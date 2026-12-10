"""Parse plain-text Commander decklists."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


# Supports: "1 Sol Ring", "8 Forest", "8x Forest", "8 x Forest".
# Important: the "x" multiplier form requires whitespace after x so
# "1 Xenagos..." is NOT parsed as qty=1 + name="enagos...".
LINE_RE = re.compile(
    r"^\s*(?:"
    r"(?P<qty>\d+)\s*[xX]\s+(?P<name>.+?)"
    r"|(?P<qty2>\d+)\s+(?P<name2>.+?)"
    r"|(?P<name3>.+?)"
    r")\s*$"
)
SECTION_RE = re.compile(
    r"^(commander|commanders|background|deck|mainboard|mainboard:|sideboard|"
    r"maybeboard|companion|considering|tokens?)\s*:?\s*$",
    re.I,
)
SKIP_RE = re.compile(r"^\s*(#|//)")


@dataclass
class ParsedDeck:
    name: str
    commanders: list[str] = field(default_factory=list)
    cards: dict[str, int] = field(default_factory=dict)  # name -> qty
    raw_lines: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def all_names(self) -> list[str]:
        names = list(self.commanders)
        for n in self.cards:
            if n not in names:
                names.append(n)
        return names

    @property
    def total_main_cards(self) -> int:
        return sum(self.cards.values())


def _clean_name(name: str) -> str:
    name = name.strip()
    # Strip set codes / collector numbers: "Sol Ring (C21) 263" or "[C21]".
    # Do NOT strip a bare trailing integer — card names like "Deep Space 9",
    # "Spider-Man 2099", and "Pip-Boy 3000" end in digits.
    name = re.sub(r"\s*\[[^\]]+\]\s*$", "", name)
    name = re.sub(r"\s*\([^)]*\)\s*\d*\s*$", "", name)
    # Moxfield-ish tags
    name = re.sub(r"\s*#.*$", "", name)
    return name.strip()


def parse_decklist(text: str, *, deck_name: str = "Deck") -> ParsedDeck:
    """Parse a plain-text decklist.

    Supports:
    - `1 Sol Ring`
    - `Sol Ring`
    - section headers: Commander / Deck
    - first legendary-looking line as commander if no Commander section
    """
    deck = ParsedDeck(name=deck_name or "Deck")
    section = "main"
    pending_commander_fallback: list[str] = []

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or SKIP_RE.match(line):
            continue
        deck.raw_lines += 1
        if SECTION_RE.match(line):
            key = re.sub(r":\s*$", "", line.lower()).strip()
            if key.startswith("commander") or key == "background":
                # Background = second command-zone card (choose a background)
                section = "commander"
            elif (
                key.startswith("side")
                or key.startswith("maybe")
                or key.startswith("token")
                or key.startswith("consider")
            ):
                section = "ignore"
            else:
                section = "main"
            continue

        m = LINE_RE.match(line)
        if not m:
            continue
        qty = int(m.group("qty") or m.group("qty2") or 1)
        name = _clean_name(m.group("name") or m.group("name2") or m.group("name3") or "")
        if not name or name.lower() in {"deck", "sideboard"}:
            continue
        # Drop foil / etched markers
        name = re.sub(r"\s*\*F\*\s*$", "", name, flags=re.I).strip()

        if section == "ignore":
            continue
        if section == "commander":
            if name not in deck.commanders:
                deck.commanders.append(name)
            continue

        deck.cards[name] = deck.cards.get(name, 0) + qty
        pending_commander_fallback.append(name)

    if not deck.commanders and pending_commander_fallback:
        # Heuristic: first card listed is often the commander in pasted lists.
        deck.commanders = [pending_commander_fallback[0]]
        deck.notes.append(
            "No Commander section found; treated the first card as commander. "
            "If that is wrong, add a 'Commander:' section (and 'Background:' if needed)."
        )

    if not deck.commanders:
        deck.notes.append(
            "Could not determine a commander from the pasted list. "
            "Banner art and commander text may be missing."
        )

    return deck
