"""Audit tag-derived category membership vs oracle-text heuristics.

Read-only. Compares every card in sample decks (and optionally popular
Commander cards) against ``oracle_categories_for_card``. Reports likely
false negatives (oracle hit, no tag membership) and egregious false
positives (tag membership, no oracle support for selected cats).

  PYTHONPATH=. python scripts/audit_category_assignments.py
  PYTHONPATH=. python scripts/audit_category_assignments.py --popular 200
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mtg_app.categories import CATEGORY_DEFS, CATEGORY_LABELS, slug_categories
from mtg_app.db import get_db, resolve_card_names, tag_counts_for_oracle_ids
from mtg_app.deck_parse import parse_decklist
from mtg_app.oracle_fallback import oracle_categories_for_card
from mtg_app.samples import sample_names, sample_text

# Categories where a tag hit without oracle support is often noisy / expected
# (broad tags, engines). Only flag egregious FPs for these.
_STRICT_FP_CATS = {
    "drain",
    "board_wipes",
    "tutors",
    "silence_flash",
    "stax",
    "interaction",
    "protection",
}


def _tag_cats_for_oid(tag_map: dict[str, set[str]], oid: str) -> dict[str, set[str]]:
    """slug -> oids inverted to oid -> {cat -> tags}."""
    out: dict[str, set[str]] = defaultdict(set)
    for slug, oids in tag_map.items():
        if oid not in oids:
            continue
        for cat in slug_categories(slug):
            out[cat].add(slug)
    return out


def _collect_sample_cards() -> dict[str, dict]:
    """name -> resolved card doc (unique across all samples)."""
    names: set[str] = set()
    for deck_name in sample_names():
        deck = parse_decklist(sample_text(deck_name), deck_name=deck_name)
        names.update(deck.commanders)
        names.update(deck.cards.keys())
    resolved = resolve_card_names(sorted(names))
    return {n: d for n, d in resolved.items() if d}


def _collect_popular(limit: int) -> dict[str, dict]:
    """Broader sample: cards with most taggings (proxy for EDH popularity)."""
    if limit <= 0:
        return {}
    db = get_db()
    pipeline = [
        {"$group": {"_id": "$oracle_id", "n": {"$sum": 1}}},
        {"$sort": {"n": -1}},
        {"$limit": limit},
    ]
    oids = [str(r["_id"]) for r in db.taggings.aggregate(pipeline) if r.get("_id")]
    docs = {
        str(d.get("oracle_id")): d
        for d in db.cards.find(
            {"oracle_id": {"$in": oids}},
            {
                "oracle_id": 1,
                "name": 1,
                "oracle_text": 1,
                "type_line": 1,
                "cmc": 1,
            },
        )
    }
    return {str(d.get("name")): d for d in docs.values() if d.get("name")}


def audit(cards: dict[str, dict]) -> dict:
    oids = [str(d.get("oracle_id")) for d in cards.values() if d.get("oracle_id")]
    tag_map = tag_counts_for_oracle_ids(oids)

    fn: dict[str, list[dict]] = defaultdict(list)
    fp: dict[str, list[dict]] = defaultdict(list)

    for name, doc in sorted(cards.items()):
        oid = str(doc.get("oracle_id") or "")
        if not oid:
            continue
        tag_cats = _tag_cats_for_oid(tag_map, oid)
        oracle_cats = oracle_categories_for_card(doc)

        for cat, synth in oracle_cats.items():
            if CATEGORY_DEFS.get(cat, {}).get("computed"):
                continue
            if cat not in tag_cats or not tag_cats[cat]:
                fn[cat].append(
                    {
                        "name": name,
                        "oracle_tags": synth,
                        "have_tags": sorted(tag_cats.get(cat) or []),
                        "snippet": (doc.get("oracle_text") or "")[:160].replace("\n", " / "),
                    }
                )

        for cat, tags in tag_cats.items():
            if cat not in _STRICT_FP_CATS:
                continue
            if cat in oracle_cats:
                continue
            # Tag says yes, oracle heuristic says no.
            fp[cat].append(
                {
                    "name": name,
                    "tags": sorted(tags),
                    "snippet": (doc.get("oracle_text") or "")[:160].replace("\n", " / "),
                }
            )

    return {"false_negatives": dict(fn), "false_positives": dict(fp), "n_cards": len(cards)}


def _print_report(result: dict, limit_per: int = 25) -> None:
    print(f"Audited {result['n_cards']} cards\n")
    print("=== Likely false negatives (oracle yes, tags no) ===")
    for cat in CATEGORY_DEFS:
        rows = result["false_negatives"].get(cat) or []
        if not rows:
            continue
        label = CATEGORY_LABELS.get(cat, cat)
        print(f"\n## {label} ({cat}): {len(rows)}")
        for r in rows[:limit_per]:
            print(f"  - {r['name']}")
            print(f"      oracle={r['oracle_tags']}  tags={r['have_tags']}")
            print(f"      {r['snippet'][:120]}")
        if len(rows) > limit_per:
            print(f"  … +{len(rows) - limit_per} more")

    print("\n=== Egregious false positives (tags yes, oracle no; strict cats) ===")
    for cat in sorted(_STRICT_FP_CATS):
        rows = result["false_positives"].get(cat) or []
        if not rows:
            continue
        label = CATEGORY_LABELS.get(cat, cat)
        print(f"\n## {label} ({cat}): {len(rows)}")
        for r in rows[:limit_per]:
            print(f"  - {r['name']}  tags={r['tags']}")
            print(f"      {r['snippet'][:120]}")
        if len(rows) > limit_per:
            print(f"  … +{len(rows) - limit_per} more")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--popular", type=int, default=0, help="Also audit N popular cards")
    ap.add_argument("--json-out", type=str, default="", help="Write raw JSON path")
    args = ap.parse_args()

    cards = _collect_sample_cards()
    print(f"Sample-deck unique cards: {len(cards)}")
    if args.popular:
        pop = _collect_popular(args.popular)
        before = len(cards)
        cards.update(pop)
        print(f"After popular merge: {len(cards)} (+{len(cards) - before})")

    result = audit(cards)
    _print_report(result)

    if args.json_out:
        import json

        Path(args.json_out).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"\nWrote {args.json_out}")


if __name__ == "__main__":
    main()
