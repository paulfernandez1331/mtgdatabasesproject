"""Map Scryfall Tagger slugs into Commander evaluation categories."""

from __future__ import annotations

# Each category lists tag_slug prefixes or exact slugs that contribute.
# Matching: exact match OR slug startswith any listed prefix.
# Default weights are equal (1.0); the UI can override per run.
CATEGORY_DEFS: dict[str, dict] = {
    "removal": {
        "label": "Removal",
        "weight": 1.0,
        # doom-blade: classic "destroy target creature" (Heartless Act, etc.)
        # that Tagger often tags without also using spot-removal.
        "exact": {
            "spot-removal",
            "multi-removal",
            "repeatable-removal",
            "sweeper",
            "doom-blade",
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
            "cost-reducer",
        },
        "prefixes": ("mana-dork-", "mana-rock-", "land-ramp", "cost-reducer"),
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
            # Closest value category among the 13 for tempo (no dedicated slot).
            "extra-turn",
            # Loot/rummage engines often lack pure-draw / cantrip tags.
            "loot",
            "rummage",
            "repeatable-loot",
            "repeatable-rummage",
        },
        "prefixes": (),
    },
    "tutors": {
        "label": "Tutors",
        "weight": 1.0,
        # Explicit include only — no tutor-* prefix. Excludes land/ramp/fetch
        # tutors, destination-only tags (shared with land tutors), tutor-self,
        # partner/named-pair tutors (tutors-by-name), and tutored-by-name targets.
        "exact": {
            "tutor-artifact",
            "tutor-artifact-colored",
            "tutor-artifact-creature",
            "tutor-artifact-equipment",
            "tutor-artifact-food",
            "tutor-artifact-legendary",
            "tutor-artifact-noncreature",
            "tutor-artifact-spacecraft",
            "tutor-artifact-vehicle",
            "tutor-augment",
            "tutor-aura-creature",
            "tutor-aura-curse",
            "tutor-battle",
            "tutor-black",
            "tutor-blue",
            "tutor-card",
            "tutor-cast",
            "tutor-copy",
            "tutor-creature",
            "tutor-creature-ally",
            "tutor-creature-assembly-worker",
            "tutor-creature-aurochs",
            "tutor-creature-bird",
            "tutor-creature-colorless",
            "tutor-creature-construct",
            "tutor-creature-deathtouch",
            "tutor-creature-demigod",
            "tutor-creature-demon",
            "tutor-creature-dinosaur",
            "tutor-creature-doctor",
            "tutor-creature-dragon",
            "tutor-creature-dwarf",
            "tutor-creature-eldrazi",
            "tutor-creature-elemental",
            "tutor-creature-elf",
            "tutor-creature-embalm",
            "tutor-creature-eternalize",
            "tutor-creature-faerie",
            "tutor-creature-flying",
            "tutor-creature-giant",
            "tutor-creature-goblin",
            "tutor-creature-god",
            "tutor-creature-green",
            "tutor-creature-halfling",
            "tutor-creature-hexproof",
            "tutor-creature-kithkin",
            "tutor-creature-legendary",
            "tutor-creature-mercenary",
            "tutor-creature-merfolk",
            "tutor-creature-minotaur",
            "tutor-creature-mount",
            "tutor-creature-myr",
            "tutor-creature-nephilim",
            "tutor-creature-ninja",
            "tutor-creature-noble",
            "tutor-creature-phyrexian",
            "tutor-creature-pirate",
            "tutor-creature-power",
            "tutor-creature-praetor",
            "tutor-creature-rat",
            "tutor-creature-reach",
            "tutor-creature-rebel",
            "tutor-creature-sliver",
            "tutor-creature-specific",
            "tutor-creature-sphinx",
            "tutor-creature-spirit",
            "tutor-creature-squirrel",
            "tutor-creature-toughness",
            "tutor-creature-trample",
            "tutor-creature-treefolk",
            "tutor-creature-vampire",
            "tutor-creature-vanilla",
            "tutor-creature-whale",
            "tutor-creature-wizard",
            "tutor-creature-zombie",
            "tutor-enchantment",
            "tutor-enchantment-aura",
            "tutor-enchantment-plan",
            "tutor-enchantment-room",
            "tutor-enchantment-saga",
            "tutor-enchantment-shrine",
            "tutor-flash",
            "tutor-flashback",
            "tutor-from-opponent",
            "tutor-green",
            "tutor-host",
            "tutor-instant",
            "tutor-instant-sorcery-arcane",
            "tutor-instant-sorcery-lesson",
            "tutor-instant-sorcery-trap",
            "tutor-interaction",
            "tutor-legendary",
            "tutor-monocolored",
            "tutor-multicolored",
            "tutor-mv",
            "tutor-nonland",
            "tutor-permanent",
            "tutor-permanent-snow",
            "tutor-planeswalker",
            "tutor-red",
            "tutor-rune",
            "tutor-sorcery",
            "tutor-white",
        },
        "prefixes": (),
    },
    "interaction": {
        "label": "Interaction",
        "weight": 1.0,
        # Stack interaction: counters + redirect / change-target (e.g. Deflecting Swat).
        # Spot removal stays under removal; change-target is not removal.
        "exact": {
            "change-target",
        },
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
        # reanimate-* was the only prefix; Tagger also uses regrowth-* /
        # recursion-* and bare reanimate / mass-reanimation / mass-regrowth.
        "exact": {
            "reanimate",
            "regrowth",
            "mass-reanimation",
            "mass-regrowth",
            "temporary-reanimation",
            "impulsive-recursion",
            "recursion-from-exile",
        },
        "prefixes": ("reanimate-", "regrowth-", "recursion-"),
    },
    "stax": {
        "label": "Stax",
        "weight": 1.0,
        # Core taxes / locks / hatebears, plus Tagger slugs used by classic
        # spheres & engines that were missing from the first pass:
        # cost-increaser (Trinisphere, God-Pharaoh's Statue, Defense Grid),
        # hate-noncreature (Thorn of Amethyst, Ruric Thar), draw-hate (Narset,
        # Omen Machine), etc. Deliberately NOT matching bare ``symmetrical``.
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
            "cost-increaser",
            "hate-noncreature",
            "hate-storm",
            "draw-hate",
            "abyss",
            "graveyard-seal",
            "hate-tutor",
            "blood-moon-effect",
            "null-rod",
        },
        "prefixes": ("lockdown-",),
    },
    "drain": {
        "label": "Non-combat damage",
        "weight": 1.0,
        # burn-any / impact-effect: ETB / trigger burn to any target (Terror,
        # Drakuseth, Omnath, Sarkhan's Unsealing) — Tagger often omits burn-player.
        # damage-increaser: Torbran-style opponent damage amplifiers.
        "exact": {
            "opponent-loses-life",
            "burn-player",
            "burn-player-each",
            "burn-any",
            "drain-life",
            "pinger",
            "blood-artist-ability",
            "impact-effect",
            "damage-increaser",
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
            "creates-creature-tokens",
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
