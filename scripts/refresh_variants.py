#!/usr/bin/env python3
"""One-off Commander Spellbook → Mongo ``variants`` refresh.

Uses ``MONGODB_URI_WRITE`` only. Never imported by the Streamlit app.
Never prints connection strings or secrets.

Usage:
  python scripts/refresh_variants.py --dry-run
  python scripts/refresh_variants.py --apply
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

from dotenv import load_dotenv
from pymongo import MongoClient, ReplaceOne, ASCENDING
from pymongo.collection import Collection
from pymongo.database import Database

BULK_URL = "https://json.commanderspellbook.com/variants.json"
BACKUP_NAME = "variants_backup_20261210"
STAGING_NAME = "variants_staging"
USER_AGENT = "MTGPodRaterVariantsRefresh/1.0 (+local one-off; contact: local)"
OK_STATUSES = frozenset({"OK", "ok", "Ok"})
# Match existing app docs: only these top-level fields.
DOC_KEYS = ("_id", "identity", "popularity", "bracketTag", "produces", "cards")


def _load_write_uri() -> str:
    load_dotenv()
    uri = (os.environ.get("MONGODB_URI_WRITE") or "").strip()
    if not uri:
        raise SystemExit("MONGODB_URI_WRITE is not set in the environment / .env")
    return uri


def _write_db() -> Database:
    # Short-lived client for this script only. DB name matches the app (`mtg`).
    client = MongoClient(_load_write_uri(), serverSelectionTimeoutMS=30000)
    client.admin.command("ping")
    return client["mtg"]


def _download_bulk(dest: Path) -> dict[str, str]:
    """Stream bulk JSON to disk. Returns {bytes, content_type} metadata only."""
    req = urllib.request.Request(BULK_URL, headers={"User-Agent": USER_AGENT})
    attempts = 0
    while True:
        attempts += 1
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                total = 0
                with dest.open("wb") as out:
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        total += len(chunk)
                return {
                    "bytes": str(total),
                    "content_type": str(resp.headers.get("Content-Type") or ""),
                }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempts >= 4:
                raise SystemExit(f"Failed to download bulk JSON after retries: {exc}") from exc
            wait = 2**attempts
            print(f"download retry {attempts} in {wait}s ({type(exc).__name__})")
            time.sleep(wait)


def _iter_bulk_variants(path: Path) -> Iterator[dict[str, Any]]:
    import ijson  # optional dependency for this script only

    with path.open("rb") as fh:
        for item in ijson.items(fh, "variants.item"):
            if isinstance(item, dict):
                yield item


def _peek_bulk_meta(path: Path) -> dict[str, Any]:
    """Read tiny header fields without loading the whole file."""
    import ijson

    meta: dict[str, Any] = {}
    with path.open("rb") as fh:
        parser = ijson.parse(fh)
        for prefix, event, value in parser:
            if prefix == "timestamp" and event == "string":
                meta["timestamp"] = value
            elif prefix == "version" and event == "string":
                meta["version"] = value
            if "timestamp" in meta and "version" in meta:
                break
            # Stop once we enter the variants array.
            if prefix == "variants" and event == "start_array":
                break
    return meta


def transform_variant(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Map Spellbook bulk/API variant → our Mongo doc schema, or None to skip."""
    status = str(raw.get("status") or "")
    if status not in OK_STATUSES:
        return None
    vid = raw.get("id")
    if not vid or not isinstance(vid, str):
        return None

    cards_out: list[dict[str, Any]] = []
    for use in raw.get("uses") or []:
        if not isinstance(use, dict):
            return None
        card = use.get("card") or {}
        if not isinstance(card, dict):
            return None
        oid = card.get("oracleId") or card.get("oracle_id")
        name = card.get("name")
        cid = card.get("id")
        if not oid or not str(oid).strip() or not name:
            # Template / unresolved piece — existing snapshot only stores concrete uses.
            return None
        entry: dict[str, Any] = {
            "name": str(name),
            "oracleId": str(oid),
            "id": int(cid) if cid is not None else None,
        }
        if entry["id"] is None:
            entry.pop("id")
        cards_out.append(entry)

    if len(cards_out) < 1:
        return None

    produces: list[str] = []
    for p in raw.get("produces") or []:
        if isinstance(p, dict):
            feat = p.get("feature") or {}
            pname = feat.get("name") if isinstance(feat, dict) else None
            if pname:
                produces.append(str(pname))
        elif p:
            produces.append(str(p))

    pop = raw.get("popularity")
    try:
        popularity = int(pop or 0)
    except (TypeError, ValueError):
        popularity = 0

    doc = {
        "_id": str(vid),
        "identity": str(raw.get("identity") or ""),
        "popularity": popularity,
        "bracketTag": str(raw.get("bracketTag") or "") or None,
        "produces": produces,
        "cards": cards_out,
    }
    return doc


def _oracle_set(db: Database) -> set[str]:
    oids: set[str] = set()
    for doc in db.cards.find({}, {"oracle_id": 1}):
        oid = doc.get("oracle_id")
        if oid:
            oids.add(str(oid))
    return oids


def build_docs_from_bulk(
    path: Path, known_oids: set[str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: dict[str, Any] = Counter()
    unmatched_oids: Counter[str] = Counter()
    docs: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    target = None

    for raw in _iter_bulk_variants(path):
        stats["raw"] += 1
        status = str(raw.get("status") or "")
        stats[f"status:{status or 'missing'}"] += 1
        doc = transform_variant(raw)
        if doc is None:
            stats["skipped"] += 1
            continue
        if doc["_id"] in seen_ids:
            stats["duplicate_id"] += 1
            continue
        seen_ids.add(doc["_id"])

        missing = 0
        for card in doc["cards"]:
            oid = card["oracleId"]
            if oid not in known_oids:
                unmatched_oids[oid] += 1
                missing += 1
        if missing:
            stats["docs_with_unmatched_oid"] += 1

        docs.append(doc)
        stats["kept"] += 1
        if doc["_id"] == "3519-8294":
            target = doc

    summary = {
        "raw": stats["raw"],
        "kept": stats["kept"],
        "skipped": stats["skipped"],
        "duplicate_id": stats["duplicate_id"],
        "docs_with_unmatched_oid": stats["docs_with_unmatched_oid"],
        "status_counts": {
            k.split(":", 1)[1]: v for k, v in stats.items() if k.startswith("status:")
        },
        "unique_unmatched_oids": len(unmatched_oids),
        "unmatched_oid_mentions": int(sum(unmatched_oids.values())),
        "top_unmatched_oids": unmatched_oids.most_common(10),
        "has_3519_8294": target is not None,
        "sample_3519_8294": target,
    }
    return docs, summary


def ensure_indexes(coll: Collection) -> None:
    # Match production: _id implicit + cards.oracleId_1
    coll.create_index([("cards.oracleId", ASCENDING)], name="cards.oracleId_1")


def backup_variants(db: Database) -> int:
    if BACKUP_NAME in db.list_collection_names():
        existing = db[BACKUP_NAME].count_documents({})
        src = db.variants.count_documents({})
        if existing == src and existing > 0:
            print(f"backup {BACKUP_NAME} already exists with matching count {existing}")
            return existing
        raise SystemExit(
            f"{BACKUP_NAME} already exists with count {existing} "
            f"(variants={src}); refusing to overwrite"
        )
    src_count = db.variants.count_documents({})
    # $out replaces the named collection atomically from the aggregation.
    list(db.variants.aggregate([{"$out": BACKUP_NAME}], allowDiskUse=True))
    bak = db[BACKUP_NAME].count_documents({})
    if bak != src_count:
        raise SystemExit(f"backup count mismatch: variants={src_count} backup={bak}")
    # Mirror index on backup for convenience (not required).
    ensure_indexes(db[BACKUP_NAME])
    print(f"backup ok: {BACKUP_NAME} count={bak}")
    return bak


def load_staging(db: Database, docs: list[dict[str, Any]]) -> int:
    if STAGING_NAME in db.list_collection_names():
        db.drop_collection(STAGING_NAME)
    staging = db[STAGING_NAME]
    if not docs:
        raise SystemExit("no docs to stage")
    # Insert in batches
    batch: list[dict[str, Any]] = []
    n = 0
    for doc in docs:
        batch.append(doc)
        if len(batch) >= 1000:
            staging.insert_many(batch, ordered=False)
            n += len(batch)
            batch.clear()
    if batch:
        staging.insert_many(batch, ordered=False)
        n += len(batch)
    ensure_indexes(staging)
    got = staging.count_documents({})
    if got != len(docs):
        raise SystemExit(f"staging count mismatch: inserted~{n} count={got} expected={len(docs)}")
    print(f"staging ok: {STAGING_NAME} count={got}")
    return got


def validate_staging(db: Database, summary: dict[str, Any]) -> None:
    staging = db[STAGING_NAME]
    n = staging.count_documents({})
    sample = staging.find_one()
    if not sample or set(sample.keys()) - {"_id"} != {
        "identity",
        "popularity",
        "bracketTag",
        "produces",
        "cards",
    }:
        # bracketTag may be null; keys should still be present
        keys = set(sample.keys()) if sample else set()
        expected = {"_id", "identity", "popularity", "bracketTag", "produces", "cards"}
        if keys != expected:
            raise SystemExit(f"schema mismatch on staging sample keys={sorted(keys)}")
    card0 = (sample.get("cards") or [{}])[0]
    if not {"name", "oracleId"} <= set(card0.keys()):
        raise SystemExit(f"card schema mismatch: {card0}")

    target = staging.find_one({"_id": "3519-8294"})
    if not target:
        raise SystemExit("staging missing spot-check variant 3519-8294 — aborting before upsert")
    names = [c.get("name") for c in target.get("cards") or []]
    if "Food Chain" not in names or not any(n and "Khan" in n for n in names):
        raise SystemExit(f"3519-8294 cards unexpected: {names}")
    known = _oracle_set(db)
    for c in target.get("cards") or []:
        oid = c.get("oracleId")
        if oid not in known:
            raise SystemExit(f"3519-8294 oracleId {oid} not in cards collection")
    print(
        f"staging validate ok: count={n} has_3519_8294=True "
        f"cards={names} bracket={target.get('bracketTag')}"
    )
    if summary.get("unique_unmatched_oids", 0) > 5000:
        raise SystemExit(
            f"too many unmatched oracle ids ({summary['unique_unmatched_oids']}); aborting"
        )


def upsert_docs(db: Database, docs: Iterable[dict[str, Any]]) -> dict[str, int]:
    variants = db.variants
    ops: list[ReplaceOne] = []
    upserted = 0
    modified = 0
    matched = 0
    batch_n = 0
    for doc in docs:
        ops.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
        if len(ops) >= 1000:
            res = variants.bulk_write(ops, ordered=False)
            upserted += res.upserted_count
            modified += res.modified_count
            matched += res.matched_count
            batch_n += len(ops)
            ops.clear()
            print(f"  upsert progress ~{batch_n}")
    if ops:
        res = variants.bulk_write(ops, ordered=False)
        upserted += res.upserted_count
        modified += res.modified_count
        matched += res.matched_count
        batch_n += len(ops)
    ensure_indexes(variants)
    bak_count = (
        db[BACKUP_NAME].count_documents({})
        if BACKUP_NAME in db.list_collection_names()
        else 0
    )
    return {
        "bulk_ops": batch_n,
        "upserted": upserted,
        "modified": modified,
        "matched": matched,
        "variants_count": variants.count_documents({}),
        "backup_count": bak_count,
    }


def upsert_into_variants(db: Database) -> dict[str, int]:
    staging = db[STAGING_NAME]
    result = upsert_docs(db, staging.find({}))
    result["staging_count"] = staging.count_documents({})
    return result


def old_only_count(db: Database) -> int:
    """Docs in variants (post-upsert≈union) that were only in the pre-refresh backup.

    After upsert-without-delete, old-only == backup ids not in staging.
    """
    # Prefer aggregation against staging ids.
    pipe = [
        {
            "$lookup": {
                "from": STAGING_NAME,
                "localField": "_id",
                "foreignField": "_id",
                "as": "s",
            }
        },
        {"$match": {"s": {"$size": 0}}},
        {"$count": "n"},
    ]
    rows = list(db[BACKUP_NAME].aggregate(pipe, allowDiskUse=True))
    return int(rows[0]["n"]) if rows else 0


def dry_run(db: Database, bulk_path: Path) -> dict[str, Any]:
    meta = _peek_bulk_meta(bulk_path)
    print("bulk_meta", meta)
    print("loading cards.oracle_id set…")
    known = _oracle_set(db)
    print("cards_oracle_ids", len(known))
    print("transforming variants (stream)…")
    docs, summary = build_docs_from_bulk(bulk_path, known)
    before = db.variants.count_documents({})
    summary["variants_before"] = before
    summary["bulk_meta"] = meta
    # Estimate new vs update
    existing_ids = set()
    # Only sample check for dry-run speed: count intersection via staging would be heavy;
    # compute with a set of new ids vs existing for the kept set.
    print("scanning existing _id set…")
    for doc in db.variants.find({}, {"_id": 1}):
        existing_ids.add(doc["_id"])
    new_ids = [d["_id"] for d in docs if d["_id"] not in existing_ids]
    update_ids = [d["_id"] for d in docs if d["_id"] in existing_ids]
    old_only = len(existing_ids) - len(update_ids)
    summary["would_insert"] = len(new_ids)
    summary["would_replace"] = len(update_ids)
    summary["old_snapshot_only_estimate"] = old_only
    # Spot-check
    t = summary.get("sample_3519_8294")
    if t:
        print(
            "spot_check_3519_8294",
            {
                "cards": [c.get("name") for c in t.get("cards") or []],
                "identity": t.get("identity"),
                "bracketTag": t.get("bracketTag"),
                "popularity": t.get("popularity"),
                "produces_n": len(t.get("produces") or []),
                "oids_in_cards": all(
                    c["oracleId"] in known for c in (t.get("cards") or [])
                ),
            },
        )
    else:
        print("spot_check_3519_8294 MISSING in transformed set")
    print(
        "dry_run_summary",
        {
            k: summary[k]
            for k in (
                "raw",
                "kept",
                "skipped",
                "variants_before",
                "would_insert",
                "would_replace",
                "old_snapshot_only_estimate",
                "docs_with_unmatched_oid",
                "unique_unmatched_oids",
                "unmatched_oid_mentions",
                "has_3519_8294",
                "status_counts",
            )
            if k in summary
        },
    )
    print("top_unmatched_oids", summary.get("top_unmatched_oids"))
    return {"docs": docs, "summary": summary, "known": known}


def validate_docs_in_memory(
    db: Database, docs: list[dict[str, Any]], summary: dict[str, Any]
) -> None:
    if not docs:
        raise SystemExit("no docs")
    sample = docs[0]
    expected = {"_id", "identity", "popularity", "bracketTag", "produces", "cards"}
    if set(sample.keys()) != expected:
        raise SystemExit(f"schema mismatch keys={sorted(sample.keys())}")
    target = summary.get("sample_3519_8294")
    if not target:
        raise SystemExit("missing spot-check variant 3519-8294 — aborting before upsert")
    names = [c.get("name") for c in target.get("cards") or []]
    if "Food Chain" not in names or not any(n and "Khan" in n for n in names):
        raise SystemExit(f"3519-8294 cards unexpected: {names}")
    known = _oracle_set(db)
    for c in target.get("cards") or []:
        if c.get("oracleId") not in known:
            raise SystemExit(f"3519-8294 oracleId {c.get('oracleId')} not in cards")
    print(
        f"memory validate ok: docs={len(docs)} has_3519_8294=True "
        f"cards={names} bracket={target.get('bracketTag')}"
    )
    if summary.get("unique_unmatched_oids", 0) > 5000:
        raise SystemExit(
            f"too many unmatched oracle ids ({summary['unique_unmatched_oids']}); aborting"
        )


def apply_refresh(
    db: Database, bulk_path: Path, *, direct: bool = False
) -> dict[str, Any]:
    result = dry_run(db, bulk_path)
    docs: list[dict[str, Any]] = result["docs"]
    summary: dict[str, Any] = result["summary"]

    if not summary.get("has_3519_8294"):
        raise SystemExit("dry-run missing 3519-8294 — refusing apply")
    if summary["kept"] < 100_000:
        raise SystemExit(f"suspiciously low kept count {summary['kept']} — refusing apply")
    if summary["unique_unmatched_oids"] > 5000:
        raise SystemExit("unmatched oid threshold exceeded — refusing apply")

    local_backup = Path("data") / f"{BACKUP_NAME}.jsonl"
    if direct:
        if not local_backup.is_file():
            raise SystemExit(
                f"--direct requires local backup at {local_backup.as_posix()} "
                "(dump variants first; Atlas free tier cannot hold a second copy)"
            )
        print("using_local_backup", local_backup.as_posix(), "bytes", local_backup.stat().st_size)
        validate_docs_in_memory(db, docs, summary)
        print("upserting into variants (direct, no Atlas staging)…")
        ups = upsert_docs(db, docs)
        print("upsert_result", ups)
        # Old-only ≈ before estimate from dry-run (backup ids not in new set).
        new_ids = {d["_id"] for d in docs}
        old_only = 0
        with local_backup.open(encoding="utf-8") as fh:
            for line in fh:
                doc = json.loads(line)
                if doc.get("_id") not in new_ids:
                    old_only += 1
        print("old_snapshot_only", old_only)
        mode = "direct_local_backup"
    else:
        print("creating Atlas backup…")
        backup_variants(db)
        print("loading staging…")
        load_staging(db, docs)
        print("validating staging…")
        validate_staging(db, summary)
        print("upserting into variants…")
        ups = upsert_into_variants(db)
        print("upsert_result", ups)
        old_only = old_only_count(db)
        print("old_snapshot_only", old_only)
        print("dropping staging…")
        db.drop_collection(STAGING_NAME)
        print("done. Atlas backup retained:", BACKUP_NAME)
        mode = "atlas_backup_and_staging"

    return {
        "mode": mode,
        "summary": {
            k: summary[k]
            for k in summary
            if k != "sample_3519_8294" and k != "top_unmatched_oids"
        },
        "upsert": ups,
        "old_snapshot_only": old_only,
        "spot_3519_8294": summary.get("sample_3519_8294"),
        "top_unmatched_oids": summary.get("top_unmatched_oids"),
        "local_backup": local_backup.as_posix() if local_backup.is_file() else None,
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Fetch+transform; no writes")
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Atlas backup + staging + upsert (needs free cluster storage)",
    )
    mode.add_argument(
        "--apply-direct",
        action="store_true",
        help=(
            "Upsert using in-memory validation; requires data/"
            f"{BACKUP_NAME}.jsonl local backup (for Atlas free-tier quotas)"
        ),
    )
    parser.add_argument(
        "--bulk-file",
        type=Path,
        default=None,
        help="Reuse a previously downloaded variants.json",
    )
    args = parser.parse_args(argv)

    db = _write_db()
    # Confirm DB identity without secrets
    print("db_name", db.name)
    print("variants_before", db.variants.count_documents({}))
    print("indexes", [ix.get("name") for ix in db.variants.list_indexes()])

    if args.bulk_file:
        bulk_path = args.bulk_file
        if not bulk_path.is_file():
            raise SystemExit(f"bulk file not found: {bulk_path}")
        print("using_bulk_file", bulk_path.name, "bytes", bulk_path.stat().st_size)
    else:
        tmp = Path(tempfile.gettempdir()) / "spellbook_variants.json"
        print("downloading", BULK_URL, "→", tmp.name)
        meta = _download_bulk(tmp)
        print("download_ok", meta)
        bulk_path = tmp

    if args.dry_run:
        dry_run(db, bulk_path)
        print("dry-run complete (no writes)")
        return 0

    report = apply_refresh(db, bulk_path, direct=bool(args.apply_direct))
    out = Path("scripts") / "refresh_variants_last_run.json"
    # Strip large nested card lists from spot check in saved report
    spot = report.get("spot_3519_8294")
    if isinstance(spot, dict):
        report["spot_3519_8294"] = {
            "_id": spot.get("_id"),
            "identity": spot.get("identity"),
            "bracketTag": spot.get("bracketTag"),
            "popularity": spot.get("popularity"),
            "produces": spot.get("produces"),
            "cards": [
                {"name": c.get("name"), "oracleId": c.get("oracleId"), "id": c.get("id")}
                for c in (spot.get("cards") or [])
            ],
        }
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("wrote", out.as_posix())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
