"""Radar hover tips must use full category labels, not axis abbreviations."""

from __future__ import annotations

from mtg_app.categories import CATEGORY_LABELS, CATEGORY_ORDER
from streamlit_app import RADAR_AXIS_LABELS, _radar_option


def test_radar_tooltip_uses_full_category_labels():
    pod = [
        {
            "name": "Alpha",
            "category_scores": {c: 50.0 + i for i, c in enumerate(CATEGORY_ORDER)},
            "category_scores_base": {c: 50.0 for c in CATEGORY_ORDER},
            "opponent_multipliers": {c: 1.0 for c in CATEGORY_ORDER},
            "raw": {c: 1.0 for c in CATEGORY_ORDER},
            "category_contributions": {c: [] for c in CATEGORY_ORDER},
        }
    ]
    opt = _radar_option(pod, ["#2DD4BF"])
    tip = opt["series"][0]["data"][0]["tooltip"]["formatter"]
    for cat in ("protection", "recursion", "interaction", "silence_flash", "card_draw"):
        full = CATEGORY_LABELS[cat]
        short = RADAR_AXIS_LABELS[cat]
        assert full in tip, f"expected full label {full!r} in radar tip"
        # Abbreviated axis-only forms must not appear as the tip's category name.
        if short != full:
            # Allow short form only if it is a prefix substring of the full label
            # that still appears inside the full string (e.g. "Silence" in
            # "Silence / flash hate"). Require the "Full: " tip line pattern.
            assert f"{full}:" in tip
            assert f"{short}:" not in tip or short == full


def test_radar_axis_keeps_short_labels_where_abbreviated():
    """Axis ring text stays compact; tooltip is where full names live."""
    assert RADAR_AXIS_LABELS["protection"] == "Prot."
    assert CATEGORY_LABELS["protection"] == "Protection"
    assert RADAR_AXIS_LABELS["recursion"] == "Recur."
    assert CATEGORY_LABELS["recursion"] == "Recursion"
