"""Regression: Seven Drop Tribal non-combat damage + related category fills."""

from __future__ import annotations

from mtg_app.categories import slug_categories
from mtg_app.deck_parse import parse_decklist
from mtg_app.oracle_fallback import oracle_categories_for_card, oracle_matches_drain
from mtg_app.samples import sample_text
from mtg_app.scoring import analyze_deck


def test_burn_any_and_related_map_to_drain():
    assert "drain" in slug_categories("burn-any")
    assert "drain" in slug_categories("impact-effect")
    assert "drain" in slug_categories("damage-increaser")
    assert "removal" in slug_categories("burn-any")  # still removal too


def test_cost_reducer_loot_regrowth_doom_blade_map():
    assert "ramp" in slug_categories("cost-reducer")
    assert "ramp" in slug_categories("cost-reducer-instant-sorcery")
    assert "card_draw" in slug_categories("loot")
    assert "card_draw" in slug_categories("extra-turn")
    assert "removal" in slug_categories("doom-blade")
    assert "recursion" in slug_categories("regrowth-creature")
    assert "recursion" in slug_categories("mass-reanimation")
    assert "go_wide" in slug_categories("creates-creature-tokens")


def test_oracle_drain_matches_named_burn_engines():
    terror = {
        "oracle_text": (
            "Flying\nWhenever another creature you control enters, "
            "Terror of the Peaks deals damage equal to that creature's power to any target."
        )
    }
    assert oracle_matches_drain(terror["oracle_text"])
    assert "drain" in oracle_categories_for_card(terror)

    # Self life-payment alone is not non-combat damage.
    whisper = {"oracle_text": "You draw two cards and lose 2 life."}
    assert not oracle_matches_drain(whisper["oracle_text"])
    assert "drain" not in oracle_categories_for_card(whisper)


def test_seven_drop_tribal_includes_named_drain_cards():
    analysis = analyze_deck(
        parse_decklist(
            sample_text("Seven Drop Tribal"),
            deck_name="Seven Drop Tribal",
        )
    )
    drain = set(analysis.category_cards.get("drain") or [])
    for name in (
        "Terror of the Peaks",
        "Drakuseth, Maw of Flames",
        "Omnath, Locus of Rage",
        "Sarkhan's Unsealing",
    ):
        assert name in drain, f"{name} missing from Non-combat damage"
    assert analysis.raw_scores.get("drain", 0) > 0
