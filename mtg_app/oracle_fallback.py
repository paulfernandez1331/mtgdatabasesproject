"""Oracle-text category heuristics (read-only; fills tagger gaps).

Used when a card is missing from a category via Scryfall Tagger membership.
Synthetic tag slugs are prefixed with ``oracle:`` so UI/tooltips can show
the source. Magnitudes still come from ``contribution.magnitude``.

Heuristics stay conservative — prefer missing a fringe case over flooding
categories with self-life-loss, fetch lands, or spell-copy "new targets".
"""

from __future__ import annotations

import re
from typing import Any

# --- Drain / non-combat damage (opponent-facing only) ---
_RE_DRAIN = re.compile(
    r"(?:"
    r"deals?\s+\d+\s+damage\s+to\s+(?:each\s+opponent|target\s+player|any\s+target|each\s+player|"
    r"target\s+opponent|each\s+creature\s+and\s+each\s+(?:opponent|player)|"
    r"target\s+creature\s+or\s+player|any\s+number\s+of\s+targets)"
    r"|deals?\s+damage\s+equal\s+to\s+.{0,40}?\s+to\s+(?:any\s+target|each\s+opponent|target\s+player|"
    r"each\s+(?:other\s+)?creature\s+and\s+each\s+(?:opponent|player))"
    r"|deals?\s+damage\s+to\s+each\s+player\b"
    r"|(?:each\s+opponent|target\s+(?:player|opponent))\s+loses?\s+\d+\s+life"
    r"|deals?\s+that\s+much\s+damage\s+(?:plus\s+\d+\s+)?to\s+(?:each\s+opponent|any\s+target|target\s+player)"
    r"|whenever\s+.{0,50}deals?\s+damage\s+to\s+(?:a\s+)?(?:player|opponent|any\s+target)"
    r")",
    re.I | re.DOTALL,
)
_RE_DAMAGE_INC = re.compile(
    r"deal(?:s|t)?\s+that\s+much\s+damage\s+plus\s+\d+"
    r"|additional\s+\d+\s+damage"
    r"|damage\s+(?:to\s+(?:an?\s+)?opponent|from\s+sources?\s+you\s+control).{0,40}plus",
    re.I | re.DOTALL,
)
_RE_COMBAT_ONLY = re.compile(
    r"deals?\s+combat\s+damage|combat\s+damage\s+to\s+(?:a\s+)?player",
    re.I,
)
# --- Removal / wipes ---
_RE_WIPE = re.compile(
    r"(?:destroy|exile)\s+all\s+(?:creatures|permanents|artifacts|enchantments|nonland)"
    r"|each\s+creature\s+gets\s+-\d+/-\d+"
    r"|destroy\s+all\s+other\s+creatures"
    r"|deals?\s+\d+\s+damage\s+to\s+each\s+creature",
    re.I,
)
_RE_SPOT_KILL = re.compile(
    r"(?:destroy|exile)\s+target\s+(?:creature|permanent|artifact|enchantment|planeswalker|"
    r"nonland\s+permanent)"
    r"|deals?\s+\d+\s+damage\s+to\s+target\s+creature",
    re.I,
)
_RE_NOT_SPOT = re.compile(
    r"exile\s+target\s+(?:creature\s+card|permanent\s+you\s+control|card\s+from)"
    r"|destroy\s+target\s+land"
    r"|from\s+(?:a\s+|your\s+|an?\s+opponent'?s\s+)?graveyard",
    re.I,
)

# --- Ramp ---
_RE_COST_REDUCE = re.compile(
    r"(?:spells?|permanents?|creatures?|artifacts?|enchantments?|instants?\s+and\s+sorceries?|"
    r"instant\s+and\s+sorcery\s+spells?)"
    r".{0,40}cost\s+(?:\{[^}]+\}|\d+)\s+less"
    r"|cost\s+\{[^}]+\}\s+less",
    re.I | re.DOTALL,
)
# Non-land ramp spells that put lands onto the battlefield (Cultivate-style).
# Excludes fetch lands / landcycling (type_line Land or landcycling keyword).
_RE_LAND_RAMP_SPELL = re.compile(
    r"search\s+your\s+library\s+for\s+(?:a\s+|up\s+to\s+\w+\s+)?(?:basic\s+)?"
    r"(?:land|forest|plains|island|swamp|mountain).{0,80}onto\s+the\s+battlefield",
    re.I | re.DOTALL,
)

# --- Card draw ---
_RE_DRAW = re.compile(
    r"draw\s+(?:a\s+card|two\s+cards|three\s+cards|\d+\s+cards)",
    re.I,
)
_RE_EXTRA_TURN = re.compile(
    r"take\s+an\s+extra\s+turn|extra\s+turn\s+after\s+this\s+one",
    re.I,
)

# --- Tutors (non-land) ---
_RE_TUTOR = re.compile(
    r"search\s+your\s+library\s+for\s+(?:a|an|up\s+to\s+\w+)\s+"
    r"(?!basic\s)(?!land\b)(?!plains\b)(?!island\b)(?!swamp\b)(?!mountain\b)(?!forest\b)"
    r"(?!gate\b)(?!wastes\b)"
    r".{0,50}?\bcard",
    re.I,
)
_RE_LANDISH_SEARCH = re.compile(
    r"\b(?:basic\s+)?(?:land|plains|island|swamp|mountain|forest|gate|wastes)\b",
    re.I,
)

# --- Interaction ---
_RE_COUNTER = re.compile(
    r"counter\s+target\s+(?:spell|activated|triggered)",
    re.I,
)
# Redirects only — not "choose new targets for the copy".
_RE_CHANGE_TARGET = re.compile(
    r"change\s+(?:a|the)\s+target\s+of\s+target\s+(?:spell|ability)"
    r"|change\s+the\s+target(?:s)?\s+of\s+target"
    r"|choose\s+new\s+targets?\s+for\s+target\s+(?:spell|ability)",
    re.I,
)

# --- Protection ---
_RE_BOARD_PROTECT = re.compile(
    r"(?:creatures|permanents)\s+you\s+control\s+(?:gain|have|get)\s+"
    r"(?:hexproof|indestructible|protection|shroud)"
    r"|prevent\s+all\s+(?:combat\s+)?damage\s+that\s+would\s+be\s+dealt\s+to\s+"
    r"(?:(?:creature|permanent)s?\s+you\s+control|you)",
    re.I,
)

# --- Recursion ---
_RE_REANIMATE = re.compile(
    r"return\s+.{0,80}from\s+(?:a\s+|your\s+|an\s+opponent'?s\s+)?graveyard"
    r".{0,50}(?:onto\s+the\s+battlefield|into\s+your\s+hand|to\s+the\s+battlefield|"
    r"to\s+your\s+hand)",
    re.I | re.DOTALL,
)

# --- Stax ---
_RE_STAX = re.compile(
    r"cost\s+\{[^}]+\}\s+more|spells\s+cost\s+more|"
    r"can'?t\s+cast\s+more\s+than\s+one|players\s+can'?t\s+cast|"
    r"don'?t\s+untap|skip\s+(?:their|your)\s+untap|"
    r"can'?t\s+search\s+libraries|can'?t\s+draw\s+more\s+than",
    re.I,
)

# --- Go-wide ---
_RE_ANTHEM = re.compile(
    r"creatures\s+you\s+control\s+get\s+\+\d+/\+\d+"
    r"|other\s+creatures\s+you\s+control\s+get\s+\+\d+/\+\d+",
    re.I,
)
_RE_CREATURE_TOKEN = re.compile(
    r"create\s+(?:a|an|\d+|x)\s+.{0,40}creature\s+token",
    re.I,
)
_RE_OVERRUN = re.compile(
    r"creatures\s+you\s+control\s+gain\s+trample"
    r"|get\s+\+\d+/\+\d+\s+until\s+end\s+of\s+turn.{0,40}trample"
    r"|trample\s+and\s+get\s+\+",
    re.I | re.DOTALL,
)

# --- Silence / flash hate ---
_RE_SILENCE = re.compile(
    r"can'?t\s+cast\s+(?:instant|sorcery|noncreature)\s+spells|"
    r"can'?t\s+be\s+cast\s+at\s+instant\s+speed|"
    r"players\s+can'?t\s+cast\s+spells|"
    r"cast\s+spells\s+only\s+during|"
    r"can\s+cast\s+spells\s+only\s+any\s+time\s+they\s+could\s+cast\s+a\s+sorcery|"
    r"can'?t\s+cast\s+more\s+than\s+one\s+spell",
    re.I,
)


def _text(doc: dict[str, Any]) -> str:
    return str(doc.get("oracle_text") or "")


def oracle_matches_drain(text: str) -> bool:
    """Opponent-facing burn / life loss / damage amplifiers only."""
    t = text or ""
    if not t.strip():
        return False
    if _RE_DAMAGE_INC.search(t):
        return True
    if not _RE_DRAIN.search(t):
        return False
    # Pure combat-damage triggers without any-target / opponent burn stay out.
    if _RE_COMBAT_ONLY.search(t) and not re.search(
        r"deals?\s+\d+\s+damage|each\s+opponent\s+loses?|any\s+target|damage\s+equal\s+to",
        t,
        re.I,
    ):
        return False
    return True


def oracle_categories_for_card(doc: dict[str, Any]) -> dict[str, list[str]]:
    """Return category -> synthetic ``oracle:…`` tags for text matches.

    Does not consult Tagger; callers decide whether to merge with tag hits.
    """
    text = _text(doc)
    tl = str(doc.get("type_line") or "")
    out: dict[str, list[str]] = {}

    def add(cat: str, tag: str) -> None:
        out.setdefault(cat, [])
        if tag not in out[cat]:
            out[cat].append(tag)

    if oracle_matches_drain(text):
        add("drain", "oracle:drain-damage")

    if _RE_WIPE.search(text):
        add("board_wipes", "oracle:board-wipe")
    if _RE_SPOT_KILL.search(text) and not _RE_NOT_SPOT.search(text):
        if "destroy all" not in text.lower() and "exile all" not in text.lower():
            add("removal", "oracle:spot-removal")

    if _RE_COST_REDUCE.search(text):
        add("ramp", "oracle:cost-reducer")
    is_land = bool(re.search(r"\bLand\b", tl))
    if (
        not is_land
        and "landcycling" not in text.lower()
        and _RE_LAND_RAMP_SPELL.search(text)
    ):
        add("ramp", "oracle:land-ramp")

    if _RE_DRAW.search(text):
        add("card_draw", "oracle:draw")
    if _RE_EXTRA_TURN.search(text):
        add("card_draw", "oracle:extra-turn")

    if _RE_TUTOR.search(text):
        # Extra guard: reject land-fetch tutors that slipped the lookahead.
        m = _RE_TUTOR.search(text)
        window = text[m.start() : m.start() + 120] if m else ""
        if not _RE_LANDISH_SEARCH.search(window):
            add("tutors", "oracle:tutor")

    if _RE_COUNTER.search(text) or _RE_CHANGE_TARGET.search(text):
        add("interaction", "oracle:stack-interaction")

    if _RE_BOARD_PROTECT.search(text):
        add("protection", "oracle:protection")

    if _RE_REANIMATE.search(text):
        add("recursion", "oracle:reanimate")

    if _RE_STAX.search(text):
        add("stax", "oracle:stax")

    if _RE_ANTHEM.search(text) or _RE_OVERRUN.search(text):
        add("go_wide", "oracle:anthem-overrun")
    if _RE_CREATURE_TOKEN.search(text):
        add("go_wide", "oracle:tokens")

    if _RE_SILENCE.search(text):
        add("silence_flash", "oracle:silence")

    return out
