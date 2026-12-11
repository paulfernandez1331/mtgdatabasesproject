"""Per-category / per-deck / global reset of include-exclude edits."""

from __future__ import annotations

from unittest.mock import patch

import streamlit_app as app


class _FakeSS(dict):
    """Minimal stand-in for st.session_state (item + attribute access)."""

    def setdefault(self, key, default=None):
        if key not in self:
            self[key] = default
        return self[key]

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as e:
            raise AttributeError(name) from e

    def __setattr__(self, name, value):
        self[name] = value


def test_edit_counts():
    ss = _FakeSS(
        {
            "category_exclusions": {
                "dk": {"drain": ["a", "b"], "combo": ["v"]},
                "other": {"ramp": ["z"]},
            },
            "category_inclusions": {"dk": {"stax": ["c"]}},
        }
    )
    with patch.object(app.st, "session_state", ss):
        assert app._edit_count_for_category("dk", "drain") == 2
        assert app._edit_count_for_category("dk", "stax") == 1
        assert app._edit_count_for_deck("dk") == 4  # 2+1+1
        assert app._total_edit_count() == 5


def test_reset_category_edits_leaves_other_cats():
    ss = _FakeSS(
        {
            "category_exclusions": {"dk": {"drain": ["a"], "removal": ["b"]}},
            "category_inclusions": {"dk": {"drain": ["c"], "stax": ["d"]}},
        }
    )
    with patch.object(app.st, "session_state", ss):
        app._reset_category_edits("dk", "drain")
        assert "drain" not in ss["category_exclusions"]["dk"]
        assert ss["category_exclusions"]["dk"]["removal"] == ["b"]
        assert "drain" not in ss["category_inclusions"]["dk"]
        assert ss["category_inclusions"]["dk"]["stax"] == ["d"]
        assert app._edit_count_for_category("dk", "drain") == 0


def test_reset_deck_edits_and_global():
    ss = _FakeSS(
        {
            "category_exclusions": {
                "dk": {"drain": ["a"]},
                "other": {"ramp": ["z"]},
            },
            "category_inclusions": {"dk": {"stax": ["c"]}},
        }
    )
    with patch.object(app.st, "session_state", ss):
        app._reset_deck_edits("dk")
        assert "dk" not in ss["category_exclusions"]
        assert "dk" not in ss["category_inclusions"]
        assert ss["category_exclusions"]["other"]["ramp"] == ["z"]
        app._reset_all_exclusions()
        assert ss["category_exclusions"] == {}
        assert ss["category_inclusions"] == {}
        assert app._total_edit_count() == 0
