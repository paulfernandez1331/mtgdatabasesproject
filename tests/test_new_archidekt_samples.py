"""Bundled Archidekt community samples: 100 cards, commander, 0 unresolved."""

from __future__ import annotations

import pytest

from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_meta, sample_names, sample_text
from mtg_app.scoring import analyze_deck

NEW_SAMPLES = [
    "Unshackled by Compassion",
    "Seven Drop Tribal",
    "The Menagerie",
    "Stackwarts School of Magecraft and Wizardry",
]


@pytest.mark.parametrize("name", NEW_SAMPLES)
def test_new_sample_is_complete(name: str):
    assert name in sample_names()
    meta = sample_meta(name)
    assert meta["total_cards"] == 100
    assert meta.get("kind") == "community"
    assert meta.get("commanders")

    deck = parse_decklist(sample_text(name), deck_name=name)
    total = deck.total_main_cards + len(deck.commanders)
    assert total == 100
    assert deck.commanders
    assert deck.commanders == meta["commanders"]

    analysis = analyze_deck(deck)
    assert analysis.unresolved == []
    assert analysis.unique_resolved >= 60


def test_new_samples_appended_after_prior_list():
    names = sample_names()
    # Default pod uses the front of the list; new decks stay at the end.
    for name in NEW_SAMPLES:
        assert names.index(name) >= 12


def test_default_front_samples_unchanged():
    names = sample_names()
    assert names[:4] == [
        "Veloci-Ramp-Tor",
        "Eldrazi Unbound",
        "Food and Fellowship",
        "Quick Draw",
    ]
