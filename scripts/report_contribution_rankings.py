"""Report magnitude-weighted pod rankings for all 16 samples + default 4.

Read-only helper for demos / design notes. Requires Mongo.

  PYTHONPATH=. python scripts/report_contribution_rankings.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mtg_app.categories import CATEGORY_ORDER
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_names, sample_text
from mtg_app.scoring import analyze_deck, relative_pod_scores


def _mean_base(result: dict) -> float:
    scores = result.get("category_scores_base") or {}
    return sum(float(v) for v in scores.values()) / max(len(CATEGORY_ORDER), 1)


def main() -> None:
    names = sample_names()
    analyses = [
        analyze_deck(parse_decklist(sample_text(n), deck_name=n)) for n in names
    ]
    results = relative_pod_scores(analyses)
    print("=== All 16 — overall (with opponent mult) ===")
    for i, r in enumerate(results, 1):
        print(f"{i:2d}. {float(r['overall']):6.2f}  {r['name']}")

    print("\n=== All 16 — mean base score (no opponent mult) ===")
    by_base = sorted(
        ((str(r["name"]), _mean_base(r)) for r in results), key=lambda t: -t[1]
    )
    for i, (name, overall) in enumerate(by_base, 1):
        print(f"{i:2d}. {overall:6.2f}  {name}")

    pod = analyses[:4]
    pod_res = relative_pod_scores(pod)
    print("\n=== Default 4-pod overall ===")
    for i, r in enumerate(pod_res, 1):
        print(f"{i}. {float(r['overall']):6.2f}  {r['name']}")


if __name__ == "__main__":
    main()
