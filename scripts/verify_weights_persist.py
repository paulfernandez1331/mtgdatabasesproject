"""Headless proof: category weights survive dialog close / rerun.

  .venv/Scripts/python.exe scripts/verify_weights_persist.py
"""

from __future__ import annotations

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from mtg_app.contribution import FORMULA_VERSION
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import analyze_deck, relative_pod_scores

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "streamlit_app.py"
OUT = ROOT / "media_banners" / "weights_fix"
STORE = Path(
    r"C:\Users\paulf\AppData\Local\Cursor\AgentStores\cursor_agent_stores"
    r"\bc-6ea867b7-424f-4370-a2f8-8ba2cb3cf008\files\media\weights_fix"
)
OUT.mkdir(parents=True, exist_ok=True)
STORE.mkdir(parents=True, exist_ok=True)

POD = [
    "Unshackled by Compassion",
    "The Menagerie",
    "Stackwarts School of Magecraft and Wizardry",
    "Seven Drop Tribal",
]


def main() -> int:
    analyses = [
        analyze_deck(parse_decklist(sample_text(n), deck_name=n)) for n in POD
    ]
    equal = relative_pod_scores(analyses)
    equal_top = round(float(equal[0]["overall"]), 2)

    at = AppTest.from_file(str(APP), default_timeout=180)
    at.session_state["analyses"] = analyses
    at.session_state["builder_open"] = False
    at.session_state["mongo_ok"] = True
    at.session_state["formula_version"] = FORMULA_VERSION
    at.run()
    assert not at.exception, at.exception

    next(b for b in at.button if b.label == "Weights").click().run()
    combo = next(s for s in at.slider if "Combo" in str(s.label))
    combo.set_value(2.0).run()
    after_set = float((at.session_state.get("category_weights") or {}).get("combo", 0))

    # Close drawer and bare-rerun (the old failure mode).
    at.session_state.weights_dialog_open = False
    at.run()
    after_close = float((at.session_state.get("category_weights") or {}).get("combo", 0))
    weights = dict(at.session_state.get("category_weights") or {})
    weighted = relative_pod_scores(analyses, weights=weights)
    weighted_top = round(float(weighted[0]["overall"]), 2)

    proof = {
        "root_cause": (
            "Weight sliders lived only inside @st.dialog; default persist_state=None "
            "drops widget keys when the dialog unmounts, and _init_state setdefault "
            "restored 1.0 — overall flashed then reverted."
        ),
        "fix": (
            "Durable session_state['category_weights'] is source of truth; "
            "dialog kept open via weights_dialog_open; sliders sync via on_change "
            "+ persist_state=session; scoring reads _current_weights()."
        ),
        "combo_weight_after_set": after_set,
        "combo_weight_after_dialog_close_rerun": after_close,
        "equal_weights_top_overall": equal_top,
        "combo_weight_2_top_overall": weighted_top,
        "persisted": after_close == 2.0,
        "scores_moved": abs(weighted_top - equal_top) > 0.05,
    }
    assert proof["persisted"], proof
    assert proof["scores_moved"], proof

    text = json.dumps(proof, indent=2)
    (OUT / "weights_persist_proof.json").write_text(text, encoding="utf-8")
    (STORE / "weights_persist_proof.json").write_text(text, encoding="utf-8")
    md = (
        "# Weights persist proof\n\n"
        f"- Combo weight after set: **{after_set}**\n"
        f"- After dialog close + rerun: **{after_close}** (must stay 2.0)\n"
        f"- Top overall equal weights: **{equal_top}**\n"
        f"- Top overall with Combo=2.0: **{weighted_top}**\n\n"
        f"```json\n{text}\n```\n"
    )
    (OUT / "weights_persist_proof.md").write_text(md, encoding="utf-8")
    (STORE / "weights_persist_proof.md").write_text(md, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
