"""Archidekt thematic 'Tokens' labels must not drop maindeck cards."""

from __future__ import annotations

from mtg_app.commander_detect import is_excluded_board_category


def test_thematic_tokens_not_hard_excluded():
    assert not is_excluded_board_category("Tokens")
    assert not is_excluded_board_category("ETB")
    assert is_excluded_board_category("Sideboard")
    assert is_excluded_board_category("Maybeboard")
