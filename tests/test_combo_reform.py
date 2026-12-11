"""Phase-1 combo reform: MV gentleness, tiers, absolute MM, pod independence."""

from __future__ import annotations

import math

from mtg_app.combos import result_tier_for_produces, tier_letter_for_produce
from mtg_app.scoring import combo_absolute_score, combo_piece_weight


def test_tier_letter_win_over_etb():
    assert tier_letter_for_produce("Win the game") == "S"
    assert tier_letter_for_produce("Infinite colored mana") == "A"
    assert tier_letter_for_produce("Infinite creature ETB") == "B"
    assert tier_letter_for_produce("Infinite lifegain") == "C"


def test_max_tier_among_produces():
    info = result_tier_for_produces(
        [
            "Infinite creature ETB",
            "Infinite mana lands you control can produce",
            "Infinite storm count",
        ]
    )
    assert info["tier"] == "A"
    assert abs(float(info["tier_mult"]) - 1.35) < 1e-9


def test_tier_ordering_s_beats_a_beats_b_beats_c():
    w_s = combo_piece_weight(
        2, 8.0, popularity=0.0, bracket_tag="E", produces=["Win the game"]
    )
    w_a = combo_piece_weight(
        2, 8.0, popularity=0.0, bracket_tag="E", produces=["Infinite colored mana"]
    )
    w_b = combo_piece_weight(
        2, 8.0, popularity=0.0, bracket_tag="E", produces=["Infinite creature ETB"]
    )
    w_c = combo_piece_weight(
        2, 8.0, popularity=0.0, bracket_tag="E", produces=["Infinite lifegain"]
    )
    # Sanity: tiers must actually multiply (guards against silent no-op).
    assert abs(w_s / w_b - 1.75) < 1e-9
    assert abs(w_a / w_b - 1.35) < 1e-9
    assert abs(w_c / w_b - 0.65) < 1e-9
    assert w_s > w_a > w_b > w_c


def test_mv_gentleness_k022_vs_old_k040():
    """MV 13 vs MV 8 should retain ~33% under k=0.22, not ~14% under old k=0.40."""
    produces = ["Infinite colored mana"]
    w8 = combo_piece_weight(
        2, 8.0, popularity=0.0, bracket_tag="O", produces=produces
    )
    w13 = combo_piece_weight(
        2, 13.0, popularity=0.0, bracket_tag="O", produces=produces
    )
    ratio_new = w13 / w8
    ratio_old = math.exp(-0.40 * 13.0) / math.exp(-0.40 * 8.0)
    expected_new = math.exp(-0.22 * 13.0) / math.exp(-0.22 * 8.0)
    assert abs(ratio_new - expected_new) < 1e-9
    assert ratio_new > 0.30
    assert ratio_new > ratio_old * 1.5


def test_combo_absolute_mm_scale():
    assert abs(combo_absolute_score(0.0) - 0.0) < 1e-12
    assert abs(combo_absolute_score(2.0) - 50.0) < 1e-9
    assert abs(combo_absolute_score(0.16) - (100.0 * 0.16 / 2.16)) < 1e-9
    assert combo_absolute_score(0.16) < 10.0
    assert combo_absolute_score(24.0) > 90.0


def test_combo_score_pod_independent():
    """Absolute MM does not inflate when a deck is the sole combo threat."""
    from mtg_app.scoring import relative_pod_scores
    from mtg_app.deck_parse import parse_decklist
    from mtg_app.samples import sample_text
    from mtg_app.scoring import analyze_deck

    veloci = analyze_deck(
        parse_decklist(sample_text("Veloci-Ramp-Tor"), deck_name="Veloci-Ramp-Tor")
    )
    qd = analyze_deck(
        parse_decklist(sample_text("Quick Draw"), deck_name="Quick Draw")
    )
    # Solo-combo-ish pod: Veloci has tiny raw; QD typically none/near-none.
    results = relative_pod_scores([veloci, qd])
    by_name = {str(r["name"]): r for r in results}
    v_combo = float((by_name["Veloci-Ramp-Tor"].get("category_scores_base") or {}).get("combo") or 0)
    # Old share-of-leader would pin ~100; absolute MM must stay small.
    assert v_combo < 25.0
    # Same absolute base whether alone or with QD.
    solo = relative_pod_scores([veloci])
    solo_combo = float((solo[0].get("category_scores_base") or {}).get("combo") or 0)
    assert abs(v_combo - solo_combo) < 1e-6
