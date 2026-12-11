"""Compose per-card contribution + diminishing category raw sums."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .magnitude import magnitude_detail_for_category

# Bump when weights.yaml / magnitude / clip / kappa change so Streamlit
# session_state analyses (and any future cache_data keys) are invalidated.
FORMULA_VERSION = "contrib-v5-2026-12-11-category-oracle"

_WEIGHTS_PATH = Path(__file__).with_name("weights.yaml")


@lru_cache(maxsize=1)
def load_weights() -> dict[str, Any]:
    with _WEIGHTS_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError("weights.yaml must be a mapping")
    return data


def _tag_specificity(
    tags: list[str], weights: dict[str, Any]
) -> tuple[float, str | None]:
    exact = weights.get("tag_specificity") or {}
    prefixes = weights.get("tag_specificity_prefixes") or {}
    best = 1.0
    best_tag: str | None = None
    for t in tags or []:
        val = None
        if t in exact:
            val = float(exact[t])
        else:
            for pref, pval in prefixes.items():
                if str(t).startswith(str(pref)):
                    val = float(pval)
                    break
        if val is not None and val >= best:
            best = float(val)
            best_tag = str(t)
    if best_tag is None and tags:
        best_tag = str(tags[0])
    return float(best), best_tag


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


def _role_mult(cat: str, type_line: str) -> tuple[float, str]:
    tl = (type_line or "").lower()
    if cat in ("removal", "interaction", "protection") and "instant" in tl:
        return 1.2, "instant speed"
    if cat == "board_wipes" and "instant" in tl:
        return 1.15, "instant wipe"
    return 1.0, "—"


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
    s, s_tag = _tag_specificity(tags, w)
    mag_detail = magnitude_detail_for_category(
        category, oracle_text=oracle_text or "", cmc=cmc, type_line=type_line or ""
    )
    m = float(mag_detail["magnitude"])
    t_mult, t_key = _tagger_mult(tag_weights, w)
    r, r_reason = _role_mult(category, type_line or "")
    gc = float(w.get("game_changer_mult") or 1.25) if game_changer else 1.0
    c = _commander_mult(category, is_commander, w)
    raw = s * m * t_mult * r * gc * c
    lo = float((w.get("clip") or {}).get("lo") or 0.15)
    hi = float((w.get("clip") or {}).get("hi") or 8.0)
    contrib = max(lo, min(hi, float(raw)))
    mag_reasons = list(mag_detail.get("reasons") or [])
    return {
        "contribution": contrib,
        "factors": {
            "specificity": round(s, 3),
            "specificity_tag": s_tag,
            "specificity_reason": (
                f"best tag {s_tag}" if s_tag else "default tag weight"
            ),
            "magnitude": round(m, 3),
            "magnitude_reasons": mag_reasons,
            "magnitude_reason": ", ".join(mag_reasons) if mag_reasons else "baseline",
            "tagger": round(t_mult, 3),
            "tagger_key": t_key,
            "tagger_reason": f"Tagger weight {t_key}",
            "role": round(r, 3),
            "role_reason": r_reason,
            "game_changer": round(gc, 3),
            "game_changer_reason": (
                "Mongo game_changer flag" if game_changer else "not a game changer"
            ),
            "commander": round(c, 3),
            "commander_reason": (
                f"commander ×{c:g} in {category}" if is_commander else "99-card"
            ),
            "raw_uncapped": round(raw, 3),
            "clipped": abs(contrib - raw) > 1e-9,
            "clip_hi": hi,
            "product": round(raw, 3),
        },
    }


def _diminish_full_count(weights: dict[str, Any]) -> int:
    try:
        return max(0, int(weights.get("diminish_full_count") or 5))
    except (TypeError, ValueError):
        return 5


def diminish_factor(
    index: int,
    *,
    kappa: float | None = None,
    weights: dict[str, Any] | None = None,
    full_count: int | None = None,
) -> float:
    """Weight for the index-th contribution after sorting desc (0-based).

    The first ``full_count`` cards (default 5) count at 1.0. Cards past that
    use ``1 / (1 + kappa * (rank - full_count))`` with 1-based ``rank``.
    """
    w = weights if weights is not None else load_weights()
    k = float(w.get("diminish_kappa") if kappa is None else kappa)
    free = _diminish_full_count(w) if full_count is None else max(0, int(full_count))
    rank = max(int(index), 0) + 1  # 1-based among sorted contributions
    excess = max(0, rank - free)
    if excess == 0:
        return 1.0
    return 1.0 / (1.0 + k * excess)


def diminishing_sum(
    contributions: list[float],
    *,
    kappa: float | None = None,
    weights: dict[str, Any] | None = None,
    full_count: int | None = None,
) -> float:
    """Sum contributions: top ``full_count`` full weight, then soft diminish."""
    w = weights if weights is not None else load_weights()
    ordered = sorted((float(x) for x in contributions), reverse=True)
    total = 0.0
    for i, val in enumerate(ordered):
        total += val * diminish_factor(i, kappa=kappa, weights=w, full_count=full_count)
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
