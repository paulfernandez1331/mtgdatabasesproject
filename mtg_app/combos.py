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
