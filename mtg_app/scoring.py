"""Live deck analysis and relative pod scoring (no DB writes)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .categories import (
    CATEGORY_DEFS,
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    CATEGORY_WEIGHTS,
    slug_categories,
)
from .db import (
    cmc_by_oracle_ids,
    find_combos_in_deck,
    resolve_card_names,
    tag_counts_for_oracle_ids,
)
from .deck_parse import ParsedDeck

BRACKET_SCORE = {"C": 0.35, "B": 0.5, "P": 0.65, "O": 0.75, "R": 0.9, "S": 1.0, "E": 1.15}

# Opponent-pressure multiplier bounds.
MULT_LO = 0.75
MULT_HI = 1.25


@dataclass
class DeckAnalysis:
    deck: ParsedDeck
    resolved: dict[str, dict[str, Any]] = field(default_factory=dict)
    unresolved: list[str] = field(default_factory=list)
    oracle_ids: list[str] = field(default_factory=list)
    raw_scores: dict[str, float] = field(default_factory=dict)
    category_cards: dict[str, list[str]] = field(default_factory=dict)
    combos: list[dict[str, Any]] = field(default_factory=list)
    combo_details: list[dict[str, Any]] = field(default_factory=list)
    color_identity: list[str] = field(default_factory=list)
    avg_cmc: float | None = None
    commander_images: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def combo_piece_weight(
    n_cards: int,
    total_mv: float,
    *,
    popularity: float = 0.0,
    bracket_tag: str | None = None,
) -> float:
    """Weight one contained combo by compactness + cheapness.

    Primary: fewer cards and lower total mana value => much higher weight.
    Secondary: bracketTag and popularity.

      weight = (2 / n)^2.5 * exp(-0.40 * total_mv)
               * bracket_factor * (1 + ln(1 + popularity))
    """
    n = max(int(n_cards), 1)
    mv = max(float(total_mv), 0.0)
    compact = (2.0 / n) ** 2.5
    cheap = math.exp(-0.40 * mv)
    bracket = BRACKET_SCORE.get(str(bracket_tag or ""), 0.6)
    pop = 1.0 + math.log1p(max(popularity, 0.0))
    return compact * cheap * bracket * pop


def combo_weight_sanity_examples() -> dict[str, dict[str, float]]:
    """Reference weights for the two sanity-check combos (bracket E, pop=0)."""
    to_dc = combo_piece_weight(2, 3.0, popularity=0.0, bracket_tag="E")
    five_heavy = combo_piece_weight(5, 18.0, popularity=0.0, bracket_tag="E")
    return {
        "thassa_oracle_demonic_consultation": {
            "n_cards": 2,
            "total_mv": 3.0,
            "weight": to_dc,
        },
        "five_card_mv18": {
            "n_cards": 5,
            "total_mv": 18.0,
            "weight": five_heavy,
        },
        "ratio_cheap_over_expensive": {
            "weight": (to_dc / five_heavy) if five_heavy else float("inf")
        },
    }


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
    analysis.commander_images = []
    for cname in deck.commanders:
        doc = resolved.get(cname) or {}
        uris = doc.get("image_uris") or {}
        url = uris.get("art_crop") or uris.get("normal") or uris.get("small")
        if url:
            analysis.commander_images.append(url)

    tag_map = tag_counts_for_oracle_ids(oracle_ids)
    oid_to_name = {
        doc["oracle_id"]: doc["name"]
        for doc in resolved.values()
        if doc.get("oracle_id")
    }

    cat_oracles: dict[str, set[str]] = {
        k: set() for k in CATEGORY_DEFS if not CATEGORY_DEFS[k].get("computed")
    }
    for slug, oids in tag_map.items():
        for cat in slug_categories(slug):
            cat_oracles[cat].update(oids)

    raw: dict[str, float] = {}
    cat_cards: dict[str, list[str]] = {}
    for cat, oids in cat_oracles.items():
        raw[cat] = float(len(oids))
        cat_cards[cat] = sorted(oid_to_name.get(o, o) for o in oids)

    combos = find_combos_in_deck(oracle_ids, max_pieces=5, limit=60)
    analysis.combos = combos

    combo_oids = []
    for combo in combos:
        for c in combo.get("cards") or []:
            oid = c.get("oracleId")
            if oid:
                combo_oids.append(oid)
    cmc_map = cmc_by_oracle_ids(combo_oids)

    combo_score = 0.0
    combo_names: list[str] = []
    combo_details: list[dict[str, Any]] = []
    for combo in combos:
        pieces = int(combo.get("pieceCount") or len(combo.get("cards") or []))
        oids = [c.get("oracleId") for c in (combo.get("cards") or []) if c.get("oracleId")]
        total_mv = 0.0
        missing_cmc = 0
        for oid in oids:
            if oid in cmc_map:
                total_mv += cmc_map[oid]
            else:
                missing_cmc += 1
        # Unknown cmc: assume 3 as mild penalty rather than treating as free.
        total_mv += 3.0 * missing_cmc

        w = combo_piece_weight(
            pieces,
            total_mv,
            popularity=float(combo.get("popularity") or 0),
            bracket_tag=str(combo.get("bracketTag") or ""),
        )
        combo_score += w
        produces = combo.get("produces") or []
        label = produces[0] if produces else "combo"
        card_names = ", ".join(c.get("name", "?") for c in (combo.get("cards") or [])[:5])
        combo_names.append(f"{label} ({card_names})")
        combo_details.append(
            {
                "produces": label,
                "cards": card_names,
                "n_cards": pieces,
                "total_mv": total_mv,
                "weight": w,
                "bracketTag": combo.get("bracketTag"),
                "popularity": combo.get("popularity"),
            }
        )

    raw["combo"] = combo_score
    cat_cards["combo"] = combo_names[:12]
    analysis.combo_details = combo_details

    for key in CATEGORY_DEFS:
        raw.setdefault(key, 0.0)
        cat_cards.setdefault(key, [])

    analysis.raw_scores = raw
    analysis.category_cards = cat_cards
    return analysis


def _share_of_leader(values: list[float]) -> list[float]:
    """Leader = 1.0; others = value/leader. All-zero => all 0.0."""
    if not values:
        return []
    hi = max(values)
    if hi <= 0:
        return [0.0 for _ in values]
    return [v / hi for v in values]


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _avg(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def opponent_multipliers(
    base_scores: list[dict[str, float]],
) -> list[dict[str, float]]:
    """Bounded 0.75–1.25 multipliers from the other decks' base category scores.

    Uses mean of opponents' 0–100 base scores / 100 as pressure in [0, 1].
    """
    n = len(base_scores)
    out: list[dict[str, float]] = []
    for i in range(n):
        opp = [base_scores[j] for j in range(n) if j != i]
        if not opp:
            out.append({c: 1.0 for c in CATEGORY_ORDER})
            continue

        def opp_avg(cat: str) -> float:
            return _avg([o.get(cat, 0.0) for o in opp]) / 100.0

        go_wide = opp_avg("go_wide")
        combo = opp_avg("combo")
        wipes = opp_avg("board_wipes")
        removal = opp_avg("removal")
        ramp = opp_avg("ramp")

        mult = {c: 1.0 for c in CATEGORY_ORDER}
        # Wipes / mass removal vs go-wide pods
        mult["board_wipes"] = _clamp(1.0 + 0.25 * go_wide, MULT_LO, MULT_HI)
        mult["removal"] = _clamp(1.0 + 0.15 * go_wide + 0.10 * combo, MULT_LO, MULT_HI)
        # Interaction / protection / silence vs combo
        mult["interaction"] = _clamp(1.0 + 0.25 * combo, MULT_LO, MULT_HI)
        mult["protection"] = _clamp(1.0 + 0.20 * combo, MULT_LO, MULT_HI)
        mult["silence_flash"] = _clamp(1.0 + 0.25 * combo, MULT_LO, MULT_HI)
        # Recursion vs wipe/removal-heavy pods
        mult["recursion"] = _clamp(1.0 + 0.20 * wipes + 0.15 * removal, MULT_LO, MULT_HI)
        # Stax vs ramp-heavy pods
        mult["stax"] = _clamp(1.0 + 0.25 * ramp, MULT_LO, MULT_HI)
        out.append(mult)
    return out


def relative_pod_scores(
    analyses: list[DeckAnalysis],
    *,
    weights: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Share-of-leader category scores (0–100), then opponent-pressure multipliers."""
    if not analyses:
        return []

    cats = list(CATEGORY_ORDER)
    wmap = dict(CATEGORY_WEIGHTS)
    if weights:
        for k, v in weights.items():
            if k in wmap:
                wmap[k] = float(v)

    # 1) Share of pod leader per category -> base 0–100
    base_by_deck: list[dict[str, float]] = [{} for _ in analyses]
    for cat in cats:
        vals = [a.raw_scores.get(cat, 0.0) for a in analyses]
        shares = _share_of_leader(vals)
        for i, s in enumerate(shares):
            base_by_deck[i][cat] = s * 100.0

    # 2) Opponent-pressure multipliers
    mults = opponent_multipliers(base_by_deck)

    results: list[dict[str, Any]] = []
    for i, analysis in enumerate(analyses):
        base = base_by_deck[i]
        mult = mults[i]
        adjusted = {c: base[c] * mult[c] for c in cats}

        weight_sum = sum(max(wmap[c], 0.0) for c in cats) or 1.0
        overall = sum(adjusted[c] * max(wmap[c], 0.0) for c in cats) / weight_sum

        ranked = sorted(adjusted.items(), key=lambda kv: kv[1], reverse=True)
        strengths = [
            f"{CATEGORY_LABELS[c]} ({adjusted[c]:.0f})"
            for c, _ in ranked[:3]
            if adjusted[c] >= 55
        ]
        weaknesses = [
            f"{CATEGORY_LABELS[c]} ({adjusted[c]:.0f})"
            for c, _ in ranked[::-1][:2]
            if adjusted[c] <= 45
        ]
        reasons = []
        if strengths:
            reasons.append("Strongest vs this pod: " + ", ".join(strengths))
        if weaknesses:
            reasons.append("Weakest vs this pod: " + ", ".join(weaknesses))
        bumped = [
            f"{CATEGORY_LABELS[c]} ×{mult[c]:.2f}"
            for c in cats
            if abs(mult[c] - 1.0) >= 0.03
        ]
        if bumped:
            reasons.append("Opponent pressure: " + ", ".join(bumped[:6]))
        if analysis.combos:
            reasons.append(f"{len(analysis.combos)} contained combo variant(s) found.")
        if analysis.unresolved:
            reasons.append(f"{len(analysis.unresolved)} unresolved card name(s).")

        results.append(
            {
                "name": analysis.deck.name,
                "commanders": analysis.deck.commanders,
                "overall": overall,
                "category_scores": adjusted,
                "category_scores_base": base,
                "opponent_multipliers": mult,
                "raw": dict(analysis.raw_scores),
                "category_cards": analysis.category_cards,
                "combos": analysis.combos,
                "combo_details": analysis.combo_details,
                "unresolved": analysis.unresolved,
                "color_identity": analysis.color_identity,
                "avg_cmc": analysis.avg_cmc,
                "card_count": analysis.deck.total_main_cards
                + len(analysis.deck.commanders),
                "resolved_count": len(analysis.oracle_ids),
                "commander_images": analysis.commander_images,
                "reasons": reasons,
                "notes": analysis.notes,
                "weights_used": {c: wmap[c] for c in cats},
            }
        )
    results.sort(key=lambda d: d["overall"], reverse=True)
    return results
