"""Read-only MongoDB access for the mtg database."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database


class ConfigError(RuntimeError):
    pass


def _secret_mongodb_uri() -> str:
    """Read MONGODB_URI from Streamlit secrets when the runtime provides them."""
    try:
        import streamlit as st

        if not hasattr(st, "secrets"):
            return ""
        # st.secrets may raise if no secrets file / Cloud secrets are configured.
        secret = st.secrets.get("MONGODB_URI", "")
        return str(secret or "").strip()
    except Exception:
        return ""


def _load_uri() -> str:
    """Resolve the read-only Mongo URI.

    Order: Streamlit secrets → process env → ``.env`` via python-dotenv.
    Never reads ``MONGODB_URI_WRITE`` (ETL-only).
    """
    uri = _secret_mongodb_uri()
    if not uri:
        uri = os.environ.get("MONGODB_URI", "").strip()
    if not uri:
        from dotenv import load_dotenv

        load_dotenv()
        uri = os.environ.get("MONGODB_URI", "").strip()

    if not uri or uri.startswith("PASTE_") or "PASSWORD" in uri and "READONLY_USER" in uri:
        raise ConfigError(
            "MONGODB_URI is not configured.\n\n"
            "• Streamlit Community Cloud: App settings → Secrets, set "
            'MONGODB_URI = "mongodb+srv://…" (read-only Atlas user).\n'
            "• Local: copy .streamlit/secrets.toml.example → "
            ".streamlit/secrets.toml, or set MONGODB_URI in a .env file.\n"
            "See DEPLOY.md for Atlas IP allowlist (0.0.0.0/0) and deploy steps."
        )
    return uri


@lru_cache(maxsize=1)
def get_client() -> MongoClient:
    uri = _load_uri()
    client = MongoClient(
        uri,
        serverSelectionTimeoutMS=20000,
        connectTimeoutMS=20000,
        # Read preference primary is fine for Atlas; no writes issued.
    )
    client.admin.command("ping")
    return client


def get_db() -> Database:
    return get_client()["mtg"]


def resolve_card_names(names: list[str]) -> dict[str, dict[str, Any]]:
    """Map decklist names -> card docs (oracle_id, name, cmc, type_line, color_identity).

    Returns dict keyed by the *input* name (as provided after cleaning).
    """
    db = get_db()
    cleaned = [n.strip() for n in names if n and n.strip()]
    unique = list(dict.fromkeys(cleaned))
    if not unique:
        return {}

    projection = {
        "name": 1,
        "oracle_id": 1,
        "cmc": 1,
        "type_line": 1,
        "color_identity": 1,
        "mana_cost": 1,
        "oracle_text": 1,
        "power": 1,
        "toughness": 1,
        "loyalty": 1,
        "layout": 1,
        "keywords": 1,
        "produced_mana": 1,
        "game_changer": 1,
        "edhrec_rank": 1,
        "legalities.commander": 1,
        "image_uris": 1,
        "card_faces": 1,
    }

    # Exact match batch (uses name index).
    found: dict[str, dict[str, Any]] = {}
    docs = list(db.cards.find({"name": {"$in": unique}}, projection))
    by_name_groups: dict[str, list[dict[str, Any]]] = {}
    for d in docs:
        by_name_groups.setdefault(d["name"], []).append(d)

    _SKIP_LAYOUTS = {
        "art_series",
        "token",
        "double_faced_token",
        "emblem",
        "planar",
        "scheme",
        "vanguard",
    }

    def _prefer_doc(candidates: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not candidates:
            return None
        playable = [
            c
            for c in candidates
            if (c.get("layout") or "normal") not in _SKIP_LAYOUTS
        ]
        pool = playable or candidates
        # Prefer docs that already have oracle text or image_uris / faces.
        pool = sorted(
            pool,
            key=lambda c: (
                0 if c.get("oracle_text") or c.get("card_faces") else 1,
                0 if c.get("image_uris") else 1,
                0 if (c.get("legalities") or {}).get("commander") == "legal" else 1,
            ),
        )
        return pool[0]

    def _with_images(doc: dict[str, Any]) -> dict[str, Any]:
        faces = doc.get("card_faces") or []
        needs_copy = False
        out = doc
        if not doc.get("image_uris") and faces and isinstance(faces[0], dict):
            if faces[0].get("image_uris"):
                out = dict(doc)
                out["image_uris"] = faces[0]["image_uris"]
                needs_copy = True
        if not doc.get("oracle_text") and faces:
            texts = [
                str(f.get("oracle_text"))
                for f in faces
                if isinstance(f, dict) and f.get("oracle_text")
            ]
            if texts:
                if not needs_copy:
                    out = dict(out)
                    needs_copy = True
                out["oracle_text"] = "\n\n".join(texts)
        if not doc.get("mana_cost") and faces and isinstance(faces[0], dict):
            if faces[0].get("mana_cost"):
                if not needs_copy:
                    out = dict(out)
                    needs_copy = True
                out["mana_cost"] = faces[0]["mana_cost"]
        if not doc.get("type_line") and faces and isinstance(faces[0], dict):
            if faces[0].get("type_line"):
                if not needs_copy:
                    out = dict(out)
                    needs_copy = True
                out["type_line"] = faces[0]["type_line"]
        if doc.get("power") is None and faces and isinstance(faces[0], dict):
            if faces[0].get("power") is not None:
                if not needs_copy:
                    out = dict(out)
                    needs_copy = True
                out["power"] = faces[0].get("power")
                out["toughness"] = faces[0].get("toughness")
        return out

    def _find_regex(pattern: str) -> dict[str, Any] | None:
        matches = list(
            db.cards.find(
                {"name": {"$regex": pattern, "$options": "i"}},
                projection,
            ).limit(12)
        )
        return _prefer_doc(matches)

    for n in unique:
        doc = _prefer_doc(by_name_groups.get(n) or [])
        if doc:
            found[n] = _with_images(doc)

    missing = [n for n in unique if n not in found]
    if missing:
        # Case-insensitive exact fallback for stubborn capitalization.
        for n in missing:
            doc = _find_regex(f"^{re.escape(n)}$")
            if doc:
                found[n] = _with_images(doc)

    still = [n for n in unique if n not in found]
    if still:
        # Front-face of DFCs: "Front // Back" → try front only / full DFC name.
        for n in still:
            if "//" in n:
                front = n.split("//", 1)[0].strip()
                doc = _prefer_doc(by_name_groups.get(front) or []) or _find_regex(
                    f"^{re.escape(front)}$"
                )
                if doc:
                    found[n] = _with_images(doc)
                    continue
            # Try matching cards whose name starts with the query (DFC stored as full name).
            doc = _find_regex(f"^{re.escape(n)}(\\s*//|$)")
            if doc:
                found[n] = _with_images(doc)

    return found


def tag_counts_for_oracle_ids(oracle_ids: list[str]) -> dict[str, set[str]]:
    """Return mapping tag_slug -> set of oracle_ids in the deck with that tag."""
    if not oracle_ids:
        return {}
    db = get_db()
    pipeline = [
        {"$match": {"oracle_id": {"$in": oracle_ids}}},
        {
            "$group": {
                "_id": "$tag_slug",
                "oracle_ids": {"$addToSet": "$oracle_id"},
            }
        },
    ]
    out: dict[str, set[str]] = {}
    for row in db.taggings.aggregate(pipeline, allowDiskUse=True):
        out[row["_id"]] = set(row["oracle_ids"])
    return out


def tagging_weights_for_oracle_ids(
    oracle_ids: list[str],
) -> dict[str, dict[str, str]]:
    """Return oracle_id -> {tag_slug -> weight} for deck taggings.

    Weight values are Scryfall Tagger strings: very_strong / strong / median / weak.
    """
    if not oracle_ids:
        return {}
    db = get_db()
    out: dict[str, dict[str, str]] = {}
    cursor = db.taggings.find(
        {"oracle_id": {"$in": list(dict.fromkeys(oracle_ids))}},
        {"oracle_id": 1, "tag_slug": 1, "weight": 1},
    )
    for row in cursor:
        oid = str(row.get("oracle_id") or "")
        slug = str(row.get("tag_slug") or "")
        if not oid or not slug:
            continue
        weight = str(row.get("weight") or "median")
        out.setdefault(oid, {})[slug] = weight
    return out


def cmc_by_oracle_ids(oracle_ids: list[str]) -> dict[str, float]:
    """Map oracle_id -> cmc (one doc per oracle). Missing ids omitted."""
    if not oracle_ids:
        return {}
    db = get_db()
    out: dict[str, float] = {}
    for doc in db.cards.find(
        {"oracle_id": {"$in": list(dict.fromkeys(oracle_ids))}},
        {"oracle_id": 1, "cmc": 1},
    ):
        oid = doc.get("oracle_id")
        if oid and oid not in out and doc.get("cmc") is not None:
            out[oid] = float(doc["cmc"])
    return out


def find_combos_in_deck(
    oracle_ids: list[str],
    *,
    max_pieces: int = 5,
    min_pieces: int = 2,
    limit: int = 60,
) -> list[dict[str, Any]]:
    """Return combo variants fully contained in the deck's oracle set.

    Guards (also re-checked in Python via ``mtg_app.combos``):
    - every card has a non-empty ``oracleId``
    - at least ``min_pieces`` cards (rejects 1-card "engine" stubs)
    - ``$setIsSubset`` of those oracleIds against the deck
    """
    if not oracle_ids:
        return []
    oid_set = list(dict.fromkeys(oracle_ids))
    db = get_db()
    pipeline: list[dict[str, Any]] = [
        {"$match": {"cards.oracleId": {"$in": oid_set}}},
        {
            "$addFields": {
                "pieceCount": {"$size": {"$ifNull": ["$cards", []]}},
                "oracleIds": {
                    "$filter": {
                        "input": {"$ifNull": ["$cards.oracleId", []]},
                        "as": "oid",
                        "cond": {
                            "$and": [
                                {"$ne": ["$$oid", None]},
                                {"$ne": ["$$oid", ""]},
                            ]
                        },
                    }
                },
            }
        },
        # Drop variants with empty/template pieces or too few/many cards.
        {
            "$match": {
                "$expr": {
                    "$and": [
                        {"$gte": ["$pieceCount", min_pieces]},
                        {"$lte": ["$pieceCount", max_pieces]},
                        {"$eq": [{"$size": "$oracleIds"}, "$pieceCount"]},
                    ]
                }
            }
        },
        {
            "$match": {
                "$expr": {"$setIsSubset": ["$oracleIds", oid_set]},
            }
        },
        {"$sort": {"popularity": -1, "pieceCount": 1}},
        {"$limit": limit},
        {
            "$project": {
                "_id": 1,
                "identity": 1,
                "popularity": 1,
                "bracketTag": 1,
                "produces": 1,
                "cards": 1,
                "pieceCount": 1,
                "oracleIds": 1,
            }
        },
    ]
    return list(db.variants.aggregate(pipeline, allowDiskUse=True))
