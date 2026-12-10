"""Restore ``cards`` from local ``data/cards_backup_20261210.jsonl``.

Uses ``MONGODB_URI_WRITE``. Never prints the URI.
Upsert-only by ``_id`` (does not delete cards added after the backup).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient, ReplaceOne, TEXT

BACKUP = Path("data") / "cards_backup_20261210.jsonl"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true", help="Required to actually write")
    args = parser.parse_args()
    load_dotenv()
    uri = (os.environ.get("MONGODB_URI_WRITE") or "").strip()
    if not uri:
        raise SystemExit("MONGODB_URI_WRITE missing")
    if not BACKUP.is_file():
        raise SystemExit(f"missing {BACKUP}")
    if not args.yes:
        n = sum(1 for _ in BACKUP.open(encoding="utf-8"))
        print(
            "would_restore_from",
            BACKUP.as_posix(),
            "lines",
            n,
            "bytes",
            BACKUP.stat().st_size,
        )
        print("re-run with --yes to upsert these docs into cards (no deletes)")
        return 0

    client = MongoClient(uri, serverSelectionTimeoutMS=30000)
    db = client["mtg"]
    coll = db.cards
    ops: list[ReplaceOne] = []
    n = 0
    with BACKUP.open(encoding="utf-8") as fh:
        for line in fh:
            doc = json.loads(line)
            ops.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
            if len(ops) >= 500:
                coll.bulk_write(ops, ordered=False)
                n += len(ops)
                ops.clear()
                print("restored", n)
    if ops:
        coll.bulk_write(ops, ordered=False)
        n += len(ops)

    coll.create_index([("oracle_id", ASCENDING)], name="oracle_id_1")
    coll.create_index([("name", ASCENDING)], name="name_1")
    # text index may already exist
    existing = {ix["name"] for ix in coll.list_indexes()}
    if "name_text_oracle_text_text" not in existing:
        coll.create_index(
            [("name", TEXT), ("oracle_text", TEXT)],
            name="name_text_oracle_text_text",
            default_language="english",
        )
    print("done restored_ops", n, "cards_count", coll.count_documents({}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
