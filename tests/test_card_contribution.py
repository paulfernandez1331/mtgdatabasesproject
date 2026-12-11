"""Unit tests for Phase-1 per-card contribution magnitudes."""

from __future__ import annotations

from mtg_app.contribution.formula import (
    card_contribution,
    diminishing_sum,
    load_weights,
)


HOOF_ORACLE = (
    "Haste\nWhen this creature enters, creatures you control gain trample "
    "and get +X/+X until end of turn, where X is the number of creatures you control."
)
EAGLES_ORACLE = (
    "Flying\nWhen this creature enters, creatures you control get +1/+0 and "
    "gain first strike until end of turn.\nPlainscycling {1}"
)
SOL_ORACLE = "{T}: Add {C}{C}."
SIGNET_ORACLE = (
    "{T}: Add one mana of any color in your commander's color identity."
)


def test_weights_yaml_loads():
    w = load_weights()
    assert w["diminish_kappa"] == 0.55
    assert w["clip"]["hi"] == 8.0
    assert w["commander_mult_by_category"]["card_draw"] == 2.3


def test_craterhoof_beats_eagles_go_wide():
    hoof = card_contribution(
        category="go_wide",
        tags=["overrun", "anthem"],
        oracle_text=HOOF_ORACLE,
        cmc=8,
        type_line="Creature — Beast",
    )
    eagles = card_contribution(
        category="go_wide",
        tags=["anthem"],
        oracle_text=EAGLES_ORACLE,
        cmc=5,
        type_line="Creature — Bird Soldier",
    )
    assert hoof["contribution"] > eagles["contribution"] * 3
    assert hoof["contribution"] <= 8.0


def test_sol_ring_beats_arcane_signet_ramp():
    sol = card_contribution(
        category="ramp",
        tags=["mana-rock", "adds-multiple-mana"],
        oracle_text=SOL_ORACLE,
        cmc=1,
        type_line="Artifact",
    )
    signet = card_contribution(
        category="ramp",
        tags=["mana-rock"],
        oracle_text=SIGNET_ORACLE,
        cmc=2,
        type_line="Artifact",
    )
    assert sol["contribution"] > signet["contribution"] * 2


VAULT_ORACLE = (
    "This artifact doesn't untap during your untap step.\n"
    "{T}: Add {C}{C}{C}."
)
WORKSHOP_ORACLE = (
    "{T}: Add {C}{C}{C}. Spend this mana only to cast artifact spells."
)
CRYPT_ORACLE = (
    "At the beginning of your upkeep, flip a coin. If you lose the flip, "
    "this artifact deals 3 damage to you.\n{T}: Add {C}{C}."
)
CITY_ORACLE = (
    "When you play another land, sacrifice this land.\n{T}: Add {C}{C}."
)
PLAINS_ORACLE = "{T}: Add {W}."


def test_zero_cmc_ramp_outscores_one_cmc():
    workshop = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana", "ramp"],
        oracle_text=WORKSHOP_ORACLE,
        cmc=0,
        type_line="Land",
        game_changer=True,
    )
    vault = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana", "mana-rock"],
        oracle_text=VAULT_ORACLE,
        cmc=1,
        type_line="Artifact",
        game_changer=True,
    )
    crypt = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana", "mana-rock"],
        oracle_text=CRYPT_ORACLE,
        cmc=0,
        type_line="Artifact",
        game_changer=False,
    )
    sol = card_contribution(
        category="ramp",
        tags=["mana-rock", "adds-multiple-mana"],
        tag_weights=["very_strong"],
        oracle_text=SOL_ORACLE,
        cmc=1,
        type_line="Artifact",
    )
    assert workshop["contribution"] > vault["contribution"]
    assert abs(workshop["contribution"] - vault["contribution"]) > 0.05
    assert crypt["contribution"] > sol["contribution"]
    assert "CMC 0 premium" in (workshop["factors"].get("magnitude_reason") or "")
    assert "CMC 1" in (vault["factors"].get("magnitude_reason") or "")


def test_tap_for_one_land_skips_cmc0_premium():
    plains = card_contribution(
        category="ramp",
        tags=["ramp"],
        oracle_text=PLAINS_ORACLE,
        cmc=0,
        type_line="Basic Land — Plains",
    )
    city = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana"],
        oracle_text=CITY_ORACLE,
        cmc=0,
        type_line="Land",
    )
    assert plains["factors"]["magnitude"] < city["factors"]["magnitude"]
    assert "no CMC-0 boost" in (plains["factors"].get("magnitude_reason") or "")
    assert city["contribution"] >= 4.0  # still a meaningful ramp signal
    assert city["contribution"] <= 8.0


def test_commander_multiplier_above_99():
    as_99 = card_contribution(
        category="card_draw",
        tags=["draw-engine", "repeatable-pure-draw"],
        oracle_text="Whenever Korvold enters or attacks, draw a card.",
        cmc=5,
        type_line="Legendary Creature — Dragon",
        is_commander=False,
    )
    as_cmd = card_contribution(
        category="card_draw",
        tags=["draw-engine", "repeatable-pure-draw"],
        oracle_text="Whenever Korvold enters or attacks, draw a card.",
        cmc=5,
        type_line="Legendary Creature — Dragon",
        is_commander=True,
    )
    assert as_cmd["contribution"] > as_99["contribution"]
    assert as_cmd["factors"]["commander"] == 2.3
    assert as_99["factors"]["commander"] == 1.0


def test_diminishing_returns_kappa():
    flat = diminishing_sum([4.0, 4.0, 4.0, 4.0], kappa=0.55)
    assert flat < 16.0  # less than undiminished sum
    assert flat > 4.0
    # First card counts fully
    assert abs(diminishing_sum([5.0], kappa=0.55) - 5.0) < 1e-9


def test_soft_cap_hi_8():
    huge = card_contribution(
        category="tutors",
        tags=["tutor-card"],
        tag_weights=["very_strong"],
        oracle_text=(
            "Search your library for a card, put that card into your hand, then shuffle."
        ),
        cmc=1,
        type_line="Instant",
        is_commander=True,
        game_changer=True,
    )
    assert huge["contribution"] == 8.0
    assert huge["factors"]["clipped"] is True
    assert huge["factors"]["raw_uncapped"] > 8.0


def test_game_changer_flag_boosts():
    base = card_contribution(
        category="interaction",
        tags=["counterspell"],
        oracle_text="Counter target spell.",
        cmc=2,
        type_line="Instant",
        game_changer=False,
    )
    gc = card_contribution(
        category="interaction",
        tags=["counterspell"],
        oracle_text="Counter target spell.",
        cmc=2,
        type_line="Instant",
        game_changer=True,
    )
    assert gc["contribution"] > base["contribution"]
