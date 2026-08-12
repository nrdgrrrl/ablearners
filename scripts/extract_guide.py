#!/usr/bin/env python3
"""Extract page-preserving text and render visual guide pages.

The extraction outputs are promoted as one artifact set only after text
extraction, PDF metadata inspection, and every requested render succeed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = ROOT / "sources" / "alberta-drivers-guide-2026.pdf"
OUTPUT_PATH = ROOT / "sources" / "extracted-pages.jsonl"
RENDER_DIR = ROOT / "sources" / "rendered-pages"
MANIFEST_PATH = ROOT / "sources" / "source_manifest.json"

VISUAL_TERMS = (
    "signs",
    "sign shapes",
    "traffic signal",
    "traffic signals",
    "road markings",
    "pavement markings",
    "railway crossing",
    "diagram",
    "yield sign",
    "stop sign",
)
FOOTER_RE = re.compile(r"^\s*(?:Page\s+)?(\d{1,3})\s+Driver[’']s Guide\b", re.I)
STANDALONE_PAGE_RE = re.compile(r"^\s*(?:Page\s+)?(\d{1,3})\s*$", re.I)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def printed_page(text: str) -> str | None:
    """Extract a printed page from a normal guide footer or page-only line."""

    footer_candidates: list[str] = []
    standalone_candidates: list[str] = []
    for line in text.splitlines():
        footer = FOOTER_RE.match(line)
        if footer:
            footer_candidates.append(footer.group(1))
            continue
        standalone = STANDALONE_PAGE_RE.match(line)
        if standalone:
            standalone_candidates.append(standalone.group(1))
    if footer_candidates:
        return footer_candidates[-1]
    return standalone_candidates[-1] if standalone_candidates else None


def parse_image_metadata(output: str) -> dict[int, dict[str, int]]:
    """Parse primary image objects reported by ``pdfimages -list``.

    Soft masks are implementation details of an image and are excluded from
    the count. ``image`` and ``stencil`` objects both represent page artwork.
    """

    pages: dict[int, dict[str, int]] = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 5 or not fields[0].isdigit() or fields[2] in {"smask", "mask"}:
            continue
        try:
            page = int(fields[0])
            width = int(fields[3])
            height = int(fields[4])
        except ValueError:
            continue
        summary = pages.setdefault(page, {"image_count": 0, "image_area": 0})
        summary["image_count"] += 1
        summary["image_area"] += width * height
    return pages


def pdf_image_metadata(pdf: Path) -> dict[int, dict[str, int]]:
    try:
        result = subprocess.run(
            ["pdfimages", "-list", str(pdf)],
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("pdfimages is required for image-aware extraction") from exc
    return parse_image_metadata(result.stdout)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pdf_page_count(path: Path) -> int:
    try:
        result = subprocess.run(
            ["pdfinfo", str(path)], check=True, capture_output=True, text=True
        )
    except FileNotFoundError as exc:
        raise RuntimeError("pdfinfo is required to verify source page counts") from exc
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError("pdfinfo did not report a page count")


def resolve_manifest_file(manifest: dict, manifest_path: Path) -> Path:
    value = manifest.get("file")
    if not isinstance(value, str) or not value:
        raise RuntimeError(f"source manifest {manifest_path} does not declare file")
    candidate = Path(value)
    return (candidate if candidate.is_absolute() else ROOT / candidate).resolve()


def load_source_manifest(pdf: Path, manifest_path: Path, *, explicit_override: bool) -> tuple[dict, int]:
    if not manifest_path.exists():
        raise RuntimeError(f"missing source manifest: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid source manifest: {manifest_path}") from exc
    if resolve_manifest_file(manifest, manifest_path) != pdf.resolve():
        raise RuntimeError(
            f"source manifest file does not match PDF {pdf}; provide explicit metadata with --manifest"
        )

    actual_hash = sha256(pdf)
    actual_size = pdf.stat().st_size
    actual_pages = pdf_page_count(pdf)
    if not explicit_override:
        mismatches = []
        if manifest.get("sha256") != actual_hash:
            mismatches.append("sha256")
        if manifest.get("file_size_bytes") != actual_size:
            mismatches.append("file_size_bytes")
        if manifest.get("pdf_page_count") != actual_pages:
            mismatches.append("pdf_page_count")
        if mismatches:
            raise RuntimeError(
                "source manifest does not match the checked-in PDF ("
                + ", ".join(mismatches)
                + "); run download_sources.py to refresh provenance"
            )
    else:
        # An explicitly supplied manifest is the authority for source identity;
        # derived file identity fields are refreshed so they cannot remain stale.
        manifest["sha256"] = actual_hash
        manifest["file_size_bytes"] = actual_size
        manifest["pdf_page_count"] = actual_pages
    return manifest, actual_pages


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def replace_artifacts(replacements: list[tuple[Path, Path]]) -> None:
    """Atomically promote files/directories with rollback on promotion error."""

    backups: list[tuple[Path, Path]] = []
    installed: list[Path] = []
    try:
        for _staged, destination in replacements:
            if destination.exists() or destination.is_symlink():
                backup = destination.with_name(f".{destination.name}.backup-{uuid.uuid4().hex}")
                os.replace(destination, backup)
                backups.append((destination, backup))
        for staged, destination in replacements:
            os.replace(staged, destination)
            installed.append(destination)
    except Exception:
        for destination in reversed(installed):
            _remove_path(destination)
        for destination, backup in reversed(backups):
            os.replace(backup, destination)
        raise
    else:
        for _destination, backup in backups:
            _remove_path(backup)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", type=Path, default=PDF_PATH)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="explicit source manifest required when --pdf is not the checked-in guide",
    )
    parser.add_argument("--render-dpi", type=int, default=120)
    args = parser.parse_args()

    pdf = args.pdf.resolve()
    if not pdf.exists():
        raise SystemExit(f"missing PDF: {pdf}; run download_sources.py first")
    custom_pdf = pdf != PDF_PATH.resolve()
    if custom_pdf and args.manifest is None:
        raise SystemExit("--pdf overrides require explicit source metadata via --manifest")
    manifest_path = (args.manifest or MANIFEST_PATH).resolve()

    raw = subprocess.run(
        ["pdftotext", "-raw", "-enc", "UTF-8", str(pdf), "-"],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8", errors="replace")
    pages = raw.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    manifest, source_page_count = load_source_manifest(
        pdf, manifest_path, explicit_override=custom_pdf
    )
    if len(pages) != source_page_count:
        raise RuntimeError(
            f"pdftotext returned {len(pages)} pages but pdfinfo reported {source_page_count}"
        )
    image_pages = pdf_image_metadata(pdf)

    with tempfile.TemporaryDirectory(prefix=".extract-", dir=str(RENDER_DIR.parent)) as temp_dir:
        temp_root = Path(temp_dir)
        staged_render_dir = temp_root / "rendered-pages"
        staged_render_dir.mkdir()
        staged_output = temp_root / "extracted-pages.jsonl"
        records: list[dict[str, object]] = []
        for index, page_text in enumerate(pages, start=1):
            normalized = normalize(page_text)
            keyword_visual = any(term in normalized.casefold() for term in VISUAL_TERMS)
            image_summary = image_pages.get(index, {"image_count": 0, "image_area": 0})
            metadata_visual = image_summary["image_count"] > 0
            visual = keyword_visual or metadata_visual
            rendered = None
            if visual:
                prefix = staged_render_dir / f"page-{index:03d}"
                subprocess.run(
                    [
                        "pdftoppm",
                        "-singlefile",
                        "-f",
                        str(index),
                        "-l",
                        str(index),
                        "-png",
                        "-r",
                        str(args.render_dpi),
                        str(pdf),
                        str(prefix),
                    ],
                    check=True,
                    capture_output=True,
                )
                target = prefix.with_suffix(".png")
                if not target.is_file():
                    raise RuntimeError(f"pdftoppm did not create expected render: {target}")
                rendered = str((RENDER_DIR / target.name).relative_to(ROOT))
            records.append(
                {
                    "pdf_page": index,
                    "printed_page": printed_page(page_text),
                    "text": page_text,
                    "normalized_text": normalized,
                    "text_length": len(normalized),
                    "visual_content": visual,
                    "visual_detection": (
                        "keyword+pdf_image_metadata"
                        if keyword_visual and metadata_visual
                        else "keyword"
                        if keyword_visual
                        else "pdf_image_metadata"
                        if metadata_visual
                        else "none"
                    ),
                    "image_count": image_summary["image_count"],
                    "image_area": image_summary["image_area"],
                    "rendered_image": rendered,
                }
            )

        with staged_output.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")

        manifest["extraction"] = {
            "tool": "pdftotext",
            "command": "pdftotext -raw -enc UTF-8",
            "image_metadata_tool": "pdfimages -list",
            "page_count": len(records),
            "visual_page_count": sum(bool(item["visual_content"]) for item in records),
            "image_metadata_page_count": len(image_pages),
            "render_dpi": args.render_dpi,
            "output": str(OUTPUT_PATH.relative_to(ROOT)),
        }
        staged_manifest = temp_root / "source_manifest.json"
        staged_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        # Keep the old artifact set untouched until all extraction and render
        # checks above have succeeded.
        replace_artifacts(
            [
                (staged_render_dir, RENDER_DIR),
                (staged_output, OUTPUT_PATH),
                (staged_manifest, manifest_path),
            ]
        )

    print(f"extracted {len(records)} pages; rendered {sum(bool(item['visual_content']) for item in records)} visual pages")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
