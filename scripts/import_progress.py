#!/usr/bin/env python3
"""Restore a progress export transactionally."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storage import connect, import_payload, init_db


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path, help="JSON export to restore")
    parser.add_argument("--database", type=Path, default=None)
    args = parser.parse_args()
    database = args.database or Path(__file__).resolve().parents[1] / "data" / "progress.sqlite3"
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    init_db(database)
    db = connect(database)
    try:
        import_payload(db, payload)
    finally:
        db.close()
    print(f"imported progress from {args.input}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
