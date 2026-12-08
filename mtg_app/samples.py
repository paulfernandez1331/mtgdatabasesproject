"""Load verified 100-card sample Commander decks from local files."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DECK_DIR = ROOT / "sample_decks"
MANIFEST_PATH = DECK_DIR / "manifest.json"


def _manifest() -> list[dict]:
    if not MANIFEST_PATH.exists():
        return []
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def sample_names() -> list[str]:
    return [m["name"] for m in _manifest()]


def sample_slug(name: str) -> str | None:
    for m in _manifest():
        if m["name"] == name:
            return m["slug"]
    return None


def sample_text(name: str) -> str:
    for m in _manifest():
        if m["name"] == name:
            path = ROOT / m["file"]
            return path.read_text(encoding="utf-8")
    raise KeyError(f"Unknown sample deck: {name}")


def sample_meta(name: str) -> dict:
    for m in _manifest():
        if m["name"] == name:
            return dict(m)
    raise KeyError(f"Unknown sample deck: {name}")
