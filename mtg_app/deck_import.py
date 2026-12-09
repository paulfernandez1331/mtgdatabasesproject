"""Import decklists from popular deckbuilders (public endpoints)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import requests

from .commander_detect import (
    is_commander_category,
    is_excluded_board_category,
    looks_like_commander,
)
from .deck_parse import ParsedDeck, parse_decklist

TIMEOUT = 20
HEADERS = {
    "User-Agent": "MTGDatabasesProject-CommanderRater/0.1 (student project; read-only)",
    "Accept": "application/json,text/plain,*/*",
}


class ImportError_(RuntimeError):
    """Raised when a deck URL cannot be imported."""


def detect_source(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    if "moxfield.com" in host:
        return "moxfield"
    if "archidekt.com" in host:
        return "archidekt"
    return None


def _moxfield_id(url: str) -> str:
    # https://www.moxfield.com/decks/<id>
    m = re.search(r"/decks/([A-Za-z0-9_-]+)", url)
    if not m:
        raise ImportError_("Could not parse Moxfield deck id from URL.")
    return m.group(1)


def _archidekt_id(url: str) -> str:
    m = re.search(r"/decks/(\d+)", url)
    if not m:
        raise ImportError_("Could not parse Archidekt deck id from URL.")
    return m.group(1)


def _apply_commander_fallback(
    deck: ParsedDeck,
    *,
    candidates: list[tuple[str, dict[str, Any] | None]] | None = None,
    source_label: str = "import",
) -> None:
    """If no commanders flagged, infer from legal-commander heuristics."""
    if deck.commanders:
        return
    # Prefer explicit candidate docs (Archidekt oracleCard), else resolve later in scoring.
    inferred: list[str] = []
    for name, doc in candidates or []:
        if not name or name in inferred:
            continue
        if looks_like_commander(doc):
            inferred.append(name)
    if inferred:
        deck.commanders = inferred[:2]  # partner/background at most two
        deck.notes.append(
            f"No commander category flagged in {source_label}; "
            f"inferred commander(s) from card type/text: {', '.join(deck.commanders)}."
        )
        # Remove inferred commanders from mainboard counts if present.
        for cname in deck.commanders:
            deck.cards.pop(cname, None)
        return
    deck.notes.append(
        f"Could not determine a commander from {source_label}. "
        "Banner art and commander text may be missing."
    )


def import_moxfield(url: str) -> ParsedDeck:
    deck_id = _moxfield_id(url)
    api = f"https://api2.moxfield.com/v3/decks/all/{deck_id}"
    r = requests.get(api, headers=HEADERS, timeout=TIMEOUT)
    if r.status_code == 404:
        # Fall back to v2
        api = f"https://api2.moxfield.com/v2/decks/all/{deck_id}"
        r = requests.get(api, headers=HEADERS, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise ImportError_(f"Moxfield API returned HTTP {r.status_code}.")
    data = r.json()
    name = data.get("name") or "Moxfield deck"
    boards = data.get("boards") or {}
    commanders: list[str] = []
    cards: dict[str, int] = {}
    fallback_candidates: list[tuple[str, dict[str, Any] | None]] = []

    def _entry_name(entry: dict) -> str | None:
        card = entry.get("card") or {}
        return card.get("name") or entry.get("name")

    def absorb(board_key: str, *, into_commander: bool = False, ignore: bool = False) -> None:
        board = boards.get(board_key) or {}
        for entry in (board.get("cards") or {}).values():
            qty = int(entry.get("quantity") or 1)
            card = entry.get("card") or {}
            cname = _entry_name(entry)
            if not cname:
                continue
            if ignore:
                continue
            if into_commander:
                if cname not in commanders:
                    commanders.append(cname)
            else:
                cards[cname] = cards.get(cname, 0) + qty
                fallback_candidates.append((cname, card))

    # v3 shape
    if boards:
        absorb("commanders", into_commander=True)
        # Some partner/background lists put the second commander under companions
        absorb("companions", into_commander=True)
        absorb("mainboard")
        absorb("sideboard", ignore=True)
        absorb("maybeboard", ignore=True)
        absorb("considering", ignore=True)
    else:
        # Older / alternate shapes
        for entry in (data.get("mainboard") or {}).values():
            cname = _entry_name(entry)
            if cname:
                cards[cname] = cards.get(cname, 0) + int(entry.get("quantity") or 1)
                fallback_candidates.append((cname, entry.get("card") or {}))
        for entry in (data.get("commanders") or {}).values():
            cname = _entry_name(entry)
            if cname and cname not in commanders:
                commanders.append(cname)

    deck = ParsedDeck(name=name, commanders=commanders, cards=cards)
    if not commanders:
        _apply_commander_fallback(
            deck, candidates=fallback_candidates, source_label="Moxfield"
        )
    return deck


def _archidekt_card_name(entry: dict) -> str | None:
    card = entry.get("card") or {}
    oracle = card.get("oracleCard") or {}
    return (
        oracle.get("name")
        or card.get("name")
        or card.get("displayName")
        or entry.get("name")
    )


def _archidekt_category_names(
    entry: dict, categories_by_id: dict[Any, dict]
) -> list[str]:
    """Normalize Archidekt per-card categories to lowercase names.

    The API usually sends category *names* as strings (e.g. ``\"Commander\"``),
    but older payloads may send numeric category ids or dicts.
    """
    names: list[str] = []
    for cat in entry.get("categories") or []:
        if isinstance(cat, dict):
            names.append((cat.get("name") or "").strip().lower())
        elif isinstance(cat, str):
            # Primary modern shape: category name string
            names.append(cat.strip().lower())
        else:
            meta = categories_by_id.get(cat) or {}
            names.append((meta.get("name") or "").strip().lower())
    return [n for n in names if n]


def import_archidekt(url: str) -> ParsedDeck:
    deck_id = _archidekt_id(url)
    api = f"https://archidekt.com/api/decks/{deck_id}/"
    r = requests.get(api, headers=HEADERS, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise ImportError_(f"Archidekt API returned HTTP {r.status_code}.")
    data = r.json()
    name = data.get("name") or "Archidekt deck"
    commanders: list[str] = []
    cards: dict[str, int] = {}
    fallback_candidates: list[tuple[str, dict[str, Any] | None]] = []

    categories_by_id = {c.get("id"): c for c in (data.get("categories") or [])}
    # Categories marked includedInDeck=False (Maybeboard) should always be skipped.
    excluded_by_meta = {
        (c.get("name") or "").strip().lower()
        for c in (data.get("categories") or [])
        if c.get("includedInDeck") is False
    }

    for entry in data.get("cards") or []:
        qty = int(entry.get("quantity") or 1)
        cname = _archidekt_card_name(entry)
        if not cname:
            continue
        cat_names = _archidekt_category_names(entry, categories_by_id)
        oracle = (entry.get("card") or {}).get("oracleCard") or {}

        if any(is_excluded_board_category(c) for c in cat_names) or any(
            c in excluded_by_meta for c in cat_names
        ):
            continue

        flagged = bool(entry.get("commander")) or any(
            is_commander_category(c) for c in cat_names
        )
        if flagged:
            if cname not in commanders:
                commanders.append(cname)
            continue

        cards[cname] = cards.get(cname, 0) + qty
        fallback_candidates.append((cname, oracle))

    deck = ParsedDeck(name=name, commanders=commanders, cards=cards)
    if not commanders:
        _apply_commander_fallback(
            deck, candidates=fallback_candidates, source_label="Archidekt"
        )
    return deck


def import_deck_url(url: str) -> ParsedDeck:
    source = detect_source(url)
    if source == "moxfield":
        return import_moxfield(url)
    if source == "archidekt":
        return import_archidekt(url)
    raise ImportError_(
        "Unsupported URL. Use a public Moxfield or Archidekt deck link."
    )


def deck_from_input(
    *,
    mode: str,
    paste: str = "",
    url: str = "",
    sample_text: str = "",
    deck_name: str = "Deck",
) -> ParsedDeck:
    mode = (mode or "").lower()
    if mode == "sample":
        return parse_decklist(sample_text, deck_name=deck_name)
    if mode == "paste":
        return parse_decklist(paste, deck_name=deck_name)
    if mode == "url":
        return import_deck_url(url.strip())
    raise ValueError(f"Unknown input mode: {mode}")
