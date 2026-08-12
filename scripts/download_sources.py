#!/usr/bin/env python3
"""Download and fingerprint the current official Alberta driver's guide."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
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
PDF_PATH = ROOT / "sources" / "alberta-drivers-guide-2026.pdf"
MANIFEST_PATH = ROOT / "sources" / "source_manifest.json"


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


def download(url: str, destination: Path, replace: bool) -> tuple[str, int, str | None]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = Request(url, headers={"User-Agent": "AlbertaLearner/1.0 source workflow"})
    try:
        with urlopen(request, timeout=60) as response:
            content_type = response.headers.get_content_type()
            data = response.read()
            last_modified = response.headers.get("Last-Modified")
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"could not download official guide: {exc}") from exc

    if content_type != "application/pdf" or not data.startswith(b"%PDF"):
        raise RuntimeError(
            f"official guide response was not a PDF (content-type={content_type!r})"
        )

    new_hash = hashlib.sha256(data).hexdigest()
    if destination.exists():
        old_hash = sha256(destination)
        if old_hash != new_hash and not replace:
            raise RuntimeError(
                f"existing guide hash {old_hash} differs from downloaded {new_hash}; "
                "use --replace only after updating source review"
            )
        if old_hash != new_hash:
            backup = destination.with_name(f"{destination.stem}.previous-{old_hash[:12]}.pdf")
            shutil.copy2(destination, backup)
    destination.write_bytes(data)
    return new_hash, len(data), last_modified


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()

    file_hash, file_size, last_modified = download(args.url, PDF_PATH, args.replace)
    manifest = {
        "resource_url": RESOURCE_URL,
        "direct_pdf_url": args.url,
        "title": "Driver's Guide: Cars and Light Trucks",
        "edition": "2026-06-15",
        "publication_date": "May 2026",
        "update_date": "2026-06-15",
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "http_last_modified": last_modified,
        "sha256": file_hash,
        "file_size_bytes": file_size,
        "pdf_page_count": pdf_page_count(PDF_PATH),
        "file": str(PDF_PATH.relative_to(ROOT)),
        "source_check": {
            "knowledge_test_page": "https://www.alberta.ca/drivers-knowledge-test",
            "class_7_page": "https://www.alberta.ca/class-7-learners-licence",
            "guides_overview": "https://www.alberta.ca/driver-guides-overview-and-pdf-versions",
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "documented_test_questions": 30,
            "documented_passing_score": 25,
        },
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
