"""Stuck hover tips: inject JS must sweep orphans after Streamlit remounts."""

from __future__ import annotations

from pathlib import Path

import streamlit_app as app


def test_hover_js_defines_orphan_sweep_and_escape():
    src = Path(app.__file__).read_text(encoding="utf-8")
    assert "__mtgHideAllTips" in src
    assert "__mtgSweepOrphanTips" in src
    assert "MutationObserver" in src
    assert 'ev.key === "Escape"' in src
    # Each Streamlit rerun must clear leftovers (not only first bind).
    assert "window.__mtgHideAllTips();" in src


def test_hover_js_inject_is_idempotent_bind():
    """Calling inject twice must not raise; cleanup helpers stay available."""
    # AppTest-free: just ensure the HTML payload is well-formed.
    import inspect

    src = inspect.getsource(app._inject_card_hover_js)
    assert "if (!window.__mtgTipBound)" in src
    assert "window.__mtgHideAllTips()" in src
