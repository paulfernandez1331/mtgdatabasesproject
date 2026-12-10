"""Card names that end in digits must survive decklist cleaning."""

from __future__ import annotations

from mtg_app.deck_parse import _clean_name, parse_decklist


def test_clean_name_keeps_deep_space_9():
    assert _clean_name("Deep Space 9") == "Deep Space 9"
    assert _clean_name("Spider-Man 2099") == "Spider-Man 2099"
    assert _clean_name("Deep Space 9 (TRK) 12") == "Deep Space 9"
    assert _clean_name("Sol Ring (C21) 263") == "Sol Ring"


def test_parse_deep_space_9_line():
    deck = parse_decklist(
        "Commander\n1 Belbe, Corrupted Observer\n\nDeck\n1 Deep Space 9\n",
        deck_name="t",
    )
    assert "Deep Space 9" in deck.cards
    assert "Deep Space" not in deck.cards
