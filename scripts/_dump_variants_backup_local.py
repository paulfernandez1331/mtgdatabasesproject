"""Dump Atlas variants_backup_20261210 → local JSONL, then free Atlas space."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
uri = (os.environ.get("MONGODB_URI_WRITE") or "").strip()
if not uri:
    raise SystemExit("MONGODB_URI_WRITE missing")

OUT = Path("data") / "variants_backup_20261210.jsonl"
OUT.parent.mkdir(parents=True, exist_ok=True)

client = MongoClient(uri, serverSelectionTimeoutMS=30000)
db = client["mtg"]
bak = db["variants_backup_20261210"]
expected = bak.count_documents({})
print("backup_count", expected)

n = 0
with OUT.open("w", encoding="utf-8") as fh:
    for doc in bak.find({}):
        fh.write(json.dumps(doc, ensure_ascii=False, default=str) + "\n")
        n += 1
        if n % 20000 == 0:
            print("dumped", n)

print("dumped_lines", n, "bytes", OUT.stat().st_size)
if n != expected:
    raise SystemExit(f"dump count mismatch {n} != {expected}")

# Free Atlas quota: drop partial staging + backup (local dump is rollback source).
for name in ("variants_staging", "variants_backup_20261210"):
    if name in db.list_collection_names():
        db.drop_collection(name)
        print("dropped", name)

print("remaining", sorted(db.list_collection_names()))
print("variants_count", db.variants.count_documents({}))
