"""Regression: UI-facing contribution HTML must show fractional values + factors."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from mtg_app.contribution import FORMULA_VERSION
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import DeckAnalysis, analyze_deck, relative_pod_scores
from streamlit_app import (
    _contrib_card_html,
    _contrib_factor_tip_html,
    analyses_need_formula_refresh,
    refresh_analyses_for_formula,
)


def _rhys_analysis():
    return analyze_deck(
        parse_decklist(
            sample_text("I found out the power of rhys"),
            deck_name="I found out the power of rhys",
        )
    )


def test_analyze_deck_stamps_formula_version():
    a = _rhys_analysis()
    assert a.formula_version == FORMULA_VERSION


def test_ui_facing_contribs_not_all_one():
    a = _rhys_analysis()
    go_wide = a.category_contributions.get("go_wide") or []
    assert go_wide
    vals = [float(r["contribution"]) for r in go_wide]
    assert any(abs(v - 1.0) > 0.05 for v in vals)
    hoof = next(r for r in go_wide if "Craterhoof" in (r.get("name") or ""))
    assert float(hoof["contribution"]) > 3.0
    assert hoof.get("contribution_factors")


def test_tile_tooltip_shows_fractional_and_factor_breakdown():
    a = _rhys_analysis()
    hoof = next(
        r
        for r in (a.category_contributions.get("go_wide") or [])
        if "Craterhoof" in (r.get("name") or "")
    )
    tip = _contrib_factor_tip_html(hoof, category="go_wide")
    html = _contrib_card_html(hoof, category="go_wide")
    assert 'class="tip-contrib"' in tip
    contrib = float(hoof["contribution"])
    assert contrib != pytest.approx(1.0)
    assert f"+{contrib:.1f}" in tip
    assert "+1.0" not in tip[:12]
    assert "S " in tip and "M " in tip and "T " in tip
    assert "Go-wide" in tip
    assert f"+{contrib:.1f}" in html
    assert "tip-contrib" in html
    assert "Commander" not in tip  # Hoof is a 99 card


def test_pod_result_rows_keep_fractional_contribs():
    a = _rhys_analysis()
    b = analyze_deck(
        parse_decklist(sample_text("Quick Draw"), deck_name="Quick Draw")
    )
    pod = relative_pod_scores([a, b])
    rhys = next(d for d in pod if "rhys" in (d.get("name") or "").lower())
    rows = (rhys.get("category_contributions") or {}).get("go_wide") or []
    assert any(abs(float(r.get("contribution") or 0) - 1.0) > 0.05 for r in rows)


def test_stale_session_analyses_detected_and_refreshed():
    fresh = _rhys_analysis()
    stale = DeckAnalysis(deck=fresh.deck, formula_version="")
    # Mimic pre-reform flat 1.0 rows still hanging in session_state.
    stale.category_contributions = {
        "go_wide": [
            {
                "name": "Craterhoof Behemoth",
                "contribution": 1.0,
                "oracle_id": "x",
                "tags": ["overrun"],
            }
        ]
    }
    assert analyses_need_formula_refresh([stale]) is True
    assert analyses_need_formula_refresh([fresh]) is False

    refreshed = refresh_analyses_for_formula([stale])
    assert len(refreshed) == 1
    assert refreshed[0].formula_version == FORMULA_VERSION
    go_wide = refreshed[0].category_contributions.get("go_wide") or []
    hoof = next(r for r in go_wide if "Craterhoof" in (r.get("name") or ""))
    assert float(hoof["contribution"]) > 3.0
    tip = _contrib_factor_tip_html(hoof, category="go_wide")
    assert float(hoof["contribution"]) != pytest.approx(1.0)
    assert f'+{float(hoof["contribution"]):.1f}' in tip
    assert "S " in tip


def test_missing_formula_version_attr_treated_as_stale():
    # Objects pickled / constructed before the field existed.
    bare = SimpleNamespace(deck=None, formula_version=None)
    assert analyses_need_formula_refresh([bare]) is True
