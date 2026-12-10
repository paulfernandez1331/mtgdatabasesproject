"""Stax opponent-pressure multiplier is driven only by opponents' combo."""

from __future__ import annotations

from mtg_app.categories import CATEGORY_ORDER
from mtg_app.scoring import MULT_HI, MULT_LO, opponent_multipliers


def _base(**overrides: float) -> dict[str, float]:
    row = {c: 0.0 for c in CATEGORY_ORDER}
    row.update(overrides)
    return row


def test_stax_mult_is_one_when_opponents_have_zero_combo():
    # High ramp / go-wide / wipes on opponents must NOT lift stax.
    bases = [
        _base(stax=80.0, ramp=10.0, combo=0.0),
        _base(stax=20.0, ramp=100.0, go_wide=100.0, board_wipes=100.0, combo=0.0),
        _base(stax=40.0, ramp=90.0, removal=100.0, combo=0.0),
    ]
    mults = opponent_multipliers(bases)
    assert mults[0]["stax"] == 1.0
    assert mults[1]["stax"] == 1.0
    assert mults[2]["stax"] == 1.0


def test_stax_mult_rises_only_with_opponent_combo():
    bases = [
        _base(stax=50.0, combo=0.0, ramp=0.0),
        _base(stax=10.0, combo=100.0, ramp=0.0),  # sole combo threat
        _base(stax=10.0, combo=0.0, ramp=100.0),  # ramp only
    ]
    mults = opponent_multipliers(bases)
    # Seat 0 sees opp combo mean = 50/100 = 0.5 → 1 + 0.25*0.5 = 1.125
    assert abs(mults[0]["stax"] - 1.125) < 1e-9
    # Seat 1 sees opp combo mean = 0 → 1.0 (ramp on seat 2 ignored)
    assert mults[1]["stax"] == 1.0
    # Seat 2 sees opp combo mean = 50/100 = 0.5 → 1.125
    assert abs(mults[2]["stax"] - 1.125) < 1e-9


def test_stax_mult_clamped():
    bases = [
        _base(stax=0.0, combo=0.0),
        _base(stax=0.0, combo=100.0),
        _base(stax=0.0, combo=100.0),
        _base(stax=0.0, combo=100.0),
    ]
    mults = opponent_multipliers(bases)
    # Seat 0: opp combo mean = 1.0 → 1 + 0.25 = 1.25 (at hi clamp)
    assert mults[0]["stax"] == MULT_HI
    assert MULT_LO <= mults[0]["stax"] <= MULT_HI
