"""Commander pod strength rater — Streamlit dashboard entrypoint."""

from __future__ import annotations

import traceback
import pandas as pd
import streamlit as st

from mtg_app.categories import CATEGORY_LABELS, CATEGORY_ORDER, CATEGORY_WEIGHTS
from mtg_app.contribution import FORMULA_VERSION, diminish_factor
from mtg_app.db import ConfigError, get_db
from mtg_app.deck_import import ImportError_, deck_from_input
from mtg_app.samples import sample_meta, sample_names, sample_text
from mtg_app.scoring import (
    analyze_deck,
    freeze_exclusions,
    freeze_inclusions,
    relative_pod_scores,
    scryfall_size_url,
    validate_category_inclusions,
)

REPO_URL = "https://github.com/paulfernandez1331/mtgdatabasesproject"
README_URL = f"{REPO_URL}/blob/main/README.md"
REPORT_URL = f"{REPO_URL}/blob/main/REPORT.md"
LIVE_URL = "https://mtgdatabasesproject.streamlit.app/"

st.set_page_config(
    page_title="Commander pod rater",
    page_icon=":material/swords:",
    layout="wide",
    initial_sidebar_state="collapsed",
    menu_items={
        "Get help": REPO_URL,
        "Report a bug": f"{REPO_URL}/issues",
        "About": (
            "### Commander Pod Rater\n"
            "**Databases final project** — rate 2–6 Commander decks with "
            "MongoDB tags, Spellbook combos, and relative pod scoring.\n\n"
            f"- [GitHub repository]({REPO_URL})\n"
            f"- [README]({README_URL})\n"
            f"- [Final report (REPORT.md)]({REPORT_URL})\n"
            f"- [Live app]({LIVE_URL})\n"
        ),
    },
)

DECK_COLORS = ["#2DD4BF", "#F59E0B", "#38BDF8", "#F472B6", "#A3E635", "#FB7185"]
CAT_ORDER = list(CATEGORY_ORDER)
CAT_LABELS_ORDERED = [CATEGORY_LABELS[k] for k in CAT_ORDER]
# Short radar *axis* labels only — ring text must stay compact so adjacent
# names (esp. bottom rim) don't collide. Hover tooltips use CATEGORY_LABELS.
RADAR_AXIS_LABELS = {
    "removal": "Spot removal",
    "board_wipes": "Board wipes",
    "ramp": "Ramp",
    "card_draw": "Draw",
    "tutors": "Tutors",
    "interaction": "Interact",
    "protection": "Prot.",
    "recursion": "Recur.",
    "stax": "Stax",
    "drain": "Drain",
    "go_wide": "Go-wide",
    "silence_flash": "Silence",
    "combo": "Combo",
}
RADAR_LABELS_ORDERED = [RADAR_AXIS_LABELS.get(k, CATEGORY_LABELS[k]) for k in CAT_ORDER]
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
.project-strip {
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.45rem 0.85rem;
  margin: -0.15rem 0 0.65rem; padding: 0.4rem 0.65rem;
  border: 1px solid rgba(36, 48, 65, 0.95);
  border-radius: 10px;
  background: rgba(15, 20, 28, 0.55);
  font-size: 0.82rem; color: var(--muted); line-height: 1.35;
}
.project-strip .proj-label {
  font-weight: 600; color: #CBD5E1; letter-spacing: 0.01em;
}
.project-strip a {
  color: #5EEAD4; text-decoration: none; font-weight: 500;
}
.project-strip a:hover { text-decoration: underline; color: #99F6E4; }
.project-strip .sep { color: #475569; user-select: none; }
.project-footer {
  margin: 1.4rem 0 0.4rem; padding: 0.65rem 0.15rem 0.2rem;
  border-top: 1px solid rgba(36, 48, 65, 0.9);
  font-size: 0.78rem; color: var(--muted); line-height: 1.4;
}
.project-footer a { color: #5EEAD4; text-decoration: none; }
.project-footer a:hover { text-decoration: underline; }
@media (max-width: 700px) {
  .project-strip { font-size: 0.75rem; gap: 0.35rem 0.55rem; }
  .project-strip .proj-desc { display: none; }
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
.deck-banner.clickable { cursor: pointer; }
.deck-banner.clickable:hover {
  transform: translateY(-3px);
  box-shadow: 0 20px 44px rgba(0, 0, 0, 0.55), 0 0 0 1px color-mix(in srgb, var(--accent) 45%, transparent);
  border-color: color-mix(in srgb, var(--accent) 55%, #243041);
}
/* Avoid scale() on banner art — it blurs Scryfall crops under overflow. */
.deck-banner.clickable:hover .deck-banner-arts .deck-banner-art {
  filter: brightness(1.05) saturate(1.04);
}
.deck-banner-arts .deck-banner-art {
  transition: filter 0.28s ease;
}
.deck-banner.selected {
  border-color: color-mix(in srgb, var(--accent) 70%, #fff);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 55%, transparent), 0 18px 40px rgba(0,0,0,0.5);
}
.deck-banner-pill {
  position: absolute; top: 0.55rem; right: 0.55rem; z-index: 4;
  font-size: 0.68rem; font-weight: 800; letter-spacing: 0.06em;
  text-transform: uppercase; padding: 0.22rem 0.55rem; border-radius: 999px;
  color: #042F2E; background: var(--accent, #2DD4BF);
  box-shadow: 0 6px 16px rgba(0,0,0,0.35);
  pointer-events: none;
}
.deck-banner-hint {
  position: absolute; left: 50%; bottom: 0.55rem; z-index: 4;
  transform: translateX(-50%) translateY(4px);
  font-size: 0.72rem; font-weight: 700; letter-spacing: 0.02em;
  color: #E8EEF6; background: rgba(11,15,20,0.72);
  border: 1px solid rgba(148,163,184,0.28); border-radius: 999px;
  padding: 0.22rem 0.7rem; opacity: 0;
  transition: opacity 0.18s ease, transform 0.18s ease;
  pointer-events: none; white-space: nowrap;
}
.deck-banner.clickable:hover .deck-banner-hint,
[class*="st-key-rank_card_"]:hover .deck-banner.clickable .deck-banner-hint {
  opacity: 1; transform: translateX(-50%) translateY(0);
}
/* Keyboard focus: ring the banner when the invisible overlay control is focused. */
[class*="st-key-rank_card_"]:has([class*="st-key-banner_select_"] button:focus-visible) .deck-banner {
  border-color: color-mix(in srgb, var(--accent) 80%, #fff);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 65%, transparent), 0 18px 40px rgba(0,0,0,0.5);
}
/* Ranking card: transparent overlay button over the banner art.
   Do not put HTML-looking tags in these comments — st.html style injection
   can truncate the block. Previously the overlay box matched the art but the
   real button stayed ~21px tall, so center art clicks hit a dead wrapper. */
[class*="st-key-rank_card_"] {
  position: relative !important;
}
/* Decorative banner must never steal hits from the overlay control. */
[class*="st-key-rank_card_"] .score-card,
[class*="st-key-rank_card_"] .deck-banner,
[class*="st-key-rank_card_"] .deck-banner * {
  pointer-events: none !important;
}
[class*="st-key-banner_select_"] {
  position: absolute !important;
  top: 0 !important;
  left: 0 !important;
  right: 0 !important;
  z-index: 30 !important;
  margin: 0 !important;
  padding: 0 !important;
  aspect-ratio: 2.7 / 1 !important;
  height: auto !important;
  min-height: 0 !important;
  max-height: none !important;
  overflow: visible !important;
  pointer-events: none !important;
}
[class*="st-key-banner_select_"] [data-testid="stButton"],
[class*="st-key-banner_select_"] [data-testid="stButton"] > div,
[class*="st-key-banner_select_"] .stTooltipHoverTarget,
[class*="st-key-banner_select_"] .stTooltipIcon,
[class*="st-key-banner_select_"] .stButton {
  position: absolute !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  max-height: none !important;
  margin: 0 !important;
  padding: 0 !important;
  display: block !important;
  max-width: none !important;
}
/* Force the real control to fill the overlay (not content-sized ~21–40px). */
[class*="st-key-banner_select_"] button {
  position: absolute !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  max-height: none !important;
  margin: 0 !important;
  padding: 0 !important;
  opacity: 0 !important;
  cursor: pointer !important;
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  color: transparent !important;
  pointer-events: auto !important;
  z-index: 31 !important;
}
[class*="st-key-banner_select_"] button:hover,
[class*="st-key-banner_select_"] button:focus,
[class*="st-key-banner_select_"] button:active,
[class*="st-key-banner_select_"] button:focus-visible {
  opacity: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
  border: none !important;
  outline: none !important;
}
/* Underlined workspace tabs (Compare | Deck detail) — Streamlit 1.68 uses stButtonGroup. */
[class*="st-key-workspace_tabs"] {
  margin: 0.2rem 0 0.95rem !important;
  padding: 0 !important;
}
[class*="st-key-workspace_tabs"] [data-testid="stButtonGroup"],
[class*="st-key-workspace_seg"][data-testid="stElementContainer"] {
  width: 100% !important;
}
[class*="st-key-workspace_tabs"] [role="radiogroup"],
[class*="st-key-workspace_seg"] [role="radiogroup"] {
  background: transparent !important;
  border: none !important;
  border-bottom: 1px solid rgba(36, 48, 65, 0.95) !important;
  border-radius: 0 !important;
  box-shadow: none !important;
  padding: 0 !important;
  gap: 0.1rem !important;
  justify-content: flex-start !important;
  width: max-content !important;
  max-width: 100% !important;
}
[class*="st-key-workspace_tabs"] [role="radio"],
[class*="st-key-workspace_seg"] [role="radio"] {
  background: transparent !important;
  border: none !important;
  border-bottom: 2px solid transparent !important;
  border-radius: 0 !important;
  box-shadow: none !important;
  color: #94A3B8 !important;
  font-weight: 650 !important;
  font-size: 0.95rem !important;
  padding: 0.45rem 0.9rem 0.62rem !important;
  margin: 0 0 -1px 0 !important;
  min-height: 0 !important;
}
[class*="st-key-workspace_tabs"] [role="radio"]:hover,
[class*="st-key-workspace_seg"] [role="radio"]:hover {
  color: #E8EEF6 !important;
  background: transparent !important;
  border-color: transparent !important;
}
[class*="st-key-workspace_tabs"] [role="radio"][aria-checked="true"],
[class*="st-key-workspace_seg"] [role="radio"][aria-checked="true"] {
  color: #F8FAFC !important;
  background: transparent !important;
  border: none !important;
  border-bottom: 2px solid var(--accent, #2DD4BF) !important;
  box-shadow: none !important;
}
/* When the rank card itself is hovered, keep the banner lift even if
   the pointer is over the invisible overlay button. */
[class*="st-key-rank_card_"]:hover .deck-banner.clickable {
  transform: translateY(-3px);
  box-shadow: 0 20px 44px rgba(0, 0, 0, 0.55), 0 0 0 1px color-mix(in srgb, var(--accent) 45%, transparent);
  border-color: color-mix(in srgb, var(--accent) 55%, #243041);
}
[class*="st-key-rank_card_"]:hover .deck-banner.clickable .deck-banner-arts .deck-banner-art {
  filter: brightness(1.05) saturate(1.04);
}
.deck-banner.detail { aspect-ratio: 21 / 9; margin-bottom: 0.75rem; }
.deck-banner.compact { aspect-ratio: 2.7 / 1; }
.deck-banner.compact .deck-banner-text .rank { font-size: 0.65rem; margin: 0; }
.deck-banner.compact .deck-banner-text .score { font-size: 1.65rem; margin: 0 0 0.1rem; }
.deck-banner.compact .deck-banner-text .name { font-size: 0.82rem; }
.deck-banner.compact .deck-banner-text .cmd { display: none; }
.deck-banner.compact .deck-banner-text { padding: 0.35rem 0.6rem 0.4rem; }

.detail-header {
  display: grid;
  grid-template-columns: minmax(140px, 260px) minmax(0, 1fr);
  gap: 0.85rem 1.1rem;
  align-items: stretch;
  max-width: min(1100px, 100%);
  max-height: clamp(180px, 22vh, 240px);
  margin: 0 0 0.85rem;
  border: 1px solid var(--panel-border);
  border-radius: 16px;
  overflow: hidden;
  background: linear-gradient(165deg, rgba(26, 34, 46, 0.96), rgba(15, 20, 28, 0.92));
  box-shadow: var(--shadow);
  position: relative;
  z-index: 2;
}
.detail-header .detail-art {
  position: relative;
  min-height: 0;
  height: clamp(180px, 22vh, 240px);
  background: #0B0F14;
}
.detail-header .detail-art .deck-banner-arts,
.detail-header .detail-art .deck-banner-art {
  position: absolute; inset: 0;
}
.detail-header .detail-art .deck-banner-art {
  background-size: cover; background-position: center 28%;
}
.detail-header .detail-art .partner-a { clip-path: polygon(0 0, 62% 0, 38% 100%, 0 100%); }
.detail-header .detail-art .partner-b { clip-path: polygon(62% 0, 100% 0, 100% 100%, 38% 100%); }
.detail-header .detail-side {
  padding: 0.7rem 0.95rem 0.75rem 0;
  min-width: 0;
  display: flex; flex-direction: column; gap: 0.35rem;
  overflow: auto; max-height: clamp(180px, 22vh, 240px);
}
.detail-header .detail-side .rank {
  font-size: 0.72rem; letter-spacing: 0.1em; text-transform: uppercase;
  font-weight: 700; color: var(--muted); margin: 0;
}
.detail-header .detail-side .score {
  font-family: Fraunces, serif; font-size: clamp(1.8rem, 2.4vw, 2.4rem);
  line-height: 1; font-weight: 700; margin: 0; color: var(--ink);
}
.detail-header .detail-side .name {
  font-size: 1.05rem; font-weight: 700; margin: 0; color: var(--ink);
}
.detail-header .detail-side .cmd {
  font-size: 0.86rem; color: var(--muted); margin: 0;
}
.detail-header .detail-oracle {
  font-size: 0.78rem; line-height: 1.35; color: #CBD5E1;
  white-space: pre-wrap; margin: 0.15rem 0 0;
  display: -webkit-box; -webkit-line-clamp: 5; -webkit-box-orient: vertical; overflow: hidden;
}
.detail-header .detail-accent {
  position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
  background: var(--accent, #2DD4BF);
}
.rate-bar { margin-top: 0.65rem; }
/* ECharts radar/heatmap should fill the bordered panel, not sit in a thin strip. */
[data-testid="stEChartsChart"],
div[data-testid="stVegaLiteChart"] {
  width: 100% !important;
}
[data-testid="stEChartsChart"] > div {
  width: 100% !important;
  max-width: 100% !important;
}
.radar-wrap [data-testid="stEChartsChart"] {
  max-width: 560px;
  margin-left: auto;
  margin-right: auto;
  min-height: 400px;
}
/* Heatmap deck headers: flex chip+name centered under each column (not ECharts rich offsets). */
.heat-deck-axis {
  /* Match _heatmap_option grid.left / grid.right so columns line up with cells. */
  padding: 0 18px 0 138px;
  margin: 0 0 0.2rem;
  box-sizing: border-box;
}
.heat-deck-track {
  display: flex;
  width: 100%;
  align-items: stretch;
  gap: 0;
}
.heat-deck-col {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding: 0 0.15rem;
  box-sizing: border-box;
}
.heat-deck-col-inner {
  display: inline-flex;
  flex-direction: row;
  align-items: flex-start;
  justify-content: center;
  gap: 0.35rem;
  max-width: 100%;
}
.heat-deck-chip {
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-top: 0.28rem;
  box-shadow: 0 0 0 1px rgba(15, 20, 28, 0.55);
}
.heat-deck-name {
  flex: 1 1 auto;
  min-width: 0;
  color: #94A3B8;
  font-size: 0.72rem;
  font-weight: 600;
  line-height: 1.25;
  text-align: left;
  font-family: "Source Sans 3", "Segoe UI", sans-serif;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
  overflow-wrap: anywhere;
}
/* Deck-detail category bars — readable width/height, no collision with header. */
div[class*="st-key-detail_bars_"] {
  min-width: 360px !important;
  width: 100% !important;
  position: relative;
  z-index: 1;
}
div[class*="st-key-detail_bars_"] [data-testid="stEChartsChart"] {
  min-width: 360px !important;
  min-height: 280px !important;
  width: 100% !important;
}
div[class*="st-key-detail_bars_"] [data-testid="stEChartsChart"] > div {
  min-width: 360px !important;
  min-height: 280px !important;
}
@media (max-width: 900px) {
  .detail-header { grid-template-columns: 1fr; max-height: none; }
  .detail-header .detail-art { height: 180px; }
  .detail-header .detail-side { max-height: none; padding: 0.75rem 0.9rem 0.9rem; }
  div[class*="st-key-detail_bars_"] {
    min-width: 0 !important;
  }
}
.vs-row {
  display: flex; flex-wrap: wrap; gap: 0.28rem; align-items: center;
  min-height: 1.7rem;
  padding-bottom: 0.15rem;
}
.score-card .below {
  padding: 0.45rem 0.05rem 0.35rem;
  overflow: visible;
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

/* Fixed-size contributor tile strip — never expand with column width. */
/* Single-row horizontal contributor strip (pre-exclusion aesthetic). */
.contrib-strip-shell {
  position: relative;
  margin: 0 0 0.15rem;
}
/* Integer tile widths (no clamp(vw) fractional pixels → less shimmer/ringing). */
.contrib-tile {
  --contrib-w: 160px;
  position: relative;
  width: var(--contrib-w);
  max-width: var(--contrib-w);
  flex: 0 0 var(--contrib-w);
}
.contrib-card {
  --contrib-w: 160px;
  --contrib-r: 9px; /* ~5.5% of 160 — past Scryfall JPEG printed corners */
  position: relative;
  width: var(--contrib-w);
  max-width: var(--contrib-w);
  border: 1px solid var(--panel-border);
  border-radius: var(--contrib-r);
  background: #0B0F14;
  overflow: hidden;
  cursor: default;
  /* Avoid transform/filter/opacity transitions — they promote scroll-strip layers. */
  transition: border-color 0.18s ease;
  contain: paint;
}
.contrib-card:hover {
  border-color: rgba(45, 212, 191, 0.45);
}
.contrib-card .thumb-wrap {
  position: relative;
  width: 160px;
  height: 224px;
  aspect-ratio: 5 / 7;
  overflow: hidden;
  background: #0B0F14;
  border-radius: var(--contrib-r) var(--contrib-r) 0 0;
  contain: paint;
  /* Inner mask hides hairline seam + residual black JPEG corner fringe. */
  box-shadow: inset 0 0 0 1px #0B0F14;
}
.contrib-card .thumb-wrap::after {
  content: "";
  position: absolute;
  inset: 0;
  border-radius: inherit;
  box-shadow: inset 0 0 0 1px rgba(11, 15, 20, 0.95);
  pointer-events: none;
  z-index: 1;
}
.contrib-card img.contrib-thumb {
  /* Absolute overscan crops JPEG black corner fill without inflating layout. */
  position: absolute;
  left: -5%;
  top: -5%;
  width: 110%;
  height: 110%;
  margin: 0;
  object-fit: cover;
  object-position: center top;
  display: block;
  border: none;
  border-radius: 0;
  image-rendering: auto;
}
@media (max-width: 1400px) {
  .contrib-tile, .contrib-card {
    --contrib-w: 152px; --contrib-r: 8px;
    width: 152px; max-width: 152px;
  }
  .contrib-card .thumb-wrap { width: 152px; height: 213px; }
}
@media (min-width: 2200px) {
  .contrib-tile, .contrib-card {
    --contrib-w: 168px; --contrib-r: 9px;
    width: 168px; max-width: 168px;
  }
  .contrib-card .thumb-wrap { width: 168px; height: 235px; }
}
.contrib-card .meta {
  padding: 0.32rem 0.45rem 0.28rem;
  min-width: 0;
  min-height: 2.35rem;
  box-sizing: border-box;
}
.contrib-card .meta strong {
  display: block; font-size: 0.74rem; line-height: 1.15; color: var(--ink);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.contrib-card.excluded {
  opacity: 0.55;
  filter: grayscale(0.35);
}
.contrib-card.excluded .meta strong {
  text-decoration: line-through;
  color: var(--muted);
}
.contrib-excl-badge {
  position: absolute;
  top: 6px;
  left: 6px;
  z-index: 2;
  display: inline-block;
  margin: 0;
  font-size: 0.6rem; font-weight: 800; letter-spacing: 0.04em;
  text-transform: uppercase; padding: 0.1rem 0.35rem; border-radius: 999px;
  color: #FECACA; background: rgba(15, 20, 28, 0.88);
  border: 1px solid rgba(248, 113, 113, 0.55);
  pointer-events: none;
}
.contrib-manual-badge {
  position: absolute;
  top: 6px;
  left: 6px;
  z-index: 2;
  display: inline-block;
  margin: 0;
  font-size: 0.6rem; font-weight: 800; letter-spacing: 0.04em;
  text-transform: uppercase; padding: 0.1rem 0.35rem; border-radius: 999px;
  color: #042F2E; background: rgba(45, 212, 191, 0.92);
  border: 1px solid rgba(45, 212, 191, 0.65);
  pointer-events: none;
}
.contrib-card.manual:not(.excluded) {
  outline: 1px solid rgba(45, 212, 191, 0.45);
}
.contrib-card.excluded .contrib-manual-badge {
  display: none;
}
.contrib-cmd-badge {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 2;
  display: inline-block;
  margin: 0;
  font-size: 0.58rem; font-weight: 800; letter-spacing: 0.04em;
  text-transform: uppercase; padding: 0.1rem 0.35rem; border-radius: 999px;
  color: #FEF3C7; background: rgba(15, 20, 28, 0.9);
  border: 1px solid rgba(251, 191, 36, 0.55);
  pointer-events: none;
}
.card-tip .tip-contrib {
  font-size: 0.78rem;
  line-height: 1.35;
  color: #5EEAD4;
  margin: 0.25rem 0 0.55rem;
}
.card-tip .tip-contrib-head {
  font-size: 0.9rem;
  font-weight: 700;
  color: #5EEAD4;
  margin: 0 0 0.35rem;
}
.card-tip .tip-factor-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.72rem;
  line-height: 1.3;
  margin: 0 0 0.3rem;
}
.card-tip .tip-factor-table th {
  text-align: left;
  font-weight: 600;
  color: #94A3B8;
  padding: 0.12rem 0.35rem 0.12rem 0;
  vertical-align: top;
  white-space: nowrap;
}
.card-tip .tip-factor-table td {
  text-align: right;
  font-variant-numeric: tabular-nums;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: #E2E8F0;
  padding: 0.12rem 0;
  vertical-align: top;
}
.card-tip .tip-factor-table td.reason {
  text-align: left;
  font-family: inherit;
  color: #94A3B8;
  padding-left: 0.45rem;
  font-size: 0.68rem;
}
.card-tip .tip-factor-table tr.subtotal th,
.card-tip .tip-factor-table tr.subtotal td {
  border-top: 1px solid #334155;
  padding-top: 0.28rem;
  color: #F8FAFC;
  font-weight: 700;
}
.card-tip .tip-contrib-note {
  font-size: 0.68rem;
  color: #94A3B8;
  margin: 0.15rem 0 0;
}
.scoring-sheet {
  background: linear-gradient(160deg, #1A222E 0%, #0F141C 100%);
  border: 1px solid #334155;
  border-radius: 14px;
  padding: 1rem 1.1rem 1.15rem;
  margin: 0 0 0.85rem;
  color: #E2E8F0;
}
.scoring-sheet h3 {
  margin: 0 0 0.45rem;
  font-family: Fraunces, serif;
  font-size: 1.15rem;
  color: #F8FAFC;
}
.scoring-sheet p { margin: 0 0 0.55rem; color: #CBD5E1; font-size: 0.92rem; line-height: 1.4; }
.scoring-sheet .formula-block {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.82rem;
  line-height: 1.45;
  background: #0B0F14;
  border: 1px solid #334155;
  border-radius: 10px;
  padding: 0.7rem 0.85rem;
  color: #5EEAD4;
  white-space: pre-wrap;
  margin: 0.35rem 0 0.75rem;
}
.scoring-sheet table.legend {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8rem;
  margin: 0.2rem 0 0.7rem;
}
.scoring-sheet table.legend th,
.scoring-sheet table.legend td {
  text-align: left;
  padding: 0.28rem 0.4rem;
  border-bottom: 1px solid #1F2937;
  vertical-align: top;
}
.scoring-sheet table.legend th { color: #94A3B8; font-weight: 600; }
.scoring-sheet table.legend td.sym {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: #2DD4BF;
  font-weight: 700;
  white-space: nowrap;
}
.scoring-sheet .worked {
  background: rgba(45, 212, 191, 0.06);
  border: 1px solid rgba(45, 212, 191, 0.25);
  border-radius: 10px;
  padding: 0.65rem 0.8rem;
  font-size: 0.84rem;
  line-height: 1.4;
}
.scoring-sheet .worked strong { color: #F8FAFC; }
/* Add-cards dialog: fixed-aspect cells; hit target == art box (no cross-row overlays). */
.add-tile {
  position: absolute;
  inset: 0;
  border-radius: 10px;
  overflow: hidden;
  background: #0B0F14;
  border: 2px solid transparent;
  box-shadow: 0 0 0 1px rgba(148, 163, 184, 0.18);
  box-sizing: border-box;
}
.add-tile img.add-thumb {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: 8px;
  /* Reserve layout even before decode — parent aspect-ratio owns the box. */
  position: absolute;
  inset: 0;
}
.add-tile.selected {
  border-color: #2DD4BF;
  box-shadow: 0 0 0 1px rgba(45, 212, 191, 0.55), 0 0 18px rgba(45, 212, 191, 0.28);
}
.add-tile.in-cat {
  opacity: 0.42;
  filter: grayscale(0.35);
}
.add-tile .qty-badge,
.add-tile .sel-badge,
.add-tile .incat-badge {
  position: absolute;
  z-index: 2;
  font-size: 0.62rem;
  font-weight: 800;
  letter-spacing: 0.03em;
  text-transform: uppercase;
  border-radius: 999px;
  padding: 0.12rem 0.38rem;
  pointer-events: none;
}
.add-tile .qty-badge {
  top: 6px; right: 6px;
  color: #E2E8F0; background: rgba(15, 20, 28, 0.88);
  border: 1px solid rgba(148, 163, 184, 0.35);
}
.add-tile .sel-badge {
  top: 6px; left: 6px;
  color: #042F2E; background: rgba(45, 212, 191, 0.95);
}
.add-tile .incat-badge {
  left: 50%; bottom: 8px; transform: translateX(-50%);
  color: #CBD5E1; background: rgba(15, 20, 28, 0.9);
  border: 1px solid rgba(148, 163, 184, 0.35);
  white-space: nowrap;
}
.add-tile .name-cap {
  position: absolute; left: 0; right: 0; bottom: 0;
  padding: 1.4rem 0.35rem 0.35rem;
  background: linear-gradient(180deg, transparent, rgba(11,15,20,0.92));
  color: #E2E8F0; font-size: 0.68rem; font-weight: 700;
  line-height: 1.15; text-align: center;
  pointer-events: none;
}
.add-tile.in-cat .name-cap { bottom: 1.55rem; }
/* Each Streamlit cell is a locked 5:7 box; html + button both fill it. */
div[class*="st-key-add_cell_"] {
  position: relative !important;
  width: 100% !important;
  aspect-ratio: 5 / 7 !important;
  height: auto !important;
  min-height: 0 !important;
  max-height: none !important;
  margin: 0 0 0.65rem 0 !important;
  padding: 0 !important;
  overflow: hidden !important;
}
div[class*="st-key-add_cell_"] [data-testid="stVerticalBlock"] {
  position: absolute !important;
  inset: 0 !important;
  gap: 0 !important;
  height: 100% !important;
  width: 100% !important;
}
div[class*="st-key-add_cell_"] [data-testid="stHtml"],
div[class*="st-key-add_cell_"] [data-testid="stElementContainer"]:has([data-testid="stHtml"]),
div[class*="st-key-add_cell_"] [data-testid="element-container"]:has([data-testid="stHtml"]),
div[class*="st-key-add_cell_"] [data-testid="stMarkdownContainer"] {
  position: absolute !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
  z-index: 1 !important;
  pointer-events: none !important;
}
div[class*="st-key-add_cell_"] [data-testid="stButton"],
div[class*="st-key-add_cell_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]),
div[class*="st-key-add_cell_"] [data-testid="element-container"]:has([data-testid="stButton"]) {
  position: absolute !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
  z-index: 5 !important;
}
div[class*="st-key-add_cell_"] [data-testid="stButton"] > button,
div[class*="st-key-add_cell_"] [data-testid="stBaseButton-tertiary"],
div[class*="st-key-add_cell_"] button {
  position: absolute !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  min-height: 0 !important;
  margin: 0 !important;
  padding: 0 !important;
  opacity: 0 !important;
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  cursor: pointer !important;
}
div[class*="st-key-add_cards_footer"] {
  border-top: 1px solid rgba(148, 163, 184, 0.18) !important;
  padding-top: 0.55rem !important;
  margin-top: 0.35rem !important;
}
/* Strip end-cap: the Add-cards control IS a contributor-sized tile button. */
div[class*="st-key-add_strip_"] {
  position: relative !important;
}
div[class*="st-key-add_strip_"] [data-testid="stButton"],
div[class*="st-key-add_strip_"] [data-testid="stElementContainer"]:has([data-testid="stButton"]),
div[class*="st-key-add_strip_"] [data-testid="element-container"]:has([data-testid="stButton"]) {
  width: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
}
div[class*="st-key-add_strip_"] [data-testid="stButton"] > button,
div[class*="st-key-add_strip_"] [data-testid="stBaseButton-tertiary"],
div[class*="st-key-add_strip_"] button {
  width: 100% !important;
  min-height: 268px !important;
  height: auto !important;
  margin: 0 !important;
  padding: 0.55rem 0.45rem 0.65rem !important;
  border-radius: 12px !important;
  border: 2px dashed rgba(45, 212, 191, 0.55) !important;
  background:
    linear-gradient(160deg, rgba(45, 212, 191, 0.10), rgba(15, 20, 28, 0.2) 55%, rgba(11, 15, 20, 0.55)) !important;
  box-shadow: none !important;
  color: #E2E8F0 !important;
  display: flex !important;
  flex-direction: column !important;
  align-items: center !important;
  justify-content: flex-start !important;
  gap: 0.55rem !important;
  cursor: pointer !important;
  transition: border-color 120ms ease, box-shadow 120ms ease !important;
}
div[class*="st-key-add_strip_"] button:hover {
  border-color: rgba(45, 212, 191, 0.95) !important;
  box-shadow: 0 0 0 1px rgba(45, 212, 191, 0.35), 0 0 22px rgba(45, 212, 191, 0.22) !important;
}
/* Large plus where art would be (matches .thumb-wrap 5:7 plane). */
div[class*="st-key-add_strip_"] button::before {
  content: "+";
  display: grid !important;
  place-items: center;
  width: 100%;
  aspect-ratio: 5 / 7;
  max-height: 224px;
  border-radius: 10px;
  font-size: 3.2rem;
  font-weight: 300;
  line-height: 1;
  color: #2DD4BF;
  background:
    radial-gradient(circle at 50% 42%, rgba(45, 212, 191, 0.18), transparent 62%),
    rgba(11, 15, 20, 0.35);
  border: 1px solid rgba(45, 212, 191, 0.28);
}
div[class*="st-key-add_strip_"] button p,
div[class*="st-key-add_strip_"] button span,
div[class*="st-key-add_strip_"] button [data-testid="stMarkdownContainer"] {
  margin: 0 !important;
  padding: 0 !important;
  color: #E2E8F0 !important;
  font-size: 0.92rem !important;
  font-weight: 700 !important;
  line-height: 1.2 !important;
}
/* Decorative twin of contrib-card for metrics / screenshots. */
.contrib-card.add-strip-tile {
  display: none;
}
/* Horizontal nowrap scroller — scoped to Category contributors section only. */
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] {
  position: relative !important;
  margin: 0 0 0.2rem !important;
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"]::before,
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"]::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 10px;
  width: 32px;
  z-index: 5;
  pointer-events: none;
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"]::before {
  left: 0;
  background: linear-gradient(90deg, rgba(11, 15, 20, 0.92), transparent);
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"]::after {
  right: 0;
  background: linear-gradient(270deg, rgba(11, 15, 20, 0.92), transparent);
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"],
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"][data-testid="stHorizontalBlock"] {
  flex-wrap: nowrap !important;
  justify-content: flex-start !important;
  align-items: flex-start !important;
  gap: 0.7rem !important;
  overflow-x: auto !important;
  overflow-y: hidden !important;
  padding: 0.08rem 0.3rem 0.55rem !important;
  scroll-snap-type: x proximity;
  scrollbar-width: thin;
  scrollbar-color: rgba(148, 163, 184, 0.45) rgba(15, 20, 28, 0.65);
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"]::-webkit-scrollbar {
  height: 8px;
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"]::-webkit-scrollbar-track {
  background: rgba(15, 20, 28, 0.65);
  border-radius: 999px;
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"]::-webkit-scrollbar-thumb {
  background: rgba(148, 163, 184, 0.45);
  border-radius: 999px;
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"] > div {
  flex: 0 0 auto !important;
  width: 160px !important;
  min-width: 160px !important;
  max-width: 160px !important;
  scroll-snap-align: start;
}
@media (max-width: 1400px) {
  div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"] > div {
    width: 152px !important; min-width: 152px !important; max-width: 152px !important;
  }
}
@media (min-width: 2200px) {
  div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] [data-testid="stHorizontalBlock"] > div {
    width: 168px !important; min-width: 168px !important; max-width: 168px !important;
  }
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] div[data-testid="stVerticalBlock"] {
  gap: 0.12rem !important;
}
div[class*="st-key-contrib_section"] div[class*="st-key-contrib_strip_"] div[data-testid="stElementContainer"] {
  margin: 0 !important;
}
/* Compact Exclude/Restore pill under each tile — scoped to contributors. */
div[class*="st-key-contrib_section"] div[class*="st-key-excl_"] {
  display: flex !important;
  justify-content: center;
  width: 100% !important;
  max-width: 168px !important;
  margin: 0.05rem 0 0 !important;
  position: relative;
  z-index: 6;
}
div[class*="st-key-contrib_section"] div[class*="st-key-excl_"]:not([class*="_combo_"]) {
  max-width: 160px !important;
}
div[class*="st-key-contrib_section"] div[class*="st-key-excl_"] [data-testid="stButton"] {
  margin: 0 !important;
  width: auto !important;
}
div[class*="st-key-contrib_section"] div[class*="st-key-excl_"] button {
  font-size: 0.62rem !important;
  font-weight: 800 !important;
  letter-spacing: 0.03em !important;
  text-transform: uppercase !important;
  min-height: 1.3rem !important;
  height: 1.3rem !important;
  min-width: 4.4rem !important;
  max-width: 140px !important;
  padding: 0 0.5rem !important;
  border-radius: 999px !important;
  line-height: 1 !important;
  background: rgba(11, 15, 20, 0.92) !important;
  border: 1px solid rgba(148, 163, 184, 0.4) !important;
}
.excl-chip-bar {
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.55rem;
  margin: 0 0 0.65rem;
}
.excl-chip {
  display: inline-flex; align-items: center; gap: 0.35rem;
  padding: 0.28rem 0.7rem; border-radius: 999px;
  border: 1px solid rgba(251, 191, 36, 0.4);
  background: rgba(251, 191, 36, 0.12);
  color: #FBBF24; font-size: 0.78rem; font-weight: 700;
}
.score-adj-tag {
  display: inline-block; margin-left: 0.3rem;
  font-size: 0.65rem; font-weight: 800; letter-spacing: 0.04em;
  text-transform: uppercase; color: #FBBF24;
}
.combo-row.excluded {
  opacity: 0.55;
  filter: grayscale(0.3);
}
.combo-row.excluded .produces {
  text-decoration: line-through;
  color: var(--muted);
}
.contrib-card .meta .tags {
  color: var(--muted); font-size: 0.72rem; margin-top: 0.25rem;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
/* Compact combo list — fixed small thumbs, capped height (above-the-fold). */
.combo-list {
  display: flex; flex-direction: column; gap: 0.4rem;
  max-height: min(38vh, 380px);
  overflow: auto;
  padding: 0.1rem 0.2rem 0.15rem 0;
  scrollbar-gutter: stable;
}
.combo-row {
  display: flex; flex-wrap: wrap;
  gap: 0.45rem 0.85rem;
  align-items: center;
  justify-content: space-between;
  padding: 0.45rem 0.7rem;
  border: 1px solid var(--panel-border);
  border-radius: 12px;
  background: linear-gradient(165deg, rgba(26, 34, 46, 0.96), rgba(15, 20, 28, 0.92));
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.combo-row:hover {
  border-color: rgba(45, 212, 191, 0.4);
  box-shadow: 0 8px 20px rgba(0,0,0,0.28);
}
.combo-row-head {
  min-width: 0; flex: 1 1 220px;
  display: flex; flex-direction: column; gap: 0.18rem;
}
.combo-row-head .produces {
  font-size: 0.9rem; font-weight: 700; color: var(--ink);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.combo-produces-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.28rem;
  margin: 0.1rem 0 0.05rem;
}
.combo-produces-chips .prod-chip {
  display: inline-block;
  font-size: 0.72rem;
  font-weight: 650;
  line-height: 1.25;
  padding: 0.14rem 0.45rem;
  border-radius: 999px;
  border: 1px solid rgba(94, 234, 212, 0.35);
  background: rgba(45, 212, 191, 0.10);
  color: #99F6E4;
}
.combo-produces-chips .prod-chip.tier-S {
  border-color: rgba(251, 191, 36, 0.55);
  background: rgba(251, 191, 36, 0.12);
  color: #FDE68A;
}
.combo-produces-chips .prod-chip.tier-A {
  border-color: rgba(56, 189, 248, 0.5);
  background: rgba(56, 189, 248, 0.12);
  color: #BAE6FD;
}
.combo-produces-chips .prod-chip.tier-C {
  border-color: rgba(148, 163, 184, 0.45);
  background: rgba(148, 163, 184, 0.12);
  color: #CBD5E1;
}
.combo-row-head .stats {
  font-size: 0.74rem; color: var(--muted); line-height: 1.3;
  display: flex; flex-wrap: wrap; gap: 0.15rem 0.55rem;
}
.combo-row-head .stats b { color: #CBD5E1; font-weight: 700; }
.combo-card-names {
  font-size: 0.78rem; color: #CBD5E1; line-height: 1.35;
  margin-top: 0.12rem;
}
.combo-thumbs {
  display: flex; flex-wrap: wrap; gap: 0.32rem; align-items: center;
  flex: 0 1 auto;
}
.combo-thumb {
  position: relative;
  width: 52px; height: 72px;
  flex: 0 0 52px;
  border-radius: 3px; /* ~5% of 52 */
  overflow: hidden;
  border: 1px solid rgba(51, 65, 85, 0.9);
  background: #0B0F14;
  cursor: default;
  contain: paint;
  box-shadow: inset 0 0 0 1px #0B0F14;
}
.combo-thumb img {
  position: absolute;
  left: -6%; top: -6%;
  width: 112%; height: 112%;
  margin: 0;
  max-width: none; max-height: none;
  object-fit: cover; object-position: center top;
  display: block;
  image-rendering: auto;
  border-radius: 0;
}
@media (max-width: 1100px) {
  .combo-list { max-height: min(44vh, 420px); }
}

.sr-only {
  position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
  overflow: hidden; clip: rect(0,0,0,0); white-space: nowrap; border: 0;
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
  width: 168px; max-width: 42%; height: auto;
  aspect-ratio: 5 / 7;
  border-radius: 9px; /* ~5% of 168 */
  border: 1px solid #334155; flex-shrink: 0;
  background: #0B0F14;
  image-rendering: auto;
  object-fit: cover;
  object-position: center top;
  contain: paint;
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


def _scryfall_img_tag(
    *,
    src: str,
    src_1x: str = "",
    src_2x: str = "",
    alt: str,
    width: int,
    height: int,
    css_class: str = "",
) -> str:
    """Lazy card image with density srcset capped near the render size.

    Prefer a ≤~2× downscale: tiles use small@1x / normal@2x (never large→150px).
    ``src`` is the mid/fallback URL (usually normal).
    """
    if not src:
        return (
            f'<div class="{css_class} img-fallback" style="width:{width}px;height:{height}px;'
            f'background:#0B0F14;border-radius:8px;"'
            f' aria-hidden="true"></div>'
        )
    one_x = src_1x or src
    two_x = src_2x or src
    srcset = ""
    if one_x != two_x:
        srcset = f' srcset="{_esc(one_x)} 1x, {_esc(two_x)} 2x"'
    elif one_x != src:
        srcset = f' srcset="{_esc(one_x)} 1x"'
    cls = f' class="{css_class}"' if css_class else ""
    return (
        f'<img{cls} src="{_esc(src)}"{srcset} alt="{alt}" '
        f'width="{width}" height="{height}" loading="lazy" decoding="async"/>'
    )


def _ordinal(n: int) -> str:
    n = int(n)
    if 10 <= (n % 100) <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _contrib_factor_tip_html(
    card: dict,
    *,
    category: str | None = None,
    diminish_index: int | None = None,
) -> str:
    """Clear labeled factor breakdown for contributor hover tips."""
    factors = card.get("contribution_factors") or {}
    if not factors and card.get("contribution") is None:
        return ""
    try:
        contrib = float(card.get("contribution") or 0.0)
    except (TypeError, ValueError):
        contrib = 0.0
    cat_key = category or (str(card.get("category")) if card.get("category") else "")
    cat_label = CATEGORY_LABELS.get(cat_key, cat_key or "category")
    s = float(factors.get("specificity") or 1.0)
    m = float(factors.get("magnitude") or 1.0)
    t = float(factors.get("tagger") or 1.0)
    role = float(factors.get("role") or 1.0)
    gc = float(factors.get("game_changer") or 1.0)
    cmd = float(factors.get("commander") or 1.0)
    product = s * m * t * role * gc * cmd
    # Prefer stored product when present (matches formula rounding).
    if factors.get("product") is not None:
        try:
            product = float(factors.get("product"))
        except (TypeError, ValueError):
            pass
    s_tag = factors.get("specificity_tag") or "tag"
    s_reason = factors.get("specificity_reason") or f"best tag {s_tag}"
    m_reason = factors.get("magnitude_reason") or "oracle / CMC rules"
    t_reason = factors.get("tagger_reason") or f"Tagger {factors.get('tagger_key') or 'median'}"
    role_reason = factors.get("role_reason") or "—"
    gc_reason = factors.get("game_changer_reason") or "—"
    cmd_reason = factors.get("commander_reason") or "—"

    rows = [
        ("Tag weight", f"{s:.3g}", f"({_esc(str(s_tag))}) {_esc(str(s_reason))}"),
        ("Magnitude", f"{m:.3g}", _esc(str(m_reason))),
        ("Tagger weight", f"{t:.3g}", _esc(str(t_reason))),
        ("Role", f"{role:.3g}", _esc(str(role_reason))),
        ("Game Changer", f"×{gc:.3g}", _esc(str(gc_reason))),
        ("Commander", f"×{cmd:.3g}", _esc(str(cmd_reason))),
    ]
    body = "".join(
        f"<tr><th>{lab}</th><td>{val}</td><td class='reason'>{reason}</td></tr>"
        for lab, val, reason in rows
    )
    body += (
        f"<tr class='subtotal'><th>Product</th>"
        f"<td>{product:.3g}</td>"
        f"<td class='reason'>S×M×T×role×GC×cmd</td></tr>"
    )
    notes: list[str] = []
    if factors.get("clipped"):
        hi = factors.get("clip_hi") or 8
        notes.append(
            f"Soft-capped to {float(contrib):.1f} (raw {float(factors.get('raw_uncapped') or product):.3g}, hi {hi})."
        )
    if diminish_index is not None and diminish_index >= 0:
        w = diminish_factor(int(diminish_index))
        if w < 0.999:
            pct = int(round(w * 100))
            notes.append(
                f"{_ordinal(int(diminish_index) + 1)} {cat_label} card: counts at {pct}% "
                f"(first 5 full; diminish after that, κ)."
            )
    note_html = "".join(
        f'<p class="tip-contrib-note">{_esc(n)}</p>' for n in notes
    )
    return (
        '<div class="tip-contrib">'
        f'<div class="tip-contrib-head">+{contrib:.1f} {_esc(cat_label)} contribution</div>'
        f'<table class="tip-factor-table">{body}</table>'
        f"{note_html}"
        "</div>"
    )


def _card_tip_markup(
    card: dict,
    *,
    category: str | None = None,
    diminish_index: int | None = None,
) -> str:
    name = _esc(card.get("name") or "Unknown")
    cost = _esc(card.get("mana_cost") or "—")
    type_line = _esc(card.get("type_line") or "—")
    oracle = _esc(card.get("oracle_text") or "No oracle text.")
    # Tip ~168 CSS: normal@1x (~2.9×), large@2x (~2.0×) — keep ≤~2× on retina.
    raw = str(card.get("image_normal") or card.get("image") or "")
    normal = scryfall_size_url(raw, "normal") or raw
    large = (
        str(card.get("image_large") or "")
        or scryfall_size_url(normal, "large")
        or normal
    )
    img_tag = _scryfall_img_tag(
        src=normal,
        src_1x=normal,
        src_2x=large,
        alt=name,
        width=168,
        height=234,
    )
    contrib_tip = _contrib_factor_tip_html(
        card, category=category, diminish_index=diminish_index
    )
    return (
        f'<div class="card-tip" role="tooltip">'
        f"{img_tag}"
        f'<div class="tip-body">'
        f'<div class="tip-name">{name}</div>'
        f'<div class="tip-cost">{cost}</div>'
        f'<div class="tip-type">{type_line}</div>'
        f"{contrib_tip}"
        f'<div class="tip-oracle">{oracle}</div>'
        f"</div></div>"
    )


_CONTRIB_TILE_WIDTH_PX = 160


def _render_card_exclusions(
    rows: list[dict],
    *,
    deck_key: str,
    category: str,
    show_add_tile: bool = True,
) -> None:
    """Single-row horizontal scrolling strip of contributor tiles + Exclude/Restore.

    When ``show_add_tile``, appends a contributor-sized Add-cards end-cap that
    opens the add dialog (same size/styling as card tiles).
    """
    if not rows and not show_add_tile:
        return
    # Native horizontal container (wrap=False) + CSS overflow-x. Each tile is a
    # fixed-width vertical stack so Exclude stays a stable st.button on_click.
    strip_key = f"contrib_strip_{deck_key}_{category}"
    with st.container(
        horizontal=True,
        wrap=False,
        gap="small",
        key=strip_key,
    ):
        for row in rows:
            oid = str(row.get("oracle_id") or "")
            excluded = bool(row.get("excluded"))
            manual = bool(row.get("manual"))
            with st.container(width=_CONTRIB_TILE_WIDTH_PX, gap="small"):
                st.html(
                    f'<div class="contrib-tile">'
                    f"{_contrib_card_html(row, category=category, diminish_index=_active_diminish_index(rows, row))}"
                    f"</div>"
                )
                if not oid:
                    continue
                if manual and not excluded:
                    st.button(
                        "Remove",
                        key=f"rm_incl_{deck_key}_{category}_{oid}",
                        type="tertiary",
                        width="content",
                        on_click=_remove_inclusion,
                        args=(deck_key, category, oid),
                        help="Remove this manual addition from the category",
                    )
                st.button(
                    "Restore" if excluded else "Exclude",
                    key=f"excl_{deck_key}_{category}_{oid}",
                    type="tertiary",
                    width="content",
                    on_click=_toggle_exclusion,
                    args=(deck_key, category, oid),
                    help=(
                        "Restore this card to the category signal"
                        if excluded
                        else "Exclude this card from this category only"
                    ),
                )
        if show_add_tile and category != "combo":
            with st.container(
                width=_CONTRIB_TILE_WIDTH_PX,
                gap="small",
                key=f"add_strip_{deck_key}_{category}",
            ):
                # The button itself is the contributor-sized tile (CSS ::before plus).
                st.button(
                    "Add cards",
                    key=f"open_add_cards_{deck_key}_{category}",
                    type="tertiary",
                    width="stretch",
                    help="Manually add deck cards to this category (session only)",
                    on_click=_open_add_cards_dialog,
                    args=(deck_key, category),
                )


def _render_combo_exclusions(combos: list[dict], *, deck_key: str) -> None:
    """Compact combo list with a fixed-footprint Exclude/Restore under each row."""
    if not combos:
        return
    for combo in combos:
        vid = str(combo.get("variant_id") or "")
        excluded = bool(combo.get("excluded"))
        st.html(_combo_row_html(combo))
        if not vid:
            continue
        st.button(
            "Restore" if excluded else "Exclude",
            key=f"excl_{deck_key}_combo_{vid}",
            type="tertiary",
            width="content",
            on_click=_toggle_exclusion,
            args=(deck_key, "combo", vid),
            help=(
                "Restore this combo to Combo potential"
                if excluded
                else "Exclude this combo from Combo potential"
            ),
        )


def _contrib_card_html(
    row: dict,
    *,
    category: str | None = None,
    diminish_index: int | None = None,
) -> str:
    tags = ", ".join(row.get("tags") or []) or "—"
    qty = row.get("qty") or 1
    qty_bit = f" ×{qty}" if qty > 1 else ""
    # Cap downscale ~2×: small@1x (146→160), normal@2x (488→320). Never large@150.
    raw = str(row.get("image_normal") or row.get("image") or "")
    small = (
        str(row.get("image") or "")
        or scryfall_size_url(raw, "small")
        or raw
    )
    small = scryfall_size_url(small, "small") or small
    normal = scryfall_size_url(raw, "normal") or raw
    name = _esc(row.get("name") or "")
    excluded = bool(row.get("excluded"))
    manual = bool(row.get("manual"))
    cls = "contrib-card"
    if manual:
        cls += " manual"
    if excluded:
        cls += " excluded"
    if row.get("is_commander"):
        cls += " commander"
    badges = ""
    if excluded:
        badges += '<span class="contrib-excl-badge">Excluded</span>'
    elif manual:
        badges += '<span class="contrib-manual-badge">Manual</span>'
    if row.get("is_commander") and not excluded:
        badges += '<span class="contrib-cmd-badge">Commander</span>'
    try:
        contrib_val = float(row.get("contribution") or 0.0)
    except (TypeError, ValueError):
        contrib_val = 0.0
    contrib_bit = (
        "excluded"
        if excluded
        else f"+{contrib_val:.1f}"
    )
    # Integer display size matching default CSS breakpoint (160×224 = 5:7).
    img_tag = _scryfall_img_tag(
        src=normal,
        src_1x=small,
        src_2x=normal,
        alt=name,
        width=160,
        height=224,
        css_class="contrib-thumb",
    )
    img_block = f'<div class="thumb-wrap">{img_tag}</div>'
    return (
        f'<div class="{cls}" data-card-hover="1">'
        f"{badges}"
        f"{img_block}"
        f'<div class="meta"><strong>{name}{qty_bit}</strong>'
        f'<div class="tags">{_esc(tags)} · {contrib_bit}</div></div>'
        f"{_card_tip_markup(row, category=category, diminish_index=diminish_index)}"
        f"</div>"
    )


def _active_diminish_index(rows: list[dict], row: dict) -> int | None:
    """0-based rank among non-excluded rows sorted by contribution desc."""
    if row.get("excluded"):
        return None
    active = [r for r in rows if not r.get("excluded")]
    active_sorted = sorted(
        active,
        key=lambda r: (
            -float(r.get("contribution") or 0.0),
            -int(r.get("qty") or 1),
            str(r.get("name") or "").lower(),
        ),
    )
    oid = str(row.get("oracle_id") or "")
    for i, r in enumerate(active_sorted):
        if oid and str(r.get("oracle_id") or "") == oid:
            return i
        if r is row or (r.get("name") == row.get("name") and r.get("contribution") == row.get("contribution")):
            return i
    return None


def _contrib_rows_html(rows: list[dict], *, category: str | None = None) -> str:
    bits = ['<div class="contrib-strip-shell"><div class="contrib-strip-track">']
    for row in rows:
        bits.append(
            f'<div class="contrib-tile">'
            f"{_contrib_card_html(row, category=category, diminish_index=_active_diminish_index(rows, row))}"
            f"</div>"
        )
    bits.append("</div></div>")
    return "".join(bits)


def _combo_thumb_html(piece: dict) -> str:
    """Fixed-size combo piece thumb with hover tip."""
    name = _esc(piece.get("name") or "")
    # 52×72 CSS (104×144 @2x): small (146) covers both — avoid normal/large downscale.
    raw = str(piece.get("image") or piece.get("image_normal") or "")
    small = scryfall_size_url(raw, "small") or raw
    img_tag = _scryfall_img_tag(
        src=small,
        src_1x=small,
        src_2x=small,
        alt=name,
        width=52,
        height=72,
    )
    if not small:
        img_tag = f'<span class="sr-only">{name}</span>'
    return (
        f'<div class="combo-thumb" data-card-hover="1" title="{name}">'
        f"{img_tag}"
        f"{_card_tip_markup(piece)}"
        f"</div>"
    )


def _combo_produces_chips_html(combo: dict) -> str:
    """All Spellbook produces as chips (no +N more truncation)."""
    primary = str(combo.get("produces") or "")
    all_p = [str(p) for p in (combo.get("produces_all") or []) if p]
    if primary and primary not in all_p:
        all_p = [primary] + all_p
    if not all_p and primary:
        all_p = [primary]
    if not all_p:
        all_p = ["Combo"]
    # Dedupe preserving order.
    seen: set[str] = set()
    ordered: list[str] = []
    for p in all_p:
        if p in seen:
            continue
        seen.add(p)
        ordered.append(p)
    from mtg_app.combos import tier_letter_for_produce

    chips = []
    for p in ordered:
        letter = tier_letter_for_produce(p)
        cls = "prod-chip"
        if letter in ("S", "A", "C"):
            cls += f" tier-{letter}"
        chips.append(f'<span class="{cls}">{_esc(p)}</span>')
    return '<div class="combo-produces-chips">' + "".join(chips) + "</div>"


def _combo_row_html(combo: dict) -> str:
    produces = _esc(combo.get("produces") or "Combo")
    weight = float(combo.get("weight") or 0.0)
    n_cards = int(combo.get("n_cards") or 0)
    n_cmd = int(combo.get("n_commanders") or 0)
    includes_cmd = bool(combo.get("includes_commander")) or n_cmd > 0
    excluded = bool(combo.get("excluded"))
    if not n_cards and not includes_cmd:
        n_cards = len(combo.get("card_rows") or [])
    if includes_cmd:
        card_count_label = (
            f"<b>{n_cards}</b> card{'s' if n_cards != 1 else ''} + commander"
        )
    else:
        card_count_label = f"<b>{n_cards}</b> cards"
    total_mv = float(combo.get("total_mv") or 0.0)
    bracket = _esc(combo.get("bracketTag") or "—")
    pop = combo.get("popularity", 0)
    tier = _esc(str(combo.get("tier") or "B"))
    tier_mult = combo.get("tier_mult")
    try:
        tier_bit = f"tier <b>{tier}</b> ×{float(tier_mult):.2f}"
    except (TypeError, ValueError):
        tier_bit = f"tier <b>{tier}</b>"
    card_names = combo.get("card_names") or [
        (p.get("name") or "?") for p in (combo.get("card_rows") or [])
    ]
    cards_line = " · ".join(_esc(n) for n in card_names)
    thumbs = "".join(_combo_thumb_html(p) for p in (combo.get("card_rows") or []))
    row_cls = "combo-row excluded" if excluded else "combo-row"
    badge = '<span class="contrib-excl-badge">Excluded</span>' if excluded else ""
    return (
        f'<div class="{row_cls}">'
        '<div class="combo-row-head">'
        f'<div class="produces">{produces}{badge}</div>'
        f"{_combo_produces_chips_html(combo)}"
        '<div class="stats">'
        f"<span>weight <b>{weight:.4f}</b></span>"
        f"<span>{tier_bit}</span>"
        f"<span>{card_count_label}</span>"
        f"<span>MV <b>{total_mv:.1f}</b></span>"
        f"<span>bracket <b>{bracket}</b></span>"
        f"<span>pop <b>{_esc(pop)}</b></span>"
        "</div>"
        f'<div class="combo-card-names">{cards_line}</div>'
        "</div>"
        f'<div class="combo-thumbs">{thumbs}</div>'
        "</div>"
    )


def _combo_list_html(combos: list[dict]) -> str:
    """Compact combo rows: produces + weight/count/MV + small card thumbs."""
    if not combos:
        return (
            '<div class="empty-state" style="padding:1.2rem;">'
            "<h3>No combos</h3>"
            "<p>No combo lines resolved for this deck in the current pod.</p>"
            "</div>"
        )
    return (
        '<div class="combo-list">'
        + "".join(_combo_row_html(c) for c in combos)
        + "</div>"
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
    # Re-inject cleanup each Streamlit run (script may already be bound) so
    # orphaned body-portaled tips from a prior run are swept immediately.
    st.html(
        """
<script>
(function () {
  window.__mtgTipAnchors = window.__mtgTipAnchors || new WeakMap();

  function sidebarRight() {
    const sb = document.querySelector('[data-testid="stSidebar"]');
    if (!sb) return 8;
    const r = sb.getBoundingClientRect();
    return (r.width > 40 && r.right > 0) ? Math.max(8, r.right + 8) : 8;
  }

  function tipForAnchor(anchor) {
    if (!anchor) return null;
    let tip = anchor.querySelector(".card-tip");
    if (tip) return tip;
    const tips = document.body.querySelectorAll(":scope > .card-tip");
    for (let i = 0; i < tips.length; i++) {
      if (window.__mtgTipAnchors.get(tips[i]) === anchor) return tips[i];
    }
    return null;
  }

  window.__mtgHideAllTips = function () {
    const tips = document.querySelectorAll("body > .card-tip, .card-tip.is-visible");
    tips.forEach(function (tip) {
      tip.classList.remove("is-visible");
      tip.style.display = "none";
      tip.style.visibility = "";
      tip.style.left = "";
      tip.style.top = "";
      const anchor = window.__mtgTipAnchors.get(tip);
      if (anchor && document.contains(anchor) && tip.parentElement === document.body) {
        try { anchor.appendChild(tip); } catch (e) { /* detached */ }
      } else if (tip.parentElement === document.body && (!anchor || !document.contains(anchor))) {
        // Orphan portaled tip from a Streamlit remount — remove so it cannot stick.
        tip.remove();
      }
    });
  };

  window.__mtgSweepOrphanTips = function () {
    document.querySelectorAll("body > .card-tip").forEach(function (tip) {
      const anchor = window.__mtgTipAnchors.get(tip);
      if (!anchor || !document.contains(anchor)) {
        tip.remove();
        return;
      }
      // Anchor remounted / no longer hovered → hide.
      if (!anchor.matches(":hover")) {
        tip.classList.remove("is-visible");
        tip.style.display = "none";
        tip.style.visibility = "";
        try { anchor.appendChild(tip); } catch (e) { tip.remove(); }
      }
    });
  };

  window.__mtgPlaceTip = function (anchor, tip) {
    if (!anchor || !tip || !document.contains(anchor)) return;
    // One tip at a time.
    document.querySelectorAll("body > .card-tip.is-visible, .card-tip.is-visible").forEach(function (other) {
      if (other !== tip) window.__mtgRestoreTip(other);
    });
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
    tip.style.left = "";
    tip.style.top = "";
    const anchor = window.__mtgTipAnchors.get(tip);
    if (anchor && document.contains(anchor) && tip.parentElement === document.body) {
      try { anchor.appendChild(tip); } catch (e) { tip.remove(); }
    } else if (!anchor || !document.contains(anchor)) {
      if (tip.parentElement === document.body) tip.remove();
    }
  };

  if (!window.__mtgTipBound) {
    window.__mtgTipBound = true;

    document.addEventListener("mouseover", function (ev) {
      const anchor = ev.target && ev.target.closest
        ? ev.target.closest("[data-card-hover]")
        : null;
      if (!anchor) return;
      const tip = tipForAnchor(anchor);
      if (!tip) return;
      window.__mtgPlaceTip(anchor, tip);
    }, true);

    document.addEventListener("mousemove", function (ev) {
      const tip = document.querySelector("body > .card-tip.is-visible");
      if (!tip) return;
      const anchor = window.__mtgTipAnchors.get(tip);
      if (!anchor || !document.contains(anchor)) {
        tip.remove();
        return;
      }
      const over = ev.target && ev.target.closest
        ? ev.target.closest("[data-card-hover]")
        : null;
      if (over !== anchor && !(over && anchor.contains(over))) {
        // Pointer left the anchor (common after Streamlit DOM replace).
        window.__mtgRestoreTip(tip);
        return;
      }
      window.__mtgPlaceTip(anchor, tip);
    }, true);

    document.addEventListener("mouseout", function (ev) {
      const anchor = ev.target && ev.target.closest
        ? ev.target.closest("[data-card-hover]")
        : null;
      if (!anchor) return;
      const related = ev.relatedTarget;
      if (related && anchor.contains(related)) return;
      const tip = tipForAnchor(anchor);
      if (tip) window.__mtgRestoreTip(tip);
    }, true);

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") window.__mtgHideAllTips();
    }, true);

    window.addEventListener("scroll", function () {
      window.__mtgHideAllTips();
    }, true);

    window.addEventListener("blur", function () {
      window.__mtgHideAllTips();
    });

    window.addEventListener("resize", function () {
      const tip = document.querySelector("body > .card-tip.is-visible");
      if (!tip) return;
      const anchor = window.__mtgTipAnchors.get(tip);
      if (!anchor || !document.contains(anchor)) {
        tip.remove();
        return;
      }
      window.__mtgPlaceTip(anchor, tip);
    });

    // Streamlit remounts replace tiles while tips sit on document.body.
    const mo = new MutationObserver(function () {
      if (window.__mtgTipSweepQueued) return;
      window.__mtgTipSweepQueued = true;
      requestAnimationFrame(function () {
        window.__mtgTipSweepQueued = false;
        window.__mtgSweepOrphanTips();
      });
    });
    mo.observe(document.body, { childList: true, subtree: true });
    window.__mtgTipObserver = mo;
  }

  // Every Streamlit script rerun: clear leftovers from the previous paint.
  window.__mtgHideAllTips();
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


PRESSURE_WHY = {
    "board_wipes": "Boosted by opponents’ go-wide presence",
    "removal": "Boosted by opponents’ go-wide / combo",
    "interaction": "Boosted by opponents’ combo density",
    "protection": "Boosted by opponents’ combo density",
    "silence_flash": "Boosted by opponents’ combo density",
    "recursion": "Boosted by opponents’ wipes / removal",
    "stax": "Boosted by opponents’ combo density",
}


def _tooltip_chrome() -> dict:
    """Shared dark-card tooltip chrome (string templates only — no JS formatters)."""
    return {
        "backgroundColor": "rgba(26, 34, 46, 0.97)",
        "borderColor": "#3B4A60",
        "borderWidth": 1,
        "padding": [12, 14],
        "textStyle": {
            "color": "#E8EEF6",
            "fontSize": 13,
            "fontFamily": "Sora, 'Segoe UI', sans-serif",
        },
        "extraCssText": (
            "box-shadow:0 18px 40px rgba(0,0,0,0.5);"
            "border-radius:12px;"
            "backdrop-filter:blur(10px);"
            "max-width:360px;"
            "white-space:normal;"
            "line-height:1.45;"
        ),
        "confine": False,
        "appendToBody": True,
        "renderMode": "html",
        "className": "mtg-echarts-tip",
    }


def _pressure_reason(cat: str, mult: float) -> str:
    if abs(mult - 1.0) < 0.03:
        return "No opponent-pressure shift"
    why = PRESSURE_WHY.get(cat)
    if mult > 1.0 and why:
        return why
    if mult < 1.0:
        return "Softened vs this pod’s pressure profile"
    return "Adjusted for opponent pressure"


def _raw_signal_line(d: dict, cat: str) -> str:
    raw = float(d.get("raw", {}).get(cat, 0.0) or 0.0)
    if cat == "combo":
        n = len(d.get("combo_details") or d.get("combos") or [])
        return f"{n} combo{'s' if n != 1 else ''} · weight sum {raw:.2f}"
    n = len((d.get("category_contributions") or {}).get(cat) or [])
    count = n if n else int(round(raw))
    return f"{count} card{'s' if count != 1 else ''} matched"


def _top_contributor_names(d: dict, cat: str, limit: int = 3) -> str:
    if cat == "combo":
        combos = d.get("combo_details") or []
        names = [str(c.get("produces") or "Combo") for c in combos[:limit]]
        return " · ".join(names) if names else "—"
    rows = (d.get("category_contributions") or {}).get(cat) or []
    names = [str(r.get("name") or "?") for r in rows[:limit]]
    return " · ".join(names) if names else "—"


def _category_rank(pod: list[dict], deck_idx: int, cat: str) -> int:
    ordered = sorted(
        range(len(pod)),
        key=lambda i: float(pod[i]["category_scores"].get(cat, 0.0)),
        reverse=True,
    )
    for rank, i in enumerate(ordered, start=1):
        if i == deck_idx:
            return rank
    return len(pod)


def _tip_cell_fields(pod: list[dict], colors: list[str], deck_idx: int, cat: str) -> dict:
    d = pod[deck_idx]
    color = colors[deck_idx % len(colors)]
    adj = float(d["category_scores"].get(cat, 0.0))
    base = float(d["category_scores_base"].get(cat, 0.0))
    mult = float(d["opponent_multipliers"].get(cat, 1.0))
    rank = _category_rank(pod, deck_idx, cat)
    n = len(pod)
    return {
        "deck": d["name"],
        "category": CATEGORY_LABELS[cat],
        "adjusted": f"{adj:.1f}",
        "base": f"{base:.1f}",
        "mult": f"×{mult:.2f}",
        "why": _pressure_reason(cat, mult),
        "signal": _raw_signal_line(d, cat),
        "rank": f"#{rank} of {n}",
        "top": _top_contributor_names(d, cat),
        "color": color,
        "score": round(adj, 1),
    }


def _rich_tip_formatter(
    *,
    deck_i: int,
    cat_i: int,
    adj_i: int,
    base_i: int,
    mult_i: int,
    why_i: int,
    signal_i: int,
    rank_i: int,
    top_i: int,
    color_i: int,
) -> str:
    """HTML tooltip template; values come from dataset dimensions via {@[i]}."""
    return (
        "<div style='min-width:248px;'>"
        "<div style='display:flex;align-items:center;gap:8px;margin:0 0 8px 0;'>"
        f"<span style='width:11px;height:11px;border-radius:999px;background:{{@[{color_i}]}};"
        "box-shadow:0 0 0 2px rgba(255,255,255,0.14);flex-shrink:0;display:inline-block;'></span>"
        f"<span style='font-weight:700;font-size:14px;color:#F8FAFC;'>{{@[{deck_i}]}}</span>"
        "</div>"
        f"<div style='color:#94A3B8;font-size:11px;letter-spacing:0.07em;"
        f"text-transform:uppercase;font-weight:700;'>{{@[{cat_i}]}}</div>"
        f"<div style='font-size:22px;font-weight:700;color:#F8FAFC;margin:2px 0 8px;'>"
        f"{{@[{adj_i}]}}</div>"
        "<div style='font-size:12.5px;color:#CBD5E1;'>"
        f"Base <b style='color:#E8EEF6;'>{{@[{base_i}]}}</b>"
        f" · Pressure <b style='color:#5EEAD4;'>{{@[{mult_i}]}}</b><br/>"
        f"<span style='color:#94A3B8;'>{{@[{why_i}]}}</span><br/>"
        f"{{@[{signal_i}]}}<br/>"
        f"Rank <b style='color:#E8EEF6;'>{{@[{rank_i}]}}</b> in this category<br/>"
        f"<span style='color:#94A3B8;'>Top</span> {{@[{top_i}]}}"
        "</div></div>"
    )


def _radar_point_tip_html(f: dict) -> str:
    """Pre-baked HTML tip (Streamlit forbids JS formatters; constants work)."""
    return (
        "<div style='min-width:220px;'>"
        "<div style='display:flex;align-items:center;gap:8px;margin:0 0 8px 0;'>"
        f"<span style='width:11px;height:11px;border-radius:999px;background:{f['color']};"
        "box-shadow:0 0 0 2px rgba(255,255,255,0.14);flex-shrink:0;"
        "display:inline-block;'></span>"
        f"<span style='font-weight:700;font-size:14px;color:#F8FAFC;'>{_esc(f['deck'])}</span>"
        "</div>"
        f"<div style='color:#94A3B8;font-size:11px;letter-spacing:0.07em;"
        f"text-transform:uppercase;font-weight:700;'>{_esc(f['category'])}</div>"
        f"<div style='font-size:22px;font-weight:700;color:#F8FAFC;margin:2px 0 6px;'>"
        f"{_esc(f['adjusted'])}</div>"
        "<div style='font-size:12.5px;color:#CBD5E1;'>"
        f"Rank <b style='color:#E8EEF6;'>{_esc(f['rank'])}</b> in this category"
        "</div></div>"
    )


def _radar_option(pod: list[dict], colors: list[str]) -> dict:
    """Native ECharts radar — closed polygons, unique axis labels, centered."""
    # Fixed 0–100 scale on every axis (share-of-leader; tip/heatmap keep exact >100).
    indicators = [{"name": lab, "max": 100, "min": 0} for lab in RADAR_LABELS_ORDERED]
    series_data = []
    for i, d in enumerate(pod):
        color = colors[i % len(colors)]
        values = [
            min(100.0, max(0.0, round(float(d["category_scores"].get(c, 0.0)), 1)))
            for c in CAT_ORDER
        ]
        tip_lines = []
        for c in CAT_ORDER:
            f = _tip_cell_fields(pod, colors, i, c)
            tip_lines.append(
                f"{CATEGORY_LABELS[c]}: {f['adjusted']} ({f['rank']})"
            )
        series_data.append(
            {
                "name": d["name"],
                "value": values,
                "areaStyle": {"opacity": 0.38, "color": color},
                "lineStyle": {"width": 2.6, "color": color},
                "itemStyle": {"color": color, "borderWidth": 0},
                "symbol": "circle",
                "symbolSize": 7,
                "tooltip": {
                    "formatter": (
                        "<div style='min-width:200px;'>"
                        f"<div style='display:flex;align-items:center;gap:8px;margin-bottom:6px;'>"
                        f"<span style='width:10px;height:10px;border-radius:999px;background:{color};"
                        "display:inline-block;'></span>"
                        f"<b style='color:#F8FAFC;'>{_esc(d['name'])}</b></div>"
                        "<div style='font-size:12px;color:#CBD5E1;line-height:1.45;'>"
                        + "<br/>".join(_esc(t) for t in tip_lines)
                        + "</div></div>"
                    )
                },
            }
        )
    # Legend is drawn outside the chart (Streamlit caption) so the radar fills the panel.
    return {
        "backgroundColor": "transparent",
        "color": colors[: len(pod)],
        "animationDuration": 400,
        "tooltip": {**_tooltip_chrome(), "trigger": "item"},
        "legend": {"show": False},
        "radar": {
            "indicator": indicators,
            "center": ["50%", "52%"],
            "radius": "75%",
            # Half-step offset so Prot./Recur. aren't both parked on the bottom rim.
            "startAngle": 90 + (360 / max(len(indicators), 1)) / 2,
            "shape": "polygon",
            "axisName": {
                "color": "#E2E8F0",
                "fontWeight": 700,
                "fontSize": 12,
                "fontFamily": "Source Sans 3, Segoe UI, sans-serif",
                "overflow": "truncate",
                "width": 86,
            },
            "axisNameGap": 16,
            "splitNumber": 4,
            "splitArea": {
                "show": True,
                "areaStyle": {
                    "color": [
                        "rgba(15,20,28,0.55)",
                        "rgba(36,48,65,0.22)",
                        "rgba(15,20,28,0.45)",
                        "rgba(36,48,65,0.18)",
                    ]
                },
            },
            "axisLine": {"lineStyle": {"color": "rgba(148,163,184,0.35)"}},
            "splitLine": {"lineStyle": {"color": "rgba(148,163,184,0.28)"}},
        },
        "series": [
            {
                "type": "radar",
                "name": "Pod categories",
                "data": series_data,
                "symbol": "circle",
                "symbolSize": 6,
                "emphasis": {
                    "lineStyle": {"width": 3.2},
                    "areaStyle": {"opacity": 0.45},
                },
            }
        ],
    }


def _heatmap_deck_axis_html(pod: list[dict], colors: list[str]) -> str:
    """Equal-width column headers: accent chip + name (flex), centered per column.

    ECharts rich-text chips used a fixed name box width, so short/long labels
    shifted the painted dot relative to the visible text. HTML flex keeps the
    chip glued to the name and centers that pair under each heatmap column.
    """
    cols: list[str] = []
    for i, d in enumerate(pod):
        name = _esc(d.get("name") or "Deck")
        color = colors[i % len(colors)]
        cols.append(
            f'<div class="heat-deck-col" title="{name}">'
            f'<div class="heat-deck-col-inner">'
            f'<span class="heat-deck-chip" style="background:{color}"></span>'
            f'<span class="heat-deck-name">{name}</span>'
            f"</div></div>"
        )
    return (
        '<div class="heat-deck-axis" aria-hidden="false">'
        f'<div class="heat-deck-track">{"".join(cols)}</div>'
        "</div>"
    )


def _heatmap_option(pod: list[dict], colors: list[str]) -> dict:
    # Plain arrays keep visualMap reliable; tip fields ride along as extra dims.
    # value layout: x, y, score(number), deck, category, adjusted, base, mult,
    # why, signal, rank, top, color
    data: list[list] = []
    scores: list[float] = []
    for yi, cat in enumerate(CAT_ORDER):
        for xi, _d in enumerate(pod):
            f = _tip_cell_fields(pod, colors, xi, cat)
            score = float(f["score"])
            scores.append(score)
            data.append(
                [
                    int(xi),
                    int(yi),
                    score,
                    f["deck"],
                    f["category"],
                    f["adjusted"],
                    f["base"],
                    f["mult"],
                    f["why"],
                    f["signal"],
                    f["rank"],
                    f["top"],
                    f["color"],
                ]
            )
    tip = _rich_tip_formatter(
        deck_i=3,
        cat_i=4,
        adj_i=5,
        base_i=6,
        mult_i=7,
        why_i=8,
        signal_i=9,
        rank_i=10,
        top_i=11,
        color_i=12,
    )
    # x labels live in HTML above the chart (chip+name flex); keep category keys only.
    deck_keys = [str(i) for i in range(len(pod))]
    # Scale must cover observed adjusted scores (can exceed 100 under pressure).
    data_max = max(scores) if scores else 100.0
    vmax = max(120.0, float(int(data_max + 9.999) // 10 * 10))
    axis_font = {
        "color": "#94A3B8",
        "fontSize": 12,
        "fontWeight": 600,
        "fontFamily": "Source Sans 3, Segoe UI, sans-serif",
    }
    return {
        "backgroundColor": "transparent",
        # No palette `color` — it fights visualMap on heatmaps.
        "tooltip": {
            **_tooltip_chrome(),
            "trigger": "item",
            "formatter": tip,
        },
        "grid": {
            "left": 138,
            "right": 18,
            "top": 8,
            "bottom": 44,
            "containLabel": False,
        },
        "xAxis": {
            "type": "category",
            "data": deck_keys,
            "splitArea": {"show": False},
            "axisLabel": {"show": False},
            "axisTick": {"show": False},
            "axisLine": {"lineStyle": {"color": "rgba(148,163,184,0.28)"}},
        },
        "yAxis": {
            "type": "category",
            "data": CAT_LABELS_ORDERED,
            "inverse": True,
            "axisLabel": {
                **axis_font,
                "fontWeight": 700,
                "align": "right",
                "margin": 12,
                "width": 118,
                "overflow": "truncate",
                "ellipsis": "…",
            },
            "axisTick": {"show": False},
            "axisLine": {"show": False},
            "splitArea": {"show": False},
            "splitLine": {"show": False},
        },
        "visualMap": {
            "type": "continuous",
            "min": 0,
            "max": vmax,
            # Bind explicitly to the numeric score (index 2), not tip strings.
            "dimension": 2,
            "calculable": False,
            "orient": "horizontal",
            "left": "center",
            "bottom": 6,
            # Horizontal bar: itemWidth = thickness, itemHeight = length.
            "itemWidth": 10,
            "itemHeight": min(360, 72 * max(len(pod), 2)),
            "text": [f"{vmax:.0f}", "0"],
            "textGap": 10,
            "textStyle": {**axis_font, "fontSize": 11},
            "inRange": {
                # Panel dark → teal/sky accents (matches site --accent / bg washes).
                "color": [
                    "#121821",
                    "#1A2836",
                    "#155E75",
                    "#0E7490",
                    "#14B8A6",
                    "#2DD4BF",
                    "#5EEAD4",
                    "#38BDF8",
                    "#7DD3FC",
                ]
            },
            "outOfRange": {"color": "#151B24"},
            "borderColor": "transparent",
            "backgroundColor": "transparent",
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
                    "fontFamily": "Source Sans 3, Segoe UI, sans-serif",
                    "formatter": "{@[2]}",
                    "textBorderColor": "rgba(11,15,20,0.88)",
                    "textBorderWidth": 2,
                },
                "itemStyle": {
                    # Dark gaps + soft radius echo glass-panel / deck-slot cards.
                    "borderColor": "rgba(11,15,20,0.92)",
                    "borderWidth": 3,
                    "borderRadius": 8,
                },
                "emphasis": {
                    "itemStyle": {
                        "shadowBlur": 12,
                        "shadowColor": "rgba(45,212,191,0.45)",
                        "borderColor": "#5EEAD4",
                        "borderWidth": 2,
                        "borderRadius": 8,
                    }
                },
                "tooltip": {"formatter": tip},
            }
        ],
    }


def _per_deck_bars(d: dict, color: str, pod: list[dict] | None = None) -> dict:
    deck_idx = 0
    colors = [color]
    local_pod = pod or [d]
    if pod:
        for i, other in enumerate(pod):
            if other is d or other.get("name") == d.get("name"):
                deck_idx = i
                break
        colors = [DECK_COLORS[i % len(DECK_COLORS)] for i in range(len(pod))]
        colors[deck_idx] = color

    cats = [CATEGORY_LABELS[c] for c in CAT_ORDER]
    # One bar series per category with a constant pre-baked HTML tip
    # (same approach as radar scatter tips — Streamlit forbids JS formatters).
    series = []
    for i, cat in enumerate(CAT_ORDER):
        f = _tip_cell_fields(local_pod, colors, deck_idx, cat)
        padded: list[float | None] = [None] * len(CAT_ORDER)
        padded[i] = f["score"]
        series.append(
            {
                "type": "bar",
                "name": f["category"],
                "data": padded,
                "barMaxWidth": 14,
                "barGap": "-100%",
                "label": {
                    "show": True,
                    "position": "right",
                    "formatter": f"{f['adjusted']}",
                    "fontSize": 12,
                    "fontWeight": 700,
                    "color": "#E8EEF6",
                },
                "itemStyle": {"color": color, "borderRadius": [0, 7, 7, 0]},
                "tooltip": {
                    "formatter": (
                        "<div style='min-width:248px;'>"
                        "<div style='display:flex;align-items:center;gap:8px;margin:0 0 8px 0;'>"
                        f"<span style='width:11px;height:11px;border-radius:999px;background:{f['color']};"
                        "box-shadow:0 0 0 2px rgba(255,255,255,0.14);flex-shrink:0;"
                        "display:inline-block;'></span>"
                        f"<span style='font-weight:700;font-size:14px;color:#F8FAFC;'>{_esc(f['deck'])}</span>"
                        "</div>"
                        f"<div style='color:#94A3B8;font-size:11px;letter-spacing:0.07em;"
                        f"text-transform:uppercase;font-weight:700;'>{_esc(f['category'])}</div>"
                        f"<div style='font-size:22px;font-weight:700;color:#F8FAFC;margin:2px 0 8px;'>"
                        f"{_esc(f['adjusted'])}</div>"
                        "<div style='font-size:12.5px;color:#CBD5E1;'>"
                        f"Base <b style='color:#E8EEF6;'>{_esc(f['base'])}</b>"
                        f" · Pressure <b style='color:#5EEAD4;'>{_esc(f['mult'])}</b><br/>"
                        f"<span style='color:#94A3B8;'>{_esc(f['why'])}</span><br/>"
                        f"{_esc(f['signal'])}<br/>"
                        f"Rank <b style='color:#E8EEF6;'>{_esc(f['rank'])}</b> in this category<br/>"
                        f"<span style='color:#94A3B8;'>Top</span> {_esc(f['top'])}"
                        "</div></div>"
                    )
                },
            }
        )

    return {
        "backgroundColor": "transparent",
        "color": [color],
        "tooltip": {**_tooltip_chrome(), "trigger": "item"},
        "grid": {"left": 168, "right": 52, "top": 10, "bottom": 12, "containLabel": False},
        "xAxis": {
            "type": "value",
            "max": 125,
            "axisLabel": {**_chart_text_style(), "fontSize": 11},
            "splitLine": {"lineStyle": {"color": "#243041"}},
        },
        "yAxis": {
            "type": "category",
            "data": cats,
            "inverse": True,
            "axisLabel": {
                **_chart_text_style(),
                "fontWeight": 700,
                "fontSize": 12,
                "interval": 0,
                "hideOverlap": False,
            },
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "series": series,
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
    viewing: bool = False,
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
    # Ranking banners are clickable (transparent button overlay); detail header is not.
    if compact and not detail:
        cls += " clickable"
    viewing_html = (
        '<div class="deck-banner-pill">Viewing</div>' if viewing else ""
    )
    hint_html = (
        '<div class="deck-banner-hint">Click to view details</div>'
        if compact and not detail
        else ""
    )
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
  {viewing_html}
  {hint_html}
  <div class="deck-banner-text">
    {rank_html}
    <div class="score">{d["overall"]:.0f}</div>
    <p class="name">{d["name"]}</p>
    <p class="cmd">{cmds}</p>
  </div>
</div>
"""


def _detail_header_html(d: dict, *, color: str, rank: int) -> str:
    """Compact side-by-side art + score + short oracle for the detail pane."""
    arts = _commander_arts(d)
    art_urls = [
        a.get("art") or a.get("full") or ""
        for a in arts
        if a.get("art") or a.get("full")
    ]
    cmds = ", ".join(d.get("commanders") or []) or "—"
    if len(art_urls) >= 2:
        arts_html = f"""
<div class="deck-banner-arts">
  <div class="deck-banner-art partner-a" style="background-image:url('{art_urls[0]}')"></div>
  <div class="deck-banner-art partner-b" style="background-image:url('{art_urls[1]}')"></div>
  <div class="deck-banner-seam"></div>
</div>"""
    elif art_urls:
        arts_html = f"""
<div class="deck-banner-arts">
  <div class="deck-banner-art" style="background-image:url('{art_urls[0]}')"></div>
</div>"""
    else:
        arts_html = '<div class="deck-banner-arts"></div>'

    oracle_bits: list[str] = []
    for cmd in (d.get("commander_oracle") or [])[:2]:
        faces = cmd.get("faces") or []
        for face in faces[:1]:
            text = (face.get("oracle_text") or "").strip()
            if text:
                oracle_bits.append(text)
    oracle_block = ""
    if oracle_bits:
        oracle_block = (
            '<div class="detail-oracle">'
            + _esc("\n\n".join(oracle_bits)[:520])
            + "</div>"
        )

    return f"""
<div class="detail-header" style="--accent:{color}; position:relative;">
  <div class="detail-accent"></div>
  <div class="detail-art">{arts_html}</div>
  <div class="detail-side">
    <div class="rank">Rank {rank}</div>
    <div class="score">{d["overall"]:.0f}</div>
    <p class="name">{_esc(d.get("name") or "Deck")}</p>
    <p class="cmd">{_esc(cmds)}</p>
    {oracle_block}
  </div>
</div>
"""


def _workspace_is_detail(value: object) -> bool:
    """True when the workspace control is on the detail tab (stable internal value)."""
    return str(value or "") not in ("", "Compare")


def _detail_tab_label(pod: list[dict]) -> str:
    idx = int(st.session_state.get("selected_deck_idx") or 0)
    idx = max(0, min(idx, max(len(pod) - 1, 0)))
    name = str((pod[idx].get("name") if pod else None) or "Deck")
    if len(name) > 28:
        name = name[:27] + "…"
    return f"Deck detail: {name}"


def _migrate_workspace_seg() -> None:
    """Map legacy 'Deck detail' labels onto the stable internal value 'detail'."""
    cur = st.session_state.get("workspace_seg")
    if cur is None or cur == "Compare":
        return
    if cur == "detail":
        return
    # Old plain label, or a formatted "Deck detail: …" from earlier experiments.
    if cur == "Deck detail" or str(cur).startswith("Deck detail"):
        st.session_state.workspace_seg = "detail"


def _select_deck(idx: int) -> None:
    """on_click callback — runs before widgets instantiate (safe for workspace_seg)."""
    st.session_state.selected_deck_idx = int(idx)
    st.session_state.workspace_seg = "detail"
    st.session_state.workspace = "Deck detail"
    st.session_state.detail_deck_pills = int(idx)


def _on_workspace_change() -> None:
    # Keep legacy alias in sync for any readers.
    val = st.session_state.get("workspace_seg", "Compare")
    st.session_state.workspace = (
        "Deck detail" if _workspace_is_detail(val) else "Compare"
    )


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


def analyses_need_formula_refresh(analyses: list | None, *, version: str = FORMULA_VERSION) -> bool:
    """True when session analyses predate the contribution formula (all +1.0 era)."""
    if not analyses:
        return False
    for a in analyses:
        if getattr(a, "formula_version", None) != version:
            return True
    return False


def refresh_analyses_for_formula(analyses: list) -> list:
    """Re-run analyze_deck from stored ParsedDeck so fractional contribs reach the UI."""
    return [analyze_deck(a.deck) for a in analyses]


def _ensure_fresh_analyses() -> None:
    """Invalidate / re-score session analyses when FORMULA_VERSION advances.

    Streamlit keeps ``session_state.analyses`` across script reruns and hot reloads.
    Pre-reform objects still carry ``contribution: 1.0`` with no factor breakdown —
    that is what made every contributor tip show ``+1.0 contribution``.
    """
    ss = st.session_state
    analyses = ss.get("analyses")
    if analyses_need_formula_refresh(analyses):
        with st.spinner("Updating card contributions…"):
            ss.analyses = refresh_analyses_for_formula(list(analyses or []))
    ss["formula_version"] = FORMULA_VERSION


def _init_state() -> None:
    ss = st.session_state
    ss.setdefault("n_decks", 4)
    ss.setdefault("builder_open", True)
    ss.setdefault("analyses", None)
    ss.setdefault("selected_deck_idx", 0)
    ss.setdefault("selected_category", CAT_ORDER[0])
    ss.setdefault("workspace_seg", "Compare")
    ss.setdefault("workspace", ss.get("workspace_seg", "Compare"))
    ss.setdefault("mongo_ok", False)
    ss.setdefault("mongo_msg", "")
    ss.setdefault("formula_version", "")
    # deck_key -> category -> list[oracle_id|variant_id]
    ss.setdefault("category_exclusions", {})
    ss.setdefault("category_inclusions", {})
    # Durable category weights (not tied to dialog widget lifetime).
    # Dialog sliders use w_* keys that vanish when the dialog unmounts
    # (Streamlit persist_state default None); this dict is the source of truth.
    ss.setdefault(
        "category_weights", {c: float(DEFAULT_WEIGHTS[c]) for c in CAT_ORDER}
    )
    ss.setdefault("weights_dialog_open", False)
    for c in CAT_ORDER:
        ss.setdefault(f"w_{c}", float(ss["category_weights"].get(c, DEFAULT_WEIGHTS[c])))


def _clean_override_store(store: dict | None) -> dict[str, dict[str, list[str]]]:
    cleaned: dict[str, dict[str, list[str]]] = {}
    for deck_key, cats in (store or {}).items():
        for cat, ids in (cats or {}).items():
            vals = [str(x) for x in (ids or []) if x]
            if vals:
                cleaned.setdefault(str(deck_key), {})[str(cat)] = vals
    return cleaned


def _exclusions_by_deck() -> dict[str, dict[str, list[str]]]:
    cleaned = _clean_override_store(
        st.session_state.setdefault("category_exclusions", {})
    )
    st.session_state.category_exclusions = cleaned
    return cleaned


def _inclusions_by_deck() -> dict[str, dict[str, list[str]]]:
    cleaned = _clean_override_store(
        st.session_state.setdefault("category_inclusions", {})
    )
    st.session_state.category_inclusions = cleaned
    return cleaned


def _total_exclusion_count() -> int:
    return sum(
        len(ids)
        for cats in _exclusions_by_deck().values()
        for ids in cats.values()
    )


def _total_inclusion_count() -> int:
    return sum(
        len(ids)
        for cats in _inclusions_by_deck().values()
        for ids in cats.values()
    )


def _toggle_id_list(store_key: str, deck_key: str, category: str, item_id: str) -> None:
    if not deck_key or not category or not item_id:
        return
    store = st.session_state.setdefault(store_key, {})
    cats = store.setdefault(str(deck_key), {})
    ids = list(cats.get(str(category)) or [])
    sid = str(item_id)
    if sid in ids:
        ids = [x for x in ids if x != sid]
    else:
        ids.append(sid)
    if ids:
        cats[str(category)] = ids
    else:
        cats.pop(str(category), None)
    if not cats:
        store.pop(str(deck_key), None)


def _toggle_exclusion(deck_key: str, category: str, item_id: str) -> None:
    """on_click: toggle one card/combo exclusion for a deck+category."""
    _toggle_id_list("category_exclusions", deck_key, category, item_id)


def _remove_inclusion(deck_key: str, category: str, item_id: str) -> None:
    """on_click: drop a manual inclusion (and clear a matching exclusion)."""
    store = st.session_state.setdefault("category_inclusions", {})
    cats = store.get(str(deck_key)) or {}
    ids = [x for x in (cats.get(str(category)) or []) if x != str(item_id)]
    if ids:
        cats[str(category)] = ids
    else:
        cats.pop(str(category), None)
    if cats:
        store[str(deck_key)] = cats
    else:
        store.pop(str(deck_key), None)
    # Also clear exclusion so a re-add starts active.
    excl = st.session_state.setdefault("category_exclusions", {})
    ecats = excl.get(str(deck_key)) or {}
    eids = [x for x in (ecats.get(str(category)) or []) if x != str(item_id)]
    if eids:
        ecats[str(category)] = eids
    else:
        ecats.pop(str(category), None)
    if ecats:
        excl[str(deck_key)] = ecats
    else:
        excl.pop(str(deck_key), None)


def _add_inclusions(deck_key: str, category: str, oracle_ids: list[str]) -> int:
    """Add validated oracle ids to session inclusions. Returns how many were new."""
    if not deck_key or not category or category == "combo":
        return 0
    store = st.session_state.setdefault("category_inclusions", {})
    cats = store.setdefault(str(deck_key), {})
    ids = list(cats.get(str(category)) or [])
    added = 0
    for oid in oracle_ids:
        sid = str(oid)
        if sid and sid not in ids:
            ids.append(sid)
            added += 1
    if ids:
        cats[str(category)] = ids
    return added


def _edit_count_for_deck(deck_key: str) -> int:
    """Total manual include + exclude ids for one deck."""
    n = 0
    for store_key in ("category_exclusions", "category_inclusions"):
        cats = (st.session_state.get(store_key) or {}).get(str(deck_key)) or {}
        for ids in (cats or {}).values():
            n += len(ids or [])
    return n


def _edit_count_for_category(deck_key: str, category: str) -> int:
    n = 0
    for store_key in ("category_exclusions", "category_inclusions"):
        cats = (st.session_state.get(store_key) or {}).get(str(deck_key)) or {}
        n += len((cats or {}).get(str(category)) or [])
    return n


def _total_edit_count() -> int:
    return _total_exclusion_count() + _total_inclusion_count()


def _reset_category_edits(deck_key: str, category: str) -> None:
    """Clear inclusions + exclusions for one deck/category (weights untouched)."""
    if not deck_key or not category:
        return
    for store_key in ("category_exclusions", "category_inclusions"):
        store = st.session_state.setdefault(store_key, {})
        cats = store.get(str(deck_key)) or {}
        cats.pop(str(category), None)
        if cats:
            store[str(deck_key)] = cats
        else:
            store.pop(str(deck_key), None)


def _reset_deck_edits(deck_key: str) -> None:
    """Clear all include/exclude edits for one deck."""
    if not deck_key:
        return
    for store_key in ("category_exclusions", "category_inclusions"):
        store = st.session_state.setdefault(store_key, {})
        store.pop(str(deck_key), None)


def _reset_all_exclusions() -> None:
    """Clear every session include/exclude edit (all decks). Weights untouched."""
    st.session_state.category_exclusions = {}
    st.session_state.category_inclusions = {}


def _current_weights() -> dict[str, float]:
    """Category weights for scoring — durable session dict, not dialog widgets."""
    stored = st.session_state.get("category_weights")
    if not isinstance(stored, dict):
        stored = {c: float(DEFAULT_WEIGHTS[c]) for c in CAT_ORDER}
        st.session_state.category_weights = stored
    out: dict[str, float] = {}
    for c in CAT_ORDER:
        raw = stored.get(c, DEFAULT_WEIGHTS[c])
        try:
            out[c] = float(raw)
        except (TypeError, ValueError):
            out[c] = float(DEFAULT_WEIGHTS[c])
    return out


def _sync_weight_from_widget(cat: str) -> None:
    """on_change: copy dialog slider into durable category_weights, then full rerun."""
    ss = st.session_state
    weights = ss.setdefault(
        "category_weights", {c: float(DEFAULT_WEIGHTS[c]) for c in CAT_ORDER}
    )
    try:
        weights[cat] = float(ss.get(f"w_{cat}", DEFAULT_WEIGHTS[cat]))
    except (TypeError, ValueError):
        weights[cat] = float(DEFAULT_WEIGHTS[cat])
    # Dialog is a fragment; force a full app rerun so ranking/radar/heatmap refresh.
    st.rerun(scope="app")


def _flush_weight_widgets_to_durable() -> None:
    """Copy any live w_* slider values into category_weights."""
    stored = st.session_state.setdefault(
        "category_weights", {c: float(DEFAULT_WEIGHTS[c]) for c in CAT_ORDER}
    )
    for c in CAT_ORDER:
        key = f"w_{c}"
        if key not in st.session_state:
            continue
        try:
            stored[c] = float(st.session_state[key])
        except (TypeError, ValueError):
            pass


def _open_weights_dialog() -> None:
    """Seed widget keys from durable store once, then mount the drawer."""
    durable = _current_weights()
    for c in CAT_ORDER:
        st.session_state[f"w_{c}"] = float(durable[c])
    st.session_state.weights_dialog_open = True


def _close_weights_dialog() -> None:
    """on_dismiss: keep durable weights; drop the open flag."""
    _flush_weight_widgets_to_durable()
    st.session_state.weights_dialog_open = False


def _reset_category_weights() -> None:
    fresh = {c: float(DEFAULT_WEIGHTS[c]) for c in CAT_ORDER}
    st.session_state.category_weights = fresh
    for c in CAT_ORDER:
        st.session_state[f"w_{c}"] = fresh[c]



def _close_add_cards_dialog() -> None:
    st.session_state.pop("add_cards_open", None)


def _open_add_cards_dialog(deck_key: str, category: str) -> None:
    """on_click: open Add-cards dialog (runs before script body)."""
    st.session_state["add_cards_open"] = {
        "deck_key": str(deck_key),
        "category": str(category),
    }


def _toggle_add_card_sel(deck_key: str, category: str, oid: str) -> None:
    key = f"add_sel_{deck_key}_{category}"
    cur = set(st.session_state.get(key) or [])
    sid = str(oid)
    if sid in cur:
        cur.discard(sid)
    else:
        cur.add(sid)
    st.session_state[key] = sorted(cur)


def _clear_add_card_sel(deck_key: str, category: str) -> None:
    st.session_state[f"add_sel_{deck_key}_{category}"] = []


def _build_add_card_tiles(
    analysis,
    *,
    in_category: set[str],
    query: str = "",
) -> list[dict]:
    """Whole deck as deduped tiles (oracle_id), optional name filter."""
    from mtg_app.scoring import _card_image_fields

    q = (query or "").strip().lower()
    tiles: list[dict] = []
    seen: set[str] = set()
    for name, doc in sorted(
        (analysis.resolved or {}).items(), key=lambda kv: kv[0].lower()
    ):
        oid = str(doc.get("oracle_id") or "")
        if not oid or oid in seen:
            continue
        seen.add(oid)
        if q and q not in name.lower():
            continue
        qty = int((analysis.name_quantities or {}).get(name) or 1)
        imgs = _card_image_fields(doc)
        tiles.append(
            {
                "name": name,
                "oid": oid,
                "qty": qty,
                "in_category": oid in in_category,
                "image": imgs.get("image") or "",
                "image_normal": imgs.get("image_normal") or "",
            }
        )
    return tiles


def _add_tile_html(
    *,
    name: str,
    oid: str,
    qty: int,
    selected: bool,
    in_category: bool,
    image: str,
    image_normal: str,
) -> str:
    # Dense grid tile ~112 CSS wide: small@1x / normal@2x (≤~2× downscale).
    small = scryfall_size_url(image or image_normal, "small") or image or image_normal
    normal = scryfall_size_url(image_normal or image, "normal") or image_normal or image
    cls = "add-tile"
    if in_category:
        cls += " in-cat"
    elif selected:
        cls += " selected"
    badges = ""
    if qty > 1:
        badges += f'<span class="qty-badge">×{qty}</span>'
    if in_category:
        badges += '<span class="incat-badge">In category</span>'
    elif selected:
        badges += '<span class="sel-badge">✓</span>'
    # Eager load inside dialog so row heights don't jump as images resolve.
    img = _scryfall_img_tag(
        src=normal or "",
        src_1x=small or "",
        src_2x=normal or "",
        alt=_esc(name),
        width=112,
        height=156,
        css_class="add-thumb",
    ).replace('loading="lazy"', 'loading="eager"')
    # data-oid lets the click-matrix verify pixel→card identity.
    return (
        f'<div class="{cls}" data-oid="{_esc(oid)}" data-name="{_esc(name)}">'
        f"{badges}{img}"
        f'<div class="name-cap">{_esc(name)}</div>'
        f"</div>"
    )


@st.dialog(
    "Add cards to category",
    width="large",
    on_dismiss=_close_add_cards_dialog,
)
def _add_cards_dialog(deck_key: str, category: str, analysis) -> None:
    """Single searchable art grid; sticky Add footer. Session-only inclusions."""
    label = CATEGORY_LABELS.get(category, category)
    st.caption(
        f"Pick cards from this deck to add to **{label}**. "
        "Session only — no database writes."
    )
    if category == "combo":
        st.info("Combo potential is driven by Spellbook variants; cards can’t be added here.")
        return

    sel_key = f"add_sel_{deck_key}_{category}"
    st.session_state.setdefault(sel_key, [])
    selected = {str(x) for x in (st.session_state.get(sel_key) or [])}

    q = st.text_input(
        "Search cards",
        key=f"add_cards_search_{deck_key}_{category}",
        placeholder="Search by name…",
        label_visibility="collapsed",
    )
    q_norm = (q or "").strip().lower()

    existing = {
        str(r.get("oracle_id") or "")
        for r in (analysis.category_contributions.get(category) or [])
        if r.get("oracle_id")
    }
    already_incl = set(
        (_inclusions_by_deck().get(deck_key) or {}).get(category) or []
    )
    in_cat = existing | already_incl

    tiles = _build_add_card_tiles(
        analysis, in_category=in_cat, query=q_norm
    )

    # One scroll region. Row-wise columns (not tall i%N stacks) so each cell's
    # absolute hit target cannot bleed onto the tile above/below.
    with st.container(height=440, border=False, key="add_cards_scroll"):
        if not tiles:
            st.caption("No cards match this search.")
        else:
            with st.container(key="add_cards_grid"):
                n_cols = 6
                for row_start in range(0, len(tiles), n_cols):
                    row = tiles[row_start : row_start + n_cols]
                    cols = st.columns(n_cols, gap="small")
                    for j, tile in enumerate(row):
                        with cols[j]:
                            with st.container(
                                key=f"add_cell_{deck_key}_{tile['oid']}"
                            ):
                                st.html(
                                    _add_tile_html(
                                        name=tile["name"],
                                        oid=tile["oid"],
                                        qty=tile["qty"],
                                        selected=tile["oid"] in selected
                                        and not tile["in_category"],
                                        in_category=tile["in_category"],
                                        image=str(tile["image"] or ""),
                                        image_normal=str(
                                            tile["image_normal"] or ""
                                        ),
                                    )
                                )
                                if tile["in_category"]:
                                    continue
                                st.button(
                                    f"Toggle {tile['name']}",
                                    key=(
                                        f"add_tog_{deck_key}_{category}_"
                                        f"{tile['oid']}"
                                    ),
                                    type="tertiary",
                                    width="stretch",
                                    on_click=_toggle_add_card_sel,
                                    args=(deck_key, category, tile["oid"]),
                                )

    # Sticky-ish footer (outside the scroll container).
    n_sel = len(selected - in_cat)
    with st.container(key="add_cards_footer"):
        c1, c2, c3 = st.columns([1.4, 1.1, 2.0], vertical_alignment="center")
        with c1:
            st.markdown(f"**{n_sel}** selected")
        with c2:
            st.button(
                "Clear",
                key=f"add_cards_clear_{deck_key}_{category}",
                type="tertiary",
                width="stretch",
                disabled=n_sel == 0,
                on_click=_clear_add_card_sel,
                args=(deck_key, category),
            )
        with c3:
            if st.button(
                f"Add {n_sel} card{'s' if n_sel != 1 else ''}",
                key=f"add_cards_confirm_{deck_key}_{category}",
                type="primary",
                width="stretch",
                disabled=n_sel == 0,
            ):
                want = sorted(selected - in_cat)
                valid = validate_category_inclusions(analysis, category, want)
                n = _add_inclusions(deck_key, category, valid)
                st.session_state[sel_key] = []
                st.session_state["_add_cards_flash"] = (
                    f"Added {n} card(s) to {label}."
                )
                _close_add_cards_dialog()
                st.rerun()


def _scoring_worked_example_html() -> str:
    """Live Workshop ramp + combo examples so the dialog matches current formula numbers."""
    from mtg_app.contribution.formula import card_contribution
    from mtg_app.scoring import combo_absolute_score, combo_piece_weight

    workshop = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana", "ramp"],
        tag_weights=["median", "median"],
        oracle_text="{T}: Add {C}{C}{C}. Spend this mana only to cast artifact spells.",
        cmc=0,
        type_line="Land",
        is_commander=False,
        game_changer=True,
    )
    vault = card_contribution(
        category="ramp",
        tags=["adds-multiple-mana", "mana-rock"],
        tag_weights=["median", "median"],
        oracle_text=(
            "This artifact doesn't untap during your untap step.\n"
            "{T}: Add {C}{C}{C}."
        ),
        cmc=1,
        type_line="Artifact",
        is_commander=False,
        game_changer=True,
    )
    wf = workshop["factors"]
    vf = vault["factors"]
    # High Tide-ish: n=2, MV≈8, bracket O, pop~3659, produces include infinite mana → A.
    high_tide_w = combo_piece_weight(
        2,
        8.0,
        popularity=3659.0,
        bracket_tag="O",
        produces=[
            "Infinite creature ETB",
            "Infinite mana lands you control can produce",
        ],
    )
    # Same shape at MV 13 (e.g. Mana Reflection line) — gentler k=0.22 keeps it alive.
    heavy_w = combo_piece_weight(
        2,
        13.0,
        popularity=3659.0,
        bracket_tag="O",
        produces=[
            "Infinite creature ETB",
            "Infinite mana lands you control can produce",
        ],
    )
    # Tiny precon stub raw → absolute MM, not fake 100 in a solo-combo pod.
    stub_score = combo_absolute_score(0.16)
    return f"""
<div class="worked">
  <strong>Worked example — Mishra's Workshop (ramp)</strong><br/>
  S {wf['specificity']} (tag <code>adds-multiple-mana</code>)
  × M {wf['magnitude']} ({_esc(str(wf.get('magnitude_reason') or ''))})
  × T {wf['tagger']} (median)
  × role {wf['role']}
  × GC {wf['game_changer']}
  × Commander {wf['commander']}
  = raw {wf['raw_uncapped']}
  → contribution <strong>+{float(workshop['contribution']):.1f}</strong>
  {"(soft-capped)" if wf.get("clipped") else ""}.
  <br/><br/>
  Same path for <strong>Mana Vault</strong> (CMC 1 rock): raw {vf['raw_uncapped']}
  → <strong>+{float(vault['contribution']):.1f}</strong>
  — Workshop outscores Vault because CMC&nbsp;0 premium &gt; CMC&nbsp;1 band.
  <br/><br/>
  <strong>Combo</strong> — High Tide shape (n=2, MV&nbsp;8, pop&nbsp;3659, max tier&nbsp;A from infinite mana):
  weight <strong>{high_tide_w:.3f}</strong>.
  Same package at MV&nbsp;13 still weighs <strong>{heavy_w:.3f}</strong>
  (~{100.0 * heavy_w / high_tide_w:.0f}% of the MV&nbsp;8 line under k=0.22).
  A precon stub raw 0.16 maps to combo score <strong>{stub_score:.0f}</strong>
  via 100·raw/(raw+2) — not a fake 100 when it is the only combo deck in the pod.
</div>
"""


@st.dialog("How scoring works", width="large")
def _how_scoring_dialog() -> None:
    st.html(
        f"""
<div class="scoring-sheet">
  <h3>Pipeline</h3>
  <p>Tag categories are <strong>relative to this pod</strong> (share of leader).
  <strong>Combo</strong> uses an absolute saturating scale (pod-independent).
  Tag membership is unchanged; each card’s category signal is a weighted contribution.</p>
  <div class="formula-block">contrib = clip( S × M × T × role × GC × Commander , 0.15 … 8 )
raw(tag cat) = Σ weight_k · contrib_k                 // sorted desc
  weight_k = 1                     if k ≤ 5
           = 1 / (1 + κ·(k−5))     if k > 5            // κ ≈ 0.55
score_cat = 100 × raw / max_pod(raw)          // share of leader (tag cats)
combo_w = (2/n_eff)^2.5 × e^(-0.22·MV) × bracket × pop × tier   // tier = max produces
combo_raw = Σ combo_w
score_combo = 100 × combo_raw / (combo_raw + 2)       // absolute MM scale
score'_cat = score_cat × opponent_mult         // mult ∈ [0.75, 1.25]
overall = Σ (score'_cat × weight_cat) / Σ weight_cat</div>
  <h3>Legend</h3>
  <table class="legend">
    <tr><th>Symbol</th><th>Meaning</th><th>Typical range</th><th>Source</th></tr>
    <tr><td class="sym">S</td><td>Tag specificity (best matching slug)</td><td>~0.55–2.4</td><td><code>weights.yaml</code> tag table</td></tr>
    <tr><td class="sym">M</td><td>Magnitude from oracle text / CMC</td><td>~0.5–5+</td><td>regex heuristics in <code>magnitude.py</code></td></tr>
    <tr><td class="sym">T</td><td>Scryfall Tagger confidence</td><td>0.75–1.35</td><td>Mongo <code>taggings.weight</code></td></tr>
    <tr><td class="sym">role</td><td>Speed / type bonus (e.g. instant)</td><td>1.0–1.2</td><td>card <code>type_line</code></td></tr>
    <tr><td class="sym">GC</td><td>Game Changer bump</td><td>1.0 or 1.25</td><td>Mongo <code>cards.game_changer</code></td></tr>
    <tr><td class="sym">Commander</td><td>Command-zone availability</td><td>1.0 or 1.5–2.3</td><td>by-category map in <code>weights.yaml</code></td></tr>
    <tr><td class="sym">κ</td><td>Diminishing returns after the top 5</td><td>≈ 0.55</td><td><code>weights.yaml</code> (<code>diminish_full_count: 5</code>)</td></tr>
    <tr><td class="sym">clip</td><td>Per-card soft cap</td><td>0.15…8</td><td><code>weights.yaml</code></td></tr>
    <tr><td class="sym">tier</td><td>Combo result tier (max of produces)</td><td>S1.75 / A1.35 / B1 / C0.65</td><td>Spellbook <code>produces</code></td></tr>
    <tr><td class="sym">MM</td><td>Combo absolute scale</td><td>100·raw/(raw+2)</td><td>pod-independent</td></tr>
  </table>
  {_scoring_worked_example_html()}
  <p style="margin-top:0.75rem;margin-bottom:0">
  <strong>Combo</strong> uses Spellbook compactness + gentler MV (k=0.22) + result tiers,
  then an absolute saturating score (not share-of-leader). All <code>produces</code> results
  show as chips on each combo row. Database access is <strong>read-only</strong>.
  </p>
</div>
"""
    )
    st.caption("Full method notes live in `design-notes.md`.")
    if st.button("Close", width="stretch"):
        st.rerun()


@st.dialog(
    "Category weights",
    width="small",
    position="right",
    on_dismiss=_close_weights_dialog,
)
def _weights_dialog() -> None:
    st.caption("Overall score = weighted average of category scores.")
    if st.button(
        "Reset weights",
        icon=":material/restart_alt:",
        width="stretch",
        key="reset_category_weights",
        on_click=_reset_category_weights,
    ):
        st.rerun(scope="app")
    # Do NOT re-seed w_* from durable on every dialog render — that clobbers the
    # widget value during fragment reruns before on_change can flush it.
    durable = _current_weights()
    for c in CAT_ORDER:
        key = f"w_{c}"
        if key not in st.session_state:
            st.session_state[key] = float(durable[c])
        st.slider(
            CATEGORY_LABELS[c],
            min_value=0.0,
            max_value=2.0,
            step=0.05,
            key=key,
            persist_state="session",
            on_change=_sync_weight_from_widget,
            args=(c,),
        )
    # Fragment / full reruns: keep durable in lockstep with live widgets.
    _flush_weight_widgets_to_durable()
    st.caption("Changes apply immediately to the current pod ranking.")


def _project_links_html(*, footer: bool = False) -> str:
    cls = "project-footer" if footer else "project-strip"
    desc = (
        '<span class="proj-desc">Rate Commander pods with Mongo tags &amp; Spellbook combos.</span>'
        if not footer
        else "Rate Commander pods with MongoDB tags, Spellbook combos, and relative scoring."
    )
    return f"""
<div class="{cls}">
  <span class="proj-label">Databases final project</span>
  <span class="sep">·</span>
  {desc}
  <span class="sep">·</span>
  <a href="{REPO_URL}" target="_blank" rel="noopener">GitHub</a>
  <span class="sep">·</span>
  <a href="{README_URL}" target="_blank" rel="noopener">README</a>
  <span class="sep">·</span>
  <a href="{REPORT_URL}" target="_blank" rel="noopener">REPORT.md</a>
</div>
"""


def _render_sidebar_project() -> None:
    with st.sidebar:
        st.markdown("### Project")
        st.caption("Databases final project")
        st.markdown(
            f"- [GitHub repository]({REPO_URL})\n"
            f"- [README]({README_URL})\n"
            f"- [Final report]({REPORT_URL})\n"
            f"- [Live app]({LIVE_URL})"
        )
        st.caption("Source: Scryfall cards/tags · Commander Spellbook variants · MongoDB Atlas.")


def _render_about_project() -> None:
    with st.expander("About / project info", expanded=False):
        st.markdown(
            f"""
**Commander Pod Rater** — *Databases final project*

Rates 2–6 Commander decks against each other using a read-only MongoDB Atlas
database (`cards`, `taggings`, `tags`, `variants`).

**Data sources**
- Scryfall oracle cards + community Tagger taggings
- Commander Spellbook combo variants bulk export

**Docs**
- [GitHub repository]({REPO_URL})
- [README]({README_URL})
- [Final report (REPORT.md)]({REPORT_URL}) — schema, ETL, scoring, screenshots
- [Live app]({LIVE_URL})
"""
        )


def _render_project_footer() -> None:
    st.html(_project_links_html(footer=True))


def _render_top_bar() -> None:
    left, right = st.columns([3.2, 1.4], vertical_alignment="center")
    with left:
        st.html(
            """
<div class="top-bar">
  <div class="brand">
    <h1>Pod Rater</h1>
    <span class="tagline">Databases final project · relative Commander pod strength</span>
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
            st.button(
                "Weights",
                icon=":material/tune:",
                help="Category weights",
                key="open_weights",
                width="stretch",
                on_click=_open_weights_dialog,
            )
        with b3:
            if st.session_state.mongo_ok:
                st.badge("Mongo ready", icon=":material/check_circle:", color="green")
            else:
                st.badge("Mongo", icon=":material/error:", color="red")
    st.html(_project_links_html(footer=False))
    _render_about_project()
    # Keep the drawer mounted across full-app reruns (slider → score refresh).
    if st.session_state.get("weights_dialog_open"):
        _weights_dialog()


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


def _sync_sample_label(i: int) -> None:
    """When Sample mode is active, keep the label field equal to the sample name."""
    if st.session_state.get(f"mode_{i}") != "Sample":
        return
    sample = st.session_state.get(f"sample_{i}")
    if sample:
        st.session_state[f"name_{i}"] = sample


def _on_mode_change(i: int) -> None:
    """Entering Sample syncs the label; leaving Sample leaves a custom label alone."""
    if st.session_state.get(f"mode_{i}") == "Sample":
        _sync_sample_label(i)


def _collect_deck_inputs(n: int) -> list[dict]:
    names = sample_names()
    deck_inputs: list[dict] = []
    cols = st.columns(n, gap="small")
    for i, col in enumerate(cols):
        accent = DECK_COLORS[i % len(DECK_COLORS)]
        default_sample = names[i % len(names)] if names else f"Deck {i + 1}"
        st.session_state.setdefault(f"mode_{i}", "Sample")
        st.session_state.setdefault(f"sample_{i}", default_sample)
        st.session_state.setdefault(
            f"name_{i}",
            st.session_state.get(f"sample_{i}") or default_sample,
        )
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
                    key=f"mode_{i}",
                    label_visibility="collapsed",
                    on_change=_on_mode_change,
                    args=(i,),
                )
                mode = mode or st.session_state.get(f"mode_{i}") or "Sample"
                deck_name = st.text_input(
                    "Label",
                    key=f"name_{i}",
                    label_visibility="collapsed",
                    placeholder="Deck label",
                )
                paste = ""
                url = ""
                sample = st.session_state.get(f"sample_{i}") or default_sample
                meta = None
                if mode == "Sample":
                    sample = st.selectbox(
                        "Sample",
                        options=names,
                        key=f"sample_{i}",
                        label_visibility="collapsed",
                        on_change=_sync_sample_label,
                        args=(i,),
                    )
                    meta = sample_meta(sample)
                    arch = meta.get("archetype") or "—"
                    colors = meta.get("colors")
                    bits = [colors, arch, meta.get("source")] if colors else [arch, meta.get("source")]
                    st.caption(" · ".join(str(b) for b in bits if b))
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
                        "deck_name": st.session_state.get(f"name_{i}") or deck_name,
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
        st.html('<div class="rate-bar"></div>')
        rate = st.button(
            "Rate pod",
            type="primary",
            icon=":material/swords:",
            width="stretch",
            key="rate_pod",
        )
        if st.session_state.analyses is not None:
            if st.button(
                "Collapse builder",
                icon=":material/unfold_less:",
                key="collapse_builder",
                width="stretch",
                type="tertiary",
            ):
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
    st.session_state.formula_version = FORMULA_VERSION
    st.session_state.builder_open = False
    st.session_state.selected_deck_idx = 0
    st.session_state.workspace_seg = "Compare"
    st.session_state.workspace = "Compare"
    st.rerun()


def _render_exclusion_chip() -> None:
    n_ex = _total_exclusion_count()
    n_in = _total_inclusion_count()
    n_edits = n_ex + n_in
    if n_edits <= 0:
        return
    bits = [f"{n_edits} edit{'s' if n_edits != 1 else ''}"]
    detail = []
    if n_ex:
        detail.append(f"{n_ex} exclusion{'s' if n_ex != 1 else ''}")
    if n_in:
        detail.append(f"{n_in} manual add{'s' if n_in != 1 else ''}")
    if detail:
        bits.append("(" + ", ".join(detail) + ")")
    left, right = st.columns([4.2, 1.35], vertical_alignment="center")
    with left:
        st.html(
            f'<div class="excl-chip-bar"><span class="excl-chip">'
            f"{' '.join(bits)}</span>"
            "<span style='color:#94A3B8;font-size:0.8rem;'>"
            "Scores, ranking, and charts use the adjusted tagger signal. "
            "Category weights are separate.</span></div>"
        )
    with right:
        st.button(
            "Reset all edits",
            key="reset_all_exclusions",
            type="tertiary",
            width="stretch",
            on_click=_reset_all_exclusions,
            help="Clear every include/exclude edit for all decks (weights unchanged)",
        )


def _render_leaderboard(pod: list[dict], colors: list[str]) -> None:
    st.markdown("##### :material/emoji_events: Pod ranking")
    st.caption(
        "Scores are **relative to this pod**, not absolute power. "
        "In each category, **100 = the strongest deck here** (share of that leader’s raw signal); "
        "opponent pressure can nudge some categories to about **75–125**. "
        "The big number is the **weighted average** of those category scores "
        "(Weights drawer; defaults equal). Rank is overall, high → low. "
        "See **Scoring** for the full method."
    )
    _migrate_workspace_seg()
    # Clamp selection (default rank-1) before painting selected / Viewing states.
    sel = int(st.session_state.get("selected_deck_idx") or 0)
    sel = max(0, min(sel, len(pod) - 1))
    st.session_state.selected_deck_idx = sel
    on_detail = _workspace_is_detail(st.session_state.get("workspace_seg"))

    cols = st.columns(len(pod), gap="small")
    for idx, (col, d, color) in enumerate(zip(cols, pod, colors)):
        selected = sel == idx
        viewing = selected and on_detail
        with col:
            # Keyed container so CSS can overlay a transparent full-banner button.
            with st.container(key=f"rank_card_{idx}"):
                below = f'<div class="below">{_vs_badges_html(d, limit=3)}</div>'
                st.html(
                    f"""
<div class="score-card">
  {_deck_banner_html(
      d,
      color=color,
      rank=idx + 1,
      detail=False,
      selected=selected,
      compact=True,
      viewing=viewing,
  )}
  {below}
</div>
"""
                )
                # Invisible hit-target over the whole banner (keyboard-focusable).
                # No help= — tooltip wrappers collapse the real button height.
                st.button(
                    f"Open {d.get('name') or 'deck'} detail",
                    key=f"banner_select_{idx}",
                    width="stretch",
                    type="tertiary",
                    on_click=_select_deck,
                    args=(idx,),
                )

    # Minimal underlined tabs — internal values stay Compare|detail; label shows deck.
    detail_label = _detail_tab_label(pod)

    def _format_workspace(opt: str) -> str:
        return detail_label if opt == "detail" else "Compare"

    with st.container(key="workspace_tabs"):
        workspace = st.segmented_control(
            "Workspace",
            options=["Compare", "detail"],
            format_func=_format_workspace,
            key="workspace_seg",
            label_visibility="collapsed",
            required=True,
            on_change=_on_workspace_change,
            width="stretch",
        )
    # Never allow a cleared control to fall through to Deck detail.
    resolved = workspace or st.session_state.get("workspace_seg") or "Compare"
    st.session_state.workspace = (
        "Deck detail" if _workspace_is_detail(resolved) else "Compare"
    )


def _render_compare_panel(pod: list[dict], colors: list[str]) -> None:
    left, right = st.columns((1.05, 1), gap="medium")
    with left:
        with st.container(border=True):
            st.markdown("**Category radar**")
            legend_bits = " · ".join(
                f'<span style="color:{colors[i]};font-weight:700;">●</span> {_esc(d["name"])}'
                for i, d in enumerate(pod)
            )
            st.html(
                f'<div class="panel-caption" style="margin:0 0 0.35rem;">{legend_bits}'
                " · axes 0–100</div>"
            )
            # Slight side padding; radius is % of the shorter canvas side so the
            # ring fills the panel height without looking shoved to one side.
            _gutter_l, radar_col, _gutter_r = st.columns(
                [0.06, 1, 0.06], gap="small"
            )
            with radar_col:
                st.echarts_chart(
                    _radar_option(pod, colors),
                    height=400,
                    width="stretch",
                    theme=None,
                    key="pod_radar_v4",
                    alt="Radar chart of pod-relative category scores for each deck",
                )
    with right:
        with st.container(border=True):
            st.markdown("**Category heatmap**")
            st.html(
                '<div class="panel-caption" style="margin:0 0 0.35rem;">'
                "Hover a cell for full breakdown</div>"
            )
            # Deck headers outside ECharts so chips stay glued to names at any length.
            st.html(_heatmap_deck_axis_html(pod, colors))
            st.echarts_chart(
                _heatmap_option(pod, colors),
                height=400,
                width="stretch",
                theme=None,
                key="pod_heatmap_v5",
                alt="Heatmap of category scores by deck",
            )


def _render_detail_panel(pod: list[dict], colors: list[str]) -> None:
    idx = int(st.session_state.selected_deck_idx or 0)
    idx = max(0, min(idx, len(pod) - 1))
    st.session_state.selected_deck_idx = idx

    # Obvious deck switcher at the top of detail.
    def _deck_pill_label(i: int) -> str:
        chip = "●"
        return f"{chip} {pod[i]['name']}"

    picked = st.pills(
        "Deck",
        options=list(range(len(pod))),
        format_func=_deck_pill_label,
        selection_mode="single",
        default=idx,
        key="detail_deck_pills",
        required=True,
        label_visibility="collapsed",
        help="Switch which deck’s detail is shown",
    )
    if picked is not None and int(picked) != idx:
        st.session_state.selected_deck_idx = int(picked)
        idx = int(picked)
        st.rerun()

    d = pod[idx]
    color = colors[idx]
    st.html(_detail_header_html(d, color=color, rank=idx + 1))

    meta_l, meta_r = st.columns((1.85, 1.15), gap="medium")
    with meta_l:
        st.markdown(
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
        elif not (d.get("commander_oracle") or []):
            st.warning(
                "Commander name(s) found but not resolved in `cards` for oracle/art.",
                icon=":material/warning:",
            )
        with st.popover("Full commander text", icon=":material/menu_book:"):
            oracle_html = _commander_oracle_html(d)
            if oracle_html:
                st.html(oracle_html)
            else:
                st.caption("No oracle text available.")
        adjusted_set = set(d.get("adjusted_categories") or [])
        raw_tbl = pd.DataFrame(
            [
                {
                    "Category": CATEGORY_LABELS[k]
                    + (" †" if k in adjusted_set else ""),
                    "Raw": round(d["raw"][k], 3),
                    "Base": round(d["category_scores_base"][k], 1),
                    "× pod": round(d["opponent_multipliers"][k], 2),
                    "Score": round(d["category_scores"][k], 1),
                    "Adjusted": "yes" if k in adjusted_set else "",
                    "Contribs": len(
                        (d.get("category_contributions") or {}).get(k) or []
                    ),
                }
                for k in CAT_ORDER
            ]
        )
        with st.popover("Score table", icon=":material/table_chart:"):
            st.dataframe(
                raw_tbl, hide_index=True, width="stretch", alt=f"Scores for {d['name']}"
            )
    with meta_r:
        with st.container(key="detail_bars_panel", border=False):
            st.echarts_chart(
                _per_deck_bars(d, color, pod=pod),
                height=300,
                width="stretch",
                alt=f"Category scores for {d['name']}",
            )

    contribs = d.get("category_contributions") or {}
    adjusted_cats = set(d.get("adjusted_categories") or [])
    deck_key = str(d.get("deck_key") or "")
    cat_options = CAT_ORDER
    default_cat = st.session_state.selected_category
    if default_cat not in cat_options:
        default_cat = cat_options[0]

    def _set_category() -> None:
        st.session_state.selected_category = st.session_state.get(
            "detail_cat_pills", default_cat
        )

    if "detail_cat_pills" not in st.session_state:
        st.session_state.detail_cat_pills = default_cat

    def _pill_label(k: str) -> str:
        n = len(contribs.get(k) or [])
        adj = " · adj" if k in adjusted_cats else ""
        return f"{CATEGORY_LABELS[k]} · {n}{adj}"

    picked_cat = st.pills(
        "Category contributors",
        options=cat_options,
        format_func=_pill_label,
        selection_mode="single",
        key="detail_cat_pills",
        required=True,
        on_change=_set_category,
    )
    cat = picked_cat or st.session_state.get("selected_category", default_cat)
    rows = contribs.get(cat) or []
    active_n = sum(1 for r in rows if not r.get("excluded"))
    excl_n = sum(1 for r in rows if r.get("excluded"))

    # Scoped contributor panel — strip CSS keys only touch this section.
    with st.container(border=True, key="contrib_section"):
        adj_bit = (
            ' <span class="score-adj-tag">adjusted</span>'
            if cat in adjusted_cats
            else ""
        )
        cat_edits = _edit_count_for_category(deck_key, cat)
        deck_edits = _edit_count_for_deck(deck_key)
        head_l, head_r = st.columns([3.4, 1.6], vertical_alignment="center")
        with head_l:
            st.html(
                f"<div style='margin:0;'><strong>{_esc(CATEGORY_LABELS[cat])}</strong>"
                f"{adj_bit}"
                f" · {active_n} active"
                f"{f' · {excl_n} excluded' if excl_n else ''}"
                f"{f' · {cat_edits} edit' + ('s' if cat_edits != 1 else '') if cat_edits else ''}"
                f" · exclude miscategorized "
                f"{'combos' if cat == 'combo' else 'cards'}</div>"
            )
        with head_r:
            r1, r2 = st.columns(2, gap="small")
            with r1:
                st.button(
                    "Reset",
                    key=f"reset_cat_{deck_key}_{cat}",
                    type="tertiary",
                    width="stretch",
                    disabled=cat_edits <= 0,
                    on_click=_reset_category_edits,
                    args=(deck_key, cat),
                    help=(
                        f"Clear include/exclude edits for {CATEGORY_LABELS[cat]} "
                        "(this deck only; weights unchanged)"
                    ),
                )
            with r2:
                st.button(
                    "Reset deck",
                    key=f"reset_deck_{deck_key}",
                    type="tertiary",
                    width="stretch",
                    disabled=deck_edits <= 0,
                    on_click=_reset_deck_edits,
                    args=(deck_key,),
                    help=(
                        f"Clear all {deck_edits} include/exclude edit"
                        f"{'s' if deck_edits != 1 else ''} for this deck "
                        "(weights unchanged)"
                    ),
                )
        # Keep dialog mounted across fragment reruns (tile toggles) until closed.
        open_ctx = st.session_state.get("add_cards_open") or {}
        if (
            open_ctx.get("deck_key") == deck_key
            and open_ctx.get("category") == cat
            and cat != "combo"
        ):
            analysis_open = next(
                (
                    a
                    for a in (st.session_state.get("analyses") or [])
                    if (a.deck_key or "") == deck_key
                ),
                None,
            )
            if analysis_open is not None:
                _add_cards_dialog(deck_key, cat, analysis_open)
            else:
                _close_add_cards_dialog()
        flash = st.session_state.pop("_add_cards_flash", None)
        if flash:
            st.caption(flash)
        if cat == "combo":
            if not rows:
                st.html(
                    '<div class="empty-state" style="padding:1.4rem;">'
                    "<h3>No contributors</h3>"
                    "<p>Nothing in this deck mapped to this category "
                    "for the current pod.</p>"
                    "</div>"
                )
            else:
                _render_combo_exclusions(
                    d.get("combo_details") or [], deck_key=deck_key
                )
        else:
            if not rows:
                st.html(
                    '<div class="empty-state" style="padding:0.85rem 1.4rem 0;">'
                    "<h3>No contributors</h3>"
                    "<p>Nothing in this deck mapped to this category for the "
                    "current pod. Use the <strong>Add cards</strong> tile "
                    "to include pieces manually.</p>"
                    "</div>"
                )
            _render_card_exclusions(
                rows,
                deck_key=deck_key,
                category=cat,
                show_add_tile=True,
            )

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
    _render_sidebar_project()

    try:
        cols = _cached_ping()
        st.session_state.mongo_ok = True
        st.session_state.mongo_msg = cols
    except ConfigError as e:
        st.session_state.mongo_ok = False
        st.session_state.mongo_msg = str(e)
        _render_top_bar()
        st.error("MongoDB is not configured", icon=":material/error:")
        st.markdown(str(e))
        st.info(
            "On Streamlit Community Cloud, open **App settings → Secrets** and "
            "set `MONGODB_URI` (read-only Atlas user). See **DEPLOY.md**."
        )
        st.markdown(
            f"Project docs: [GitHub]({REPO_URL}) · [REPORT.md]({REPORT_URL})"
        )
        _render_project_footer()
        st.stop()
    except Exception as e:
        st.session_state.mongo_ok = False
        st.session_state.mongo_msg = str(e)
        _render_top_bar()
        st.error(f"MongoDB connection failed: {e}", icon=":material/error:")
        st.info(
            "If this is Streamlit Cloud, confirm Atlas Network Access allows "
            "`0.0.0.0/0` and that Secrets contain a read-only `MONGODB_URI`. "
            "See **DEPLOY.md**."
        )
        st.markdown(
            f"Project docs: [GitHub]({REPO_URL}) · [REPORT.md]({REPORT_URL})"
        )
        _render_project_footer()
        st.stop()

    _render_top_bar()
    # Hot-reload / long-lived sessions may still hold pre-reform DeckAnalysis
    # objects (flat contribution=1.0). Re-score before any UI reads them.
    _ensure_fresh_analyses()

    pending_inputs = _render_builder()
    if pending_inputs is not None:
        _analyze_pod(pending_inputs)
        _render_project_footer()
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
        _render_project_footer()
        return

    weights = _current_weights()
    exclusions = _exclusions_by_deck()
    inclusions = _inclusions_by_deck()
    # freeze_* keeps any future cache key stable with the override sets.
    _ = freeze_exclusions(exclusions)
    _ = freeze_inclusions(inclusions)
    pod = relative_pod_scores(
        analyses,
        weights=weights,
        exclusions_by_deck=exclusions,
        inclusions_by_deck=inclusions,
    )
    colors = [DECK_COLORS[i % len(DECK_COLORS)] for i in range(len(pod))]

    if st.session_state.selected_deck_idx >= len(pod):
        st.session_state.selected_deck_idx = 0

    _render_exclusion_chip()
    _render_leaderboard(pod, colors)

    _migrate_workspace_seg()
    workspace = st.session_state.get("workspace_seg") or st.session_state.get(
        "workspace"
    ) or "Compare"
    st.session_state.workspace = (
        "Deck detail" if _workspace_is_detail(workspace) else "Compare"
    )
    if _workspace_is_detail(workspace):
        _render_detail_panel(pod, colors)
    else:
        _render_compare_panel(pod, colors)
    _render_project_footer()



if __name__ == "__main__":
    try:
        main()
    except Exception:
        st.error("App failed to render.")
        st.code(traceback.format_exc())
