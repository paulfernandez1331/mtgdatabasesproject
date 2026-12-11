"""Manual category inclusions reshape raw signals like exclusions (session path)."""

from __future__ import annotations

from mtg_app.contribution import diminishing_sum
from mtg_app.deck_parse import ParsedDeck
from mtg_app.scoring import (
    DeckAnalysis,
    apply_exclusions_to_analysis,
    relative_pod_scores,
    validate_category_inclusions,
)


def _analysis(
    *,
    name: str,
    deck_key: str,
    raw: dict[str, float],
    contribs: dict[str, list[dict]],
    oracle_ids: list[str] | None = None,
    resolved: dict | None = None,
) -> DeckAnalysis:
    from mtg_app.categories import CATEGORY_ORDER

    deck = ParsedDeck(name=name, commanders=["Cmd"], cards={"Shock": 1, "Forest": 1})
    a = DeckAnalysis(deck=deck)
    a.deck_key = deck_key
    full_raw = {c: 0.0 for c in CATEGORY_ORDER}
    full_raw.update(raw)
    full_contribs = {c: [] for c in CATEGORY_ORDER}
    full_contribs.update(contribs)
    a.raw_scores = full_raw
    a.category_contributions = full_contribs
    a.oracle_ids = oracle_ids or ["a", "b", "c"]
    a.resolved = resolved or {
        "Card-a": {"oracle_id": "a", "name": "Card-a"},
        "Card-b": {"oracle_id": "b", "name": "Card-b"},
        "Card-c": {"oracle_id": "c", "name": "Card-c"},
    }
    a.name_quantities = {n: 1 for n in a.resolved}
    return a


def test_validate_inclusions_requires_deck_membership():
    a = _analysis(
        name="A",
        deck_key="dk",
        raw={"removal": 1.0},
        contribs={
            "removal": [
                {
                    "name": "Card-a",
                    "qty": 1,
                    "oracle_id": "a",
                    "tags": ["spot-removal"],
                    "contribution": 1.0,
                }
            ]
        },
        oracle_ids=["a", "b"],
    )
    assert validate_category_inclusions(a, "removal", ["b", "z", "a"]) == ["b"]
    assert validate_category_inclusions(a, "combo", ["b"]) == []


def test_manual_inclusion_raises_raw_and_marks_manual():
    a = _analysis(
        name="A",
        deck_key="dk",
        raw={"stax": 1.0},
        contribs={
            "stax": [
                {
                    "name": "Card-a",
                    "qty": 1,
                    "oracle_id": "a",
                    "tags": ["tax"],
                    "contribution": 1.0,
                }
            ]
        },
    )
    raw, contribs, _, adjusted = apply_exclusions_to_analysis(
        a, None, {"stax": ["b"]}
    )
    # Existing row (1.0) + scored manual inclusion → diminished sum of two weights.
    assert "stax" in adjusted
    by_oid = {r["oracle_id"]: r for r in contribs["stax"]}
    assert by_oid["b"]["manual"] is True
    assert by_oid["b"]["excluded"] is False
    weights = [float(r["contribution"]) for r in contribs["stax"] if not r.get("excluded")]
    assert abs(raw["stax"] - diminishing_sum(weights)) < 1e-9
    assert raw["stax"] > 1.0


def test_inclusion_then_exclusion_mutes_signal():
    a = _analysis(
        name="A",
        deck_key="dk",
        raw={"stax": 0.0},
        contribs={"stax": []},
        oracle_ids=["x"],
        resolved={"Card-x": {"oracle_id": "x", "name": "Card-x"}},
    )
    raw, contribs, _, _ = apply_exclusions_to_analysis(
        a, {"stax": ["x"]}, {"stax": ["x"]}
    )
    assert raw["stax"] == 0.0
    assert contribs["stax"][0]["manual"] is True
    assert contribs["stax"][0]["excluded"] is True


def test_pod_scores_include_manual_cards():
    leader = _analysis(
        name="Leader",
        deck_key="lead",
        raw={"stax": 1.0, "ramp": 1.0},
        contribs={
            "stax": [
                {
                    "name": "Card-a",
                    "qty": 1,
                    "oracle_id": "a",
                    "tags": ["tax"],
                    "contribution": 1.0,
                }
            ]
        },
    )
    other = _analysis(
        name="Other",
        deck_key="oth",
        raw={"stax": 0.0, "ramp": 1.0},
        contribs={"stax": []},
        oracle_ids=["z"],
        resolved={"Card-z": {"oracle_id": "z", "name": "Card-z"}},
    )
    pod = relative_pod_scores(
        [leader, other],
        inclusions_by_deck={"oth": {"stax": ["z"]}},
    )
    by_name = {d["name"]: d for d in pod}
    assert by_name["Other"]["raw"]["stax"] == 1.0
    assert by_name["Leader"]["category_scores_base"]["stax"] == 100.0
    assert by_name["Other"]["category_scores_base"]["stax"] == 100.0
