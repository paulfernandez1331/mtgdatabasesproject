"""Map Scryfall Tagger slugs into Commander evaluation categories."""

from __future__ import annotations

# Each category lists tag_slug prefixes or exact slugs that contribute.
# Matching: exact match OR slug startswith any listed prefix.
# Default weights are equal (1.0); the UI can override per run.
CATEGORY_DEFS: dict[str, dict] = {
    "removal": {
        "label": "Removal",
        "weight": 1.0,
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
        "exact": {"sweeper", "multi-removal", "sweeper-one-sided"},
        "prefixes": (),
    },
    "ramp": {
        "label": "Ramp",
        "weight": 1.0,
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
        "weight": 1.0,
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
        "weight": 1.0,
        "exact": set(),
        "prefixes": ("counterspell", "hate-counterspell"),
    },
    "protection": {
        "label": "Protection",
        "weight": 1.0,
        # protects-self is keyword protection on the card itself (e.g. hexproof
        # on Stonecoil Serpent), not protecting your board — excluded below.
        "exact": {
            "protects-creature",
            "gives-protection",
            "gains-protection",
            "unique-protection",
        },
        "prefixes": ("protects-",),
        "exclude": {"protects-self"},
    },
    "recursion": {
        "label": "Recursion",
        "weight": 1.0,
        "exact": set(),
        "prefixes": ("reanimate-",),
    },
    "stax": {
        "label": "Stax",
        "weight": 1.0,
        "exact": {
            "pillowfort",
            "rule-of-law",
            "stasis",
            "hatebear",
            "tax-attack",
            "cast-tax",
            "tax",
            "tax-block",
            "exile-with-tax",
            "mass-land-denial",
            "hate-nonbasic-land",
            "hate-activation",
            "hate-wide",
            "hate-token",
            "hate-etb",
            "hate-artifact",
            "hate-graveyard",
            "hate-instant",
            "hate-sorcery",
        },
        "prefixes": ("lockdown-",),
    },
    "drain": {
        "label": "Non-combat damage",
        "weight": 1.0,
        "exact": {
            "opponent-loses-life",
            "burn-player",
            "burn-player-each",
            "drain-life",
            "pinger",
            "blood-artist-ability",
        },
        "prefixes": ("drain-",),
    },
    "go_wide": {
        "label": "Go-wide / overrun",
        "weight": 1.0,
        "exact": {
            "anthem",
            "keyword-anthem",
            "power-boost-to-all",
            "toughness-boost-to-all",
            "overrun",
            "repeatable-creature-tokens",
            "repeatable-token-generator",
            "token-doubler",
            "token-increaser",
        },
        "prefixes": (),
    },
    "silence_flash": {
        "label": "Silence / flash hate",
        "weight": 1.0,
        # Silence / can't-cast / flash hate only — not cards that grant or
        # gain flash, and not flash-synergy tutoring.
        "exact": {
            "silence",
            "rule-of-law",
            "hate-flash",
            "prevent-cast",
        },
        "prefixes": (),
    },
    "combo": {
        "label": "Combo potential",
        "weight": 1.0,
        "exact": set(),
        "prefixes": (),
        "computed": True,
    },
}


def slug_categories(slug: str) -> list[str]:
    """Return category keys a tag_slug belongs to."""
    hits: list[str] = []
    for key, spec in CATEGORY_DEFS.items():
        if spec.get("computed"):
            continue
        exclude = spec.get("exclude") or set()
        if slug in exclude:
            continue
        exact = spec.get("exact") or set()
        prefixes = spec.get("prefixes") or ()
        if slug in exact:
            hits.append(key)
            continue
        if any(slug.startswith(p) for p in prefixes):
            hits.append(key)
    return hits


CATEGORY_LABELS = {k: v["label"] for k, v in CATEGORY_DEFS.items()}

CATEGORY_WEIGHTS = {k: float(v["weight"]) for k, v in CATEGORY_DEFS.items()}

CATEGORY_ORDER = list(CATEGORY_DEFS.keys())
