"""Compose per-card contribution + diminishing category raw sums."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .magnitude import magnitude_for_category

# Bump when weights.yaml / magnitude / clip / kappa change so Streamlit
# session_state analyses (and any future cache_data keys) are invalidated.
FORMULA_VERSION = "contrib-v1-2026-12-10"

_WEIGHTS_PATH = Path(__file__).with_name("weights.yaml")


@lru_cache(maxsize=1)
def load_weights() -> dict[str, Any]:
    with _WEIGHTS_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError("weights.yaml must be a mapping")
    return data


def _tag_specificity(tags: list[str], weights: dict[str, Any]) -> float:
    exact = weights.get("tag_specificity") or {}
    prefixes = weights.get("tag_specificity_prefixes") or {}
    best = 1.0
    for t in tags or []:
        if t in exact:
            best = max(best, float(exact[t]))
        for pref, val in prefixes.items():
            if str(t).startswith(str(pref)):
                best = max(best, float(val))
    return float(best)


def _tagger_mult(tag_weights: list[str] | None, weights: dict[str, Any]) -> tuple[float, str]:
    table = weights.get("tagger_weight_mult") or {}
    order = ("very_strong", "strong", "median", "weak")
    rank = {k: i for i, k in enumerate(order)}
    best_key = "median"
    best_rank = rank["median"]
    for w in tag_weights or []:
        key = str(w or "median").lower()
        if key in rank and rank[key] < best_rank:
            best_key = key
            best_rank = rank[key]
    return float(table.get(best_key, 1.0)), best_key


def _role_mult(cat: str, type_line: str) -> float:
    tl = (type_line or "").lower()
    if cat in ("removal", "interaction", "protection") and "instant" in tl:
        return 1.2
    if cat == "board_wipes" and "instant" in tl:
        return 1.15
    return 1.0


def _commander_mult(cat: str, is_commander: bool, weights: dict[str, Any]) -> float:
    if not is_commander:
        return 1.0
    by_cat = weights.get("commander_mult_by_category") or {}
    if cat in by_cat:
        return float(by_cat[cat])
    return float(weights.get("commander_mult_default") or 2.0)


def card_contribution(
    *,
    category: str,
    tags: list[str] | None = None,
    tag_weights: list[str] | None = None,
    oracle_text: str = "",
    cmc: Any = None,
    type_line: str = "",
    is_commander: bool = False,
    game_changer: bool = False,
    weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return contribution + factor breakdown for one card in one category.

    No curated name staples — only automatic / data-derived factors.
    """
    w = weights if weights is not None else load_weights()
    tags = list(tags or [])
    s = _tag_specificity(tags, w)
    m = magnitude_for_category(
        category, oracle_text=oracle_text or "", cmc=cmc, type_line=type_line or ""
    )
    t_mult, t_key = _tagger_mult(tag_weights, w)
    r = _role_mult(category, type_line or "")
    gc = float(w.get("game_changer_mult") or 1.25) if game_changer else 1.0
    c = _commander_mult(category, is_commander, w)
    raw = s * m * t_mult * r * gc * c
    lo = float((w.get("clip") or {}).get("lo") or 0.15)
    hi = float((w.get("clip") or {}).get("hi") or 8.0)
    contrib = max(lo, min(hi, float(raw)))
    return {
        "contribution": contrib,
        "factors": {
            "specificity": round(s, 3),
            "magnitude": round(m, 3),
            "tagger": round(t_mult, 3),
            "tagger_key": t_key,
            "role": round(r, 3),
            "game_changer": round(gc, 3),
            "commander": round(c, 3),
            "raw_uncapped": round(raw, 3),
            "clipped": abs(contrib - raw) > 1e-9,
        },
    }


def diminishing_sum(
    contributions: list[float], *, kappa: float | None = None, weights: dict[str, Any] | None = None
) -> float:
    """Sum contributions with soft diminishing returns after sorting desc."""
    w = weights if weights is not None else load_weights()
    k = float(w.get("diminish_kappa") if kappa is None else kappa)
    ordered = sorted((float(x) for x in contributions), reverse=True)
    total = 0.0
    for i, val in enumerate(ordered):
        total += val / (1.0 + k * i)
    return float(total)


def score_category_rows(
    rows: list[dict[str, Any]],
    *,
    category: str,
    weights: dict[str, Any] | None = None,
) -> tuple[float, list[dict[str, Any]]]:
    """Annotate rows with contribution/factors and return (diminished raw, rows)."""
    w = weights if weights is not None else load_weights()
    out_rows: list[dict[str, Any]] = []
    vals: list[float] = []
    for row in rows:
        result = card_contribution(
            category=category,
            tags=list(row.get("tags") or []),
            tag_weights=list(row.get("tag_weights") or []),
            oracle_text=str(row.get("oracle_text") or ""),
            cmc=row.get("cmc"),
            type_line=str(row.get("type_line") or ""),
            is_commander=bool(row.get("is_commander")),
            game_changer=bool(row.get("game_changer")),
            weights=w,
        )
        annotated = dict(row)
        annotated["contribution"] = float(result["contribution"])
        annotated["contribution_factors"] = result["factors"]
        out_rows.append(annotated)
        vals.append(float(result["contribution"]))
    out_rows.sort(
        key=lambda r: (
            -float(r.get("contribution") or 0.0),
            -int(r.get("qty") or 1),
            str(r.get("name") or "").lower(),
        )
    )
    return diminishing_sum(vals, weights=w), out_rows
