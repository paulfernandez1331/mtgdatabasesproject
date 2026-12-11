"""Add-cards dialog tile builder: whole deck, dedupe, filter, in-category flags."""

from __future__ import annotations

from mtg_app.deck_parse import ParsedDeck
from mtg_app.scoring import DeckAnalysis


def _analysis() -> DeckAnalysis:
    deck = ParsedDeck(
        name="T",
        commanders=["Cmd"],
        cards={"Sol Ring": 1, "Forest": 8, "Shock": 1},
    )
    a = DeckAnalysis(deck=deck)
    a.oracle_ids = ["oid-sol", "oid-forest", "oid-shock"]
    a.resolved = {
        "Sol Ring": {"oracle_id": "oid-sol", "name": "Sol Ring", "image_uris": {}},
        "Forest": {"oracle_id": "oid-forest", "name": "Forest", "image_uris": {}},
        "Shock": {"oracle_id": "oid-shock", "name": "Shock", "image_uris": {}},
    }
    a.name_quantities = {"Sol Ring": 1, "Forest": 8, "Shock": 1}
    return a


def test_build_tiles_marks_in_category_and_qty():
    # Import from app module under test.
    import streamlit_app as app

    tiles = app._build_add_card_tiles(
        _analysis(), in_category={"oid-sol"}, query=""
    )
    by_oid = {t["oid"]: t for t in tiles}
    assert set(by_oid) == {"oid-sol", "oid-forest", "oid-shock"}
    assert by_oid["oid-sol"]["in_category"] is True
    assert by_oid["oid-forest"]["qty"] == 8
    assert by_oid["oid-shock"]["in_category"] is False


def test_build_tiles_filters_by_name():
    import streamlit_app as app

    tiles = app._build_add_card_tiles(
        _analysis(), in_category=set(), query="for"
    )
    assert [t["name"] for t in tiles] == ["Forest"]
