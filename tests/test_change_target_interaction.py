"""change-target Tagger slug maps to Interaction (not Removal)."""

from __future__ import annotations

from mtg_app.categories import slug_categories
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import analyze_deck


def test_change_target_slug_is_interaction_only():
    cats = slug_categories("change-target")
    assert cats == ["interaction"]
    assert "removal" not in cats


def test_counterspell_prefix_still_interaction():
    assert "interaction" in slug_categories("counterspell")
    assert "interaction" in slug_categories("counterspell-free")


def test_korvold_deflecting_swat_counts_as_interaction():
    analysis = analyze_deck(
        parse_decklist(sample_text("Korvold"), deck_name="Korvold")
    )
    names = {
        r.get("name")
        for r in (analysis.category_contributions.get("interaction") or [])
    }
    assert "Deflecting Swat" in names
    assert "Imp's Mischief" in names
    # Raw is distinct-card count for matching tags.
    assert analysis.raw_scores["interaction"] >= 5.0
