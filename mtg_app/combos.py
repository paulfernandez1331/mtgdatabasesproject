"""Combo-variant validation helpers (Commander Spellbook `variants`)."""

from __future__ import annotations

import re
from typing import Any

# A real combo needs at least two concrete cards. One-card "engine" variants
# (e.g. Stella Lee alone → infinite copies) omit required partners/prereqs.
MIN_COMBO_PIECES = 2
COLOR_LETTERS = frozenset("WUBRG")
MEANINGFUL_PRODUCES_RE = re.compile(
    r"infinite|near-infinite|\bwin\b|\block\b|extra turn|infinite turn|"
    r"destroy all|exile all|mill entire|combo",
    re.IGNORECASE,
)

# Result-tier classification from Spellbook ``produces`` strings (Phase-1).
_WIN_EXACT = frozenset(
    {
        "win the game",
        "infinite turns",
        "infinite combat phases",
        "infinite combat damage",
        "infinite damage",
        "infinite lifeloss",
        "near-infinite damage",
        "near-infinite lifeloss",
        "near-infinite lifeloss for all players",
        "exile your library",
        "put all creature cards from your library onto the battlefield tapped",
    }
)
_MANA_KEYS = (
    "infinite colored mana",
    "infinite colorless mana",
    "infinite treasure",
    "infinite red mana",
    "infinite green mana",
    "infinite blue mana",
    "infinite black mana",
    "infinite white mana",
    "infinite mana ",
    "near-infinite colored mana",
    "near-infinite colorless mana",
)
_DRAW_KEYS = (
    "infinite card draw",
    "infinite draw triggers",
    "infinite looting",
    "infinite rummaging",
    "infinite self-mill",
    "infinite mill",
    "near-infinite card draw",
)
_LIFE_KEYS = (
    "infinite lifegain",
    "infinite lifegain triggers",
    "near-infinite lifegain",
)
_DEFAULT_TIER_MULT = {"S": 1.75, "A": 1.35, "B": 1.0, "C": 0.65, "near": 0.9}


def tier_letter_for_produce(text: str) -> str:
    t = (text or "").strip().lower()
    if not t:
        return "B"
    if t in _WIN_EXACT or t.startswith("win the game"):
        return "S"
    if "lock" == t or t.startswith("lock"):
        return "A"
    if any(k in t for k in _MANA_KEYS) or any(k in t for k in _DRAW_KEYS):
        return "A"
    if any(k in t for k in _LIFE_KEYS):
        return "C"
    if t.startswith("near-infinite"):
        return "near"
    return "B"


def result_tier_for_produces(
    produces: list[Any] | None,
    *,
    tier_mult: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Return best tier among produces (max mult) for Phase-1 combo weighting."""
    table = dict(_DEFAULT_TIER_MULT)
    if tier_mult:
        table.update({str(k): float(v) for k, v in tier_mult.items()})
    # Track the best (highest) mult among produces. Do not default to B before
    # scanning — a lone C-tier result must stay C (0.65), not get stuck at B.
    best_letter: str | None = None
    best_mult = float("-inf")
    labels: list[str] = []
    for p in produces or []:
        label = str(p or "").strip()
        if not label:
            continue
        labels.append(label)
        letter = tier_letter_for_produce(label)
        mult = float(table.get(letter, table.get("B", 1.0)))
        if best_letter is None or mult > best_mult:
            best_letter = letter
            best_mult = mult
    if best_letter is None:
        best_letter = "B"
        best_mult = float(table.get("B", 1.0))
    display = "B" if best_letter == "near" else best_letter
    return {
        "tier": display,
        "tier_letter": best_letter,
        "tier_mult": float(best_mult),
        "produces": labels,
    }


def deck_covers_identity(
    variant_identity: str | None, deck_colors: list[str] | None
) -> bool:
    """True when every WUBRG letter in the variant identity is in the deck CI."""
    need = {c for c in (variant_identity or "") if c in COLOR_LETTERS}
    have = set(deck_colors or [])
    return need <= have


def variant_oracle_ids(variant: dict[str, Any]) -> list[str]:
    oids: list[str] = []
    for card in variant.get("cards") or []:
        if not isinstance(card, dict):
            continue
        oid = card.get("oracleId") or card.get("oracle_id")
        if oid:
            oids.append(str(oid))
    return oids


def produces_is_meaningful(produces: list[Any] | None) -> bool:
    if not produces:
        return False
    return any(MEANINGFUL_PRODUCES_RE.search(str(p) or "") for p in produces)


def is_valid_combo_variant(
    variant: dict[str, Any],
    *,
    deck_oracle_ids: set[str],
    deck_color_identity: list[str] | None,
    min_pieces: int = MIN_COMBO_PIECES,
) -> tuple[bool, str]:
    """Return (ok, reason_code). Reject incomplete / template / off-identity lines."""
    cards = variant.get("cards") or []
    if not isinstance(cards, list) or len(cards) < min_pieces:
        return False, "too_few_cards"

    oids: list[str] = []
    for card in cards:
        if not isinstance(card, dict):
            return False, "invalid_card_entry"
        oid = card.get("oracleId") or card.get("oracle_id")
        if not oid or not str(oid).strip():
            # Template / unresolved piece — not a concrete deck card.
            return False, "missing_oracle_id"
        oids.append(str(oid))

    if len(oids) != len(cards):
        return False, "unresolved_cards"

    for oid in oids:
        if oid not in deck_oracle_ids:
            return False, "card_not_in_deck"

    if not deck_covers_identity(variant.get("identity"), deck_color_identity):
        return False, "identity_mismatch"

    if not produces_is_meaningful(variant.get("produces")):
        return False, "trivial_or_empty_produces"

    return True, "ok"


def filter_combos_for_deck(
    variants: list[dict[str, Any]],
    *,
    deck_oracle_ids: set[str] | list[str],
    deck_color_identity: list[str] | None,
    min_pieces: int = MIN_COMBO_PIECES,
) -> list[dict[str, Any]]:
    """Keep only variants that fully resolve inside the deck."""
    oid_set = set(deck_oracle_ids)
    kept: list[dict[str, Any]] = []
    for variant in variants:
        ok, _reason = is_valid_combo_variant(
            variant,
            deck_oracle_ids=oid_set,
            deck_color_identity=deck_color_identity,
            min_pieces=min_pieces,
        )
        if ok:
            kept.append(variant)
    return kept
