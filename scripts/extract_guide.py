#!/usr/bin/env python3
"""Extract page-preserving text and render visual guide pages."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PDF_PATH = ROOT / "sources" / "alberta-drivers-guide-2026.pdf"
OUTPUT_PATH = ROOT / "sources" / "extracted-pages.jsonl"
RENDER_DIR = ROOT / "sources" / "rendered-pages"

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


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def printed_page(text: str) -> str | None:
    candidates = re.findall(r"(?:^|\n)\s*(?:Page\s+)?(\d{1,3})\s*(?:$|\n)", text)
    return candidates[-1] if candidates else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", type=Path, default=PDF_PATH)
    parser.add_argument("--render-dpi", type=int, default=120)
    args = parser.parse_args()

    if not args.pdf.exists():
        raise SystemExit(f"missing PDF: {args.pdf}; run download_sources.py first")
    raw = subprocess.run(
        ["pdftotext", "-raw", "-enc", "UTF-8", str(args.pdf), "-"],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8", errors="replace")
    pages = raw.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()

    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    for old in RENDER_DIR.glob("page-*.png"):
        old.unlink()

    records: list[dict[str, object]] = []
    for index, page_text in enumerate(pages, start=1):
        normalized = normalize(page_text)
        visual = any(term in normalized.lower() for term in VISUAL_TERMS)
        rendered = None
        if visual:
            prefix = RENDER_DIR / f"page-{index:03d}"
            subprocess.run(
                [
                    "pdftoppm",
                    "-f",
                    str(index),
                    "-l",
                    str(index),
                    "-png",
                    "-r",
                    str(args.render_dpi),
                    str(args.pdf),
                    str(prefix),
                ],
                check=True,
                capture_output=True,
            )
            generated = prefix.with_name(prefix.name + f"-{index}.png")
            target = RENDER_DIR / f"page-{index:03d}.png"
            if generated.exists():
                generated.replace(target)
            rendered = str(target.relative_to(ROOT))
        records.append(
            {
                "pdf_page": index,
                "printed_page": printed_page(page_text),
                "text": page_text,
                "normalized_text": normalized,
                "text_length": len(normalized),
                "visual_content": visual,
                "rendered_image": rendered,
            }
        )

    with OUTPUT_PATH.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    manifest_path = ROOT / "sources" / "source_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["extraction"] = {
            "tool": "pdftotext",
            "command": "pdftotext -raw -enc UTF-8",
            "page_count": len(records),
            "visual_page_count": sum(bool(item["visual_content"]) for item in records),
            "render_dpi": args.render_dpi,
            "output": str(OUTPUT_PATH.relative_to(ROOT)),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"extracted {len(records)} pages; rendered {sum(bool(item['visual_content']) for item in records)} visual pages")


if __name__ == "__main__":
    main()
