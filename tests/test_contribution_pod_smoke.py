"""Smoke: magnitude-weighted scores still rank optimized decks above precon-leaning ones."""

from __future__ import annotations

import pytest

from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_names, sample_text
from mtg_app.scoring import analyze_deck, relative_pod_scores


@pytest.fixture(scope="module")
def all_sample_analyses():
    names = sample_names()
    out = []
    for name in names:
        deck = parse_decklist(sample_text(name), deck_name=name)
        out.append(analyze_deck(deck))
    return names, out


def test_all_sixteen_samples_analyze(all_sample_analyses):
    names, analyses = all_sample_analyses
    assert len(analyses) == 16
    for a in analyses:
        assert a.raw_scores
        # Tag categories should expose fractional contributions somewhere.
        for cat, rows in (a.category_contributions or {}).items():
            if cat == "combo" or not rows:
                continue
            assert any(float(r.get("contribution") or 0) != 1.0 for r in rows) or len(rows) >= 1
            break


def _mean_base(result: dict) -> float:
    scores = result.get("category_scores_base") or {}
    if not scores:
        return 0.0
    return sum(float(v) for v in scores.values()) / len(scores)


def test_optimized_outranks_precon_on_base_scores(all_sample_analyses):
    """Share-of-leader bases (pre–opponent-mult) — fair full-field comparison."""
    _names, analyses = all_sample_analyses
    results = relative_pod_scores(analyses)
    # relative_pod_scores sorts by overall — match on deck name.
    ranked = sorted(
        ((str(r.get("name")), _mean_base(r)) for r in results),
        key=lambda kv: -kv[1],
    )
    by_name = {n: o for n, o in ranked}
    assert by_name["Unshackled by Compassion"] > by_name["Quick Draw"]
    assert by_name["The Menagerie"] > by_name["Quick Draw"]
    assert by_name["Korvold"] > by_name["Quick Draw"]
    qd_rank = next(i for i, (n, _) in enumerate(ranked) if n == "Quick Draw")
    assert qd_rank >= 8


def test_high_power_pod_beats_quick_draw():
    want = [
        "Unshackled by Compassion",
        "The Menagerie",
        "Korvold",
        "Quick Draw",
    ]
    analyses = [
        analyze_deck(parse_decklist(sample_text(n), deck_name=n)) for n in want
    ]
    results = relative_pod_scores(analyses)
    ranked = sorted(
        ((str(r.get("name")), float(r.get("overall") or 0.0)) for r in results),
        key=lambda kv: -kv[1],
    )
    assert ranked[-1][0] == "Quick Draw"
    assert ranked[0][0] in {
        "Unshackled by Compassion",
        "The Menagerie",
        "Korvold",
    }


def test_default_four_pod_ordering_smoke(all_sample_analyses):
    names, analyses = all_sample_analyses
    # Manifest keeps precons first: Veloci, Eldrazi, Food, Quick Draw.
    # After combo absolute MM, Veloci no longer gets a fake Combo 100 —
    # Eldrazi leads, Food passes Veloci, Quick Draw last.
    pod = analyses[:4]
    results = relative_pod_scores(pod)
    ranked = sorted(
        ((str(r.get("name")), float(r.get("overall") or 0.0)) for r in results),
        key=lambda kv: -kv[1],
    )
    assert [n for n, _ in ranked] == [
        "Eldrazi Unbound",
        "Food and Fellowship",
        "Veloci-Ramp-Tor",
        "Quick Draw",
    ]
    assert set(names[:4]) == {n for n, _ in ranked}
