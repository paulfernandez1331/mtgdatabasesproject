"""Food Chain + Khan (Spellbook 3519-8294) after variants refresh."""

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


def test_variants_snapshot_includes_food_chain_khan():
    db = get_db()
    doc = db.variants.find_one({"_id": SPELLBOOK_ID})
    assert doc is not None
    names = {c.get("name") for c in (doc.get("cards") or [])}
    assert "Food Chain" in names
    assert any(n and "Khan" in n for n in names)
    oids = {c.get("oracleId") for c in (doc.get("cards") or [])}
    assert FOOD_CHAIN_OID in oids
    assert KHAN_OID in oids
    # Oracle ids resolve in cards collection.
    assert db.cards.count_documents({"oracle_id": KHAN_OID}) >= 1


def test_filters_accept_food_chain_khan():
    ok, reason = is_valid_combo_variant(
        FOOD_CHAIN_KHAN_VARIANT,
        deck_oracle_ids={FOOD_CHAIN_OID, KHAN_OID},
        deck_color_identity=["B", "G"],
    )
    assert ok is True
    assert reason == "ok"


def test_belbe_archidekt_deck_reports_food_chain_khan():
    deck = import_archidekt(ARCHIDEKT_BELBE)
    analysis = analyze_deck(deck)
    assert analysis.unresolved == []
    assert "Food Chain" in deck.cards
    assert "Khan, Vengeful Heart" in deck.cards
    assert FOOD_CHAIN_OID in analysis.oracle_ids
    assert KHAN_OID in analysis.oracle_ids

    reported_ids = {str(c.get("_id")) for c in analysis.combos}
    assert SPELLBOOK_ID in reported_ids

    deck_oids = set(analysis.oracle_ids)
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
