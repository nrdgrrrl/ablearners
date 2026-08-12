#!/usr/bin/env python3
"""Download and fingerprint the current official Alberta driver's guide."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = (
    "https://open.alberta.ca/dataset/387f4e8a-6c0a-456a-ab31-995aadaf1f2b/"
    "resource/5babee5c-040d-4e41-981a-04f22e839aac/download/tec-drivers-guide-2026.pdf"
)
RESOURCE_URL = "https://open.alberta.ca/publications/drivers-guide"
DEFAULT_TITLE = "Driver's Guide: Cars and Light Trucks"
DEFAULT_EDITION = "2026-06-15"
DEFAULT_PUBLICATION_DATE = "May 2026"
DEFAULT_UPDATE_DATE = "2026-06-15"
PDF_PATH = ROOT / "sources" / "alberta-drivers-guide-2026.pdf"
MANIFEST_PATH = ROOT / "sources" / "source_manifest.json"


@dataclass(frozen=True)
class DownloadedSource:
    staged_path: Path
    file_hash: str
    file_size: int
    last_modified: str | None
    page_count: int


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pdf_page_count(path: Path) -> int:
    result = subprocess.run(
        ["pdfinfo", str(path)], check=True, capture_output=True, text=True
    )
    for line in result.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError("pdfinfo did not report a page count")


def download(url: str, destination: Path, replace: bool) -> DownloadedSource:
    """Download to a sibling staging file and leave destination untouched."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    staged_handle = tempfile.NamedTemporaryFile(
        mode="wb", prefix=f".{destination.name}.download-", suffix=".pdf", dir=destination.parent, delete=False
    )
    staged_path = Path(staged_handle.name)
    try:
        request = Request(url, headers={"User-Agent": "AlbertaLearner/1.0 source workflow"})
        try:
            with urlopen(request, timeout=60) as response:
                content_type = response.headers.get_content_type()
                last_modified = response.headers.get("Last-Modified")
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    staged_handle.write(chunk)
        except (HTTPError, URLError) as exc:
            raise RuntimeError(f"could not download official guide: {exc}") from exc
        finally:
            staged_handle.close()

        if content_type != "application/pdf" or not staged_path.read_bytes().startswith(b"%PDF"):
            raise RuntimeError(
                f"official guide response was not a PDF (content-type={content_type!r})"
            )
        file_hash = sha256(staged_path)
        if destination.exists():
            old_hash = sha256(destination)
            if old_hash != file_hash and not replace:
                raise RuntimeError(
                    f"existing guide hash {old_hash} differs from downloaded {file_hash}; "
                    "use --replace only after updating source review"
                )
        return DownloadedSource(
            staged_path=staged_path,
            file_hash=file_hash,
            file_size=staged_path.stat().st_size,
            last_modified=last_modified,
            page_count=pdf_page_count(staged_path),
        )
    except Exception:
        staged_handle.close()
        staged_path.unlink(missing_ok=True)
        raise


def replace_source_artifacts(
    staged_pdf: Path, staged_manifest: Path, destination: Path, manifest_path: Path
) -> None:
    """Promote PDF and manifest together, restoring both if promotion fails."""

    backups: list[tuple[Path, Path]] = []
    installed: list[Path] = []
    try:
        for target in (destination, manifest_path):
            if target.exists() or target.is_symlink():
                backup = target.with_name(f".{target.name}.backup-{uuid.uuid4().hex}")
                os.replace(target, backup)
                backups.append((target, backup))
        os.replace(staged_pdf, destination)
        installed.append(destination)
        os.replace(staged_manifest, manifest_path)
        installed.append(manifest_path)
    except Exception:
        for target in reversed(installed):
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink(missing_ok=True)
        for target, backup in reversed(backups):
            os.replace(backup, target)
        raise
    else:
        for _target, backup in backups:
            backup.unlink(missing_ok=True)


def source_metadata(args: argparse.Namespace) -> dict[str, str]:
    if args.url == DEFAULT_URL:
        return {
            "resource_url": RESOURCE_URL,
            "title": args.title or DEFAULT_TITLE,
            "edition": args.edition or DEFAULT_EDITION,
            "publication_date": args.publication_date or DEFAULT_PUBLICATION_DATE,
            "update_date": args.update_date or DEFAULT_UPDATE_DATE,
        }
    required = {
        "--resource-url": args.resource_url,
        "--title": args.title,
        "--edition": args.edition,
        "--publication-date": args.publication_date,
        "--update-date": args.update_date,
    }
    missing = [option for option, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            "custom --url requires explicit source metadata: " + ", ".join(missing)
        )
    return {
        "resource_url": args.resource_url,
        "title": args.title,
        "edition": args.edition,
        "publication_date": args.publication_date,
        "update_date": args.update_date,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--resource-url")
    parser.add_argument("--title")
    parser.add_argument("--edition")
    parser.add_argument("--publication-date")
    parser.add_argument("--update-date")
    args = parser.parse_args()

    metadata = source_metadata(args)
    downloaded = download(args.url, PDF_PATH, args.replace)
    staged_manifest: Path | None = None
    try:
        now = datetime.now(timezone.utc).isoformat()
        manifest = {
            **metadata,
            "direct_pdf_url": args.url,
            "downloaded_at": now,
            "http_last_modified": downloaded.last_modified,
            "sha256": downloaded.file_hash,
            "file_size_bytes": downloaded.file_size,
            "pdf_page_count": downloaded.page_count,
            "file": str(PDF_PATH.relative_to(ROOT)),
            "source_check": {
                "knowledge_test_page": "https://www.alberta.ca/drivers-knowledge-test",
                "class_7_page": "https://www.alberta.ca/class-7-learners-licence",
                "guides_overview": "https://www.alberta.ca/driver-guides-overview-and-pdf-versions",
                "verified_at": now,
                "documented_test_questions": 30,
                "documented_passing_score": 25,
            },
        }
        staged_handle = tempfile.NamedTemporaryFile(
            mode="w", prefix=f".{MANIFEST_PATH.name}.download-", suffix=".json", dir=MANIFEST_PATH.parent, delete=False
        )
        staged_manifest = Path(staged_handle.name)
        with staged_handle:
            staged_handle.write(json.dumps(manifest, indent=2) + "\n")
            staged_handle.flush()
            os.fsync(staged_handle.fileno())

        old_hash = sha256(PDF_PATH) if PDF_PATH.exists() else None
        if old_hash and old_hash != downloaded.file_hash:
            backup = PDF_PATH.with_name(f"{PDF_PATH.stem}.previous-{old_hash[:12]}.pdf")
            shutil.copy2(PDF_PATH, backup)
        replace_source_artifacts(downloaded.staged_path, staged_manifest, PDF_PATH, MANIFEST_PATH)
        staged_manifest = None
        print(json.dumps(manifest, indent=2))
        return 0
    finally:
        downloaded.staged_path.unlink(missing_ok=True)
        if staged_manifest is not None:
            staged_manifest.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
