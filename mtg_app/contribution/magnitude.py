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
    r"loses? \d+ life|each opponent loses|drain|"
    r"deals? \d+ damage to (?:each opponent|target player|each player|any target|"
    r"target opponent|each creature and each (?:opponent|player)|"
    r"target creature or player)|"
    r"deals? damage equal to .{0,40}? to (?:any target|each opponent|target player)|"
    r"deals? that much damage (?:plus \d+ )?to (?:each opponent|any target|target player)|"
    r"additional \d+ damage",
    re.I | re.DOTALL,
)


def _cmc(doc_cmc: Any) -> float:
    try:
        return float(doc_cmc)
    except (TypeError, ValueError):
        return 3.0


def _ramp_adds_multi(text: str) -> tuple[bool, bool]:
    """Return (adds_three_or_more, adds_two)."""
    if _RE_ADD_THREE.search(text):
        return True, False
    if _RE_ADD_TWO.search(text):
        return False, True
    return False, False


def _ramp_zero_cost_eligible(
    *, is_land: bool, adds_multi: bool
) -> bool:
    """CMC-0 premium: net-positive (adds >1 mana) or nonland 0-cost source.

    Lands that merely tap for one mana must not get a CMC-0 inflation.
    """
    if adds_multi:
        return True
    return not is_land


def magnitude_detail_for_category(
    cat: str,
    *,
    oracle_text: str,
    cmc: Any,
    type_line: str = "",
) -> dict[str, Any]:
    """Return magnitude plus human-readable reasons for tooltips."""
    text = oracle_text or ""
    tl = (type_line or "").lower()
    cmc_v = _cmc(cmc)
    m = 1.0
    reasons: list[str] = []

    if cat == "go_wide":
        if _RE_OVERRUN.search(text) or _RE_ANTHEM_PLUS2.search(text):
            m *= 2.15
            reasons.append("overrun / +2 anthem")
        elif _RE_ANTHEM_PLUS1.search(text):
            m *= 1.3
            reasons.append("+1 anthem")
        if _RE_TOKEN.search(text):
            m *= 1.12
            reasons.append("makes tokens")
        if cmc_v >= 7 and (_RE_OVERRUN.search(text) or _RE_ANTHEM_PLUS2.search(text)):
            m *= 1.2
            reasons.append("high-CMC finisher")
        # Tiny one-shot anthems (e.g. Eagles of the North) stay modest.
        if (
            re.search(r"get \+1/\+0", text, re.I)
            and "until end of turn" in text.lower()
            and not _RE_OVERRUN.search(text)
        ):
            m *= 0.55
            reasons.append("tiny one-shot anthem")

    elif cat == "ramp":
        is_land = "land" in tl
        adds_three, adds_two = _ramp_adds_multi(text)
        adds_multi = adds_three or adds_two
        if adds_three:
            m *= 2.1
            reasons.append("adds 3+ mana")
        elif adds_two:
            m *= 1.75
            reasons.append("adds 2 mana")

        # Split CMC bands: 0 > 1 > 2 > expensive.
        # Lands only get a cost band when they are net-positive ramp (adds >1).
        # Nonland 0-cost rocks/petals always qualify for the CMC-0 premium.
        # Lands that merely tap for 1 mana: skip all CMC cost bands.
        apply_cost_band = (not is_land) or adds_multi
        if cmc_v < 0.5 and is_land and not adds_multi:
            reasons.append("land tap-for-1: no CMC-0 boost")
        elif apply_cost_band:
            if cmc_v < 0.5 and _ramp_zero_cost_eligible(
                is_land=is_land, adds_multi=adds_multi
            ):
                m *= 2.2
                reasons.append("CMC 0 premium")
            elif cmc_v <= 1:
                m *= 1.55
                reasons.append("CMC 1")
            elif cmc_v <= 2:
                m *= 1.2
                reasons.append("CMC 2")
            elif cmc_v >= 4:
                m *= 0.85
                reasons.append("CMC 4+")
        if is_land and "search your library" in text.lower():
            m *= 1.15
            reasons.append("land-search ramp")

    elif cat == "tutors":
        if _RE_TUTOR_ANY.search(text) and "creature card" not in text.lower():
            m *= 1.85
            reasons.append("unrestricted tutor")
        elif _RE_TUTOR_CREATURE.search(text):
            m *= 1.15
            reasons.append("narrow tutor")
        if _RE_TO_HAND.search(text):
            m *= 1.25
            reasons.append("to hand")
        if _RE_TO_TOP.search(text) and not _RE_TO_HAND.search(text):
            m *= 0.85
            reasons.append("to top")
        if cmc_v <= 1:
            m *= 1.3
            reasons.append("CMC ≤1")
        elif cmc_v <= 2:
            m *= 1.12
            reasons.append("CMC ≤2")

    elif cat == "interaction":
        if _RE_COUNTER.search(text):
            m *= 1.4
            reasons.append("counterspell")
        if _RE_ALT_COST.search(text):
            m *= 1.65
            reasons.append("alt / free cost")
        if cmc_v <= 1:
            m *= 1.25
            reasons.append("CMC ≤1")
        if "change the target" in text.lower() or "choose new targets" in text.lower():
            m *= 1.35
            reasons.append("change target")

    elif cat == "removal":
        if _RE_EXILE_TARGET.search(text):
            m *= 1.45
            reasons.append("exile")
        elif _RE_DESTROY_TARGET.search(text):
            m *= 1.25
            reasons.append("destroy")
        if _RE_ANY_TARGET.search(text):
            m *= 1.15
            reasons.append("flexible target")
        if "instant" in tl:
            m *= 1.15
            reasons.append("instant speed")
        if cmc_v <= 1:
            m *= 1.25
            reasons.append("CMC ≤1")
        elif cmc_v <= 2:
            m *= 1.1
            reasons.append("CMC ≤2")
        if _RE_DESTROY_TARGET.search(text) and _RE_TOKEN.search(text):
            m *= 0.8
            reasons.append("soft removal")

    elif cat == "board_wipes":
        if _RE_ONE_SIDED.search(text):
            m *= 1.75
            reasons.append("one-sided")
        if _RE_WIPE_ALL.search(text):
            m *= 1.35
            reasons.append("sweeps board")
        if "overload" in text.lower():
            m *= 1.55
            reasons.append("overload")
        if cmc_v <= 4:
            m *= 1.2
            reasons.append("CMC ≤4")
        elif cmc_v >= 7:
            m *= 0.9
            reasons.append("CMC 7+")

    elif cat == "card_draw":
        if _RE_DRAW_ENGINE.search(text):
            m *= 1.65
            reasons.append("draw engine")
        if _RE_BURST_DRAW.search(text):
            m *= 1.4
            reasons.append("burst draw")
        if cmc_v <= 2 and _RE_DRAW_ENGINE.search(text):
            m *= 1.25
            reasons.append("cheap engine")
        if re.search(r"^draw a card\.?$", text.strip(), re.I | re.M):
            m *= 0.7
            reasons.append("cantrip-scale")

    elif cat == "stax":
        if _RE_STAX_LOCK.search(text):
            m *= 1.35
            reasons.append("lock / tax text")
        if cmc_v <= 2:
            m *= 1.2
            reasons.append("CMC ≤2")
        elif cmc_v >= 5:
            m *= 0.9
            reasons.append("CMC 5+")

    elif cat == "silence_flash":
        if _RE_SILENCE.search(text):
            m *= 1.55
            reasons.append("silence / can't cast")
        if "flash" in text.lower() and "hate" not in text.lower():
            if re.search(r"instant|flash", text, re.I):
                m *= 1.2
                reasons.append("flash timing hate")

    elif cat == "protection":
        if _RE_PROTECT.search(text):
            m *= 1.35
            reasons.append("protection keywords")
        if "all creatures you control" in text.lower() or "permanents you control" in text.lower():
            m *= 1.25
            reasons.append("blanket protect")

    elif cat == "recursion":
        if _RE_REANIMATE.search(text):
            m *= 1.35
            reasons.append("graveyard return")
        if "whenever" in text.lower():
            m *= 1.25
            reasons.append("repeatable")

    elif cat == "drain":
        if _RE_DRAIN.search(text):
            m *= 1.3
            reasons.append("drain / burn players")
        if "whenever" in text.lower():
            m *= 1.25
            reasons.append("repeatable")

    mag = float(max(0.5, m))
    return {
        "magnitude": mag,
        "reasons": reasons,
    }


def magnitude_for_category(
    cat: str,
    *,
    oracle_text: str,
    cmc: Any,
    type_line: str = "",
) -> float:
    """Return a magnitude multiplier (≥0.5) from automatic heuristics."""
    return float(
        magnitude_detail_for_category(
            cat, oracle_text=oracle_text, cmc=cmc, type_line=type_line
        )["magnitude"]
    )
