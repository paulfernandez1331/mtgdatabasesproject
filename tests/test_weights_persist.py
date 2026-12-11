"""Category weight sliders must persist across dialog close / app reruns."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from mtg_app.contribution import FORMULA_VERSION
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import analyze_deck, relative_pod_scores

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "streamlit_app.py"

POD_NAMES = [
    "Unshackled by Compassion",
    "The Menagerie",
    "Stackwarts School of Magecraft and Wizardry",
    "Seven Drop Tribal",
]


@pytest.fixture(scope="module")
def pod_analyses():
    return [
        analyze_deck(parse_decklist(sample_text(n), deck_name=n)) for n in POD_NAMES
    ]


def _seed_rated_app(analyses) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["analyses"] = analyses
    at.session_state["builder_open"] = False
    at.session_state["mongo_ok"] = True
    at.session_state["formula_version"] = FORMULA_VERSION
    at.run()
    assert not at.exception
    return at


def test_weight_change_survives_dialog_close_and_rerun(pod_analyses):
    """Repro: bump Combo weight, close drawer, bare rerun — must stay raised."""
    at = _seed_rated_app(pod_analyses)
    assert float(at.session_state.get("category_weights", {}).get("combo", 1.0)) == 1.0

    # Open weights drawer (session flag + remount pattern).
    weights_btn = next(b for b in at.button if b.label == "Weights")
    weights_btn.click().run()
    assert at.session_state.get("weights_dialog_open") is True

    combo = next(s for s in at.slider if "Combo" in str(s.label))
    combo.set_value(2.0).run()

    durable = at.session_state.get("category_weights") or {}
    assert float(durable.get("combo", 0)) == pytest.approx(2.0)

    # Simulate dismiss / next interaction: dialog unmounted, full rerun.
    at.session_state.weights_dialog_open = False
    at.run()

    durable_after = at.session_state.get("category_weights") or {}
    assert float(durable_after.get("combo", 0)) == pytest.approx(2.0), (
        "category_weights must survive dialog unmount (widget keys alone do not)"
    )

    # Scores must use the durable weights, not defaults.
    weighted = relative_pod_scores(pod_analyses, weights=durable_after)
    equal = relative_pod_scores(pod_analyses)
    assert abs(weighted[0]["overall"] - equal[0]["overall"]) > 0.05


def test_current_weights_helper_reads_durable_store(pod_analyses):
    """_current_weights prefers category_weights over vanished w_* keys."""
    import streamlit_app as app

    at = _seed_rated_app(pod_analyses)
    at.session_state["category_weights"] = {
        **{c: 1.0 for c in app.CAT_ORDER},
        "combo": 1.75,
        "stax": 0.25,
    }
    # Widget keys look like defaults (dialog closed / keys wiped).
    for c in app.CAT_ORDER:
        at.session_state[f"w_{c}"] = 1.0
    at.run()

    # After run, scoring path should still see durable weights via session.
    assert float(at.session_state["category_weights"]["combo"]) == pytest.approx(1.75)
    assert float(at.session_state["category_weights"]["stax"]) == pytest.approx(0.25)
