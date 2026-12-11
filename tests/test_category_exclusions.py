"""Category/card exclusions reshape raw signals and pod-relative scores."""

from __future__ import annotations

from mtg_app.contribution import diminishing_sum
from mtg_app.deck_parse import ParsedDeck
from mtg_app.scoring import (
    DeckAnalysis,
    apply_exclusions_to_analysis,
    deck_content_key,
    freeze_exclusions,
    relative_pod_scores,
)


def _analysis(
    *,
    name: str,
    deck_key: str,
    raw: dict[str, float],
    contribs: dict[str, list[dict]],
    combo_details: list[dict] | None = None,
) -> DeckAnalysis:
    deck = ParsedDeck(name=name, commanders=["Cmd"], cards={"Shock": 1})
    a = DeckAnalysis(deck=deck)
    a.deck_key = deck_key
    # Fill every category so relative_pod_scores has a complete map.
    from mtg_app.categories import CATEGORY_ORDER

    full_raw = {c: 0.0 for c in CATEGORY_ORDER}
    full_raw.update(raw)
    full_contribs = {c: [] for c in CATEGORY_ORDER}
    full_contribs.update(contribs)
    a.raw_scores = full_raw
    a.category_contributions = full_contribs
    a.combo_details = combo_details or []
    a.combos = list(combo_details or [])
    return a


def _removal_rows(*oids: str) -> list[dict]:
    return [
        {
            "name": f"Card-{oid}",
            "qty": 1,
            "oracle_id": oid,
            "tags": ["removal"],
            "contribution": 1.0,
        }
        for oid in oids
    ]


def test_deck_content_key_stable_and_sensitive():
    d1 = ParsedDeck(name="A", commanders=["X"], cards={"Forest": 2, "Shock": 1})
    d2 = ParsedDeck(name="B", commanders=["X"], cards={"Shock": 1, "Forest": 2})
    d3 = ParsedDeck(name="C", commanders=["X"], cards={"Forest": 3, "Shock": 1})
    assert deck_content_key(d1) == deck_content_key(d2)
    assert deck_content_key(d1) != deck_content_key(d3)


def test_excluding_card_lowers_category_raw():
    a = _analysis(
        name="Alpha",
        deck_key="dk1",
        raw={"removal": 3.0},
        contribs={"removal": _removal_rows("a", "b", "c")},
    )
    raw, contribs, _combos, adjusted = apply_exclusions_to_analysis(
        a, {"removal": {"b"}}
    )
    assert raw["removal"] == diminishing_sum([1.0, 1.0])
    assert adjusted == ["removal"]
    by_oid = {r["oracle_id"]: r for r in contribs["removal"]}
    assert by_oid["b"]["excluded"] is True
    assert by_oid["a"]["excluded"] is False
    assert by_oid["c"]["excluded"] is False


def test_exclusions_are_per_category():
    a = _analysis(
        name="Alpha",
        deck_key="dk1",
        raw={"removal": 2.0, "interaction": 2.0},
        contribs={
            "removal": _removal_rows("a", "b"),
            "interaction": [
                {
                    "name": "Card-a",
                    "qty": 1,
                    "oracle_id": "a",
                    "tags": ["counter"],
                    "contribution": 1.0,
                },
                {
                    "name": "Card-x",
                    "qty": 1,
                    "oracle_id": "x",
                    "tags": ["counter"],
                    "contribution": 1.0,
                },
            ],
        },
    )
    raw, _, _, adjusted = apply_exclusions_to_analysis(a, {"removal": {"a"}})
    assert raw["removal"] == diminishing_sum([1.0])
    assert raw["interaction"] == diminishing_sum([1.0, 1.0])
    assert adjusted == ["removal"]


def test_pod_shares_shift_when_leader_excludes():
    leader = _analysis(
        name="Leader",
        deck_key="lead",
        raw={"removal": 4.0, "ramp": 1.0},
        contribs={"removal": _removal_rows("a", "b", "c", "d"), "ramp": []},
    )
    other = _analysis(
        name="Other",
        deck_key="oth",
        raw={"removal": 2.0, "ramp": 1.0},
        contribs={"removal": _removal_rows("e", "f"), "ramp": []},
    )
    before = relative_pod_scores([leader, other])
    by_name = {d["name"]: d for d in before}
    assert by_name["Leader"]["category_scores_base"]["removal"] == 100.0
    # Other / leader share = diminished(2 ones) / diminished(4 ones)
    expected_other = (
        100.0
        * diminishing_sum([1.0, 1.0])
        / diminishing_sum([1.0, 1.0, 1.0, 1.0])
    )
    assert abs(by_name["Other"]["category_scores_base"]["removal"] - expected_other) < 1e-6

    after = relative_pod_scores(
        [leader, other],
        exclusions_by_deck={"lead": {"removal": {"a", "b"}}},
    )
    by_name = {d["name"]: d for d in after}
    # Leader raw removal 2 active, Other 2 → both 100 share-of-leader.
    expected_pair = diminishing_sum([1.0, 1.0])
    assert abs(by_name["Leader"]["raw"]["removal"] - expected_pair) < 1e-9
    assert abs(by_name["Other"]["raw"]["removal"] - expected_pair) < 1e-9
    assert by_name["Leader"]["category_scores_base"]["removal"] == 100.0
    assert by_name["Other"]["category_scores_base"]["removal"] == 100.0
    assert "removal" in by_name["Leader"]["adjusted_categories"]
    assert by_name["Leader"]["exclusion_count"] == 2


def test_restore_returns_original_score():
    a = _analysis(
        name="Alpha",
        deck_key="dk1",
        raw={"removal": 3.0},
        contribs={"removal": _removal_rows("a", "b", "c")},
    )
    b = _analysis(
        name="Beta",
        deck_key="dk2",
        raw={"removal": 1.0},
        contribs={"removal": _removal_rows("z")},
    )
    baseline = relative_pod_scores([a, b])
    excluded = relative_pod_scores(
        [a, b], exclusions_by_deck={"dk1": {"removal": {"c"}}}
    )
    restored = relative_pod_scores([a, b], exclusions_by_deck={})
    base_a = next(d for d in baseline if d["name"] == "Alpha")
    excl_a = next(d for d in excluded if d["name"] == "Alpha")
    rest_a = next(d for d in restored if d["name"] == "Alpha")
    assert abs(excl_a["raw"]["removal"] - diminishing_sum([1.0, 1.0])) < 1e-9
    assert abs(rest_a["raw"]["removal"] - base_a["raw"]["removal"]) < 1e-9
    assert abs(rest_a["raw"]["removal"] - diminishing_sum([1.0, 1.0, 1.0])) < 1e-9
    assert abs(rest_a["overall"] - base_a["overall"]) < 1e-9


def test_combo_exclusion_drops_weight_from_raw():
    combos = [
        {
            "produces": "Infinite mana",
            "variant_id": "v1",
            "weight": 1.5,
            "contribution": 1.5,
            "n_cards": 1,
            "n_pieces": 2,
            "total_mv": 5.0,
            "card_rows": [],
            "bracketTag": "E",
        },
        {
            "produces": "Infinite draw",
            "variant_id": "v2",
            "weight": 0.5,
            "contribution": 0.5,
            "n_cards": 2,
            "n_pieces": 2,
            "total_mv": 6.0,
            "card_rows": [],
            "bracketTag": "E",
        },
    ]
    a = _analysis(
        name="ComboDeck",
        deck_key="cdk",
        raw={"combo": 2.0},
        contribs={"combo": []},
        combo_details=combos,
    )
    # Seed unadjusted raw on analysis to match combo sum
    a.raw_scores["combo"] = 2.0
    raw, contribs, details, adjusted = apply_exclusions_to_analysis(
        a, {"combo": {"v1"}}
    )
    assert raw["combo"] == 0.5
    assert adjusted == ["combo"]
    assert details[0]["excluded"] is True
    assert details[1]["excluded"] is False
    assert contribs["combo"][0]["excluded"] is True


def test_freeze_exclusions_is_hashable_and_ordered():
    frozen = freeze_exclusions(
        {"b": {"removal": {"z", "a"}}, "a": {"combo": ["v1"]}}
    )
    assert frozen == (
        ("a", (("combo", ("v1",)),)),
        ("b", (("removal", ("a", "z")),)),
    )
    assert hash(frozen) == hash(freeze_exclusions({"a": {"combo": ["v1"]}, "b": {"removal": ["a", "z"]}}))
