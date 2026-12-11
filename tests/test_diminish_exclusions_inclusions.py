"""Diminishing returns must re-rank correctly with exclusions and inclusions."""

from __future__ import annotations

import os

import pytest

from mtg_app.categories import CATEGORY_ORDER
from mtg_app.contribution import diminish_factor, diminishing_sum, load_weights
from mtg_app.deck_parse import ParsedDeck, parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import (
    DeckAnalysis,
    apply_exclusions_to_analysis,
    relative_pod_scores,
)


def _rows_desc(n: int, *, prefix: str = "o") -> list[dict]:
    """n contributors with contributions n, n-1, … 1."""
    return [
        {
            "name": f"C{i}",
            "oracle_id": f"{prefix}{i}",
            "qty": 1,
            "tags": ["ramp"],
            "contribution": float(n - i),
        }
        for i in range(n)
    ]


def _analysis_with_ramp(rows: list[dict]) -> DeckAnalysis:
    load_weights.cache_clear()
    deck = ParsedDeck(name="D", commanders=["Cmd"], cards={"Forest": 1})
    a = DeckAnalysis(deck=deck)
    a.deck_key = "dk"
    a.oracle_ids = [str(r["oracle_id"]) for r in rows] + ["extra"]
    a.resolved = {
        r["name"]: {
            "oracle_id": r["oracle_id"],
            "name": r["name"],
            "oracle_text": "Add {G}.",
            "cmc": 0,
            "type_line": "Land",
        }
        for r in rows
    }
    a.resolved["Extra"] = {
        "oracle_id": "extra",
        "name": "Extra",
        "oracle_text": "Add {G}{G}{G}.",
        "cmc": 0,
        "type_line": "Land",
    }
    a.name_quantities = {n: 1 for n in a.resolved}
    a.raw_scores = {c: 0.0 for c in CATEGORY_ORDER}
    vals = [float(r["contribution"]) for r in rows]
    a.raw_scores["ramp"] = diminishing_sum(vals)
    a.category_contributions = {c: [] for c in CATEGORY_ORDER}
    a.category_contributions["ramp"] = list(rows)
    return a


def test_exclude_top_of_seven_promotes_former_sixth_to_full():
    """7 cards; exclude #1 → former 6th (contrib 2) becomes 5th → full weight."""
    rows = _rows_desc(7)
    a = _analysis_with_ramp(rows)
    before = diminishing_sum([7, 6, 5, 4, 3, 2, 1])
    # top5=7+6+5+4+3=25; 6th=2/1.55; 7th=1/(1+1.1)
    assert abs(before - (25.0 + 2.0 / 1.55 + 1.0 / 2.1)) < 1e-9

    raw, contribs, _, adj = apply_exclusions_to_analysis(a, {"ramp": {"o0"}})
    assert "ramp" in adj
    # Active: 6,5,4,3,2,1 → top5 full (6+5+4+3+2=20) + 1/1.55
    expected = 20.0 + 1.0 / 1.55
    assert abs(raw["ramp"] - expected) < 1e-9
    assert abs(raw["ramp"] - diminishing_sum([6, 5, 4, 3, 2, 1])) < 1e-9

    active = [r for r in contribs["ramp"] if not r.get("excluded")]
    assert [r["oracle_id"] for r in active] == [f"o{i}" for i in range(1, 7)]
    # Tip rank of former 6th (contrib 2, oid o5) is now index 4 → full.
    assert diminish_factor(4) == 1.0


def test_exclude_matches_rebuilt_active_list():
    rows = _rows_desc(7)
    a = _analysis_with_ramp(rows)
    raw, _, _, _ = apply_exclusions_to_analysis(a, {"ramp": {"o0", "o2"}})
    remaining = [7 - i for i in range(7) if f"o{i}" not in {"o0", "o2"}]
    # remaining contribs: 6,5,3,2,1 (oids o1,o3,o4,o5,o6) wait:
    # o0=7, o1=6, o2=5, o3=4, o4=3, o5=2, o6=1 → exclude o0,o2 → 6,4,3,2,1
    assert remaining == [6, 4, 3, 2, 1]
    assert abs(raw["ramp"] - diminishing_sum(remaining)) < 1e-9


def test_manual_inclusion_sorts_into_contribution_order(monkeypatch):
    """Included card gets a real contribution and is sorted, not appended flat."""
    rows = _rows_desc(3)  # 3,2,1
    a = _analysis_with_ramp(rows)

    # Avoid Mongo: stub tag lookup empty → magnitude-based "manual" path still
    # yields a non-1.0 contribution from oracle text.
    from mtg_app import scoring as scoring_mod

    monkeypatch.setattr(
        scoring_mod,
        "_tags_for_manual_inclusion",
        lambda oid, category: (["adds-multiple-mana"], ["median"]),
    )
    # Force Extra's contribution high via stubbed card_contribution path —
    # use real card_contribution with adds-multiple-mana on Extra's oracle.
    raw, contribs, _, adj = apply_exclusions_to_analysis(
        a, None, {"ramp": ["extra"]}
    )
    assert "ramp" in adj
    by_oid = {r["oracle_id"]: r for r in contribs["ramp"]}
    assert "extra" in by_oid
    assert by_oid["extra"]["manual"] is True
    assert float(by_oid["extra"]["contribution"]) != 1.0
    # Sorted desc by contribution — not stuck at the end blindly.
    ordered = [r["oracle_id"] for r in contribs["ramp"]]
    contribs_vals = [float(r["contribution"]) for r in contribs["ramp"]]
    assert contribs_vals == sorted(contribs_vals, reverse=True)
    assert abs(raw["ramp"] - diminishing_sum(contribs_vals)) < 1e-9
    assert ordered.index("extra") == contribs_vals.index(
        float(by_oid["extra"]["contribution"])
    )


def test_active_diminish_index_skips_excluded():
    from streamlit_app import _active_diminish_index

    rows = [
        {"oracle_id": "a", "contribution": 5.0, "excluded": True, "name": "A"},
        {"oracle_id": "b", "contribution": 4.0, "excluded": False, "name": "B"},
        {"oracle_id": "c", "contribution": 3.0, "excluded": False, "name": "C"},
    ]
    assert _active_diminish_index(rows, rows[0]) is None
    assert _active_diminish_index(rows, rows[1]) == 0
    assert _active_diminish_index(rows, rows[2]) == 1


@pytest.mark.skipif(not os.environ.get("MONGODB_URI"), reason="MONGODB_URI required")
def test_live_exclude_top_drain_matches_remaining_sum():
    """Menagerie drain: exclude top contributor → raw == diminish(rest)."""
    from mtg_app.scoring import analyze_deck

    deck = parse_decklist(
        sample_text("The Menagerie"), deck_name="The Menagerie"
    )
    a = analyze_deck(deck)
    rows = list(a.category_contributions.get("drain") or [])
    if len(rows) < 6:
        pytest.skip("need ≥6 drain contributors")
    top = rows[0]
    top_oid = str(top.get("oracle_id") or "")
    rest = [float(r["contribution"]) for r in rows[1:]]
    raw, out_rows, _, _ = apply_exclusions_to_analysis(a, {"drain": {top_oid}})
    assert abs(raw["drain"] - diminishing_sum(rest)) < 1e-6
    active = [r for r in out_rows["drain"] if not r.get("excluded")]
    assert all(str(r.get("oracle_id")) != top_oid for r in active)


@pytest.mark.skipif(not os.environ.get("MONGODB_URI"), reason="MONGODB_URI required")
def test_pod_opponent_pressure_updates_when_combo_excluded():
    from mtg_app.scoring import analyze_deck

    names = [
        "Unshackled by Compassion",
        "Stackwarts School of Magecraft and Wizardry",
    ]
    analyses = [
        analyze_deck(parse_decklist(sample_text(n), deck_name=n)) for n in names
    ]
    base = relative_pod_scores(analyses)
    # Exclude all Stackwarts combos → Unshackled's stax/interaction mults should drop.
    sw = next(a for a in analyses if a.deck.name.startswith("Stackwarts"))
    vids = [str(d.get("variant_id") or "") for d in (sw.combo_details or []) if d.get("variant_id")]
    assert vids
    key = sw.deck_key
    edited = relative_pod_scores(
        analyses, exclusions_by_deck={key: {"combo": vids}}
    )
    by = {r["name"]: r for r in edited}
    base_by = {r["name"]: r for r in base}
    unsh = next(n for n in by if n.startswith("Unshackled"))
    assert by[unsh]["opponent_multipliers"]["stax"] <= base_by[unsh]["opponent_multipliers"]["stax"] + 1e-9
    assert by[unsh]["category_scores_base"]["combo"] == base_by[unsh]["category_scores_base"]["combo"]
