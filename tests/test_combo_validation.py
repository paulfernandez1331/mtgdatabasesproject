"""Regression tests for combo-variant containment / Stella Lee false positive."""

from __future__ import annotations

import os

import pytest
from dotenv import load_dotenv

load_dotenv()

pytestmark = pytest.mark.skipif(
    not os.environ.get("MONGODB_URI"),
    reason="MONGODB_URI required for live combo regression tests",
)

from mtg_app.combos import (  # noqa: E402
    filter_combos_for_deck,
    is_valid_combo_variant,
)
from mtg_app.deck_parse import parse_decklist  # noqa: E402
from mtg_app.samples import sample_names, sample_text  # noqa: E402
from mtg_app.scoring import analyze_deck  # noqa: E402


STELLA_ONE_CARD = {
    "_id": "5534--28",
    "identity": "UR",
    "popularity": 0,
    "bracketTag": "S",
    "produces": [
        "Infinite copies of one instant or sorcery",
        "Infinite magecraft triggers",
    ],
    "cards": [
        {
            "name": "Stella Lee, Wild Card",
            "oracleId": "8d0da2f9-0e05-4a94-8d42-fd57d06b09ba",
        }
    ],
}

STELLA_WITH_ALARM = {
    "_id": "1636-5534--27",
    "identity": "UR",
    "popularity": 236,
    "bracketTag": "S",
    "produces": [
        "Infinite copies of one instant or sorcery",
        "Infinite creature tokens",
        "Infinite magecraft triggers",
    ],
    "cards": [
        {
            "name": "Stella Lee, Wild Card",
            "oracleId": "8d0da2f9-0e05-4a94-8d42-fd57d06b09ba",
        },
        {
            "name": "Intruder Alarm",
            "oracleId": "1e943e04-e213-4781-b1a7-935aad8790e1",
        },
    ],
}


def test_rejects_one_card_stella_engine_stub():
    deck_oids = {"8d0da2f9-0e05-4a94-8d42-fd57d06b09ba"}
    ok, reason = is_valid_combo_variant(
        STELLA_ONE_CARD,
        deck_oracle_ids=deck_oids,
        deck_color_identity=["R", "U"],
    )
    assert ok is False
    assert reason == "too_few_cards"


def test_accepts_two_card_stella_when_both_present():
    deck_oids = {
        "8d0da2f9-0e05-4a94-8d42-fd57d06b09ba",
        "1e943e04-e213-4781-b1a7-935aad8790e1",
    }
    ok, reason = is_valid_combo_variant(
        STELLA_WITH_ALARM,
        deck_oracle_ids=deck_oids,
        deck_color_identity=["R", "U"],
    )
    assert ok is True
    assert reason == "ok"


def test_rejects_missing_partner_and_off_identity():
    deck_oids = {"8d0da2f9-0e05-4a94-8d42-fd57d06b09ba"}
    ok, reason = is_valid_combo_variant(
        STELLA_WITH_ALARM,
        deck_oracle_ids=deck_oids,
        deck_color_identity=["R", "U"],
    )
    assert ok is False
    assert reason == "card_not_in_deck"

    ok2, reason2 = is_valid_combo_variant(
        STELLA_WITH_ALARM,
        deck_oracle_ids={
            "8d0da2f9-0e05-4a94-8d42-fd57d06b09ba",
            "1e943e04-e213-4781-b1a7-935aad8790e1",
        },
        deck_color_identity=["G"],  # missing U/R
    )
    assert ok2 is False
    assert reason2 == "identity_mismatch"


def test_rejects_missing_oracle_id_templates():
    bad = {
        "identity": "U",
        "produces": ["Infinite storm count"],
        "cards": [
            {"name": "Hullbreaker Horror", "oracleId": "abc"},
            {"name": "any instant", "oracleId": None},
        ],
    }
    ok, reason = is_valid_combo_variant(
        bad, deck_oracle_ids={"abc"}, deck_color_identity=["U"]
    )
    assert ok is False
    assert reason == "missing_oracle_id"


def test_quick_draw_no_longer_reports_stella_solo_combo():
    analysis = analyze_deck(
        parse_decklist(sample_text("Quick Draw"), deck_name="Quick Draw")
    )
    assert analysis.combo_details == []
    assert all(
        c.get("n_pieces", c.get("n_cards", 0)) >= 2 for c in analysis.combo_details
    )


def test_all_sample_combos_have_every_card_in_deck():
    """Invariant: every reported combo's oracleIds are present in that deck."""
    problems: list[str] = []
    for name in sample_names():
        analysis = analyze_deck(
            parse_decklist(sample_text(name), deck_name=name)
        )
        deck_oids = set(analysis.oracle_ids)
        for combo in analysis.combos:
            ok, reason = is_valid_combo_variant(
                combo,
                deck_oracle_ids=deck_oids,
                deck_color_identity=analysis.color_identity,
            )
            if not ok:
                problems.append(f"{name}: {combo.get('_id')} ({reason})")
            for card in combo.get("cards") or []:
                oid = card.get("oracleId")
                if not oid or oid not in deck_oids:
                    problems.append(
                        f"{name}: {combo.get('_id')} missing {card.get('name')}"
                    )
        # Cross-check details rows (total pieces >= 2; n_cards is non-commander count).
        for detail in analysis.combo_details:
            pieces = int(detail.get("n_pieces") or len(detail.get("card_rows") or []))
            assert pieces >= 2
            assert len(detail.get("card_rows") or []) >= 2
            assert detail.get("n_cards", 0) == pieces - int(
                detail.get("n_commanders") or 0
            )
            for row in detail["card_rows"]:
                assert row.get("oracle_id") in deck_oids, (
                    f"{name}: {detail.get('produces')} missing {row.get('name')}"
                )
    assert not problems, "false-positive combos:\n" + "\n".join(problems)


def test_filter_combos_drops_stella_stub_keeps_real():
    deck_oids = {
        "8d0da2f9-0e05-4a94-8d42-fd57d06b09ba",
        "1e943e04-e213-4781-b1a7-935aad8790e1",
    }
    kept = filter_combos_for_deck(
        [STELLA_ONE_CARD, STELLA_WITH_ALARM],
        deck_oracle_ids=deck_oids,
        deck_color_identity=["R", "U"],
    )
    assert [c["_id"] for c in kept] == ["1636-5534--27"]
