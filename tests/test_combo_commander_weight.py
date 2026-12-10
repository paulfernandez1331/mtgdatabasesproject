"""Commander pieces are excluded from combo n, but still add to total_MV."""

from __future__ import annotations

import os

import pytest
from dotenv import load_dotenv

from mtg_app.combos import is_valid_combo_variant
from mtg_app.scoring import (
    combo_piece_weight,
    commander_oracle_id_set,
)

load_dotenv()

CMD_OID = "cmd-aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PARTNER_OID = "partner-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
OTHER_OID = "other-cccc-cccc-cccc-cccccccccccc"
OTHER2_OID = "other-dddd-dddd-dddd-dddddddddddd"


def test_combo_piece_weight_floors_at_two():
    # n=1 (commander + 1 other after exclusion) must not use (2/1)^2.5.
    w1 = combo_piece_weight(1, 5.0, popularity=0.0, bracket_tag="E")
    w2 = combo_piece_weight(2, 5.0, popularity=0.0, bracket_tag="E")
    assert abs(w1 - w2) < 1e-12


def test_commander_excluded_from_n_mv_still_includes():
    """Synthetic: commander + 1 other → n=1, n_eff=2, MV = both cmcs."""
    w_true_two = combo_piece_weight(2, 2.0, popularity=0.0, bracket_tag="E")
    w_cmd_plus_one = combo_piece_weight(1, 5.0, popularity=0.0, bracket_tag="E")
    # Same compactness, higher MV → commander line must weigh less.
    assert w_cmd_plus_one < w_true_two


def test_three_piece_with_commander_uses_n_eff_two():
    # Old behavior would use n=3; new uses n_non_cmd=2 → n_eff=2 (higher weight).
    w_old_style = combo_piece_weight(3, 9.0, popularity=0.0, bracket_tag="E")
    w_new = combo_piece_weight(2, 9.0, popularity=0.0, bracket_tag="E")
    assert w_new > w_old_style


def test_commander_oracle_id_set_includes_faces_and_partners():
    resolved = {
        "Commander A": {
            "oracle_id": CMD_OID,
            "card_faces": [
                {"name": "A", "oracle_id": CMD_OID},
                {"name": "A back", "oracle_id": "face-back-eeee-eeee-eeeeeeeeeeee"},
            ],
        },
        "Partner B": {"oracle_id": PARTNER_OID},
    }
    oids = commander_oracle_id_set(resolved, ["Commander A", "Partner B"])
    assert CMD_OID in oids
    assert PARTNER_OID in oids
    assert "face-back-eeee-eeee-eeeeeeeeeeee" in oids


def test_stella_stub_still_rejected_with_commander_present():
    # Validity still requires >= 2 cards total; commander alone is not enough.
    stub = {
        "_id": "5534--28",
        "identity": "UR",
        "produces": ["Infinite copies of one instant or sorcery"],
        "cards": [{"name": "Stella Lee, Wild Card", "oracleId": CMD_OID}],
    }
    ok, reason = is_valid_combo_variant(
        stub,
        deck_oracle_ids={CMD_OID, OTHER_OID},
        deck_color_identity=["U", "R"],
    )
    assert ok is False
    assert reason == "too_few_cards"


def test_partner_both_excluded_from_n():
    """Both partner commanders excluded → remaining non-cmd count drives n."""
    w = combo_piece_weight(1, 8.0, popularity=0.0, bracket_tag="E")
    w_floor = combo_piece_weight(2, 8.0, popularity=0.0, bracket_tag="E")
    assert abs(w - w_floor) < 1e-12

    w_two = combo_piece_weight(2, 10.0, popularity=0.0, bracket_tag="E")
    w_three = combo_piece_weight(3, 10.0, popularity=0.0, bracket_tag="E")
    assert w_two > w_three


def test_weight_n_matches_non_commander_count_helper():
    """Mirror analyze_deck arithmetic for a commander-inclusive variant."""
    cards = [
        {"oracleId": CMD_OID, "cmc": 3.0},
        {"oracleId": OTHER_OID, "cmc": 2.0},
        {"oracleId": OTHER2_OID, "cmc": 4.0},
    ]
    commander_oids = {CMD_OID, PARTNER_OID}
    pieces = len(cards)
    n_commander = sum(1 for c in cards if c["oracleId"] in commander_oids)
    n_non = pieces - n_commander
    total_mv = sum(c["cmc"] for c in cards)
    assert n_non == 2
    assert total_mv == 9.0
    w = combo_piece_weight(n_non, total_mv, popularity=0.0, bracket_tag="E")
    assert abs(w - combo_piece_weight(2, 9.0, popularity=0.0, bracket_tag="E")) < 1e-12


@pytest.mark.skipif(not os.environ.get("MONGODB_URI"), reason="MONGODB_URI required")
def test_kinnan_commander_combo_excludes_commander_from_n():
    from mtg_app.deck_parse import parse_decklist
    from mtg_app.samples import sample_text
    from mtg_app.scoring import analyze_deck

    analysis = analyze_deck(
        parse_decklist(
            sample_text("Kinnan, Bonder Prodigy"),
            deck_name="Kinnan, Bonder Prodigy",
        )
    )
    cmd_oids = commander_oracle_id_set(analysis.resolved, analysis.deck.commanders)
    assert cmd_oids
    cmd_combos = [
        d
        for d in analysis.combo_details
        if any(r.get("oracle_id") in cmd_oids for r in d.get("card_rows") or [])
    ]
    assert cmd_combos, "expected commander-inclusive combos on Kinnan sample"
    for d in cmd_combos:
        assert d["includes_commander"] is True
        assert d["n_commanders"] >= 1
        assert d["n_pieces"] == d["n_cards"] + d["n_commanders"]
        assert d["n_eff"] == max(d["n_cards"], 2)
        cmd_mv = sum(
            float(r["cmc"])
            for r in d["card_rows"]
            if r.get("oracle_id") in cmd_oids
        )
        assert cmd_mv > 0
        assert d["total_mv"] >= cmd_mv
        if d["n_pieces"] == 2:
            assert d["n_cards"] == 1
            assert d["n_eff"] == 2
