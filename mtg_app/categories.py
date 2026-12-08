"""Map Scryfall Tagger slugs into Commander evaluation categories."""

from __future__ import annotations

# Each category lists tag_slug prefixes or exact slugs that contribute.
# Matching: exact match OR slug startswith any prefix ending with "-"/"" rules below.
CATEGORY_DEFS: dict[str, dict] = {
    "removal": {
        "label": "Removal",
        "weight": 1.1,
        "exact": {
            "spot-removal",
            "multi-removal",
            "repeatable-removal",
            "sweeper",
        },
        "prefixes": (
            "removal-",
            "burn-creature",
            "burn-any",
        ),
    },
    "board_wipes": {
        "label": "Board wipes",
        "weight": 1.0,
        "exact": {"sweeper", "multi-removal"},
        "prefixes": (),
    },
    "ramp": {
        "label": "Ramp",
        "weight": 1.15,
        "exact": {
            "ramp",
            "land-ramp",
            "multi-land-ramp",
            "mana-dork",
            "mana-rock",
            "utility-mana-rock",
            "adds-multiple-mana",
            "combat-ramp",
        },
        "prefixes": ("mana-dork-", "mana-rock-", "land-ramp"),
    },
    "card_draw": {
        "label": "Card draw",
        "weight": 1.15,
        "exact": {
            "draw-engine",
            "pure-draw",
            "burst-draw",
            "repeatable-pure-draw",
            "card-advantage",
            "repeatable-card-advantage",
            "cantrip",
            "impulsive-draw",
            "repeatable-impulsive-draw",
            "long-term-impulsive-draw",
            "force-draw",
        },
        "prefixes": (),
    },
    "tutors": {
        "label": "Tutors",
        "weight": 1.0,
        "exact": set(),
        "prefixes": ("tutor-",),
    },
    "interaction": {
        "label": "Interaction",
        "weight": 1.2,
        "exact": set(),
        "prefixes": ("counterspell", "hate-counterspell"),
    },
    "protection": {
        "label": "Protection",
        "weight": 0.85,
        "exact": {
            "protects-creature",
            "protects-self",
            "gives-protection",
            "gains-protection",
            "unique-protection",
        },
        "prefixes": ("protects-",),
    },
    "recursion": {
        "label": "Recursion",
        "weight": 0.9,
        "exact": set(),
        "prefixes": ("reanimate-",),
    },
    "combo": {
        "label": "Combo potential",
        "weight": 1.35,
        "exact": set(),
        "prefixes": (),
        "computed": True,  # filled from variants, not taggings
    },
}


def slug_categories(slug: str) -> list[str]:
    """Return category keys a tag_slug belongs to."""
    hits: list[str] = []
    for key, spec in CATEGORY_DEFS.items():
        if spec.get("computed"):
            continue
        exact = spec.get("exact") or set()
        prefixes = spec.get("prefixes") or ()
        if slug in exact:
            hits.append(key)
            continue
        if any(slug.startswith(p) for p in prefixes):
            hits.append(key)
    return hits


CATEGORY_LABELS = {
    k: v["label"] for k, v in CATEGORY_DEFS.items()
}

CATEGORY_WEIGHTS = {
    k: float(v["weight"]) for k, v in CATEGORY_DEFS.items()
}
