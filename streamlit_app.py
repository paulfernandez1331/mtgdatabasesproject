"""Commander pod strength rater — Streamlit dashboard entrypoint."""

from __future__ import annotations

import traceback

import pandas as pd
import streamlit as st

from mtg_app.categories import CATEGORY_LABELS, CATEGORY_ORDER, CATEGORY_WEIGHTS
from mtg_app.db import ConfigError, get_db
from mtg_app.deck_import import ImportError_, deck_from_input
from mtg_app.samples import sample_meta, sample_names, sample_text
from mtg_app.scoring import analyze_deck, relative_pod_scores

st.set_page_config(
    page_title="Commander pod rater",
    page_icon=":material/swords:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

DECK_COLORS = ["#2DD4BF", "#F59E0B", "#38BDF8", "#F472B6", "#A3E635", "#FB7185"]
CAT_ORDER = list(CATEGORY_ORDER)
CAT_LABELS_ORDERED = [CATEGORY_LABELS[k] for k in CAT_ORDER]
DEFAULT_WEIGHTS = {k: float(CATEGORY_WEIGHTS[k]) for k in CAT_ORDER}
SOURCE_OPTIONS = ["Sample", "Paste", "Link"]
SOURCE_TO_MODE = {
    "Sample": "sample",
    "Paste": "paste",
    "Link": "url",
}


def _inject_css() -> None:
    st.html(
        """
<style>
:root {
  --panel: rgba(21, 27, 36, 0.82);
  --panel-solid: #151B24;
  --panel-border: rgba(36, 48, 65, 0.95);
  --ink: #E8EEF6;
  --muted: #94A3B8;
  --accent: #2DD4BF;
  --glow: rgba(45, 212, 191, 0.18);
  --danger: #F87171;
  --warn: #FBBF24;
  --ok: #34D399;
  --radius: 16px;
  --shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
}
.stApp {
  background:
    radial-gradient(1100px 520px at 8% -12%, rgba(45, 212, 191, 0.16), transparent 55%),
    radial-gradient(900px 420px at 100% 0%, rgba(56, 189, 248, 0.10), transparent 48%),
    radial-gradient(700px 380px at 70% 110%, rgba(244, 114, 182, 0.08), transparent 50%),
    #0B0F14;
}
[data-testid="stHeader"] { background: transparent; }
div[data-testid="stToolbar"] { display: none; }

.top-bar {
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
  padding: 0.35rem 0 0.85rem; margin-bottom: 0.25rem;
}
.top-bar .brand {
  display: flex; align-items: baseline; gap: 0.75rem; flex-wrap: wrap;
}
.top-bar .brand h1 {
  font-family: Fraunces, serif; font-size: 1.85rem; font-weight: 700;
  margin: 0; letter-spacing: -0.02em; color: var(--ink);
}
.top-bar .brand .tagline {
  color: var(--muted); font-size: 0.92rem; font-weight: 500;
}
.status-chip {
  display: inline-flex; align-items: center; gap: 0.35rem;
  padding: 0.28rem 0.7rem; border-radius: 999px;
  border: 1px solid var(--panel-border);
  background: rgba(21, 27, 36, 0.9);
  color: var(--muted); font-size: 0.78rem; font-weight: 600;
}
.status-chip.ok { color: var(--ok); border-color: rgba(52, 211, 153, 0.35); }
.status-chip.warn { color: var(--warn); border-color: rgba(251, 191, 36, 0.35); }

.glass-panel {
  border: 1px solid var(--panel-border);
  border-radius: var(--radius);
  background: linear-gradient(165deg, rgba(26, 34, 46, 0.92), rgba(15, 20, 28, 0.88));
  box-shadow: var(--shadow);
  padding: 0.95rem 1.05rem;
  backdrop-filter: blur(12px);
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}
.glass-panel:hover {
  border-color: rgba(45, 212, 191, 0.28);
  box-shadow: 0 22px 48px rgba(0, 0, 0, 0.42), 0 0 0 1px rgba(45, 212, 191, 0.08);
}
.panel-title {
  font-family: Fraunces, serif; font-size: 1.05rem; font-weight: 700;
  margin: 0 0 0.35rem; color: var(--ink);
}
.panel-caption { color: var(--muted); font-size: 0.85rem; margin: 0 0 0.75rem; }

.deck-slot {
  border: 1px solid var(--panel-border);
  border-radius: 14px;
  background: linear-gradient(180deg, rgba(26, 34, 46, 0.95), rgba(17, 22, 30, 0.9));
  padding: 0.85rem 0.9rem 0.95rem;
  height: 100%;
  position: relative;
  overflow: hidden;
}
.deck-slot::before {
  content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
  background: var(--slot-accent, var(--accent));
}
.deck-slot .slot-head {
  display: flex; justify-content: space-between; align-items: center;
  gap: 0.5rem; margin-bottom: 0.55rem;
}
.deck-slot .slot-title {
  font-weight: 700; font-size: 0.95rem; color: var(--ink);
}
.chip-row { display: flex; flex-wrap: wrap; gap: 0.3rem; margin-top: 0.55rem; }
.mini-chip {
  font-size: 0.72rem; font-weight: 700; letter-spacing: 0.02em;
  padding: 0.18rem 0.48rem; border-radius: 999px;
  border: 1px solid var(--panel-border); color: var(--muted);
  background: rgba(11, 15, 20, 0.55);
}
.mini-chip.ok { color: var(--ok); border-color: rgba(52, 211, 153, 0.4); }
.mini-chip.warn { color: var(--warn); border-color: rgba(251, 191, 36, 0.4); }
.mini-chip.bad { color: var(--danger); border-color: rgba(248, 113, 113, 0.4); }

.builder-strip {
  display: flex; align-items: center; justify-content: space-between; gap: 1rem;
  flex-wrap: wrap;
  border: 1px solid var(--panel-border);
  border-radius: 14px;
  padding: 0.7rem 1rem;
  background: rgba(21, 27, 36, 0.75);
  margin-bottom: 0.85rem;
}
.builder-strip .strip-meta { color: var(--muted); font-size: 0.88rem; }
.builder-strip strong { color: var(--ink); }

.score-card { border: none; border-radius: 16px; padding: 0; background: transparent; }
.deck-banner {
  position: relative; width: 100%; aspect-ratio: 16 / 10;
  border-radius: 16px; overflow: hidden;
  box-shadow: 0 14px 36px rgba(0, 0, 0, 0.45);
  border: 1px solid rgba(36, 48, 65, 0.95);
  background: #0B0F14;
  transition: transform 0.22s ease, box-shadow 0.22s ease, border-color 0.22s ease;
}
.deck-banner:hover {
  transform: translateY(-3px);
  box-shadow: 0 20px 44px rgba(0, 0, 0, 0.55), 0 0 0 1px color-mix(in srgb, var(--accent) 45%, transparent);
  border-color: color-mix(in srgb, var(--accent) 55%, #243041);
}
.deck-banner.selected {
  border-color: color-mix(in srgb, var(--accent) 70%, #fff);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 55%, transparent), 0 18px 40px rgba(0,0,0,0.5);
}
.deck-banner.detail { aspect-ratio: 21 / 9; margin-bottom: 0.75rem; }
.deck-banner.compact { aspect-ratio: 16 / 9; }
.deck-banner.compact .deck-banner-text .score { font-size: 2.15rem; }
.deck-banner.compact .deck-banner-text .name { font-size: 0.92rem; }
.deck-banner.compact .deck-banner-text { padding: 0.55rem 0.75rem 0.65rem; }
.vs-row {
  display: flex; flex-wrap: wrap; gap: 0.25rem; align-items: center;
  max-height: 2.6rem; overflow: hidden;
}
.deck-banner-bg {
  position: absolute; inset: -12%;
  background-size: cover; background-position: center 28%;
  filter: blur(22px) saturate(1.1) brightness(0.42);
  transform: scale(1.08);
}
.deck-banner-arts { position: absolute; inset: 0; }
.deck-banner-art {
  position: absolute; inset: 0;
  background-size: cover; background-position: center 28%; background-repeat: no-repeat;
}
.deck-banner-art.partner-a { clip-path: polygon(0 0, 62% 0, 38% 100%, 0 100%); }
.deck-banner-art.partner-b { clip-path: polygon(62% 0, 100% 0, 100% 100%, 38% 100%); }
.deck-banner-seam {
  position: absolute; inset: 0;
  background: linear-gradient(115deg, transparent 44%, rgba(255,255,255,0.18) 49.5%, rgba(0,0,0,0.22) 50.5%, transparent 56%);
  pointer-events: none; opacity: 0.9;
}
.deck-banner-overlay {
  position: absolute; inset: 0;
  background:
    linear-gradient(180deg, rgba(0,0,0,0.18) 0%, rgba(0,0,0,0.10) 35%, rgba(0,0,0,0.82) 100%),
    linear-gradient(90deg, rgba(0,0,0,0.28) 0%, transparent 35%, transparent 65%, rgba(0,0,0,0.22) 100%);
  pointer-events: none;
}
.deck-banner-accent {
  position: absolute; left: 0; top: 0; bottom: 0; width: 5px;
  background: var(--accent, #2DD4BF);
}
.deck-banner-text {
  position: absolute; left: 0; right: 0; bottom: 0;
  padding: 0.85rem 1rem 0.95rem; color: #f8fafc;
  text-shadow: 0 1px 3px rgba(0,0,0,0.65);
}
.deck-banner-text .rank {
  font-size: 0.72rem; letter-spacing: 0.1em; text-transform: uppercase;
  font-weight: 700; opacity: 0.92; margin: 0 0 0.15rem;
}
.deck-banner-text .score {
  font-family: Fraunces, serif; font-size: 2.7rem; line-height: 1;
  font-weight: 700; margin: 0 0 0.25rem;
}
.deck-banner.detail .deck-banner-text .score { font-size: 3.05rem; }
.deck-banner-text .name { font-size: 1.02rem; font-weight: 700; margin: 0; line-height: 1.2; }
.deck-banner-text .cmd { font-size: 0.86rem; opacity: 0.92; margin: 0.15rem 0 0; }
.score-card .below { padding: 0.55rem 0.1rem 0.05rem; }

.contrib-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(148px, 1fr));
  gap: 0.7rem;
  position: relative;
}
.contrib-card {
  position: relative;
  border: 1px solid var(--panel-border);
  border-radius: 14px;
  background: linear-gradient(165deg, rgba(26, 34, 46, 0.96), rgba(15, 20, 28, 0.92));
  overflow: hidden;
  cursor: default;
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}
.contrib-card:hover {
  transform: translateY(-2px);
  border-color: rgba(45, 212, 191, 0.45);
  box-shadow: 0 12px 28px rgba(0,0,0,0.35);
}
.contrib-card .thumb-wrap {
  aspect-ratio: 5 / 3.5; overflow: hidden; background: #0B0F14;
}
.contrib-card img.contrib-thumb {
  width: 100%; height: 100%; object-fit: cover; display: block;
  border: none; border-radius: 0;
}
.contrib-card .meta { padding: 0.55rem 0.65rem 0.7rem; min-width: 0; }
.contrib-card .meta strong {
  display: block; font-size: 0.86rem; line-height: 1.25; color: var(--ink);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.contrib-card .meta .tags {
  color: var(--muted); font-size: 0.72rem; margin-top: 0.25rem;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.combo-piece {
  position: relative; display: block; width: 100%;
  border: 1px solid var(--panel-border); border-radius: 12px;
  background: rgba(15, 20, 28, 0.9); overflow: hidden;
  transition: transform 0.18s ease, border-color 0.18s ease;
}
.combo-piece:hover { transform: translateY(-2px); border-color: rgba(45, 212, 191, 0.4); }
.combo-piece img.contrib-thumb {
  width: 100%; height: auto; border-radius: 0; border: none; display: block;
}
.combo-piece .meta {
  margin: 0; padding: 0.4rem 0.5rem 0.55rem; font-size: 0.78rem; color: var(--muted);
}

.card-tip {
  display: none; position: fixed; z-index: 2000000;
  width: min(420px, calc(100vw - 24px));
  max-height: min(70vh, 560px); overflow: auto;
  padding: 0.75rem; border-radius: 14px;
  border: 1px solid #334155;
  background: linear-gradient(160deg, #1A222E 0%, #0F141C 100%);
  box-shadow: 0 22px 48px rgba(0, 0, 0, 0.55);
  pointer-events: none;
}
.card-tip.is-visible { display: flex; gap: 0.75rem; align-items: flex-start; }
.card-tip img {
  width: 168px; max-width: 42%; height: auto; border-radius: 10px;
  border: 1px solid #334155; flex-shrink: 0; background: #0B0F14;
}
.card-tip .tip-body { min-width: 0; flex: 1; }
.card-tip .tip-name {
  font-family: Fraunces, serif; font-size: 1.12rem; font-weight: 700;
  color: #F8FAFC; line-height: 1.2; margin: 0 0 0.2rem;
}
.card-tip .tip-cost { font-size: 0.95rem; font-weight: 700; color: #2DD4BF; margin: 0 0 0.25rem; }
.card-tip .tip-type { font-size: 0.86rem; font-weight: 600; color: #CBD5E1; margin: 0 0 0.45rem; }
.card-tip .tip-oracle { font-size: 0.84rem; line-height: 1.35; color: #E2E8F0; white-space: pre-wrap; }

.vs-badge {
  display: inline-block; font-size: 0.74rem; font-weight: 700;
  padding: 0.16rem 0.48rem; border-radius: 999px;
  margin-right: 0.25rem; margin-bottom: 0.2rem;
  border: 1px solid #334155; background: rgba(15, 20, 28, 0.9); color: #CBD5E1;
}
.vs-badge.up { background: rgba(52, 211, 153, 0.15); border-color: rgba(52, 211, 153, 0.45); color: #6EE7B7; }
.vs-badge.down { background: rgba(248, 113, 113, 0.15); border-color: rgba(248, 113, 113, 0.45); color: #FCA5A5; }

.cmd-oracle-wrap { margin: 0.55rem 0 0.85rem; }
.cmd-oracle-wrap .cmd-oracle-label {
  font-size: 0.74rem; letter-spacing: 0.08em; text-transform: uppercase;
  font-weight: 700; color: var(--muted); margin: 0 0 0.45rem;
}
.cmd-oracle-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 0.75rem;
}
.cmd-oracle-card {
  border: 1px solid var(--panel-border); border-radius: 14px;
  background: linear-gradient(165deg, rgba(26, 34, 46, 0.96), rgba(15, 20, 28, 0.92));
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28); overflow: hidden;
}
.cmd-oracle-card .cmd-face {
  padding: 0.85rem 0.95rem 0.95rem; border-top: 1px solid #243041;
}
.cmd-oracle-card .cmd-face:first-child { border-top: none; }
.cmd-face-header { display: flex; justify-content: space-between; gap: 0.75rem; align-items: baseline; }
.cmd-face-name {
  font-family: Fraunces, serif; font-size: 1.12rem; font-weight: 700;
  color: #F8FAFC; line-height: 1.2;
}
.cmd-face-cost { font-size: 0.95rem; font-weight: 700; color: #2DD4BF; white-space: nowrap; }
.cmd-face-type {
  font-size: 0.86rem; font-weight: 600; color: #CBD5E1;
  margin: 0.3rem 0 0.45rem; padding-bottom: 0.35rem; border-bottom: 1px solid #243041;
}
.cmd-face-text { font-size: 0.88rem; line-height: 1.4; color: #E2E8F0; white-space: pre-wrap; }
.cmd-face-pt { margin-top: 0.55rem; text-align: right; font-weight: 700; font-size: 0.95rem; color: #F8FAFC; }
.cmd-face-loyalty { margin-top: 0.55rem; text-align: right; font-weight: 700; font-size: 0.9rem; color: #2DD4BF; }

.empty-state {
  border: 1px dashed rgba(148, 163, 184, 0.35);
  border-radius: 16px; padding: 2.2rem 1.4rem; text-align: center;
  background: rgba(15, 20, 28, 0.45); color: var(--muted);
}
.empty-state h3 {
  font-family: Fraunces, serif; color: var(--ink); margin: 0 0 0.4rem; font-size: 1.35rem;
}
.empty-state p { margin: 0 auto; max-width: 36rem; line-height: 1.45; }

.skeleton-row {
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.85rem; margin: 0.5rem 0 1rem;
}
.skeleton-card {
  height: 168px; border-radius: 16px;
  background: linear-gradient(90deg, #151B24 0%, #1E2734 45%, #151B24 100%);
  background-size: 200% 100%;
  animation: shimmer 1.4s ease-in-out infinite;
  border: 1px solid #243041;
}
@keyframes shimmer {
  0% { background-position: 100% 0; }
  100% { background-position: -100% 0; }
}

@media (max-width: 1100px) {
  .top-bar .brand h1 { font-size: 1.45rem; }
  .deck-banner-text .score { font-size: 2.2rem; }
  .skeleton-row { grid-template-columns: repeat(2, 1fr); }
}
</style>
"""
    )


def _esc(text: object) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _card_tip_markup(card: dict) -> str:
    name = _esc(card.get("name") or "Unknown")
    cost = _esc(card.get("mana_cost") or "—")
    type_line = _esc(card.get("type_line") or "—")
    oracle = _esc(card.get("oracle_text") or "No oracle text.")
    img = _esc(card.get("image_normal") or card.get("image") or "")
    img_tag = (
        f'<img src="{img}" alt="{name}"/>'
        if img
        else (
            '<div style="width:168px;height:234px;background:#151B24;'
            'border-radius:10px;"></div>'
        )
    )
    return (
        f'<div class="card-tip" role="tooltip">'
        f"{img_tag}"
        f'<div class="tip-body">'
        f'<div class="tip-name">{name}</div>'
        f'<div class="tip-cost">{cost}</div>'
        f'<div class="tip-type">{type_line}</div>'
        f'<div class="tip-oracle">{oracle}</div>'
        f"</div></div>"
    )


def _contrib_rows_html(rows: list[dict]) -> str:
    bits = ['<div class="contrib-grid">']
    for row in rows:
        tags = ", ".join(row.get("tags") or []) or "—"
        qty = row.get("qty") or 1
        qty_bit = f" ×{qty}" if qty > 1 else ""
        img = _esc(row.get("image") or "")
        name = _esc(row.get("name") or "")
        img_block = (
            f'<div class="thumb-wrap"><img class="contrib-thumb" src="{img}" alt="{name}"/></div>'
            if img
            else '<div class="thumb-wrap"></div>'
        )
        bits.append(
            f'<div class="contrib-card" data-card-hover="1">'
            f"{img_block}"
            f'<div class="meta"><strong>{name}{qty_bit}</strong>'
            f'<div class="tags">{_esc(tags)} · +{row.get("contribution", 1):.0f}</div></div>'
            f"{_card_tip_markup(row)}"
            f"</div>"
        )
    bits.append("</div>")
    return "".join(bits)


def _combo_piece_html(piece: dict) -> str:
    name = _esc(piece.get("name") or "")
    img = _esc(piece.get("image") or "")
    img_tag = (
        f'<img class="contrib-thumb" src="{img}" alt="{name}"/>' if img else ""
    )
    cmc = piece.get("cmc")
    cmc_bit = f" · CMC {cmc}" if cmc is not None else ""
    return (
        f'<div class="combo-piece" data-card-hover="1">'
        f"{img_tag}"
        f'<div class="meta">{name}{cmc_bit}</div>'
        f"{_card_tip_markup(piece)}"
        f"</div>"
    )


def _commander_oracle_html(d: dict) -> str:
    commanders = d.get("commander_oracle") or []
    if not commanders:
        return ""
    bits = [
        '<div class="cmd-oracle-wrap">',
        '<div class="cmd-oracle-label">Commander text</div>',
        '<div class="cmd-oracle-grid">',
    ]
    for cmd in commanders:
        bits.append('<div class="cmd-oracle-card">')
        faces = cmd.get("faces") or []
        for face in faces:
            name = _esc(face.get("name") or cmd.get("name") or "Commander")
            cost = _esc(face.get("mana_cost") or "")
            type_line = _esc(face.get("type_line") or "—")
            text = _esc(face.get("oracle_text") or "No oracle text.")
            pt = _esc(face.get("pt") or "")
            loyalty = face.get("loyalty")
            cost_html = f'<span class="cmd-face-cost">{cost}</span>' if cost else ""
            pt_html = f'<div class="cmd-face-pt">{pt}</div>' if pt else ""
            loyalty_html = (
                f'<div class="cmd-face-loyalty">Loyalty { _esc(loyalty) }</div>'
                if loyalty not in (None, "")
                else ""
            )
            bits.append(
                f'<div class="cmd-face">'
                f'<div class="cmd-face-header">'
                f'<span class="cmd-face-name">{name}</span>{cost_html}'
                f"</div>"
                f'<div class="cmd-face-type">{type_line}</div>'
                f'<div class="cmd-face-text">{text}</div>'
                f"{pt_html}{loyalty_html}"
                f"</div>"
            )
        bits.append("</div>")
    bits.append("</div></div>")
    return "".join(bits)


def _inject_card_hover_js() -> None:
    st.html(
        """
<script>
(function () {
  if (window.__mtgTipBound) return;
  window.__mtgTipBound = true;
  window.__mtgTipAnchors = window.__mtgTipAnchors || new WeakMap();

  function sidebarRight() {
    const sb = document.querySelector('[data-testid="stSidebar"]');
    if (!sb) return 8;
    const r = sb.getBoundingClientRect();
    return (r.width > 40 && r.right > 0) ? Math.max(8, r.right + 8) : 8;
  }

  window.__mtgPlaceTip = function (anchor, tip) {
    if (!anchor || !tip) return;
    if (tip.parentElement !== document.body) {
      document.body.appendChild(tip);
    }
    window.__mtgTipAnchors.set(tip, anchor);
    tip.classList.add("is-visible");
    tip.style.visibility = "hidden";
    tip.style.display = "flex";
    const pad = 10;
    const rect = anchor.getBoundingClientRect();
    const tw = tip.offsetWidth || 360;
    const th = tip.offsetHeight || 240;
    let left = rect.left + rect.width / 2 - tw / 2;
    let top = rect.top - th - 12;
    const minL = sidebarRight();
    left = Math.max(minL, Math.min(left, window.innerWidth - tw - pad));
    if (top < pad) top = Math.min(rect.bottom + 12, window.innerHeight - th - pad);
    tip.style.left = left + "px";
    tip.style.top = top + "px";
    tip.style.visibility = "visible";
  };

  window.__mtgRestoreTip = function (tip) {
    if (!tip) return;
    tip.classList.remove("is-visible");
    tip.style.display = "none";
    tip.style.visibility = "";
    const anchor = window.__mtgTipAnchors.get(tip);
    if (anchor && tip.parentElement === document.body) {
      anchor.appendChild(tip);
    }
  };

  document.addEventListener("mouseover", function (ev) {
    const anchor = ev.target && ev.target.closest
      ? ev.target.closest("[data-card-hover]")
      : null;
    if (!anchor) return;
    const tip = anchor.querySelector(".card-tip") ||
      (function () {
        const tips = document.body.querySelectorAll(":scope > .card-tip");
        for (let i = 0; i < tips.length; i++) {
          if (window.__mtgTipAnchors.get(tips[i]) === anchor) return tips[i];
        }
        return null;
      })();
    if (!tip) return;
    window.__mtgPlaceTip(anchor, tip);
  }, true);

  document.addEventListener("mousemove", function (ev) {
    const tip = document.querySelector("body > .card-tip.is-visible, .card-tip.is-visible");
    if (!tip) return;
    const anchor = window.__mtgTipAnchors.get(tip);
    if (!anchor || !anchor.contains(ev.target)) return;
    window.__mtgPlaceTip(anchor, tip);
  }, true);

  document.addEventListener("mouseout", function (ev) {
    const anchor = ev.target && ev.target.closest
      ? ev.target.closest("[data-card-hover]")
      : null;
    if (!anchor) return;
    const related = ev.relatedTarget;
    if (related && anchor.contains(related)) return;
    let tip = anchor.querySelector(".card-tip");
    if (!tip) {
      const tips = document.body.querySelectorAll(":scope > .card-tip.is-visible");
      for (let i = 0; i < tips.length; i++) {
        if (window.__mtgTipAnchors.get(tips[i]) === anchor) { tip = tips[i]; break; }
      }
    }
    if (tip) window.__mtgRestoreTip(tip);
  }, true);

  window.addEventListener("resize", function () {
    const tip = document.querySelector("body > .card-tip.is-visible");
    if (!tip) return;
    const anchor = window.__mtgTipAnchors.get(tip);
    if (anchor) window.__mtgPlaceTip(anchor, tip);
  });
})();
</script>
""",
        unsafe_allow_javascript=True,
    )


@st.cache_resource(show_spinner="Connecting to MongoDB…")
def _cached_ping() -> str:
    db = get_db()
    names = db.list_collection_names()
    return ", ".join(sorted(names))


def _chart_text_style() -> dict:
    return {"color": "#CBD5E1", "fontSize": 12, "fontWeight": 600}


def _radar_option(pod: list[dict], colors: list[str]) -> dict:
    indicators = [{"name": CATEGORY_LABELS[c], "max": 100} for c in CAT_ORDER]
    series_data = []
    for i, d in enumerate(pod):
        series_data.append(
            {
                "name": d["name"],
                "value": [round(d["category_scores"][c], 1) for c in CAT_ORDER],
                "areaStyle": {"opacity": 0.14},
                "lineStyle": {"width": 3},
                "itemStyle": {"color": colors[i % len(colors)]},
            }
        )
    return {
        "backgroundColor": "transparent",
        "color": colors,
        "tooltip": {"trigger": "item"},
        "legend": {
            "bottom": 0,
            "textStyle": {**_chart_text_style(), "fontSize": 13},
        },
        "radar": {
            "indicator": indicators,
            "radius": "58%",
            "center": ["50%", "46%"],
            "axisName": {**_chart_text_style(), "fontWeight": 700},
            "splitArea": {
                "areaStyle": {"color": ["rgba(21,27,36,0.35)", "rgba(36,48,65,0.35)"]}
            },
            "axisLine": {"lineStyle": {"color": "#334155"}},
            "splitLine": {"lineStyle": {"color": "#334155"}},
        },
        "series": [{"type": "radar", "data": series_data, "symbolSize": 6}],
    }


def _heatmap_option(pod: list[dict], colors: list[str]) -> dict:
    decks = [d["name"] for d in pod]
    data = []
    for yi, c in enumerate(CAT_ORDER):
        for xi, d in enumerate(pod):
            data.append([xi, yi, round(d["category_scores"][c], 1)])
    return {
        "backgroundColor": "transparent",
        "tooltip": {
            "position": "top",
            "formatter": lambda params=None: None,
        },
        "grid": {"left": 128, "right": 28, "top": 16, "bottom": 48},
        "xAxis": {
            "type": "category",
            "data": decks,
            "splitArea": {"show": True},
            "axisLabel": {
                **_chart_text_style(),
                "interval": 0,
                "rotate": 18 if len(decks) > 3 else 0,
            },
            "axisTick": {"show": False},
            "axisLine": {"lineStyle": {"color": "#334155"}},
        },
        "yAxis": {
            "type": "category",
            "data": CAT_LABELS_ORDERED,
            "inverse": True,
            "axisLabel": {**_chart_text_style(), "fontWeight": 700},
            "axisTick": {"show": False},
            "axisLine": {"show": False},
            "splitArea": {"show": True},
        },
        "visualMap": {
            "min": 0,
            "max": 125,
            "calculable": False,
            "orient": "horizontal",
            "left": "center",
            "bottom": 0,
            "textStyle": _chart_text_style(),
            "inRange": {
                "color": ["#0F172A", "#134E4A", "#14B8A6", "#5EEAD4", "#FDE68A"]
            },
        },
        "series": [
            {
                "type": "heatmap",
                "data": data,
                "label": {
                    "show": True,
                    "color": "#F8FAFC",
                    "fontWeight": 700,
                    "fontSize": 12,
                    # Heatmap data is [x, y, value] — show value only.
                    "formatter": "{@[2]}",
                },
                "itemStyle": {
                    "borderColor": "#0B0F14",
                    "borderWidth": 2,
                    "borderRadius": 4,
                },
                "emphasis": {
                    "itemStyle": {
                        "shadowBlur": 12,
                        "shadowColor": "rgba(45,212,191,0.45)",
                    }
                },
            }
        ],
        # Keep colors list available for legend consistency elsewhere
        "color": colors,
    }


def _per_deck_bars(d: dict, color: str) -> dict:
    rows = [["category", "score"]]
    for c in CAT_ORDER:
        rows.append([CATEGORY_LABELS[c], round(d["category_scores"][c], 1)])
    return {
        "backgroundColor": "transparent",
        "color": [color],
        "dataset": {"source": rows},
        "tooltip": {"trigger": "item", "formatter": "{b}: {c}"},
        "grid": {"left": 150, "right": 56, "top": 8, "bottom": 8},
        "xAxis": {
            "type": "value",
            "max": 125,
            "axisLabel": _chart_text_style(),
            "splitLine": {"lineStyle": {"color": "#243041"}},
        },
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisLabel": {**_chart_text_style(), "fontWeight": 700},
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "series": [
            {
                "type": "bar",
                "encode": {"x": "score", "y": "category"},
                "barMaxWidth": 14,
                "label": {
                    "show": True,
                    "position": "right",
                    "formatter": "{@score}",
                    "fontSize": 12,
                    "fontWeight": 700,
                    "color": "#E8EEF6",
                },
                "itemStyle": {"color": color, "borderRadius": [0, 7, 7, 0]},
            }
        ],
    }


def _commander_arts(d: dict) -> list[dict]:
    metas = list(d.get("commander_image_meta") or [])
    if metas:
        return metas
    imgs = d.get("commander_images") or []
    names = d.get("commanders") or ["Commander"]
    return [
        {"name": names[i] if i < len(names) else "Commander", "art": img}
        for i, img in enumerate(imgs)
    ]


def _deck_banner_html(
    d: dict,
    *,
    color: str,
    rank: int | None = None,
    detail: bool = False,
    selected: bool = False,
    compact: bool = False,
) -> str:
    arts = _commander_arts(d)
    art_urls = [a.get("art") or a.get("full") or "" for a in arts if a.get("art") or a.get("full")]
    primary = art_urls[0] if art_urls else ""
    cmds = ", ".join(d.get("commanders") or []) or "—"
    rank_html = (
        f'<div class="rank">Rank {rank}</div>' if rank is not None else '<div class="rank">Deck</div>'
    )
    cls = "deck-banner detail" if detail else "deck-banner"
    if compact and not detail:
        cls += " compact"
    if selected:
        cls += " selected"
    if len(art_urls) >= 2:
        arts_html = f"""
<div class="deck-banner-arts">
  <div class="deck-banner-art partner-a" style="background-image:url('{art_urls[0]}')"></div>
  <div class="deck-banner-art partner-b" style="background-image:url('{art_urls[1]}')"></div>
  <div class="deck-banner-seam"></div>
</div>"""
    elif primary:
        arts_html = f"""
<div class="deck-banner-arts">
  <div class="deck-banner-art" style="background-image:url('{primary}')"></div>
</div>"""
    else:
        arts_html = '<div class="deck-banner-arts"></div>'
    bg = (
        f'<div class="deck-banner-bg" style="background-image:url(\'{primary}\')"></div>'
        if primary
        else ""
    )
    return f"""
<div class="{cls}" style="--accent:{color};">
  {bg}
  {arts_html}
  <div class="deck-banner-overlay"></div>
  <div class="deck-banner-accent"></div>
  <div class="deck-banner-text">
    {rank_html}
    <div class="score">{d["overall"]:.0f}</div>
    <p class="name">{d["name"]}</p>
    <p class="cmd">{cmds}</p>
  </div>
</div>
"""


def _vs_badges_html(d: dict, *, limit: int | None = 4) -> str:
    bits = []
    for c in CAT_ORDER:
        m = float(d["opponent_multipliers"].get(c, 1.0))
        if abs(m - 1.0) < 0.03:
            continue
        cls = "up" if m > 1 else "down"
        bits.append(
            (
                abs(m - 1.0),
                f'<span class="vs-badge {cls}" title="Base {d["category_scores_base"][c]:.0f} → '
                f'{d["category_scores"][c]:.0f}">'
                f"{CATEGORY_LABELS[c]} ×{m:.2f}</span>",
            )
        )
    bits.sort(key=lambda t: -t[0])
    labels = [b for _, b in bits]
    if not labels:
        return (
            '<div class="vs-row"><span class="vs-badge">'
            "vs this pod: no category shifts</span></div>"
        )
    extra = ""
    shown = labels
    if limit is not None and len(labels) > limit:
        shown = labels[:limit]
        extra = f'<span class="vs-badge">+{len(labels) - limit} more</span>'
    return (
        '<div class="vs-row"><span class="vs-badge">vs pod</span> '
        + "".join(shown)
        + extra
        + "</div>"
    )


def _init_state() -> None:
    ss = st.session_state
    ss.setdefault("n_decks", 4)
    ss.setdefault("builder_open", True)
    ss.setdefault("analyses", None)
    ss.setdefault("selected_deck_idx", 0)
    ss.setdefault("selected_category", CAT_ORDER[0])
    ss.setdefault("workspace", "Compare")
    ss.setdefault("mongo_ok", False)
    ss.setdefault("mongo_msg", "")
    for c in CAT_ORDER:
        ss.setdefault(f"w_{c}", DEFAULT_WEIGHTS[c])


def _current_weights() -> dict[str, float]:
    return {c: float(st.session_state.get(f"w_{c}", DEFAULT_WEIGHTS[c])) for c in CAT_ORDER}


@st.dialog("How scoring works", width="large")
def _how_scoring_dialog() -> None:
    st.markdown(
        """
Scores are **relative to this pod**, not absolute EDH power ranks.

1. Each deck gets a **raw signal** per category from tags / combo variants.
2. Category score = **share of the pod leader** (`100 × raw / leader`).
3. Opponent pressure multiplies categories by **0.75–1.25** based on what others bring.
4. Overall = weighted average of adjusted category scores (Weights drawer).

Combo weight favors cheap, short packages. Database access is **read-only**.
        """
    )
    st.caption("Full method notes live in `design-notes.md`.")
    if st.button("Close", width="stretch"):
        st.rerun()


@st.dialog("Category weights", width="small", position="right")
def _weights_dialog() -> None:
    st.caption("Overall score = weighted average of category scores.")
    if st.button("Reset weights", icon=":material/restart_alt:", width="stretch"):
        for c in CAT_ORDER:
            st.session_state[f"w_{c}"] = DEFAULT_WEIGHTS[c]
        st.rerun()
    for c in CAT_ORDER:
        st.slider(
            CATEGORY_LABELS[c],
            min_value=0.0,
            max_value=2.0,
            step=0.05,
            key=f"w_{c}",
        )
    st.caption("Changes apply immediately to the current pod ranking.")


def _render_top_bar() -> None:
    left, right = st.columns([3.2, 1.4], vertical_alignment="center")
    with left:
        st.html(
            """
<div class="top-bar">
  <div class="brand">
    <h1>Pod Rater</h1>
    <span class="tagline">Relative Commander pod strength · live Mongo tags</span>
  </div>
</div>
"""
        )
    with right:
        b1, b2, b3 = st.columns([1.15, 1.15, 1.2], vertical_alignment="center")
        with b1:
            if st.button(
                "Scoring",
                icon=":material/menu_book:",
                help="How scoring works",
                key="open_how",
                width="stretch",
            ):
                _how_scoring_dialog()
        with b2:
            if st.button(
                "Weights",
                icon=":material/tune:",
                help="Category weights",
                key="open_weights",
                width="stretch",
            ):
                _weights_dialog()
        with b3:
            if st.session_state.mongo_ok:
                st.badge("Mongo ready", icon=":material/check_circle:", color="green")
            else:
                st.badge("Mongo", icon=":material/error:", color="red")


def _slot_status_chips(meta: dict | None, mode: str, paste: str, url: str) -> str:
    chips = []
    if mode == "Sample" and meta:
        total = meta.get("total_cards")
        cmds = meta.get("commanders") or []
        if total:
            cls = "ok" if total == 100 else "warn"
            chips.append(f'<span class="mini-chip {cls}">{total} cards</span>')
        if cmds:
            chips.append(
                f'<span class="mini-chip ok">{len(cmds)} commander'
                f'{"s" if len(cmds) != 1 else ""}</span>'
            )
        else:
            chips.append('<span class="mini-chip warn">commander?</span>')
        kind = meta.get("kind") or "sample"
        chips.append(f'<span class="mini-chip">{_esc(kind)}</span>')
    elif mode == "Paste":
        lines = len([ln for ln in (paste or "").splitlines() if ln.strip()])
        if lines:
            chips.append(f'<span class="mini-chip">{lines} lines</span>')
        else:
            chips.append('<span class="mini-chip warn">empty</span>')
    else:
        if (url or "").strip():
            chips.append('<span class="mini-chip ok">URL set</span>')
        else:
            chips.append('<span class="mini-chip warn">need URL</span>')
    return '<div class="chip-row">' + "".join(chips) + "</div>"


def _collect_deck_inputs(n: int) -> list[dict]:
    names = sample_names()
    deck_inputs: list[dict] = []
    cols = st.columns(n, gap="small")
    for i, col in enumerate(cols):
        accent = DECK_COLORS[i % len(DECK_COLORS)]
        default_sample = names[i % len(names)] if names else f"Deck {i + 1}"
        with col:
            with st.container(border=True):
                st.html(
                    f'<div class="slot-head">'
                    f'<span class="slot-title" style="border-left:4px solid {accent};'
                    f'padding-left:0.45rem;">Deck {i + 1}</span></div>'
                )
                mode = st.segmented_control(
                    "Source",
                    options=SOURCE_OPTIONS,
                    default="Sample",
                    key=f"mode_{i}",
                    label_visibility="collapsed",
                )
                mode = mode or "Sample"
                deck_name = st.text_input(
                    "Label",
                    value=default_sample if mode == "Sample" else f"Deck {i + 1}",
                    key=f"name_{i}",
                    label_visibility="collapsed",
                    placeholder="Deck label",
                )
                paste = ""
                url = ""
                sample = default_sample
                meta = None
                if mode == "Sample":
                    sample = st.selectbox(
                        "Sample",
                        options=names,
                        index=i % len(names) if names else 0,
                        key=f"sample_{i}",
                        label_visibility="collapsed",
                    )
                    meta = sample_meta(sample)
                    arch = meta.get("archetype") or "—"
                    st.caption(f"{arch} · {meta.get('source')}")
                elif mode == "Paste":
                    paste = st.text_area(
                        "Decklist",
                        height=140,
                        placeholder="Commander\n1 …\n\nDeck\n1 Sol Ring\n…",
                        key=f"paste_{i}",
                        label_visibility="collapsed",
                    )
                else:
                    url = st.text_input(
                        "URL",
                        placeholder="Archidekt / Moxfield URL",
                        key=f"url_{i}",
                        label_visibility="collapsed",
                    )
                st.html(_slot_status_chips(meta, mode, paste, url))
                deck_inputs.append(
                    {
                        "mode": mode,
                        "paste": paste,
                        "url": url,
                        "sample": sample,
                        "deck_name": deck_name,
                    }
                )
    return deck_inputs


def _render_builder() -> list[dict] | None:
    open_builder = st.session_state.builder_open or st.session_state.analyses is None
    if not open_builder:
        analyses = st.session_state.analyses or []
        names = (
            ", ".join((a.deck.name or "Deck") for a in analyses) if analyses else "—"
        )
        c1, c2 = st.columns([4.2, 1], vertical_alignment="center")
        with c1:
            st.html(
                f"""
<div class="builder-strip">
  <div>
    <strong>{len(analyses)} decks rated</strong>
    <div class="strip-meta">{_esc(names)}</div>
  </div>
</div>
"""
            )
        with c2:
            if st.button(
                "Edit pod",
                icon=":material/edit:",
                key="reopen_builder",
                width="stretch",
            ):
                st.session_state.builder_open = True
                st.rerun()
        return None

    with st.container(border=True):
        head_l, head_r = st.columns([3, 2], vertical_alignment="center")
        with head_l:
            st.markdown("##### :material/style: Deck builder")
            st.caption("Load 2–6 decks, then rate the pod. Status chips show readiness.")
        with head_r:
            n = st.slider(
                "Decks in pod",
                min_value=2,
                max_value=6,
                key="n_decks",
            )
        deck_inputs = _collect_deck_inputs(n)
        b1, b2 = st.columns([3, 1], vertical_alignment="center")
        with b1:
            rate = st.button(
                "Rate pod",
                type="primary",
                icon=":material/swords:",
                width="stretch",
                key="rate_pod",
            )
        with b2:
            if st.session_state.analyses is not None:
                if st.button("Collapse", key="collapse_builder", width="stretch"):
                    st.session_state.builder_open = False
                    st.rerun()
        if rate:
            return deck_inputs
    return None


def _analyze_pod(deck_inputs: list[dict]) -> None:
    analyses = []
    errors = []
    progress = st.progress(0, text="Analyzing decks…")
    st.html('<div class="skeleton-row">' + '<div class="skeleton-card"></div>' * min(4, len(deck_inputs)) + "</div>")
    for i, spec in enumerate(deck_inputs):
        progress.progress(
            i / max(len(deck_inputs), 1), text=f"Analyzing {spec['deck_name']}…"
        )
        try:
            if spec["mode"] == "Paste" and not spec["paste"].strip():
                raise ValueError("Paste a decklist or switch source.")
            if spec["mode"] == "Link" and not spec["url"].strip():
                raise ValueError("Provide a Moxfield or Archidekt URL.")
            mode_key = spec["mode"]
            text = sample_text(spec["sample"]) if mode_key == "Sample" else spec["paste"]
            parsed = deck_from_input(
                mode=SOURCE_TO_MODE[mode_key],
                paste=spec["paste"],
                url=spec["url"],
                sample_text=text,
                deck_name=spec["deck_name"],
            )
            if mode_key == "Sample":
                parsed.name = spec["deck_name"] or spec["sample"]
            elif not parsed.name:
                parsed.name = spec["deck_name"]
            analyses.append(analyze_deck(parsed))
        except ImportError_ as e:
            errors.append(f"Deck {i + 1}: {e}")
        except Exception as e:
            errors.append(f"Deck {i + 1}: {e}")
    progress.progress(1.0, text="Done")
    st.session_state.import_errors = errors
    if len(analyses) < 2:
        st.session_state.analyses = None
        for err in errors:
            st.warning(err, icon=":material/warning:")
        st.error(
            "Need at least two successfully loaded decks to compare.",
            icon=":material/error:",
        )
        return
    st.session_state.analyses = analyses
    st.session_state.builder_open = False
    st.session_state.selected_deck_idx = 0
    st.session_state.workspace = "Compare"
    st.rerun()


def _render_leaderboard(pod: list[dict], colors: list[str], *, compact: bool) -> None:
    st.markdown("##### :material/emoji_events: Pod ranking")
    labels = [f"#{i+1} {d['name']}" for i, d in enumerate(pod)]
    cols = st.columns(len(pod), gap="small")
    for idx, (col, d, color) in enumerate(zip(cols, pod, colors)):
        selected = st.session_state.selected_deck_idx == idx
        with col:
            below = "" if compact else f'<div class="below">{_vs_badges_html(d)}</div>'
            st.html(
                f"""
<div class="score-card">
  {_deck_banner_html(
      d, color=color, rank=idx + 1, detail=False, selected=selected, compact=compact
  )}
  {below}
</div>
"""
            )
            if st.button(
                "Selected" if selected else "Details",
                key=f"select_deck_{idx}",
                width="stretch",
                type="primary" if selected else "secondary",
            ):
                st.session_state.selected_deck_idx = idx
                st.session_state.workspace = "Deck detail"
                st.rerun()
    prev_idx = int(st.session_state.selected_deck_idx)
    choice = st.pills(
        "Focus deck",
        options=list(range(len(pod))),
        format_func=lambda i: labels[i],
        selection_mode="single",
        default=prev_idx,
        key="focus_deck_pills",
        label_visibility="collapsed",
    )
    if choice is not None:
        st.session_state.selected_deck_idx = int(choice)
        if int(choice) != prev_idx:
            st.session_state.workspace = "Deck detail"
            st.session_state.workspace_seg = "Deck detail"
            st.rerun()


@st.fragment
def _render_compare_panel(pod: list[dict], colors: list[str]) -> None:
    left, right = st.columns((1.05, 1), gap="medium")
    with left:
        with st.container(border=True):
            st.markdown("**Category radar**")
            st.caption("Adjusted scores after opponent pressure.")
            st.echarts_chart(
                _radar_option(pod, colors),
                height=420,
                alt="Radar chart of pod-relative category scores for each deck",
            )
    with right:
        with st.container(border=True):
            st.markdown("**Category heatmap**")
            st.caption("Deck × category with direct labels.")
            # Tooltip formatter can't be a Python lambda for ECharts JSON — use string.
            opt = _heatmap_option(pod, colors)
            opt["tooltip"] = {
                "position": "top",
                "formatter": "{b0}<br/>{a}: {c}",
            }
            st.echarts_chart(
                opt,
                height=420,
                alt="Heatmap of category scores by deck",
            )


@st.fragment
def _render_detail_panel(pod: list[dict], colors: list[str]) -> None:
    idx = int(st.session_state.selected_deck_idx or 0)
    idx = max(0, min(idx, len(pod) - 1))
    d = pod[idx]
    color = colors[idx]

    st.html(_deck_banner_html(d, color=color, rank=idx + 1, detail=True, selected=True))

    meta_l, meta_r = st.columns((2.2, 1), gap="medium")
    with meta_l:
        st.markdown(
            f"**Commanders:** {', '.join(d['commanders']) or '—'}  \n"
            f"**Color identity:** {''.join(d['color_identity']) or 'C'} · "
            f"**Cards:** {d['card_count']} · "
            f"**Resolved:** {d.get('resolved_copies', d['card_count'])} · "
            f"**Unique:** {d.get('unique_resolved', d['resolved_count'])}"
            + (
                f" · **Avg CMC:** {d['avg_cmc']:.2f}"
                if d["avg_cmc"] is not None
                else ""
            )
        )
        st.html(_vs_badges_html(d, limit=None))
        for reason in d.get("reasons") or []:
            st.caption(reason)
    with meta_r:
        st.echarts_chart(
            _per_deck_bars(d, color),
            height=260,
            alt=f"Category scores for {d['name']}",
        )

    cmd_notes = [
        n for n in (d.get("notes") or []) if "commander" in n.lower()
    ]
    for note in cmd_notes:
        if "could not determine" in note.lower() or "may be missing" in note.lower():
            st.warning(note, icon=":material/warning:")
        else:
            st.info(note, icon=":material/info:")
    if not (d.get("commanders") or []):
        st.warning(
            "No commander identified — banner art and commander text unavailable.",
            icon=":material/warning:",
        )
    oracle_html = _commander_oracle_html(d)
    if oracle_html:
        st.html(oracle_html)
    elif d.get("commanders"):
        st.warning(
            "Commander name(s) found but not resolved in `cards` for oracle/art.",
            icon=":material/warning:",
        )

    raw_tbl = pd.DataFrame(
        [
            {
                "Category": CATEGORY_LABELS[k],
                "Raw": round(d["raw"][k], 3),
                "Base": round(d["category_scores_base"][k], 1),
                "× pod": round(d["opponent_multipliers"][k], 2),
                "Score": round(d["category_scores"][k], 1),
                "Contribs": len((d.get("category_contributions") or {}).get(k) or []),
            }
            for k in CAT_ORDER
        ]
    )
    with st.popover("Score table", icon=":material/table_chart:"):
        st.dataframe(raw_tbl, hide_index=True, width="stretch", alt=f"Scores for {d['name']}")

    qty_labels = d.get("quantity_labels") or []
    multis = [lab for lab in qty_labels if "×" in lab or " x" in lab.lower()]
    if multis:
        with st.popover("Card quantities", icon=":material/stacks:"):
            st.markdown("**Duplicates / basics:** " + ", ".join(multis))
            st.write(", ".join(qty_labels))

    contribs = d.get("category_contributions") or {}
    cat_options = CAT_ORDER
    default_cat = st.session_state.selected_category
    if default_cat not in cat_options:
        default_cat = cat_options[0]
    picked = st.pills(
        "Category contributors",
        options=cat_options,
        format_func=lambda k: (
            f"{CATEGORY_LABELS[k]} · "
            f"{len(contribs.get(k) or [])}"
        ),
        selection_mode="single",
        default=default_cat,
        key=f"cat_pills_{idx}",
        required=True,
    )
    cat = picked or default_cat
    st.session_state.selected_category = cat
    rows = contribs.get(cat) or []

    with st.container(border=True):
        st.markdown(
            f"**{CATEGORY_LABELS[cat]}** · {len(rows)} "
            f"{'combo' if cat == 'combo' else 'card'}"
            f"{'' if len(rows) == 1 else 's'}"
        )
        if not rows:
            st.html(
                '<div class="empty-state" style="padding:1.4rem;">'
                "<h3>No contributors</h3>"
                "<p>Nothing in this deck mapped to this category for the current pod.</p>"
                "</div>"
            )
        elif cat == "combo":
            for combo in d.get("combo_details") or []:
                st.markdown(
                    f"**{combo['produces']}** · weight `{combo['weight']:.4f}` · "
                    f"{combo['n_cards']} cards · MV **{combo['total_mv']:.1f}** · "
                    f"`{combo.get('bracketTag')}` · pop {combo.get('popularity', 0)}"
                )
                pieces = combo.get("card_rows") or []
                if pieces:
                    st.html(
                        '<div class="contrib-grid" style="'
                        f'grid-template-columns:repeat({min(5, max(len(pieces), 1))},1fr);">'
                        + "".join(_combo_piece_html(p) for p in pieces)
                        + "</div>"
                    )
        else:
            st.html(_contrib_rows_html(rows))

    if d.get("unresolved"):
        st.warning(
            "Unresolved names: " + ", ".join(d["unresolved"][:30]),
            icon=":material/help:",
        )
    for note in d.get("notes") or []:
        if "commander" in note.lower():
            continue
        st.caption(note)


def main() -> None:
    _init_state()
    _inject_css()
    _inject_card_hover_js()

    try:
        cols = _cached_ping()
        st.session_state.mongo_ok = True
        st.session_state.mongo_msg = cols
    except ConfigError as e:
        st.session_state.mongo_ok = False
        st.session_state.mongo_msg = str(e)
        _render_top_bar()
        st.error(str(e), icon=":material/error:")
        st.stop()
    except Exception as e:
        st.session_state.mongo_ok = False
        st.session_state.mongo_msg = str(e)
        _render_top_bar()
        st.error(f"MongoDB connection failed: {e}", icon=":material/error:")
        st.stop()

    _render_top_bar()

    pending_inputs = _render_builder()
    if pending_inputs is not None:
        _analyze_pod(pending_inputs)
        return

    for err in st.session_state.get("import_errors") or []:
        st.warning(err, icon=":material/warning:")

    analyses = st.session_state.analyses
    if not analyses:
        st.html(
            """
<div class="empty-state">
  <h3>Build a pod to begin</h3>
  <p>Pick 2–6 decks from samples, paste lists, or Archidekt/Moxfield links, then hit <strong>Rate pod</strong>. Ranking, radar, and contributor grids appear here — designed to fit a single desktop screen.</p>
</div>
"""
        )
        return

    weights = _current_weights()
    pod = relative_pod_scores(analyses, weights=weights)
    colors = [DECK_COLORS[i % len(DECK_COLORS)] for i in range(len(pod))]

    if st.session_state.selected_deck_idx >= len(pod):
        st.session_state.selected_deck_idx = 0

    _render_leaderboard(
        pod,
        colors,
        compact=(st.session_state.workspace == "Deck detail"),
    )

    workspace = st.segmented_control(
        "Workspace",
        options=["Compare", "Deck detail"],
        default=st.session_state.workspace,
        key="workspace_seg",
        label_visibility="collapsed",
    )
    if workspace:
        st.session_state.workspace = workspace

    if st.session_state.workspace == "Compare":
        _render_compare_panel(pod, colors)
    else:
        _render_detail_panel(pod, colors)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        st.error("App failed to render.")
        st.code(traceback.format_exc())
