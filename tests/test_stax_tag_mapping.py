"""Stax category includes cost-increaser / draw-hate and related Tagger slugs."""

from __future__ import annotations

from mtg_app.categories import slug_categories
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import analyze_deck


def test_cost_increaser_and_draw_hate_map_to_stax():
    assert "stax" in slug_categories("cost-increaser")
    assert "stax" in slug_categories("draw-hate")
    assert "stax" in slug_categories("hate-noncreature")
    assert "stax" in slug_categories("hate-storm")
    assert "stax" in slug_categories("abyss")
    assert "stax" in slug_categories("graveyard-seal")
    assert "stax" in slug_categories("hate-tutor")
    assert "stax" in slug_categories("blood-moon-effect")
    assert "stax" in slug_categories("null-rod")


def test_symmetrical_alone_is_not_stax():
    assert "stax" not in slug_categories("symmetrical")
    assert "stax" not in slug_categories("triggered-ability")


def test_belbe_classic_spheres_count_as_stax():
    analysis = analyze_deck(
        parse_decklist(
            sample_text("Unshackled by Compassion"),
            deck_name="Unshackled by Compassion",
        )
    )
    names = set(analysis.category_cards.get("stax") or [])
    assert "God-Pharaoh's Statue" in names
    assert "Trinisphere" in names
    assert "Omen Machine" in names
    assert "Defense Grid" in names
    # Weighted+diminished raw (not a plain count); still a strong stax suite.
    assert len(names) >= 9
    assert analysis.raw_scores["stax"] >= 5.0
