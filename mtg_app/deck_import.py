"""Import decklists from popular deckbuilders (public endpoints)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import requests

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

    def absorb(board_key: str, into_commander: bool = False) -> None:
        board = boards.get(board_key) or {}
        for entry in (board.get("cards") or {}).values():
            qty = int(entry.get("quantity") or 1)
            card = entry.get("card") or {}
            cname = card.get("name") or entry.get("name")
            if not cname:
                continue
            if into_commander:
                if cname not in commanders:
                    commanders.append(cname)
            else:
                cards[cname] = cards.get(cname, 0) + qty

    # v3 shape
    if boards:
        absorb("commanders", into_commander=True)
        absorb("mainboard")
        # ignore sideboard / maybeboard
    else:
        # Older / alternate shapes
        for entry in (data.get("mainboard") or {}).values():
            cname = (entry.get("card") or {}).get("name") or entry.get("name")
            if cname:
                cards[cname] = cards.get(cname, 0) + int(entry.get("quantity") or 1)
        for entry in (data.get("commanders") or {}).values():
            cname = (entry.get("card") or {}).get("name") or entry.get("name")
            if cname and cname not in commanders:
                commanders.append(cname)

    deck = ParsedDeck(name=name, commanders=commanders, cards=cards)
    if not commanders:
        deck.notes.append("Moxfield response had no commanders board.")
    return deck


def _archidekt_card_name(entry: dict) -> str | None:
    card = entry.get("card") or {}
    oracle = card.get("oracleCard") or {}
    return oracle.get("name") or card.get("name") or card.get("displayName") or entry.get("name")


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

    categories = {c.get("id"): c for c in (data.get("categories") or [])}
    for entry in data.get("cards") or []:
        qty = int(entry.get("quantity") or 1)
        cname = _archidekt_card_name(entry)
        if not cname:
            continue
        cat_names = []
        for cat in entry.get("categories") or []:
            if isinstance(cat, dict):
                cat_names.append((cat.get("name") or "").lower())
            else:
                meta = categories.get(cat) or {}
                cat_names.append((meta.get("name") or "").lower())
        if entry.get("commander") or "commander" in cat_names:
            if cname not in commanders:
                commanders.append(cname)
            continue
        if any(c in {"sideboard", "maybeboard", "tokens", "token"} for c in cat_names):
            continue
        cards[cname] = cards.get(cname, 0) + qty

    deck = ParsedDeck(name=name, commanders=commanders, cards=cards)
    if not commanders:
        deck.notes.append("Archidekt response had no commander category.")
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
