"""Live deck analysis and relative pod scoring (no DB writes)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .categories import CATEGORY_DEFS, CATEGORY_LABELS, CATEGORY_WEIGHTS, slug_categories
from .db import find_combos_in_deck, resolve_card_names, tag_counts_for_oracle_ids
from .deck_parse import ParsedDeck


BRACKET_SCORE = {"C": 0.35, "B": 0.5, "P": 0.65, "O": 0.75, "R": 0.9, "S": 1.0, "E": 1.15}


@dataclass
class DeckAnalysis:
    deck: ParsedDeck
    resolved: dict[str, dict[str, Any]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    oracle_ids: list[str] = field(default_factory=list)
    raw_scores: dict[str, float] = field(default_factory=dict)
    category_cards: dict[str, list[str]] = field(default_factory=dict)
    combos: list[dict[str, Any]] = field(default_factory=list)
    color_identity: list[str] = field(default_factory=list)
    avg_cmc: float | None = None
    notes: list[str] = field(default_factory=list)


def analyze_deck(deck: ParsedDeck) -> DeckAnalysis:
    analysis = DeckAnalysis(deck=deck)
    analysis.notes.extend(list(deck.notes))

    names = deck.all_names
    resolved = resolve_card_names(names)
    analysis.resolved = resolved
    analysis.unresolved = [n for n in names if n not in resolved]
    if analysis.unresolved:
        analysis.notes.append(
            f"{len(analysis.unresolved)} card name(s) not found in `cards`."
        )

    # Build oracle multiset from commanders + mainboard (unique oracles for tags/combos).
    oracle_ids: list[str] = []
    seen: set[str] = set()
    cmcs: list[float] = []
    colors: set[str] = set()

    def absorb(name: str, qty: int = 1) -> None:
        doc = resolved.get(name)
        if not doc:
            return
        oid = doc.get("oracle_id")
        if oid and oid not in seen:
            seen.add(oid)
            oracle_ids.append(oid)
        if doc.get("cmc") is not None:
            for _ in range(max(qty, 1)):
                cmcs.append(float(doc["cmc"]))
        for c in doc.get("color_identity") or []:
            colors.add(c)

    for cname in deck.commanders:
        absorb(cname, 1)
    for cname, qty in deck.cards.items():
        absorb(cname, qty)

    analysis.oracle_ids = oracle_ids
    analysis.color_identity = sorted(colors)
    analysis.avg_cmc = (sum(cmcs) / len(cmcs)) if cmcs else None

    # Tag-driven category counts: distinct cards per category.
    tag_map = tag_counts_for_oracle_ids(oracle_ids)
    oid_to_name = {
        doc["oracle_id"]: doc["name"]
        for doc in resolved.values()
        if doc.get("oracle_id")
    }

    cat_oracles: dict[str, set[str]] = {k: set() for k in CATEGORY_DEFS if not CATEGORY_DEFS[k].get("computed")}
    for slug, oids in tag_map.items():
        for cat in slug_categories(slug):
            cat_oracles[cat].update(oids)

    raw: dict[str, float] = {}
    cat_cards: dict[str, list[str]] = {}
    for cat, oids in cat_oracles.items():
        raw[cat] = float(len(oids))
        cat_cards[cat] = sorted(oid_to_name.get(o, o) for o in oids)

    # Combo potential from variants fully contained in the deck.
    combos = find_combos_in_deck(oracle_ids, max_pieces=4, limit=50)
    analysis.combos = combos
    combo_score = 0.0
    combo_names: list[str] = []
    for combo in combos:
        pieces = int(combo.get("pieceCount") or len(combo.get("cards") or []))
        pop = float(combo.get("popularity") or 0)
        bracket = BRACKET_SCORE.get(str(combo.get("bracketTag") or ""), 0.6)
        # Smaller combos + higher popularity weigh more.
        piece_factor = {2: 1.4, 3: 1.0, 4: 0.7}.get(pieces, 0.5)
        combo_score += piece_factor * bracket * (1.0 + math.log1p(pop))
        produces = combo.get("produces") or []
        label = produces[0] if produces else "combo"
        card_names = ", ".join(c.get("name", "?") for c in (combo.get("cards") or [])[:4])
        combo_names.append(f"{label} ({card_names})")

    raw["combo"] = combo_score
    cat_cards["combo"] = combo_names[:12]

    # Ensure all categories present.
    for key in CATEGORY_DEFS:
        raw.setdefault(key, 0.0)
        cat_cards.setdefault(key, [])

    analysis.raw_scores = raw
    analysis.category_cards = cat_cards
    return analysis


def _minmax(values: list[float]) -> list[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return [0.5 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def relative_pod_scores(analyses: list[DeckAnalysis]) -> list[dict[str, Any]]:
    """Min-max normalize each category within the pod; compute overall + reasons."""
    if not analyses:
        return []

    cats = list(CATEGORY_DEFS.keys())
    norm_by_deck: list[dict[str, float]] = [{} for _ in analyses]
    for cat in cats:
        vals = [a.raw_scores.get(cat, 0.0) for a in analyses]
        norms = _minmax(vals)
        for i, n in enumerate(norms):
            norm_by_deck[i][cat] = n

    results: list[dict[str, Any]] = []
    for i, analysis in enumerate(analyses):
        norms = norm_by_deck[i]
        weight_sum = sum(CATEGORY_WEIGHTS[c] for c in cats)
        overall = sum(norms[c] * CATEGORY_WEIGHTS[c] for c in cats) / weight_sum

        # Top relative edges for transparent reasoning.
        ranked = sorted(norms.items(), key=lambda kv: kv[1], reverse=True)
        strengths = [
            f"{CATEGORY_LABELS[c]} ({norms[c]:.2f})"
            for c, _ in ranked[:3]
            if norms[c] >= 0.55
        ]
        weaknesses = [
            f"{CATEGORY_LABELS[c]} ({norms[c]:.2f})"
            for c, _ in ranked[::-1][:2]
            if norms[c] <= 0.45
        ]
        reasons = []
        if strengths:
            reasons.append("Leads pod in: " + ", ".join(strengths))
        if weaknesses:
            reasons.append("Trails pod in: " + ", ".join(weaknesses))
        if analysis.combos:
            reasons.append(f"{len(analysis.combos)} contained combo variant(s) found.")
        if analysis.unresolved:
            reasons.append(f"{len(analysis.unresolved)} unresolved card name(s).")

        results.append(
            {
                "name": analysis.deck.name,
                "commanders": analysis.deck.commanders,
                "overall": overall,
                "normalized": norms,
                "raw": dict(analysis.raw_scores),
                "category_cards": analysis.category_cards,
                "combos": analysis.combos,
                "unresolved": analysis.unresolved,
                "color_identity": analysis.color_identity,
                "avg_cmc": analysis.avg_cmc,
                "card_count": analysis.deck.total_main_cards,
                "resolved_count": len(analysis.oracle_ids),
                "reasons": reasons,
                "notes": analysis.notes,
            }
        )
    return results


def pairwise_matrix(pod: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pairwise win probabilities from logistic of overall strength delta."""
    rows = []
    for a in pod:
        for b in pod:
            if a["name"] == b["name"]:
                continue
            delta = a["overall"] - b["overall"]
            # Scale delta so typical spreads map to meaningful probs.
            p = 1.0 / (1.0 + math.exp(-3.2 * delta))
            edge_cats = []
            for cat, label in CATEGORY_LABELS.items():
                da = a["normalized"].get(cat, 0.5) - b["normalized"].get(cat, 0.5)
                if abs(da) >= 0.2:
                    edge_cats.append((label, da))
            edge_cats.sort(key=lambda t: abs(t[1]), reverse=True)
            reason_bits = [
                f"{lab} {'+' if d > 0 else ''}{d:.2f}" for lab, d in edge_cats[:3]
            ]
            rows.append(
                {
                    "deck_a": a["name"],
                    "deck_b": b["name"],
                    "p_a_beats_b": p,
                    "advantage": delta,
                    "reason": "; ".join(reason_bits) or "Even across categories",
                }
            )
    return rows


def pod_win_probabilities(pod: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Softmax over overall strengths → estimated share of wins in this pod."""
    if not pod:
        return []
    temps = [math.exp(2.4 * d["overall"]) for d in pod]
    z = sum(temps) or 1.0
    out = []
    for d, t in zip(pod, temps):
        out.append(
            {
                "name": d["name"],
                "win_probability": t / z,
                "overall": d["overall"],
                "reasons": d["reasons"],
            }
        )
    out.sort(key=lambda r: r["win_probability"], reverse=True)
    return out
