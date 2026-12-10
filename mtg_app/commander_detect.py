"""Shared helpers for detecting legal commanders from card docs / names."""

from __future__ import annotations

import re
from typing import Any

CAN_BE_COMMANDER_RE = re.compile(r"can be your commander", re.I)


def _type_blob(doc: dict[str, Any]) -> str:
    parts = [doc.get("type_line") or ""]
    for face in doc.get("card_faces") or []:
        if isinstance(face, dict):
            parts.append(face.get("type_line") or "")
    # Archidekt oracleCard shape
    types = doc.get("types") or []
    supers = doc.get("superTypes") or []
    if types or supers:
        parts.append(" ".join(str(x) for x in supers))
        parts.append(" ".join(str(x) for x in types))
    return " ".join(parts).lower()


def _oracle_blob(doc: dict[str, Any]) -> str:
    parts = [doc.get("oracle_text") or doc.get("text") or ""]
    for face in doc.get("card_faces") or []:
        if isinstance(face, dict):
            parts.append(face.get("oracle_text") or face.get("text") or "")
    # Archidekt faces
    for face in doc.get("faces") or []:
        if isinstance(face, dict):
            parts.append(face.get("oracle_text") or face.get("text") or "")
    return "\n".join(str(p) for p in parts)


def looks_like_commander(doc: dict[str, Any] | None) -> bool:
    """True if this card is a legal commander candidate."""
    if not doc:
        return False
    types = _type_blob(doc)
    text = _oracle_blob(doc)
    if CAN_BE_COMMANDER_RE.search(text):
        return True
    # Legendary creature (including DFC front that is a legendary creature)
    if "legendary" in types and "creature" in types:
        return True
    # Legendary planeswalker with explicit "can be your commander" already handled;
    # also allow legendary planeswalkers that are commonly used (text check only).
    return False


def is_excluded_board_category(name: str) -> bool:
    """Board sections that are never part of the 100-card main deck.

    Archidekt also uses thematic labels like ``Tokens`` / ``ETB`` with
    ``includedInDeck=True`` for strategy tags — those must NOT be treated as
    board exclusions. Actual out-of-deck piles are still skipped via
    ``includedInDeck=False`` in the importer, plus this hard set for
    sideboard-like sections that often remain ``includedInDeck=True``.
    """
    n = (name or "").strip().lower()
    return n in {
        "sideboard",
        "maybeboard",
        "considering",
        "wishlist",
        "proxy",
        # Attractions / stickers are usually outside the main 99; keep excluded.
        "attractions",
        "stickers",
    }


def is_commander_category(name: str) -> bool:
    n = (name or "").strip().lower()
    # Archidekt / list section names that mean "this is in the command zone"
    return n in {
        "commander",
        "commanders",
        "background",  # choose-a-background second commander
    }
