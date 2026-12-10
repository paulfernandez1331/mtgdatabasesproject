#!/usr/bin/env python3
"""One-off Scryfall oracle-cards → Mongo ``cards`` refresh.

Uses ``MONGODB_URI_WRITE`` only. Never imported by the Streamlit app.
Never prints connection strings or secrets.

Upsert-only (no deletes). New oracle ids are inserted; existing oracle ids
are replaced **in place** keeping the existing Mongo ``_id`` / ``id``.

Atlas M0 (512 MB): requires a verified local JSONL backup before ``--apply``.
No on-cluster backup/staging copy.

Usage:
  python scripts/refresh_cards.py --backup-only
  python scripts/refresh_cards.py --dry-run
  python scripts/refresh_cards.py --apply
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient, ReplaceOne, TEXT
from pymongo.database import Database

BULK_META_URL = "https://api.scryfall.com/bulk-data"
USER_AGENT = "MTGPodRaterCardsRefresh/1.0 (+local one-off; contact: local)"
BACKUP_NAME = "cards_backup_20261210"
LOCAL_BACKUP = Path("data") / f"{BACKUP_NAME}.jsonl"
RING_OID = "27833a39-7a80-4cb4-9c57-88c4b323709a"
# Soft ceiling under Atlas M0 512 MB (dataSize + indexSize, uncompressed bytes).
QUOTA_SOFT_BYTES = 490 * 1024 * 1024
QUOTA_HARD_BYTES = 505 * 1024 * 1024
# Expected indexes on ``cards`` (names + keys).
EXPECTED_INDEXES = {
    "_id_": [("_id", 1)],
    "oracle_id_1": [("oracle_id", 1)],
    "name_1": [("name", 1)],
    "name_text_oracle_text_text": [("name", "text"), ("oracle_text", "text")],
}


def _load_write_uri() -> str:
    load_dotenv()
    uri = (os.environ.get("MONGODB_URI_WRITE") or "").strip()
    if not uri:
        raise SystemExit("MONGODB_URI_WRITE is not set in the environment / .env")
    return uri


def _write_db() -> Database:
    client = MongoClient(_load_write_uri(), serverSelectionTimeoutMS=30000)
    client.admin.command("ping")
    return client["mtg"]


def _request_json(url: str) -> Any:
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    attempts = 0
    while True:
        attempts += 1
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.load(resp)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempts >= 4:
                raise SystemExit(f"Failed GET {url}: {exc}") from exc
            wait = 2**attempts
            print(f"http retry {attempts} in {wait}s ({type(exc).__name__})")
            time.sleep(wait)


def _download(url: str, dest: Path) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    attempts = 0
    while True:
        attempts += 1
        try:
            total = 0
            with urllib.request.urlopen(req, timeout=600) as resp, dest.open("wb") as out:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    total += len(chunk)
            return total
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempts >= 4:
                raise SystemExit(f"Failed download after retries: {exc}") from exc
            wait = 2**attempts
            print(f"download retry {attempts} in {wait}s ({type(exc).__name__})")
            time.sleep(wait)


def fetch_oracle_bulk_meta() -> dict[str, Any]:
    data = _request_json(BULK_META_URL)
    for item in data.get("data") or []:
        if item.get("type") == "oracle_cards":
            return item
    raise SystemExit("oracle_cards entry missing from Scryfall bulk-data")


def download_oracle_bulk(dest: Path | None = None) -> tuple[Path, dict[str, Any]]:
    meta = fetch_oracle_bulk_meta()
    uri = meta.get("jsonl_download_uri")
    if not uri:
        raise SystemExit("oracle_cards jsonl_download_uri missing")
    dest = dest or (Path(tempfile.gettempdir()) / "scryfall_oracle_cards.jsonl.gz")
    expected = int(meta.get("compressed_size") or 0)
    if dest.is_file() and expected and dest.stat().st_size >= expected * 0.95:
        print("reusing_bulk", dest.name, "bytes", dest.stat().st_size)
        return dest, meta
    print("downloading_oracle_cards", meta.get("updated_at"), "→", dest.name)
    n = _download(str(uri), dest)
    print("download_ok", n)
    return dest, meta


def iter_oracle_cards(path: Path) -> Iterator[dict[str, Any]]:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:  # type: ignore[arg-type]
        for line in fh:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if isinstance(obj, dict) and obj.get("object") == "card":
                yield obj


def to_mongo_doc(scry: dict[str, Any], *, force_id: str | None = None) -> dict[str, Any]:
    """Scryfall card object → Mongo card doc. ``_id`` / ``id`` stay aligned."""
    doc = dict(scry)
    cid = force_id or str(doc.get("id") or "")
    if not cid:
        raise ValueError("card missing id")
    doc["_id"] = cid
    doc["id"] = cid
    # Drop Mongo-unfriendly None-only noise? Keep Scryfall shape as stored today.
    return doc


def quota_snapshot(db: Database) -> dict[str, Any]:
    stats = db.command("dbStats")
    data = int(stats.get("dataSize") or 0)
    index = int(stats.get("indexSize") or 0)
    storage = int(stats.get("storageSize") or 0)
    return {
        "dataSize": data,
        "indexSize": index,
        "storageSize": storage,
        "data_plus_index": data + index,
        "data_plus_index_mb": round((data + index) / 1e6, 2),
        "storage_mb": round(storage / 1e6, 2),
        "collections": stats.get("collections"),
        "objects": stats.get("objects"),
    }


def ensure_under_quota(db: Database, *, extra_bytes: int = 0) -> dict[str, Any]:
    snap = quota_snapshot(db)
    projected = snap["data_plus_index"] + max(0, extra_bytes)
    snap["projected_data_plus_index"] = projected
    snap["projected_mb"] = round(projected / 1e6, 2)
    print("quota", snap)
    if snap["data_plus_index"] >= QUOTA_SOFT_BYTES:
        raise SystemExit(
            f"Atlas quota soft ceiling reached "
            f"({snap['data_plus_index_mb']} MB data+index ≥ {QUOTA_SOFT_BYTES/1e6:.0f}); aborting"
        )
    if projected >= QUOTA_HARD_BYTES:
        raise SystemExit(
            f"projected data+index {snap['projected_mb']} MB exceeds hard ceiling "
            f"{QUOTA_HARD_BYTES/1e6:.0f}; aborting"
        )
    return snap


def dump_local_backup(db: Database, dest: Path = LOCAL_BACKUP) -> dict[str, Any]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".partial")
    if tmp.exists():
        tmp.unlink()
    count = 0
    bytes_out = 0
    oids: set[str] = set()
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        for doc in db.cards.find({}):
            # JSON-serialize; ObjectId shouldn't appear (_id is str).
            line = json.dumps(doc, ensure_ascii=False, default=str)
            fh.write(line)
            fh.write("\n")
            count += 1
            bytes_out += len(line) + 1
            oid = doc.get("oracle_id")
            if oid:
                oids.add(str(oid))
            if count % 5000 == 0:
                print("backup_progress", count)
    tmp.replace(dest)
    mongo_count = db.cards.count_documents({})
    if count != mongo_count:
        raise SystemExit(f"backup line count {count} != cards count {mongo_count}")
    # Spot-check: re-read first/last and count lines
    verify_n = 0
    first_id = last_id = None
    with dest.open(encoding="utf-8") as fh:
        for line in fh:
            verify_n += 1
            obj = json.loads(line)
            if verify_n == 1:
                first_id = obj.get("_id")
            last_id = obj.get("_id")
    if verify_n != count:
        raise SystemExit(f"backup verify lines {verify_n} != written {count}")
    meta = {
        "path": dest.as_posix(),
        "lines": count,
        "bytes": dest.stat().st_size,
        "unique_oracle_ids": len(oids),
        "first_id": first_id,
        "last_id": last_id,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }
    print("backup_ok", meta)
    return meta


def verify_local_backup(db: Database, dest: Path = LOCAL_BACKUP) -> dict[str, Any]:
    if not dest.is_file():
        raise SystemExit(f"missing local backup {dest.as_posix()}")
    mongo_count = db.cards.count_documents({})
    lines = 0
    oids: set[str] = set()
    with dest.open(encoding="utf-8") as fh:
        for line in fh:
            lines += 1
            doc = json.loads(line)
            if "_id" not in doc or "oracle_id" not in doc or "name" not in doc:
                raise SystemExit(f"backup line {lines} missing required keys")
            oids.add(str(doc["oracle_id"]))
    if lines != mongo_count:
        raise SystemExit(
            f"backup lines {lines} != live cards count {mongo_count} — re-run --backup-only"
        )
    meta = {
        "path": dest.as_posix(),
        "lines": lines,
        "bytes": dest.stat().st_size,
        "unique_oracle_ids": len(oids),
        "mongo_count": mongo_count,
    }
    print("backup_verified", meta)
    return meta


def load_existing_oracle_map(db: Database) -> dict[str, str]:
    """oracle_id → existing Mongo ``_id``."""
    out: dict[str, str] = {}
    for doc in db.cards.find({}, {"_id": 1, "oracle_id": 1}):
        oid = doc.get("oracle_id")
        if oid:
            out[str(oid)] = str(doc["_id"])
    return out


def ensure_indexes(db: Database) -> None:
    coll = db.cards
    existing = {ix["name"]: ix for ix in coll.list_indexes()}
    print("indexes_before", sorted(existing))
    if "oracle_id_1" not in existing:
        coll.create_index([("oracle_id", ASCENDING)], name="oracle_id_1")
    if "name_1" not in existing:
        coll.create_index([("name", ASCENDING)], name="name_1")
    if "name_text_oracle_text_text" not in existing:
        coll.create_index(
            [("name", TEXT), ("oracle_text", TEXT)],
            name="name_text_oracle_text_text",
            default_language="english",
        )
    after = sorted(ix["name"] for ix in coll.list_indexes())
    print("indexes_after", after)
    missing = set(EXPECTED_INDEXES) - set(after)
    if missing:
        raise SystemExit(f"missing expected indexes: {sorted(missing)}")


def plan_from_bulk(
    db: Database, bulk_path: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    existing = load_existing_oracle_map(db)
    inserts: list[dict[str, Any]] = []
    updates: list[dict[str, Any]] = []
    bulk_oids: set[str] = set()
    bulk_n = 0
    ring_doc = None
    est_insert_bytes = 0

    for scry in iter_oracle_cards(bulk_path):
        bulk_n += 1
        oid = scry.get("oracle_id")
        if not oid:
            continue
        oid = str(oid)
        bulk_oids.add(oid)
        if oid in existing:
            doc = to_mongo_doc(scry, force_id=existing[oid])
            updates.append(doc)
        else:
            doc = to_mongo_doc(scry)
            inserts.append(doc)
            est_insert_bytes += len(json.dumps(doc, ensure_ascii=False, default=str))
        if oid == RING_OID:
            ring_doc = {
                "name": doc.get("name"),
                "oracle_id": oid,
                "_id": doc.get("_id"),
                "set": doc.get("set"),
                "released_at": doc.get("released_at"),
            }

    summary = {
        "bulk_cards": bulk_n,
        "bulk_unique_oracle_ids": len(bulk_oids),
        "mongo_before": len(existing),
        "would_insert": len(inserts),
        "would_update": len(updates),
        "mongo_only_oids": len(set(existing) - bulk_oids),
        "est_insert_bytes": est_insert_bytes,
        "est_insert_mb": round(est_insert_bytes / 1e6, 3),
        "has_ring_of_unity": ring_doc is not None,
        "ring_of_unity": ring_doc,
        "sample_insert_names": [d.get("name") for d in inserts[:15]],
    }
    print("plan", {k: summary[k] for k in summary if k != "ring_of_unity"})
    print("ring_of_unity", ring_doc)
    return inserts, updates, summary


def apply_upserts(
    db: Database,
    inserts: list[dict[str, Any]],
    updates: list[dict[str, Any]],
    *,
    update_existing: bool,
) -> dict[str, Any]:
    coll = db.cards
    inserted = 0
    updated = 0
    batch: list[ReplaceOne] = []

    def flush() -> None:
        nonlocal inserted, updated, batch
        if not batch:
            return
        # Track roughly: callers pass insert ops first then updates.
        res = coll.bulk_write(batch, ordered=False)
        inserted += res.upserted_count + (res.inserted_count or 0)
        # replace with upsert=False counts as modified/matched
        updated += res.modified_count
        batch = []

    for doc in inserts:
        batch.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
        if len(batch) >= 500:
            flush()
            print("insert_progress", inserted)
    flush()
    insert_ops_done = len(inserts)

    if update_existing:
        for doc in updates:
            # No upsert: must already exist under this _id.
            batch.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=False))
            if len(batch) >= 500:
                flush()
                print("update_progress", updated)
        flush()

    return {
        "insert_ops": insert_ops_done,
        "update_ops": len(updates) if update_existing else 0,
        "bulk_inserted_or_upserted": inserted,
        "bulk_modified": updated,
    }


def post_verify(db: Database) -> dict[str, Any]:
    cards_n = db.cards.count_documents({})
    ring = db.cards.find_one({"oracle_id": RING_OID}, {"name": 1, "set": 1, "released_at": 1})
    mongo_oids = {str(d["oracle_id"]) for d in db.cards.find({}, {"oracle_id": 1}) if d.get("oracle_id")}
    missing_var = []
    for doc in db.variants.find({}, {"_id": 1, "cards": 1}):
        for c in doc.get("cards") or []:
            oid = c.get("oracleId")
            if oid and str(oid) not in mongo_oids:
                missing_var.append({"variant": doc["_id"], "oracleId": oid, "name": c.get("name")})
    tag_orphans = 0
    for doc in db.taggings.find({}, {"oracle_id": 1}):
        oid = doc.get("oracle_id")
        if oid and str(oid) not in mongo_oids:
            tag_orphans += 1
            if tag_orphans >= 5:
                break
    # Full orphan count (can be slower)
    tag_oids = {str(d["oracle_id"]) for d in db.taggings.find({}, {"oracle_id": 1}) if d.get("oracle_id")}
    tag_orphan_n = len(tag_oids - mongo_oids)
    out = {
        "cards_count": cards_n,
        "unique_oracle_ids": len(mongo_oids),
        "ring_of_unity": ring,
        "variants_oids_missing_from_cards": missing_var,
        "taggings_orphan_oracle_ids": tag_orphan_n,
        "indexes": sorted(ix["name"] for ix in db.cards.list_indexes()),
    }
    print("post_verify", out)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--backup-only",
        action="store_true",
        help=f"Dump cards → {LOCAL_BACKUP.as_posix()} and verify",
    )
    mode.add_argument("--dry-run", action="store_true", help="Plan inserts/updates; no writes")
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Verify local backup, quota-check, upsert (insert missing + update existing)",
    )
    parser.add_argument(
        "--insert-only",
        action="store_true",
        help="With --apply: only insert missing oracle ids (skip updating existing docs)",
    )
    parser.add_argument(
        "--bulk-file",
        type=Path,
        default=None,
        help="Reuse a downloaded oracle-cards .jsonl or .jsonl.gz",
    )
    args = parser.parse_args(argv)

    db = _write_db()
    print("db_name", db.name)
    print("cards_before", db.cards.count_documents({}))
    ensure_under_quota(db)

    if args.backup_only:
        dump_local_backup(db)
        verify_local_backup(db)
        return 0

    if args.bulk_file:
        bulk_path = args.bulk_file
        if not bulk_path.is_file():
            raise SystemExit(f"bulk file not found: {bulk_path}")
        meta = {"source": "reuse", "path": bulk_path.name}
        print("using_bulk_file", bulk_path.name, "bytes", bulk_path.stat().st_size)
    else:
        bulk_path, meta = download_oracle_bulk()

    inserts, updates, summary = plan_from_bulk(db, bulk_path)
    summary["bulk_meta"] = {
        "updated_at": meta.get("updated_at"),
        "compressed_size": meta.get("compressed_size"),
        "type": meta.get("type") or "oracle_cards",
    }

    if not summary.get("has_ring_of_unity"):
        raise SystemExit("Ring of Unity missing from Scryfall bulk — refusing")

    if summary["would_insert"] > 5000:
        raise SystemExit(
            f"suspiciously many inserts ({summary['would_insert']}); refusing"
        )
    if summary["bulk_unique_oracle_ids"] < 30_000:
        raise SystemExit(
            f"suspiciously small bulk ({summary['bulk_unique_oracle_ids']}); refusing"
        )

    if args.dry_run:
        print("dry-run complete (no writes)")
        out = Path("scripts") / "refresh_cards_last_dry_run.json"
        out.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        print("wrote", out.as_posix())
        return 0

    # --apply
    verify_local_backup(db)
    ensure_under_quota(db, extra_bytes=int(summary["est_insert_bytes"] * 1.5))
    if summary["would_insert"] < 1 and args.insert_only:
        print("nothing to insert")
        return 0

    update_existing = not args.insert_only
    print(
        "applying",
        {
            "inserts": len(inserts),
            "updates": len(updates) if update_existing else 0,
            "update_existing": update_existing,
        },
    )
    ups = apply_upserts(db, inserts, updates, update_existing=update_existing)
    print("upsert_result", ups)
    ensure_indexes(db)
    verify = post_verify(db)
    if verify["cards_count"] < 39_400:
        raise SystemExit(f"cards count unexpectedly low: {verify['cards_count']}")
    if not verify.get("ring_of_unity"):
        raise SystemExit("Ring of Unity still missing after apply")
    if verify["variants_oids_missing_from_cards"]:
        raise SystemExit(
            f"variants→cards gap still non-zero: {verify['variants_oids_missing_from_cards']}"
        )
    if verify["taggings_orphan_oracle_ids"] != 0:
        raise SystemExit(
            f"orphan taggings after apply: {verify['taggings_orphan_oracle_ids']}"
        )

    report = {
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "summary": summary,
        "upsert": ups,
        "verify": verify,
        "quota_after": quota_snapshot(db),
        "local_backup": LOCAL_BACKUP.as_posix(),
        "insert_only": bool(args.insert_only),
    }
    out = Path("scripts") / "refresh_cards_last_run.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("wrote", out.as_posix())
    print("apply complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
