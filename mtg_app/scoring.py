"""Live deck analysis and relative pod scoring (no DB writes)."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from .categories import (
    CATEGORY_DEFS,
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    CATEGORY_WEIGHTS,
    slug_categories,
)
from .combos import filter_combos_for_deck, result_tier_for_produces
from .contribution import (
    FORMULA_VERSION,
    card_contribution,
    diminishing_sum,
    load_weights,
    score_category_rows,
)
from .oracle_fallback import oracle_categories_for_card
from .db import (
    cmc_by_oracle_ids,
    find_combos_in_deck,
    resolve_card_names,
    tag_counts_for_oracle_ids,
    tagging_weights_for_oracle_ids,
)
from .deck_parse import ParsedDeck

BRACKET_SCORE = {"C": 0.35, "B": 0.5, "P": 0.65, "O": 0.75, "R": 0.9, "S": 1.0, "E": 1.15}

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
    category_contributions: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    combos: list[dict[str, Any]] = field(default_factory=list)
    combo_details: list[dict[str, Any]] = field(default_factory=list)
    color_identity: list[str] = field(default_factory=list)
    avg_cmc: float | None = None
    commander_images: list[str] = field(default_factory=list)
    commander_image_meta: list[dict[str, str]] = field(default_factory=list)
    commander_oracle: list[dict[str, Any]] = field(default_factory=list)
    name_quantities: dict[str, int] = field(default_factory=dict)
    total_cards: int = 0
    unique_resolved: int = 0
    resolved_copies: int = 0
    quantity_labels: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Stable content fingerprint for session exclusions (survives re-rate if unchanged).
    deck_key: str = ""
    # Stamped by analyze_deck; Streamlit clears/re-runs when this drifts.
    formula_version: str = ""


def deck_content_key(deck: ParsedDeck) -> str:
    """Hash of commanders + mainboard quantities — stable while the deck is unchanged."""
    lines = [f"CMD:{c}" for c in (deck.commanders or [])]
    for name, qty in sorted((deck.cards or {}).items(), key=lambda kv: kv[0].lower()):
        lines.append(f"{int(qty)} {name}")
    digest = hashlib.sha1("\n".join(lines).encode("utf-8")).hexdigest()
    return digest[:20]


def freeze_exclusions(
    exclusions_by_deck: Mapping[str, Mapping[str, Collection[str]]] | None,
) -> tuple[tuple[str, tuple[tuple[str, tuple[str, ...]], ...]], ...]:
    """Hashable snapshot for cache keys (deck → category → sorted ids)."""
    if not exclusions_by_deck:
        return tuple()
    decks: list[tuple[str, tuple[tuple[str, tuple[str, ...]], ...]]] = []
    for deck_key in sorted(exclusions_by_deck):
        cats_raw = exclusions_by_deck[deck_key] or {}
        cats: list[tuple[str, tuple[str, ...]]] = []
        for cat in sorted(cats_raw):
            ids = tuple(sorted(str(x) for x in (cats_raw[cat] or []) if x))
            if ids:
                cats.append((cat, ids))
        if cats:
            decks.append((deck_key, tuple(cats)))
    return tuple(decks)


def freeze_inclusions(
    inclusions_by_deck: Mapping[str, Mapping[str, Collection[str]]] | None,
) -> tuple[tuple[str, tuple[tuple[str, tuple[str, ...]], ...]], ...]:
    """Same shape as ``freeze_exclusions`` for manual category inclusions."""
    return freeze_exclusions(inclusions_by_deck)


def _normalize_exclusions(
    exclusions_by_deck: Mapping[str, Mapping[str, Collection[str]]] | None,
) -> dict[str, dict[str, set[str]]]:
    out: dict[str, dict[str, set[str]]] = {}
    if not exclusions_by_deck:
        return out
    for deck_key, cats in exclusions_by_deck.items():
        for cat, ids in (cats or {}).items():
            cleaned = {str(x) for x in (ids or []) if x}
            if cleaned:
                out.setdefault(str(deck_key), {})[str(cat)] = cleaned
    return out


def _tags_for_manual_inclusion(oid: str, category: str) -> tuple[list[str], list[str]]:
    """Resolve real category tags (and tagger weights) for a manual inclusion.

    Same path as ``analyze_deck`` so included cards score like native members,
    not a flat +1.0 / generic ``manual`` specificity. Falls back to ``manual``
    when Mongo is unavailable or the card has no tags for this category.
    """
    try:
        tag_map = tag_counts_for_oracle_ids([oid])
        tagging_weights = tagging_weights_for_oracle_ids([oid])
    except Exception:
        return ["manual"], ["median"]
    tags: list[str] = []
    for slug, oids in (tag_map or {}).items():
        if oid not in oids:
            continue
        if category in slug_categories(slug):
            tags.append(str(slug))
    tags = sorted(set(tags))
    if not tags:
        # No tagger membership for this category — still score via magnitude/role.
        return ["manual"], ["median"]
    tw_map = (tagging_weights or {}).get(str(oid)) or {}
    tag_w = [tw_map[t] for t in tags if t in tw_map] or ["median"]
    return tags, tag_w


def _manual_contrib_row(
    analysis: DeckAnalysis, oid: str, *, category: str
) -> dict[str, Any] | None:
    """Build a contributor row for a manual inclusion; None if oid not in deck."""
    oid = str(oid)
    if oid not in set(analysis.oracle_ids or []):
        return None
    name = next(
        (
            n
            for n, doc in (analysis.resolved or {}).items()
            if str(doc.get("oracle_id") or "") == oid
        ),
        oid,
    )
    doc = (analysis.resolved or {}).get(name) or {}
    qty = int((analysis.name_quantities or {}).get(name) or 1)
    imgs = _card_image_fields(doc)
    cmd_oids = commander_oracle_id_set(
        analysis.resolved or {}, list(analysis.deck.commanders or [])
    )
    tags, tag_w = _tags_for_manual_inclusion(oid, category)
    scored = card_contribution(
        category=category,
        tags=tags,
        tag_weights=tag_w,
        oracle_text=str(doc.get("oracle_text") or ""),
        cmc=doc.get("cmc"),
        type_line=str(doc.get("type_line") or ""),
        is_commander=oid in cmd_oids,
        game_changer=bool(doc.get("game_changer")),
    )
    return {
        "name": name,
        "qty": qty,
        "oracle_id": oid,
        "tags": tags,
        "tag_weights": tag_w,
        "contribution": float(scored["contribution"]),
        "contribution_factors": scored["factors"],
        "manual": True,
        "is_commander": oid in cmd_oids,
        "game_changer": bool(doc.get("game_changer")),
        "cmc": doc.get("cmc"),
        "image": imgs["image"],
        "image_normal": imgs["image_normal"],
        "image_large": imgs["image_large"],
        "mana_cost": doc.get("mana_cost") or "",
        "type_line": doc.get("type_line") or "",
        "oracle_text": doc.get("oracle_text") or "",
    }


def validate_category_inclusions(
    analysis: DeckAnalysis,
    category: str,
    oracle_ids: Collection[str],
) -> list[str]:
    """Return oracle ids that may be manually added to ``category``.

    Rules: id must be in the deck; must not already contribute to the category
    (unless it is only present as an excluded row — still treated as present).
    Combo category rejects all card inclusions.
    """
    if category == "combo" or CATEGORY_DEFS.get(category, {}).get("computed"):
        return []
    deck_oids = {str(x) for x in (analysis.oracle_ids or [])}
    existing = {
        str(r.get("oracle_id") or "")
        for r in (analysis.category_contributions.get(category) or [])
        if r.get("oracle_id")
    }
    out: list[str] = []
    for oid in oracle_ids:
        sid = str(oid)
        if sid and sid in deck_oids and sid not in existing and sid not in out:
            out.append(sid)
    return out


def apply_exclusions_to_analysis(
    analysis: DeckAnalysis,
    cat_exclusions: Mapping[str, Collection[str]] | None,
    cat_inclusions: Mapping[str, Collection[str]] | None = None,
) -> tuple[dict[str, float], dict[str, list[dict[str, Any]]], list[dict[str, Any]], list[str]]:
    """Return (effective_raw, annotated_contributions, annotated_combo_details, adjusted_cats).

    Excluded cards/combos stay visible in contributor lists with ``excluded=True`` but
    do not count toward the category raw signal. Manual inclusions (session-only)
    are appended with ``manual=True`` when the oracle id is in the deck and not
    already contributing.
    """
    excl = {
        str(cat): {str(x) for x in (ids or []) if x}
        for cat, ids in (cat_exclusions or {}).items()
    }
    incl = {
        str(cat): [str(x) for x in (ids or []) if x]
        for cat, ids in (cat_inclusions or {}).items()
    }
    raw: dict[str, float] = {}
    contribs: dict[str, list[dict[str, Any]]] = {}
    adjusted: list[str] = []

    for cat in CATEGORY_ORDER:
        if cat == "combo":
            continue
        rows_in = list(analysis.category_contributions.get(cat) or [])
        existing_oids = {
            str(r.get("oracle_id") or "") for r in rows_in if r.get("oracle_id")
        }
        manual_added = False
        for oid in incl.get(cat) or []:
            if oid in existing_oids:
                continue
            row = _manual_contrib_row(analysis, oid, category=cat)
            if row is None:
                continue
            rows_in.append(row)
            existing_oids.add(oid)
            manual_added = True

        excl_ids = excl.get(cat, set())
        # Sort full list (incl. manuals) by contribution so display order and
        # active-rank tips match analyze_deck / diminishing_sum ordering.
        rows_in.sort(
            key=lambda r: (
                -float(r.get("contribution") or 0.0),
                -int(r.get("qty") or 1),
                str(r.get("name") or "").lower(),
            )
        )
        rows_out: list[dict[str, Any]] = []
        active_weights: list[float] = []
        for row in rows_in:
            oid = str(row.get("oracle_id") or "")
            is_ex = bool(oid and oid in excl_ids)
            annotated = dict(row)
            annotated["excluded"] = is_ex
            rows_out.append(annotated)
            if not is_ex:
                active_weights.append(float(row.get("contribution") or 0.0))
        # Re-apply diminishing returns over the active (non-excluded) set so
        # exclusions reshape raw the same way analyze_deck did (top 5 full).
        raw[cat] = diminishing_sum(active_weights) if active_weights else 0.0
        contribs[cat] = rows_out
        touched = bool(
            excl_ids
            & {str(r.get("oracle_id") or "") for r in rows_in if r.get("oracle_id")}
        ) or manual_added
        if touched:
            adjusted.append(cat)

    combo_excl = excl.get("combo", set())
    combo_details_out: list[dict[str, Any]] = []
    combo_raw = 0.0
    combo_contrib_rows: list[dict[str, Any]] = []
    for detail in analysis.combo_details or []:
        vid = str(detail.get("variant_id") or "")
        is_ex = bool(vid and vid in combo_excl)
        annotated = dict(detail)
        annotated["excluded"] = is_ex
        combo_details_out.append(annotated)
        weight = float(detail.get("weight") or 0.0)
        if not is_ex:
            combo_raw += weight
        first_piece = (detail.get("card_rows") or [{}])[0]
        combo_contrib_rows.append(
            {
                "name": detail.get("produces") or "Combo",
                "qty": detail.get("n_pieces") or detail.get("n_cards") or 0,
                "tags": [
                    f"MV {float(detail.get('total_mv') or 0):.1f}",
                    f"bracket {detail.get('bracketTag')}",
                ],
                "contribution": weight,
                "image": first_piece.get("image"),
                "image_normal": first_piece.get("image_normal"),
                "image_large": first_piece.get("image_large"),
                "combo": annotated,
                "oracle_id": vid,  # exclusion id for combo rows
                "variant_id": vid,
                "excluded": is_ex,
            }
        )
    raw["combo"] = combo_raw
    contribs["combo"] = combo_contrib_rows
    if combo_excl & {
        str(d.get("variant_id") or "") for d in (analysis.combo_details or [])
    }:
        adjusted.append("combo")

    for cat in CATEGORY_ORDER:
        raw.setdefault(cat, float(analysis.raw_scores.get(cat, 0.0)))
        contribs.setdefault(cat, list(analysis.category_contributions.get(cat) or []))

    return raw, contribs, combo_details_out, adjusted


def commander_oracle_id_set(
    resolved: dict[str, dict[str, Any]], commanders: list[str]
) -> set[str]:
    """Oracle ids for commanders (partners/backgrounds + DFC face ids when present)."""
    out: set[str] = set()
    for cname in commanders or []:
        doc = resolved.get(cname) or {}
        oid = doc.get("oracle_id")
        if oid:
            out.add(str(oid))
        for face in doc.get("card_faces") or []:
            if not isinstance(face, dict):
                continue
            foid = face.get("oracle_id") or face.get("oracleId")
            if foid:
                out.add(str(foid))
    return out


def _combo_cfg() -> dict[str, Any]:
    return dict((load_weights().get("combo") or {}))


def combo_piece_weight(
    n_cards: int,
    total_mv: float,
    *,
    popularity: float = 0.0,
    bracket_tag: str | None = None,
    produces: list[Any] | None = None,
    mv_k: float | None = None,
    apply_tier: bool = True,
) -> float:
    """Weight one contained combo by compactness + cheapness + result tier.

    ``n_cards`` is the *weighting* piece count: non-commander cards only.
    Floor ``n_eff = max(n, 2)`` so a commander + 1 other card does not explode
    to (2/1)^2.5 and cannot outrank a true 2-card non-commander package on
    compactness alone (commander MV still lands in ``total_mv``).

    MV decay uses ``combo.mv_k`` from weights.yaml (Phase-1 default 0.22).
    When ``apply_tier``, multiply by the max result-tier among ``produces``.
    """
    cfg = _combo_cfg()
    k = float(cfg.get("mv_k", 0.22) if mv_k is None else mv_k)
    n_eff = max(int(n_cards), 2)
    mv = max(float(total_mv), 0.0)
    compact = (2.0 / n_eff) ** 2.5
    cheap = math.exp(-k * mv)
    bracket = BRACKET_SCORE.get(str(bracket_tag or ""), 0.6)
    pop = 1.0 + math.log1p(max(popularity, 0.0))
    base = compact * cheap * bracket * pop
    if not apply_tier:
        return float(base)
    tier = result_tier_for_produces(
        produces, tier_mult=(cfg.get("tier_mult") or None)
    )
    return float(base) * float(tier.get("tier_mult") or 1.0)


def combo_absolute_score(raw: float, *, mm_k: float | None = None) -> float:
    """Map combo raw → 0–100 via Michaelis–Menten (pod-independent)."""
    cfg = _combo_cfg()
    k = float(cfg.get("mm_k", 2.0) if mm_k is None else mm_k)
    r = max(float(raw), 0.0)
    if k <= 0:
        return 100.0 if r > 0 else 0.0
    return 100.0 * r / (r + k)


def combo_weight_sanity_examples() -> dict[str, dict[str, float]]:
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


def _img(uris: dict[str, Any] | None, *keys: str) -> str | None:
    uris = uris or {}
    for k in keys:
        if uris.get(k):
            return str(uris[k])
    return None


def _doc_image_uris(doc: dict[str, Any] | None) -> dict[str, Any]:
    """Front-face Scryfall image_uris (top-level, else card_faces[0] for DFCs)."""
    doc = doc or {}
    uris = doc.get("image_uris") or {}
    if uris:
        return dict(uris)
    faces = doc.get("card_faces") or []
    if faces and isinstance(faces[0], dict):
        face_uris = faces[0].get("image_uris") or {}
        if face_uris:
            return dict(face_uris)
    return {}


_SCRYFALL_SIZE_RE = re.compile(
    r"/(?:small|normal|large|png|art_crop|border_crop)/"
)


def scryfall_size_url(url: str | None, size: str) -> str:
    """Rewrite a Scryfall CDN URL to another size bucket (e.g. normal → large)."""
    if not url or not size:
        return ""
    return _SCRYFALL_SIZE_RE.sub(f"/{size}/", str(url), count=1)


def _card_image_fields(doc: dict[str, Any] | None) -> dict[str, str | None]:
    """small / normal / large URLs for tiles, tips, and retina srcset."""
    uris = _doc_image_uris(doc)
    small = _img(uris, "small", "normal", "large")
    normal = _img(uris, "normal", "large", "small")
    large = _img(uris, "large", "normal", "small")
    return {
        "image": small,
        "image_normal": normal,
        "image_large": large,
    }


def _face_payload(face: dict[str, Any]) -> dict[str, Any]:
    power = face.get("power")
    toughness = face.get("toughness")
    loyalty = face.get("loyalty")
    pt = ""
    if power is not None and toughness is not None and str(power) != "" and str(toughness) != "":
        pt = f"{power}/{toughness}"
    return {
        "name": face.get("name") or "",
        "mana_cost": face.get("mana_cost") or "",
        "type_line": face.get("type_line") or "",
        "oracle_text": face.get("oracle_text") or "",
        "power": power,
        "toughness": toughness,
        "loyalty": loyalty,
        "pt": pt,
    }


def commander_oracle_from_doc(doc: dict[str, Any], *, fallback_name: str = "") -> dict[str, Any]:
    """Build display payload for one commander, including DFC faces when present."""
    faces_raw = [
        f for f in (doc.get("card_faces") or []) if isinstance(f, dict)
    ]
    # Prefer gameplay faces (skip empty art_series stubs).
    face_payloads = [
        _face_payload(f)
        for f in faces_raw
        if (f.get("oracle_text") or f.get("type_line") or f.get("mana_cost"))
    ]
    if not face_payloads:
        face_payloads = [
            _face_payload(
                {
                    "name": doc.get("name") or fallback_name,
                    "mana_cost": doc.get("mana_cost") or "",
                    "type_line": doc.get("type_line") or "",
                    "oracle_text": doc.get("oracle_text") or "",
                    "power": doc.get("power"),
                    "toughness": doc.get("toughness"),
                    "loyalty": doc.get("loyalty"),
                }
            )
        ]
    return {
        "name": doc.get("name") or fallback_name,
        "layout": doc.get("layout") or "",
        "faces": face_payloads,
    }


def analyze_deck(deck: ParsedDeck) -> DeckAnalysis:
    analysis = DeckAnalysis(deck=deck)
    analysis.deck_key = deck_content_key(deck)
    analysis.formula_version = FORMULA_VERSION
    analysis.notes.extend(list(deck.notes))

    names = deck.all_names
    resolved = resolve_card_names(names)
    analysis.resolved = resolved
    analysis.unresolved = [n for n in names if n not in resolved]
    if analysis.unresolved:
        analysis.notes.append(
            f"{len(analysis.unresolved)} card name(s) not found in `cards`."
        )

    # Physical card counts: commanders (1 each) + mainboard quantities.
    name_qty: dict[str, int] = {c: 1 for c in deck.commanders}
    for cname, qty in deck.cards.items():
        name_qty[cname] = name_qty.get(cname, 0) + int(qty)

    total_cards = len(deck.commanders) + deck.total_main_cards
    analysis.name_quantities = dict(name_qty)
    analysis.total_cards = total_cards

    oracle_ids: list[str] = []
    seen: set[str] = set()
    cmcs: list[float] = []
    colors: set[str] = set()
    oid_to_input_name: dict[str, str] = {}
    oid_to_qty: dict[str, int] = {}
    resolved_copies = 0

    def absorb(name: str, qty: int = 1) -> None:
        nonlocal resolved_copies
        doc = resolved.get(name)
        if not doc:
            return
        resolved_copies += max(qty, 1)
        oid = doc.get("oracle_id")
        if oid:
            oid_to_input_name.setdefault(oid, doc.get("name") or name)
            oid_to_qty[oid] = oid_to_qty.get(oid, 0) + max(qty, 1)
            if oid not in seen:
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
    analysis.unique_resolved = len(oracle_ids)
    analysis.resolved_copies = resolved_copies
    analysis.color_identity = sorted(colors)
    analysis.avg_cmc = (sum(cmcs) / len(cmcs)) if cmcs else None

    # Quantity labels for UI (Forest ×8), commanders first then high qty.
    labels: list[str] = []
    for cname in deck.commanders:
        q = 1
        labels.append(cname if q == 1 else f"{cname} ×{q}")
    for cname, qty in sorted(
        deck.cards.items(), key=lambda kv: (-kv[1], kv[0].lower())
    ):
        labels.append(cname if qty == 1 else f"{cname} ×{qty}")
    analysis.quantity_labels = labels

    analysis.commander_images = []
    analysis.commander_image_meta = []
    analysis.commander_oracle = []
    for cname in deck.commanders:
        doc = resolved.get(cname) or {}
        uris = _doc_image_uris(doc)
        # Banner uses art_crop (illustration only). Full card for tips/fallback.
        art = _img(uris, "art_crop", "normal", "large")
        if art:
            analysis.commander_images.append(art)
            analysis.commander_image_meta.append(
                {
                    "name": cname,
                    "art": art,
                    "full": _img(uris, "normal", "large", "art_crop") or art,
                    "thumb": _img(uris, "normal", "small", "art_crop") or art,
                    "large": _img(uris, "large", "normal", "art_crop") or art,
                }
            )
        if doc:
            analysis.commander_oracle.append(
                commander_oracle_from_doc(doc, fallback_name=cname)
            )
        else:
            analysis.commander_oracle.append(
                {
                    "name": cname,
                    "layout": "",
                    "faces": [
                        {
                            "name": cname,
                            "mana_cost": "",
                            "type_line": "",
                            "oracle_text": "Commander card not found in `cards`.",
                            "power": None,
                            "toughness": None,
                            "loyalty": None,
                            "pt": "",
                        }
                    ],
                }
            )

    # tag_slug -> set(oracle_id)
    tag_map = tag_counts_for_oracle_ids(oracle_ids)
    tagging_weights = tagging_weights_for_oracle_ids(oracle_ids)
    commander_oids = commander_oracle_id_set(resolved, deck.commanders)

    # oracle -> {category -> set(slugs)}
    oid_cat_tags: dict[str, dict[str, set[str]]] = {oid: {} for oid in oracle_ids}
    for slug, oids in tag_map.items():
        for cat in slug_categories(slug):
            for oid in oids:
                oid_cat_tags.setdefault(oid, {}).setdefault(cat, set()).add(slug)

    # Oracle-text fallback: fill categories the Tagger missed (e.g. burn-any
    # ETB damage never tagged burn-player; untagged Torbran-style amplifiers).
    # Only fill empty category membership — do not override existing tag hits.
    for name, doc in (resolved or {}).items():
        oid = str(doc.get("oracle_id") or "")
        if not oid or oid not in oid_cat_tags:
            continue
        for cat, synth_tags in oracle_categories_for_card(doc).items():
            if CATEGORY_DEFS.get(cat, {}).get("computed"):
                continue
            have = oid_cat_tags.setdefault(oid, {}).setdefault(cat, set())
            if not have and synth_tags:
                have.update(synth_tags)

    cat_oracles: dict[str, set[str]] = {
        k: set() for k in CATEGORY_DEFS if not CATEGORY_DEFS[k].get("computed")
    }
    for oid, catmap in oid_cat_tags.items():
        for cat in catmap:
            if catmap[cat]:
                cat_oracles[cat].add(oid)

    raw: dict[str, float] = {}
    cat_cards: dict[str, list[str]] = {}
    contributions: dict[str, list[dict[str, Any]]] = {
        k: [] for k in CATEGORY_DEFS if not CATEGORY_DEFS[k].get("computed")
    }

    for cat, oids in cat_oracles.items():
        rows: list[dict[str, Any]] = []
        for oid in oids:
            name = oid_to_input_name.get(oid, oid)
            tags = sorted(oid_cat_tags.get(oid, {}).get(cat, set()))
            doc = next(
                (resolved[n] for n in resolved if resolved[n].get("oracle_id") == oid),
                {},
            )
            tw_map = tagging_weights.get(str(oid)) or {}
            tag_w = [tw_map[t] for t in tags if t in tw_map]
            imgs = _card_image_fields(doc)
            rows.append(
                {
                    "name": name,
                    "qty": oid_to_qty.get(oid, 1),
                    "oracle_id": oid,
                    "tags": tags,
                    "tag_weights": tag_w,
                    "cmc": (doc or {}).get("cmc"),
                    "is_commander": str(oid) in commander_oids,
                    "game_changer": bool((doc or {}).get("game_changer")),
                    "image": imgs["image"],
                    "image_normal": imgs["image_normal"],
                    "image_large": imgs["image_large"],
                    "mana_cost": (doc or {}).get("mana_cost") or "",
                    "type_line": (doc or {}).get("type_line") or "",
                    "oracle_text": (doc or {}).get("oracle_text") or "",
                }
            )
        cat_raw, scored_rows = score_category_rows(rows, category=cat)
        raw[cat] = float(cat_raw)
        contributions[cat] = scored_rows
        cat_cards[cat] = [r["name"] for r in scored_rows]

    raw_combos = find_combos_in_deck(oracle_ids, max_pieces=5, min_pieces=2, limit=60)
    # Defense in depth: reject 1-card engines, unresolved pieces, off-identity lines.
    combos = filter_combos_for_deck(
        raw_combos,
        deck_oracle_ids=oracle_ids,
        deck_color_identity=analysis.color_identity,
    )
    analysis.combos = combos

    combo_oids: list[str] = []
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
        piece_rows = []
        total_mv = 0.0
        n_commander = 0
        missing_cmc = 0
        for c in combo.get("cards") or []:
            oid = c.get("oracleId")
            cname = c.get("name") or "?"
            mv = cmc_map.get(oid) if oid else None
            if mv is None:
                missing_cmc += 1
                mv_val = 3.0
            else:
                mv_val = float(mv)
            # Commander MV still counts even though the commander is excluded from n.
            total_mv += mv_val
            is_cmd = bool(oid and str(oid) in commander_oids)
            if is_cmd:
                n_commander += 1
            doc = next(
                (
                    resolved[n]
                    for n in resolved
                    if oid and resolved[n].get("oracle_id") == oid
                ),
                {},
            )
            imgs = _card_image_fields(doc)
            piece_rows.append(
                {
                    "name": cname,
                    "oracle_id": oid,
                    "cmc": mv_val,
                    "is_commander": is_cmd,
                    "image": imgs["image"],
                    "image_normal": imgs["image_normal"],
                    "image_large": imgs["image_large"],
                    "mana_cost": (doc or {}).get("mana_cost") or "",
                    "type_line": (doc or {}).get("type_line") or "",
                    "oracle_text": (doc or {}).get("oracle_text") or "",
                }
            )

        # Weighting n = non-commander pieces; validity still used total pieces >= 2.
        n_non_commander = max(pieces - n_commander, 0)
        n_eff = max(n_non_commander, 2)
        produces = list(combo.get("produces") or [])
        cfg = _combo_cfg()
        tier_info = result_tier_for_produces(
            produces, tier_mult=(cfg.get("tier_mult") or None)
        )
        w = combo_piece_weight(
            n_non_commander,
            total_mv,
            popularity=float(combo.get("popularity") or 0),
            bracket_tag=str(combo.get("bracketTag") or ""),
            produces=produces,
        )
        combo_score += w
        label = produces[0] if produces else "combo"
        card_names = ", ".join(p["name"] for p in piece_rows)
        combo_names.append(f"{label} ({card_names})")
        combo_details.append(
            {
                "produces": label,
                "produces_all": produces,
                "cards": card_names,
                "card_names": [p["name"] for p in piece_rows],
                "card_rows": piece_rows,
                # n_cards = non-commander count used for weighting (before floor).
                "n_cards": n_non_commander,
                "n_pieces": pieces,
                "n_commanders": n_commander,
                "n_eff": n_eff,
                "includes_commander": n_commander > 0,
                "total_mv": total_mv,
                "weight": w,
                "contribution": w,
                "tier": tier_info.get("tier"),
                "tier_mult": tier_info.get("tier_mult"),
                "bracketTag": combo.get("bracketTag"),
                "popularity": combo.get("popularity"),
                "variant_id": str(combo.get("_id") or ""),
                "identity": combo.get("identity") or "",
            }
        )

    combo_details.sort(key=lambda r: -r["weight"])
    raw["combo"] = combo_score
    cat_cards["combo"] = [f"{c['produces']} ({c['cards']})" for c in combo_details[:12]]
    contributions["combo"] = [
        {
            "name": c["produces"],
            "qty": c["n_cards"],
            "tags": [f"MV {c['total_mv']:.1f}", f"bracket {c.get('bracketTag')}"],
            "contribution": c["weight"],
            "image": (c["card_rows"][0]["image"] if c["card_rows"] else None),
            "combo": c,
        }
        for c in combo_details
    ]
    analysis.combo_details = combo_details

    for key in CATEGORY_DEFS:
        raw.setdefault(key, 0.0)
        cat_cards.setdefault(key, [])
        contributions.setdefault(key, [])

    analysis.raw_scores = raw
    analysis.category_cards = cat_cards
    analysis.category_contributions = contributions
    return analysis


def _share_of_leader(values: list[float]) -> list[float]:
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

        mult = {c: 1.0 for c in CATEGORY_ORDER}
        mult["board_wipes"] = _clamp(1.0 + 0.25 * go_wide, MULT_LO, MULT_HI)
        mult["removal"] = _clamp(1.0 + 0.15 * go_wide + 0.10 * combo, MULT_LO, MULT_HI)
        mult["interaction"] = _clamp(1.0 + 0.25 * combo, MULT_LO, MULT_HI)
        mult["protection"] = _clamp(1.0 + 0.20 * combo, MULT_LO, MULT_HI)
        mult["silence_flash"] = _clamp(1.0 + 0.25 * combo, MULT_LO, MULT_HI)
        mult["recursion"] = _clamp(1.0 + 0.20 * wipes + 0.15 * removal, MULT_LO, MULT_HI)
        # Stax is only valuable vs combo — no ramp (or other) contribution.
        mult["stax"] = _clamp(1.0 + 0.25 * combo, MULT_LO, MULT_HI)
        out.append(mult)
    return out


def relative_pod_scores(
    analyses: list[DeckAnalysis],
    *,
    weights: dict[str, float] | None = None,
    exclusions_by_deck: Mapping[str, Mapping[str, Collection[str]]] | None = None,
    inclusions_by_deck: Mapping[str, Mapping[str, Collection[str]]] | None = None,
) -> list[dict[str, Any]]:
    """Share-of-leader pod scores.

    ``exclusions_by_deck`` / ``inclusions_by_deck`` map
    ``deck_key → category → oracle_id|variant_id`` sets.
    Overrides are applied here (not inside ``analyze_deck``) so Mongo analysis can
    stay cached on deck content alone; pass ``freeze_exclusions`` /
    ``freeze_inclusions`` into any cache key that wraps this function.
    """
    if not analyses:
        return []

    cats = list(CATEGORY_ORDER)
    wmap = dict(CATEGORY_WEIGHTS)
    if weights:
        for k, v in weights.items():
            if k in wmap:
                wmap[k] = float(v)

    excl_norm = _normalize_exclusions(exclusions_by_deck)
    incl_norm = _normalize_exclusions(inclusions_by_deck)

    effective: list[dict[str, Any]] = []
    for analysis in analyses:
        key = analysis.deck_key or deck_content_key(analysis.deck)
        raw, contribs, combo_details, adjusted_cats = apply_exclusions_to_analysis(
            analysis, excl_norm.get(key), incl_norm.get(key)
        )
        effective.append(
            {
                "analysis": analysis,
                "deck_key": key,
                "raw": raw,
                "contribs": contribs,
                "combo_details": combo_details,
                "adjusted_cats": adjusted_cats,
                "exclusion_count": sum(
                    len(ids) for ids in excl_norm.get(key, {}).values()
                ),
            }
        )

    base_by_deck: list[dict[str, float]] = [{} for _ in effective]
    for cat in cats:
        vals = [float(e["raw"].get(cat, 0.0)) for e in effective]
        if cat == "combo":
            # Absolute Michaelis–Menten scale — not share-of-pod-leader.
            for i, raw_v in enumerate(vals):
                base_by_deck[i][cat] = combo_absolute_score(raw_v)
        else:
            shares = _share_of_leader(vals)
            for i, s in enumerate(shares):
                base_by_deck[i][cat] = s * 100.0

    # Stax / interaction pressure still reads opponents' combo *scores* (absolute).
    mults = opponent_multipliers(base_by_deck)

    results: list[dict[str, Any]] = []
    for i, packed in enumerate(effective):
        analysis: DeckAnalysis = packed["analysis"]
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
        if packed["adjusted_cats"]:
            reasons.append(
                "Tagger exclusions applied: "
                + ", ".join(CATEGORY_LABELS[c] for c in packed["adjusted_cats"])
            )
        if analysis.combos:
            reasons.append(f"{len(analysis.combos)} contained combo variant(s) found.")
        if analysis.unresolved:
            reasons.append(f"{len(analysis.unresolved)} unresolved card name(s).")

        results.append(
            {
                "name": analysis.deck.name,
                "deck_key": packed["deck_key"],
                "commanders": analysis.deck.commanders,
                "overall": overall,
                "category_scores": adjusted,
                "category_scores_base": base,
                "opponent_multipliers": mult,
                "raw": dict(packed["raw"]),
                "raw_unadjusted": dict(analysis.raw_scores),
                "category_cards": analysis.category_cards,
                "category_contributions": packed["contribs"],
                "combos": analysis.combos,
                "combo_details": packed["combo_details"],
                "adjusted_categories": list(packed["adjusted_cats"]),
                "exclusion_count": int(packed["exclusion_count"]),
                "unresolved": analysis.unresolved,
                "color_identity": analysis.color_identity,
                "avg_cmc": analysis.avg_cmc,
                "card_count": analysis.total_cards,
                "resolved_count": analysis.unique_resolved,
                "resolved_copies": analysis.resolved_copies,
                "unique_resolved": analysis.unique_resolved,
                "quantity_labels": analysis.quantity_labels,
                "name_quantities": analysis.name_quantities,
                "commander_images": analysis.commander_images,
                "commander_image_meta": analysis.commander_image_meta,
                "commander_oracle": analysis.commander_oracle,
                "reasons": reasons,
                "notes": analysis.notes,
                "weights_used": {c: wmap[c] for c in cats},
            }
        )
    results.sort(key=lambda d: d["overall"], reverse=True)
    return results
