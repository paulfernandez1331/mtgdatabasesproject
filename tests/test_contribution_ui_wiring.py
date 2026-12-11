"""Regression: UI-facing contribution HTML must show fractional values + factors."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from mtg_app.contribution import FORMULA_VERSION
from mtg_app.contribution.formula import card_contribution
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


def test_tile_tooltip_lists_factors_and_product_matches():
    a = _rhys_analysis()
    hoof = next(
        r
        for r in (a.category_contributions.get("go_wide") or [])
        if "Craterhoof" in (r.get("name") or "")
    )
    tip = _contrib_factor_tip_html(hoof, category="go_wide", diminish_index=0)
    html = _contrib_card_html(hoof, category="go_wide", diminish_index=0)
    factors = hoof["contribution_factors"]
    contrib = float(hoof["contribution"])
    product = (
        float(factors["specificity"])
        * float(factors["magnitude"])
        * float(factors["tagger"])
        * float(factors["role"])
        * float(factors["game_changer"])
        * float(factors["commander"])
    )
    assert abs(product - float(factors["raw_uncapped"])) < 1e-6
    assert 'class="tip-contrib"' in tip
    assert "contribution" in tip
    assert f"+{contrib:.1f}" in tip
    assert "Tag weight" in tip
    assert "Magnitude" in tip
    assert "Tagger weight" in tip
    assert "Game Changer" in tip
    assert "Commander" in tip
    assert "Product" in tip
    # Product cell shows the uncapped product (may differ from headline if clipped).
    assert f"{float(factors['product']):.3g}" in tip.replace(" ", "") or (
        f"{float(factors['product']):.3g}" in tip
    )
    # Top-5 cards do not show a diminishing-returns discount note.
    assert "counts at" not in tip
    tip6 = _contrib_factor_tip_html(hoof, category="go_wide", diminish_index=5)
    assert "6th" in tip6 and "counts at" in tip6
    assert f"+{contrib:.1f}" in html
    assert "tip-factor-table" in html


def test_workshop_tip_product_equals_formula():
    scored = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana", "ramp"],
        tag_weights=["median"],
        oracle_text="{T}: Add {C}{C}{C}. Spend this mana only to cast artifact spells.",
        cmc=0,
        type_line="Land",
        game_changer=True,
    )
    row = {
        "name": "Mishra's Workshop",
        "contribution": scored["contribution"],
        "contribution_factors": scored["factors"],
        "tags": ["adds-multiple-mana", "ramp"],
        "is_commander": False,
    }
    tip = _contrib_factor_tip_html(row, category="ramp")
    f = scored["factors"]
    expected = (
        float(f["specificity"])
        * float(f["magnitude"])
        * float(f["tagger"])
        * float(f["role"])
        * float(f["game_changer"])
        * float(f["commander"])
    )
    assert abs(expected - float(f["product"])) < 1e-6
    assert "Tag weight" in tip and "Magnitude" in tip and "Product" in tip
    assert f"+{float(scored['contribution']):.1f}" in tip
    if f.get("clipped"):
        assert "Soft-capped" in tip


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
    assert "Tag weight" in tip
    assert f'+{float(hoof["contribution"]):.1f}' in tip


def test_missing_formula_version_attr_treated_as_stale():
    bare = SimpleNamespace(deck=None, formula_version=None)
    assert analyses_need_formula_refresh([bare]) is True


def test_formula_version_bumped_for_category_oracle():
    assert "category-oracle" in FORMULA_VERSION or FORMULA_VERSION.startswith("contrib-v5")
