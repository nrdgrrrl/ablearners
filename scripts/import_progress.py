#!/usr/bin/env python3
"""Restore a progress export transactionally."""

from __future__ import annotations

import argparse
import json
import sqlite3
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
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"error: input file not found: {args.input}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON in {args.input}: line {exc.lineno} column {exc.colno}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: could not read {args.input}: {exc}", file=sys.stderr)
        return 1

    try:
        init_db(database)
        db = connect(database)
        try:
            import_payload(db, payload)
        finally:
            db.close()
    except (ValueError, sqlite3.Error, OSError) as exc:
        print(f"error: could not import {args.input}: {exc}", file=sys.stderr)
        return 1
    print(f"imported progress from {args.input}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
