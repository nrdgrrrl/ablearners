#!/usr/bin/env python3
"""Export the local learner database without requiring the web app."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storage import connect, export_payload, init_db


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, help="JSON file to write")
    parser.add_argument("--database", type=Path, default=None)
    args = parser.parse_args()
    database = args.database or Path(__file__).resolve().parents[1] / "data" / "progress.sqlite3"
    init_db(database)
    db = connect(database)
    try:
        args.output.write_text(json.dumps(export_payload(db), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    finally:
        db.close()
    print(f"exported progress to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
