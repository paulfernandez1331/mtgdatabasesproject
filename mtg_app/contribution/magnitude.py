"""Category-specific oracle-text / CMC magnitude heuristics (automatic only)."""

from __future__ import annotations

import re
from typing import Any

# --- Shared patterns ---
_RE_ANTHEM_PLUS2 = re.compile(
    r"creatures you control get \+[2-9]|\+X/\+X", re.I
)
_RE_ANTHEM_PLUS1 = re.compile(
    r"creatures you control get \+1/\+1|other creatures you control get \+1",
    re.I,
)
_RE_OVERRUN = re.compile(
    r"double (?:their |its )?power|trample and get \+|gain trample|"
    r"additional combat|overrun",
    re.I,
)
_RE_TOKEN = re.compile(r"create[s]? .*(?:creature )?token", re.I)
_RE_ADD_TWO = re.compile(
    r"add \{c\}\{c\}|add two mana|\{t\}: add \{c\}\{c\}|"
    r"add \{[wubrg]\}\{[wubrg]\}",
    re.I,
)
_RE_ADD_THREE = re.compile(
    r"add \{c\}\{c\}\{c\}|add three mana|add \{c\}\{c\}\{c\}\{c\}",
    re.I,
)
_RE_DRAW_ENGINE = re.compile(
    r"whenever (?:an? )?(?:opponent|you|a player|a permanent).*draw|"
    r"at the beginning of.*draw|draw a card whenever",
    re.I,
)
_RE_BURST_DRAW = re.compile(
    r"draw (?:three|four|five|x|two) cards", re.I
)
_RE_TUTOR_ANY = re.compile(
    r"search your library for a card(?! type)|search your library for a card,",
    re.I,
)
_RE_TUTOR_CREATURE = re.compile(
    r"search your library for a(?:n)? (?:creature|basic land|land) card",
    re.I,
)
_RE_TO_HAND = re.compile(
    r"put (?:that|it|them|those cards?) (?:card )?into your hand|into your hand",
    re.I,
)
_RE_TO_TOP = re.compile(r"on top of your library", re.I)
_RE_EXILE_TARGET = re.compile(r"exile target", re.I)
_RE_DESTROY_TARGET = re.compile(r"destroy target", re.I)
_RE_ANY_TARGET = re.compile(
    r"any target|target permanent|target nonland permanent", re.I
)
_RE_WIPE_ALL = re.compile(
    r"destroy all|exile all|return all|each creature|"
    r"all creatures",
    re.I,
)
_RE_ONE_SIDED = re.compile(
    r"each opponent|creatures your opponents control|overload|"
    r"you don't control",
    re.I,
)
_RE_COUNTER = re.compile(r"counter target (?:spell|ability)", re.I)
_RE_ALT_COST = re.compile(
    r"rather than pay (?:this|its) (?:spell'?s )?mana cost|"
    r"you may (?:pay|exile).*rather than pay|cast (?:this|it) without paying",
    re.I,
)
_RE_STAX_LOCK = re.compile(
    r"can'?t (?:cast|attack|block|activate|untap)|don'?t untap|"
    r"costs? \{.\} more|skip (?:their|your|the)|each spell costs",
    re.I,
)
_RE_SILENCE = re.compile(
    r"can'?t cast (?:spells|more than)|players can'?t|only one spell|"
    r"can'?t be cast",
    re.I,
)
_RE_PROTECT = re.compile(
    r"hexproof|indestructible|protection from|phasing|prevent all|"
    r"can'?t be the target",
    re.I,
)
_RE_REANIMATE = re.compile(
    r"return .* from (?:a |your )?graveyard|put .* from.*graveyard.*"
    r"(?:onto the battlefield|into your hand)",
    re.I,
)
_RE_DRAIN = re.compile(
    r"loses? \d+ life|each opponent loses|drain|deals? \d+ damage to "
    r"(?:each opponent|target player|each player)",
    re.I,
)


def _cmc(doc_cmc: Any) -> float:
    try:
        return float(doc_cmc)
    except (TypeError, ValueError):
        return 3.0


def magnitude_for_category(
    cat: str,
    *,
    oracle_text: str,
    cmc: Any,
    type_line: str = "",
) -> float:
    """Return a magnitude multiplier (≥0.5) from automatic heuristics."""
    text = oracle_text or ""
    tl = (type_line or "").lower()
    cmc_v = _cmc(cmc)
    m = 1.0

    if cat == "go_wide":
        if _RE_OVERRUN.search(text) or _RE_ANTHEM_PLUS2.search(text):
            m *= 2.15
        elif _RE_ANTHEM_PLUS1.search(text):
            m *= 1.3
        if _RE_TOKEN.search(text):
            m *= 1.12
        if cmc_v >= 7 and (_RE_OVERRUN.search(text) or _RE_ANTHEM_PLUS2.search(text)):
            m *= 1.2
        # Tiny one-shot anthems (e.g. Eagles of the North) stay modest.
        if (
            re.search(r"get \+1/\+0", text, re.I)
            and "until end of turn" in text.lower()
            and not _RE_OVERRUN.search(text)
        ):
            m *= 0.55

    elif cat == "ramp":
        if _RE_ADD_THREE.search(text):
            m *= 2.1
        elif _RE_ADD_TWO.search(text):
            m *= 1.75
        if cmc_v <= 1:
            m *= 1.55
        elif cmc_v <= 2:
            m *= 1.2
        elif cmc_v >= 4:
            m *= 0.85
        if "land" in tl and "search your library" in text.lower():
            m *= 1.15

    elif cat == "tutors":
        if _RE_TUTOR_ANY.search(text) and "creature card" not in text.lower():
            m *= 1.85
        elif _RE_TUTOR_CREATURE.search(text):
            m *= 1.15
        if _RE_TO_HAND.search(text):
            m *= 1.25
        if _RE_TO_TOP.search(text) and not _RE_TO_HAND.search(text):
            m *= 0.85
        if cmc_v <= 1:
            m *= 1.3
        elif cmc_v <= 2:
            m *= 1.12

    elif cat == "interaction":
        if _RE_COUNTER.search(text):
            m *= 1.4
        if _RE_ALT_COST.search(text):
            m *= 1.65
        if cmc_v <= 1:
            m *= 1.25
        if "change the target" in text.lower() or "choose new targets" in text.lower():
            m *= 1.35

    elif cat == "removal":
        if _RE_EXILE_TARGET.search(text):
            m *= 1.45
        elif _RE_DESTROY_TARGET.search(text):
            m *= 1.25
        if _RE_ANY_TARGET.search(text):
            m *= 1.15
        if "instant" in tl:
            m *= 1.15
        if cmc_v <= 1:
            m *= 1.25
        elif cmc_v <= 2:
            m *= 1.1
        # Soft removal that replaces with a body.
        if _RE_DESTROY_TARGET.search(text) and _RE_TOKEN.search(text):
            m *= 0.8

    elif cat == "board_wipes":
        if _RE_ONE_SIDED.search(text):
            m *= 1.75
        if _RE_WIPE_ALL.search(text):
            m *= 1.35
        if "overload" in text.lower():
            m *= 1.55
        if cmc_v <= 4:
            m *= 1.2
        elif cmc_v >= 7:
            m *= 0.9

    elif cat == "card_draw":
        if _RE_DRAW_ENGINE.search(text):
            m *= 1.65
        if _RE_BURST_DRAW.search(text):
            m *= 1.4
        if cmc_v <= 2 and _RE_DRAW_ENGINE.search(text):
            m *= 1.25
        if re.search(r"^draw a card\.?$", text.strip(), re.I | re.M):
            m *= 0.7

    elif cat == "stax":
        if _RE_STAX_LOCK.search(text):
            m *= 1.35
        if cmc_v <= 2:
            m *= 1.2
        elif cmc_v >= 5:
            m *= 0.9

    elif cat == "silence_flash":
        if _RE_SILENCE.search(text):
            m *= 1.55
        if "flash" in text.lower() and "hate" not in text.lower():
            # flash-hate cards often say opponents can't cast at instant speed
            if re.search(r"instant|flash", text, re.I):
                m *= 1.2

    elif cat == "protection":
        if _RE_PROTECT.search(text):
            m *= 1.35
        if "all creatures you control" in text.lower() or "permanents you control" in text.lower():
            m *= 1.25

    elif cat == "recursion":
        if _RE_REANIMATE.search(text):
            m *= 1.35
        if "whenever" in text.lower():
            m *= 1.25

    elif cat == "drain":
        if _RE_DRAIN.search(text):
            m *= 1.3
        if "whenever" in text.lower():
            m *= 1.25

    return float(max(0.5, m))
