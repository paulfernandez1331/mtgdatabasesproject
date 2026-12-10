"""Food Chain + Khan (Spellbook 3519-8294) — snapshot gap vs pipeline acceptance.

Live Spellbook lists this combo; our Mongo ``variants`` snapshot does not.
These tests lock both facts: data absence, and that our filters would keep
the combo if the document existed with matching oracle ids.
"""

from __future__ import annotations

import os

import pytest
from dotenv import load_dotenv

load_dotenv()

pytestmark = pytest.mark.skipif(
    not os.environ.get("MONGODB_URI"),
    reason="MONGODB_URI required",
)

from mtg_app.combos import is_valid_combo_variant  # noqa: E402
from mtg_app.db import find_combos_in_deck, get_db  # noqa: E402
from mtg_app.deck_import import import_archidekt  # noqa: E402
from mtg_app.scoring import analyze_deck  # noqa: E402

ARCHIDEKT_BELBE = "https://archidekt.com/decks/25018603/unshackled_by_compassion"
SPELLBOOK_ID = "3519-8294"
FOOD_CHAIN_OID = "5c8e5092-962e-49ef-ab82-8434e475e4e7"
KHAN_OID = "d2a86d0c-a4fe-434c-a45c-812cdec9169f"

# Shape matching what Spellbook publishes for 3519-8294 (produces abbreviated).
FOOD_CHAIN_KHAN_VARIANT = {
    "_id": SPELLBOOK_ID,
    "identity": "BG",
    "popularity": 1316,
    "bracketTag": "R",
    "produces": [
        "Infinite colored mana that can only be spent to cast creature spells",
        "Infinite creature ETB",
        "Infinite storm count",
        "Near-infinite card draw",
    ],
    "cards": [
        {"name": "Food Chain", "oracleId": FOOD_CHAIN_OID, "id": 3519},
        {"name": "Khan, Vengeful Heart", "oracleId": KHAN_OID, "id": 8294},
    ],
}


def test_variants_snapshot_lacks_food_chain_khan():
    db = get_db()
    assert db.variants.find_one({"_id": SPELLBOOK_ID}) is None
    assert db.variants.count_documents({"cards.oracleId": KHAN_OID}) == 0
    assert db.variants.count_documents({"cards.id": 8294}) == 0
    assert (
        db.variants.count_documents(
            {"cards.oracleId": {"$all": [FOOD_CHAIN_OID, KHAN_OID]}}
        )
        == 0
    )


def test_filters_would_accept_food_chain_khan_if_present():
    ok, reason = is_valid_combo_variant(
        FOOD_CHAIN_KHAN_VARIANT,
        deck_oracle_ids={FOOD_CHAIN_OID, KHAN_OID},
        deck_color_identity=["B", "G"],
    )
    assert ok is True
    assert reason == "ok"


def test_belbe_archidekt_deck_reports_only_mongo_contained_combos():
    """Import resolves fully; every reported combo is in-deck; 3519-8294 absent."""
    deck = import_archidekt(ARCHIDEKT_BELBE)
    analysis = analyze_deck(deck)
    assert analysis.unresolved == []
    assert "Belbe, Corrupted Observer" in deck.commanders
    assert "Food Chain" in deck.cards
    assert "Khan, Vengeful Heart" in deck.cards
    assert FOOD_CHAIN_OID in analysis.oracle_ids
    assert KHAN_OID in analysis.oracle_ids
    assert analysis.color_identity == ["B", "G"]

    deck_oids = set(analysis.oracle_ids)
    reported_ids = {str(c.get("_id")) for c in analysis.combos}
    assert SPELLBOOK_ID not in reported_ids

    # Invariant: every aggregation hit that passes identity/produces is reported
    # (no silent drop). Limit raised so the cap cannot hide rows for this deck.
    raw = find_combos_in_deck(list(deck_oids), max_pieces=5, min_pieces=2, limit=200)
    for variant in raw:
        ok, reason = is_valid_combo_variant(
            variant,
            deck_oracle_ids=deck_oids,
            deck_color_identity=analysis.color_identity,
        )
        if ok:
            assert str(variant["_id"]) in reported_ids, (
                f"contained+valid {variant['_id']} not reported ({reason})"
            )
        else:
            assert str(variant["_id"]) not in reported_ids
