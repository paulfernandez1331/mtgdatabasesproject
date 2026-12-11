"""Before/after pod rankings for category-oracle reform.

Simulates the prior tag map (no burn-any→drain, no oracle fallback, etc.)
vs current scoring. Read-only.

  PYTHONPATH=. python scripts/compare_category_rankings.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mtg_app.categories as cats
import mtg_app.scoring as scoring
from mtg_app.deck_parse import parse_decklist
from mtg_app.samples import sample_text
from mtg_app.scoring import analyze_deck, relative_pod_scores

DEFAULT_POD = [
    "Veloci-Ramp-Tor",
    "Eldrazi Unbound",
    "Food and Fellowship",
    "Quick Draw",
]
SAMPLE_POD = [
    "Unshackled by Compassion",
    "Seven Drop Tribal",
    "The Menagerie",
    "Stackwarts School of Magecraft and Wizardry",
]

# Tags / mappings introduced in the category-oracle pass.
_NEW_DRAIN = {"burn-any", "impact-effect", "damage-increaser"}
_NEW_RAMP = {"cost-reducer"}
_NEW_DRAW = {"extra-turn", "loot", "rummage", "repeatable-loot", "repeatable-rummage"}
_NEW_REMOVAL = {"doom-blade"}
_NEW_GO_WIDE = {"creates-creature-tokens"}
_NEW_RECURSION_EXACT = {
    "reanimate",
    "regrowth",
    "mass-reanimation",
    "mass-regrowth",
    "temporary-reanimation",
    "impulsive-recursion",
    "recursion-from-exile",
}


def _patch_legacy_slug_categories():
    """Temporarily strip new mappings and disable oracle fallback."""
    orig_slug = cats.slug_categories
    orig_oracle = scoring.oracle_categories_for_card

    def legacy_slug(slug: str) -> list[str]:
        hits = orig_slug(slug)
        out: list[str] = []
        for cat in hits:
            if cat == "drain" and slug in _NEW_DRAIN:
                continue
            if cat == "ramp" and (
                slug in _NEW_RAMP or slug.startswith("cost-reducer")
            ):
                continue
            if cat == "card_draw" and slug in _NEW_DRAW:
                continue
            if cat == "removal" and slug in _NEW_REMOVAL:
                continue
            if cat == "go_wide" and slug in _NEW_GO_WIDE:
                continue
            if cat == "recursion" and (
                slug in _NEW_RECURSION_EXACT
                or slug.startswith("regrowth-")
                or slug.startswith("recursion-")
            ):
                continue
            out.append(cat)
        return out

    def no_oracle(_doc):
        return {}

    cats.slug_categories = legacy_slug
    scoring.slug_categories = legacy_slug
    scoring.oracle_categories_for_card = no_oracle
    return orig_slug, orig_oracle


def _restore(orig_slug, orig_oracle):
    cats.slug_categories = orig_slug
    scoring.slug_categories = orig_slug
    scoring.oracle_categories_for_card = orig_oracle


def _rank(names: list[str]) -> list[tuple[str, float]]:
    analyses = [
        analyze_deck(parse_decklist(sample_text(n), deck_name=n)) for n in names
    ]
    results = relative_pod_scores(analyses)
    return [(str(r["name"]), float(r["overall"])) for r in results]


def _print_pod(label: str, before: list[tuple[str, float]], after: list[tuple[str, float]]):
    print(f"\n=== {label} ===")
    print(f"{'rank':<4} {'before':<42} {'after'}")
    for i, ((bn, bs), (an, a_s)) in enumerate(zip(before, after), 1):
        mark = " *" if bn != an else ""
        print(f"{i:<4} {bs:6.2f} {bn:<34} {a_s:6.2f} {an}{mark}")


def main() -> None:
    orig = _patch_legacy_slug_categories()
    try:
        before_default = _rank(DEFAULT_POD)
        before_sample = _rank(SAMPLE_POD)
    finally:
        _restore(*orig)

    after_default = _rank(DEFAULT_POD)
    after_sample = _rank(SAMPLE_POD)

    _print_pod("Default precon pod", before_default, after_default)
    _print_pod("Archidekt sample pod", before_sample, after_sample)

    # Seven Drop drain detail
    a = analyze_deck(
        parse_decklist(sample_text("Seven Drop Tribal"), deck_name="Seven Drop Tribal")
    )
    drain = sorted(a.category_cards.get("drain") or [])
    print("\nSeven Drop Non-combat damage after:", drain)
    print("raw drain:", round(float(a.raw_scores.get("drain") or 0), 3))


if __name__ == "__main__":
    main()
