"""Commander pod strength rater — Streamlit entrypoint."""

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
)

DECK_COLORS = ["#0f766e", "#b45309", "#1d4ed8", "#9f1239", "#4d7c0f", "#7c2d12"]
CAT_ORDER = list(CATEGORY_ORDER)
CAT_LABELS_ORDERED = [CATEGORY_LABELS[k] for k in CAT_ORDER]
DEFAULT_WEIGHTS = {k: float(CATEGORY_WEIGHTS[k]) for k in CAT_ORDER}


def _inject_css() -> None:
    st.html(
        """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,700&family=Source+Sans+3:wght@400;600;700&display=swap');

.stApp {
  background:
    radial-gradient(1200px 500px at 10% -10%, rgba(15,118,110,0.12), transparent 55%),
    radial-gradient(900px 420px at 100% 0%, rgba(180,83,9,0.10), transparent 50%),
    #f4f0e8;
}
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #e7dece 0%, #ddd2bf 100%);
}
.hero-band {
  border: 1px solid #cbbfaa;
  border-radius: 18px;
  padding: 1.1rem 1.35rem;
  background: linear-gradient(135deg, rgba(255,255,255,0.72), rgba(235,227,212,0.9));
  margin-bottom: 1rem;
}
.hero-band h1 {
  font-family: Fraunces, serif;
  font-size: 2.6rem;
  line-height: 1.1;
  margin: 0 0 0.35rem 0;
  color: #1c1917;
}
.hero-band p {
  font-size: 1.1rem;
  margin: 0;
  color: #44403c;
}
.score-card {
  border: none;
  border-radius: 16px;
  padding: 0;
  background: transparent;
  overflow: visible;
}
.deck-banner {
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 10;
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 10px 28px rgba(28, 25, 23, 0.20);
  border: 1px solid rgba(203, 191, 170, 0.85);
  background: #1c1917;
}
.deck-banner.detail {
  aspect-ratio: 21 / 9;
  margin-bottom: 0.85rem;
}
.deck-banner-bg {
  position: absolute;
  inset: -12%;
  background-size: cover;
  background-position: center 28%;
  filter: blur(22px) saturate(1.05) brightness(0.45);
  transform: scale(1.08);
}
.deck-banner-arts {
  position: absolute;
  inset: 0;
}
.deck-banner-art {
  position: absolute;
  inset: 0;
  background-size: cover;
  background-position: center 28%;
  background-repeat: no-repeat;
}
.deck-banner-art.partner-a {
  clip-path: polygon(0 0, 62% 0, 38% 100%, 0 100%);
}
.deck-banner-art.partner-b {
  clip-path: polygon(62% 0, 100% 0, 100% 100%, 38% 100%);
}
.deck-banner-seam {
  position: absolute;
  inset: 0;
  background: linear-gradient(
    115deg,
    transparent 44%,
    rgba(255,255,255,0.18) 49.5%,
    rgba(0,0,0,0.18) 50.5%,
    transparent 56%
  );
  pointer-events: none;
  opacity: 0.9;
}
.deck-banner-overlay {
  position: absolute;
  inset: 0;
  background:
    linear-gradient(180deg, rgba(0,0,0,0.18) 0%, rgba(0,0,0,0.12) 35%, rgba(0,0,0,0.78) 100%),
    linear-gradient(90deg, rgba(0,0,0,0.28) 0%, transparent 35%, transparent 65%, rgba(0,0,0,0.22) 100%);
  pointer-events: none;
}
.deck-banner-accent {
  position: absolute;
  left: 0; top: 0; bottom: 0;
  width: 5px;
  background: var(--accent, #0f766e);
}
.deck-banner-text {
  position: absolute;
  left: 0; right: 0; bottom: 0;
  padding: 0.85rem 1rem 0.95rem;
  color: #fafaf9;
  text-shadow: 0 1px 2px rgba(0,0,0,0.55);
}
.deck-banner-text .rank {
  font-size: 0.72rem;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  font-weight: 700;
  opacity: 0.9;
  margin: 0 0 0.15rem;
}
.deck-banner-text .score {
  font-family: Fraunces, serif;
  font-size: 2.75rem;
  line-height: 1;
  font-weight: 700;
  margin: 0 0 0.25rem;
}
.deck-banner.detail .deck-banner-text .score {
  font-size: 3.1rem;
}
.deck-banner-text .name {
  font-size: 1.05rem;
  font-weight: 700;
  margin: 0;
  line-height: 1.2;
}
.deck-banner-text .cmd {
  font-size: 0.88rem;
  opacity: 0.92;
  margin: 0.15rem 0 0;
}
.score-card .below {
  padding: 0.65rem 0.15rem 0.15rem;
}
.contrib-list { position: relative; }
.contrib-row {
  display: flex;
  gap: 0.65rem;
  align-items: flex-start;
  padding: 0.45rem 0;
  border-bottom: 1px solid #e7dece;
  position: relative;
  cursor: default;
}
.contrib-row .contrib-thumb {
  width: 44px;
  height: auto;
  border-radius: 6px;
  border: 1px solid #d6cbb8;
  flex-shrink: 0;
  background: #efe7da;
}
.contrib-row .meta { min-width: 0; }
.contrib-row .meta strong { font-size: 0.95rem; }
.contrib-row .meta .tags { color: #57534e; font-size: 0.82rem; }
.combo-piece {
  position: relative;
  display: inline-block;
  width: 100%;
  margin-bottom: 0.35rem;
}
.combo-piece img.contrib-thumb {
  width: 100%;
  height: auto;
  border-radius: 8px;
  border: 1px solid #d6cbb8;
  display: block;
}
.card-tip {
  display: none;
  position: fixed;
  /* Above Streamlit sidebar (~999991) and header (~999990). */
  z-index: 2000000;
  width: min(420px, calc(100vw - 24px));
  max-height: min(70vh, 560px);
  overflow: auto;
  padding: 0.75rem;
  border-radius: 14px;
  border: 1px solid #cbbfaa;
  background: linear-gradient(160deg, #fffdf8 0%, #f3ebe0 100%);
  box-shadow: 0 18px 40px rgba(28, 25, 23, 0.28);
  pointer-events: none;
}
.card-tip.is-visible { display: flex; gap: 0.75rem; align-items: flex-start; }
.card-tip img {
  width: 168px;
  max-width: 42%;
  height: auto;
  border-radius: 10px;
  border: 1px solid #d6cbb8;
  flex-shrink: 0;
  background: #1c1917;
}
.card-tip .tip-body { min-width: 0; flex: 1; }
.card-tip .tip-name {
  font-family: Fraunces, serif;
  font-size: 1.15rem;
  font-weight: 700;
  color: #1c1917;
  line-height: 1.2;
  margin: 0 0 0.2rem;
}
.card-tip .tip-cost {
  font-family: "Source Sans 3", sans-serif;
  font-size: 0.95rem;
  font-weight: 700;
  color: #0f766e;
  margin: 0 0 0.25rem;
}
.card-tip .tip-type {
  font-size: 0.88rem;
  font-weight: 600;
  color: #44403c;
  margin: 0 0 0.45rem;
}
.card-tip .tip-oracle {
  font-size: 0.86rem;
  line-height: 1.35;
  color: #292524;
  white-space: pre-wrap;
}
.vs-badge {
  display: inline-block;
  font-size: 0.78rem;
  font-weight: 700;
  padding: 0.15rem 0.45rem;
  border-radius: 999px;
  margin-right: 0.25rem;
  margin-bottom: 0.2rem;
  border: 1px solid #cbbfaa;
  background: #fff;
  color: #44403c;
}
.vs-badge.up { background: #dcfce7; border-color: #86efac; color: #166534; }
.vs-badge.down { background: #fee2e2; border-color: #fca5a5; color: #991b1b; }
.cmd-oracle-wrap {
  margin: 0.75rem 0 1rem;
}
.cmd-oracle-wrap .cmd-oracle-label {
  font-size: 0.78rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  font-weight: 700;
  color: #78716c;
  margin: 0 0 0.45rem;
}
.cmd-oracle-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 0.75rem;
}
.cmd-oracle-card {
  border: 1px solid #cbbfaa;
  border-radius: 14px;
  background: linear-gradient(165deg, rgba(255,253,248,0.96), rgba(239,231,218,0.92));
  box-shadow: 0 8px 20px rgba(28, 25, 23, 0.08);
  overflow: hidden;
}
.cmd-oracle-card .cmd-face {
  padding: 0.85rem 0.95rem 0.95rem;
  border-top: 1px solid #e7dece;
}
.cmd-oracle-card .cmd-face:first-child { border-top: none; }
.cmd-face-header {
  display: flex;
  justify-content: space-between;
  gap: 0.75rem;
  align-items: baseline;
}
.cmd-face-name {
  font-family: Fraunces, serif;
  font-size: 1.15rem;
  font-weight: 700;
  color: #1c1917;
  line-height: 1.2;
}
.cmd-face-cost {
  font-family: "Source Sans 3", sans-serif;
  font-size: 0.95rem;
  font-weight: 700;
  color: #0f766e;
  white-space: nowrap;
}
.cmd-face-type {
  font-size: 0.88rem;
  font-weight: 600;
  color: #44403c;
  margin: 0.3rem 0 0.45rem;
  padding-bottom: 0.35rem;
  border-bottom: 1px solid #e7dece;
}
.cmd-face-text {
  font-size: 0.9rem;
  line-height: 1.4;
  color: #292524;
  white-space: pre-wrap;
}
.cmd-face-pt {
  margin-top: 0.55rem;
  text-align: right;
  font-weight: 700;
  font-size: 0.95rem;
  color: #1c1917;
}
.cmd-face-loyalty {
  margin-top: 0.55rem;
  text-align: right;
  font-weight: 700;
  font-size: 0.9rem;
  color: #0f766e;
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
            '<div style="width:168px;height:234px;background:#efe7da;'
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
    bits = ['<div class="contrib-list">']
    for row in rows:
        tags = ", ".join(row.get("tags") or []) or "—"
        qty = row.get("qty") or 1
        qty_bit = f" ×{qty}" if qty > 1 else ""
        img = _esc(row.get("image") or "")
        name = _esc(row.get("name") or "")
        img_tag = (
            f'<img class="contrib-thumb" src="{img}" alt="{name}"/>' if img else ""
        )
        bits.append(
            f'<div class="contrib-row" data-card-hover="1">'
            f"{img_tag}"
            f'<div class="meta"><strong>{name}{qty_bit}</strong>'
            f'<div class="tags">tags: {_esc(tags)} · '
            f'contribution: {row.get("contribution", 1):.0f} '
            f"(distinct card)</div></div>"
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
        f'<div class="meta" style="margin-top:0.25rem;font-size:0.82rem;">'
        f"{name}{cmc_bit}</div>"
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
  // Keep latest placement logic even if Streamlit re-injects this script.
  if (!window.__mtgTipHomes) window.__mtgTipHomes = new WeakMap();
  if (!window.__mtgTipAnchors) window.__mtgTipAnchors = new WeakMap();

  function contentBounds() {
    const pad = 12;
    let left = pad;
    const sb = document.querySelector('[data-testid="stSidebar"]');
    if (sb) {
      const r = sb.getBoundingClientRect();
      // Expanded sidebar occupies the left strip; collapsed is off-screen / zero width.
      if (r.width >= 40 && r.right > pad) {
        left = Math.max(left, r.right + pad);
      }
    }
    const main = document.querySelector('[data-testid="stMain"]');
    if (main) {
      const mr = main.getBoundingClientRect();
      if (mr.width > 80) {
        left = Math.max(left, mr.left + pad);
      }
    }
    return {
      left: left,
      right: window.innerWidth - pad,
      top: pad,
      bottom: window.innerHeight - pad,
    };
  }

  function restoreTip(tip) {
    tip.classList.remove("is-visible");
    tip.style.left = "";
    tip.style.top = "";
    tip.style.width = "";
    window.__mtgTipAnchors.delete(tip);
    const home = window.__mtgTipHomes.get(tip);
    if (home && tip.parentElement === document.body) {
      home.appendChild(tip);
    }
  }

  function placeTip(anchor, tip) {
    document.querySelectorAll(".card-tip.is-visible").forEach(function (t) {
      if (t !== tip) restoreTip(t);
    });

    if (!window.__mtgTipHomes.has(tip)) {
      window.__mtgTipHomes.set(tip, tip.parentElement || anchor);
    }
    if (tip.parentElement !== document.body) {
      document.body.appendChild(tip);
    }
    window.__mtgTipAnchors.set(tip, anchor);

    const bounds = contentBounds();
    const maxW = Math.max(220, Math.min(420, bounds.right - bounds.left));
    tip.style.width = maxW + "px";
    tip.classList.add("is-visible");
    tip.style.left = bounds.left + "px";
    tip.style.top = bounds.top + "px";

    const rect = anchor.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    const tw = tipRect.width || maxW;
    const th = tipRect.height || 280;
    const gap = 12;

    // Prefer right of the card; flip left only if it still clears the sidebar.
    let left = rect.right + gap;
    if (left + tw > bounds.right) {
      const leftCandidate = rect.left - tw - gap;
      if (leftCandidate >= bounds.left) {
        left = leftCandidate;
      } else {
        left = Math.min(bounds.right - tw, Math.max(bounds.left, rect.right + gap));
        left = Math.max(bounds.left, Math.min(left, bounds.right - tw));
      }
    }
    left = Math.max(bounds.left, Math.min(left, bounds.right - tw));

    let top = rect.top;
    if (top + th > bounds.bottom) top = bounds.bottom - th;
    if (top < bounds.top) top = bounds.top;

    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }

  window.__mtgPlaceTip = placeTip;
  window.__mtgRestoreTip = restoreTip;

  if (window.__mtgCardHoverBound) return;
  window.__mtgCardHoverBound = true;

  document.addEventListener("mouseover", function (ev) {
    const anchor = ev.target && ev.target.closest
      ? ev.target.closest("[data-card-hover]")
      : null;
    if (!anchor) return;
    const tip = anchor.querySelector(".card-tip") ||
      (function () {
        // Tip may already be portaled to body for this anchor.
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


def _radar_option(pod: list[dict], colors: list[str]) -> dict:
    indicators = [{"name": CATEGORY_LABELS[c], "max": 100} for c in CAT_ORDER]
    series_data = []
    for i, d in enumerate(pod):
        series_data.append(
            {
                "name": d["name"],
                "value": [round(d["category_scores"][c], 1) for c in CAT_ORDER],
                "areaStyle": {"opacity": 0.12},
                "lineStyle": {"width": 3},
                "itemStyle": {"color": colors[i % len(colors)]},
            }
        )
    return {
        "color": colors,
        "tooltip": {"trigger": "item"},
        "legend": {
            "bottom": 0,
            "textStyle": {"fontSize": 13, "fontWeight": 600},
        },
        "radar": {
            "indicator": indicators,
            "radius": "58%",
            "center": ["50%", "46%"],
            "axisName": {
                "color": "#1c1917",
                "fontSize": 12,
                "fontWeight": 700,
            },
            "splitArea": {"areaStyle": {"color": ["#f7f3eb", "#efe7da"]}},
            "axisLine": {"lineStyle": {"color": "#cbbfaa"}},
            "splitLine": {"lineStyle": {"color": "#d6cbb8"}},
        },
        "series": [{"type": "radar", "data": series_data, "symbolSize": 6}],
    }


def _per_deck_bars(d: dict, color: str) -> dict:
    rows = [["category", "score"]]
    for c in CAT_ORDER:
        rows.append([CATEGORY_LABELS[c], round(d["category_scores"][c], 1)])
    return {
        "color": [color],
        "dataset": {"source": rows},
        "tooltip": {"trigger": "item", "formatter": "{b}: {c}"},
        "grid": {"left": 150, "right": 56, "top": 8, "bottom": 8},
        "xAxis": {
            "type": "value",
            "max": 125,
            "axisLabel": {"fontSize": 12},
            "splitLine": {"lineStyle": {"color": "#e7dece"}},
        },
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisLabel": {"fontSize": 12, "fontWeight": 600},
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
) -> str:
    """Uniform art_crop banner for ranking cards and detail headers."""
    arts = _commander_arts(d)
    art_urls = [a.get("art") or a.get("full") or "" for a in arts if a.get("art") or a.get("full")]
    primary = art_urls[0] if art_urls else ""
    cmds = ", ".join(d.get("commanders") or []) or "—"
    rank_html = (
        f'<div class="rank">Rank {rank}</div>' if rank is not None else '<div class="rank">Deck</div>'
    )
    cls = "deck-banner detail" if detail else "deck-banner"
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


def _vs_badges_html(d: dict) -> str:
    bits = []
    for c in CAT_ORDER:
        m = float(d["opponent_multipliers"].get(c, 1.0))
        if abs(m - 1.0) < 0.03:
            continue
        cls = "up" if m > 1 else "down"
        bits.append(
            f'<span class="vs-badge {cls}" title="Base {d["category_scores_base"][c]:.0f} → '
            f'{d["category_scores"][c]:.0f}">'
            f"{CATEGORY_LABELS[c]} ×{m:.2f}</span>"
        )
    if not bits:
        return '<span class="vs-badge">vs this pod: no category shifts</span>'
    return (
        '<div><span class="vs-badge">vs this pod</span> '
        + "".join(bits)
        + "</div>"
    )


def _weight_controls() -> dict[str, float]:
    st.sidebar.subheader("Category weights")
    st.sidebar.caption("Overall score = weighted average of category scores.")
    if st.sidebar.button("Reset weights", icon=":material/restart_alt:", key="reset_weights"):
        for c in CAT_ORDER:
            st.session_state[f"w_{c}"] = DEFAULT_WEIGHTS[c]
        st.rerun()

    weights: dict[str, float] = {}
    with st.sidebar.expander("Adjust weights", expanded=False):
        for c in CAT_ORDER:
            key = f"w_{c}"
            if key not in st.session_state:
                st.session_state[key] = DEFAULT_WEIGHTS[c]
            weights[c] = st.slider(
                CATEGORY_LABELS[c],
                min_value=0.0,
                max_value=2.0,
                step=0.05,
                key=key,
            )
    # Ensure weights dict always populated even if expander not opened
    for c in CAT_ORDER:
        weights[c] = float(st.session_state.get(f"w_{c}", DEFAULT_WEIGHTS[c]))
    return weights


def main() -> None:
    if "n_decks" not in st.session_state:
        st.session_state.n_decks = 4
    _inject_css()
    _inject_card_hover_js()

    st.html(
        """
<div class="hero-band">
  <h1>Commander pod rater</h1>
  <p>Compare 2–6 decks <strong>relative to each other</strong> using live MongoDB tags and combo variants. Scores are pod-relative (share of the leader = 100), then nudged by what the rest of the pod brings.</p>
</div>
"""
    )

    with st.sidebar:
        st.header("Pod setup")
        n = st.slider("Decks in pod", min_value=2, max_value=6, key="n_decks")
        st.divider()
        st.markdown("**Data source**")
        try:
            cols = _cached_ping()
            st.success("Connected to `mtg`", icon=":material/check_circle:")
            st.caption(f"Collections: {cols}")
        except ConfigError as e:
            st.error(str(e), icon=":material/error:")
            st.stop()
        except Exception as e:
            st.error(f"MongoDB connection failed: {e}", icon=":material/error:")
            st.stop()
        st.caption("Uses `MONGODB_URI` only. No database writes.")

    weights = _weight_controls()

    deck_inputs: list[dict] = []
    names = sample_names()
    tabs = st.tabs([f"Deck {i + 1}" for i in range(n)])
    for i, tab in enumerate(tabs):
        with tab:
            default_sample = names[i % len(names)] if names else f"Deck {i + 1}"
            mode = st.segmented_control(
                "Input method",
                options=["Sample", "Paste decklist", "Import URL"],
                default="Sample",
                key=f"mode_{i}",
            )
            mode = mode or "Sample"
            deck_name = st.text_input(
                "Deck label",
                value=default_sample if mode == "Sample" else f"Deck {i + 1}",
                key=f"name_{i}",
            )
            paste = ""
            url = ""
            sample = default_sample
            if mode == "Sample":
                sample = st.selectbox(
                    "Sample deck",
                    options=names,
                    index=i % len(names),
                    key=f"sample_{i}",
                )
                meta = sample_meta(sample)
                kind = meta.get("kind") or "sample"
                arch = meta.get("archetype") or "—"
                st.caption(
                    f"{kind} · {arch} · {meta.get('total_cards')} cards · "
                    f"Commander(s): {', '.join(meta.get('commanders') or [])} · "
                    f"{meta.get('source')}"
                )
                with st.expander("Preview list"):
                    st.code(sample_text(sample), language="text")
            elif mode == "Paste decklist":
                paste = st.text_area(
                    "Decklist",
                    height=240,
                    placeholder="Commander\n1 Atraxa, Praetors' Voice\n\nDeck\n1 Sol Ring\n...",
                    key=f"paste_{i}",
                )
            else:
                url = st.text_input(
                    "Moxfield or Archidekt URL",
                    placeholder="https://www.archidekt.com/decks/…",
                    key=f"url_{i}",
                )
            deck_inputs.append(
                {
                    "mode": mode,
                    "paste": paste,
                    "url": url,
                    "sample": sample,
                    "deck_name": deck_name,
                }
            )

    run = st.button(
        "Rate this pod",
        type="primary",
        icon=":material/swords:",
        width="stretch",
        key="rate_pod",
    )

    if not run:
        st.info(
            "Configure each deck tab, then rate the pod. Category scores are "
            "each deck’s share of the pod leader (100), then adjusted for opponent pressure.",
            icon=":material/info:",
        )
        return

    analyses = []
    errors = []
    progress = st.progress(0, text="Analyzing decks…")
    for i, spec in enumerate(deck_inputs):
        progress.progress(
            i / max(len(deck_inputs), 1), text=f"Analyzing {spec['deck_name']}…"
        )
        try:
            if spec["mode"] == "Paste decklist" and not spec["paste"].strip():
                raise ValueError("Paste a decklist or switch input method.")
            if spec["mode"] == "Import URL" and not spec["url"].strip():
                raise ValueError("Provide a Moxfield or Archidekt URL.")
            mode_key = spec["mode"]
            text = sample_text(spec["sample"]) if mode_key == "Sample" else spec["paste"]
            parsed = deck_from_input(
                mode={
                    "Sample": "sample",
                    "Paste decklist": "paste",
                    "Import URL": "url",
                }[mode_key],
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

    if errors:
        for err in errors:
            st.warning(err, icon=":material/warning:")
    if len(analyses) < 2:
        st.error(
            "Need at least two successfully loaded decks to compare.",
            icon=":material/error:",
        )
        return

    pod = relative_pod_scores(analyses, weights=weights)
    colors = [DECK_COLORS[i % len(DECK_COLORS)] for i in range(len(pod))]

    st.subheader("Pod ranking")
    st.caption(
        "Overall is a weighted average of category scores. "
        "Each category starts as share-of-leader (best in pod = 100), then × opponent-pressure (0.75–1.25)."
    )

    rank_cols = st.columns(len(pod))
    for idx, (col, d, color) in enumerate(zip(rank_cols, pod, colors), start=1):
        with col:
            st.html(
                f"""
<div class="score-card">
  {_deck_banner_html(d, color=color, rank=idx, detail=False)}
  <div class="below">{_vs_badges_html(d)}</div>
</div>
"""
            )

    left, right = st.columns((1.15, 1), gap="large")
    with left:
        st.subheader("Category radar")
        st.caption("Adjusted category scores after opponent pressure (can exceed 100 slightly).")
        st.echarts_chart(
            _radar_option(pod, colors),
            height=560,
            alt="Radar chart of pod-relative category scores for each deck",
        )
    with right:
        st.subheader("At a glance")
        overview = pd.DataFrame(
            [
                {
                    "Deck": d["name"],
                    "Score": round(d["overall"], 1),
                    "Total cards": d["card_count"],
                    "Resolved copies": d.get("resolved_copies", d["card_count"]),
                    "Unique cards": d.get("unique_resolved", d["resolved_count"]),
                    "Combos": len(d["combos"]),
                    "Avg CMC": None if d["avg_cmc"] is None else round(d["avg_cmc"], 2),
                }
                for d in pod
            ]
        )
        st.dataframe(overview, hide_index=True, width="stretch", alt="Pod overview table")
        st.markdown("**How to read scores**")
        st.markdown(
            "- **100** in a category = tied for the pod’s best raw signal\n"
            "- Others = `100 × (your raw / leader raw)`\n"
            "- All-zero category ⇒ everyone gets **0**\n"
            "- **vs this pod** badges show opponent-pressure multipliers"
        )

    st.subheader("Category breakdown")
    series = []
    for i, d in enumerate(pod):
        series.append(
            {
                "name": d["name"],
                "type": "bar",
                "data": [round(d["category_scores"][c], 1) for c in CAT_ORDER],
                "itemStyle": {"color": colors[i], "borderRadius": [0, 6, 6, 0]},
                "label": {
                    "show": True,
                    "position": "right",
                    "formatter": "{c}",
                    "fontSize": 11,
                    "fontWeight": 700,
                },
                "barGap": "20%",
                "barMaxWidth": 12,
            }
        )
    grouped = {
        "color": colors,
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
        "legend": {"top": 0, "textStyle": {"fontSize": 13, "fontWeight": 600}},
        "grid": {"left": 160, "right": 48, "top": 48, "bottom": 24},
        "xAxis": {
            "type": "value",
            "max": 125,
            "axisLabel": {"fontSize": 12},
            "splitLine": {"lineStyle": {"color": "#e7dece"}},
        },
        "yAxis": {
            "type": "category",
            "data": CAT_LABELS_ORDERED,
            "inverse": True,
            "axisLabel": {"fontSize": 13, "fontWeight": 700},
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "series": series,
    }
    st.echarts_chart(
        grouped,
        height=max(480, 42 * len(CAT_ORDER)),
        alt="Grouped horizontal bar chart of category scores by deck",
    )

    st.subheader("Deck details")
    for i, d in enumerate(pod):
        color = colors[i]
        with st.expander(
            f"#{i + 1} · {d['name']} · score {d['overall']:.0f}",
            expanded=(i == 0),
        ):
            st.html(_deck_banner_html(d, color=color, rank=i + 1, detail=True))
            st.markdown(
                f"**Commanders:** {', '.join(d['commanders']) or '—'}  \n"
                f"**Color identity:** {''.join(d['color_identity']) or 'C'}  \n"
                f"**Total cards:** {d['card_count']} · "
                f"**Resolved copies:** {d.get('resolved_copies', d['card_count'])} · "
                f"**Unique cards:** {d.get('unique_resolved', d['resolved_count'])}"
                + (
                    f" · **Avg CMC:** {d['avg_cmc']:.2f}"
                    if d["avg_cmc"] is not None
                    else ""
                )
            )
            cmd_notes = [
                n
                for n in (d.get("notes") or [])
                if "commander" in n.lower()
            ]
            for note in cmd_notes:
                if "could not determine" in note.lower() or "may be missing" in note.lower():
                    st.warning(note, icon=":material/warning:")
                else:
                    st.info(note, icon=":material/info:")
            if not (d.get("commanders") or []):
                st.warning(
                    "No commander identified for this deck — banner art and "
                    "commander text are unavailable.",
                    icon=":material/warning:",
                )
            oracle_html = _commander_oracle_html(d)
            if oracle_html:
                st.html(oracle_html)
            elif d.get("commanders"):
                st.warning(
                    "Commander name(s) were found but could not be resolved in "
                    "`cards` for oracle text/art.",
                    icon=":material/warning:",
                )
            st.html(_vs_badges_html(d))
            for reason in d["reasons"]:
                st.write(f"- {reason}")
            with st.expander("Card quantities", expanded=False):
                qty_labels = d.get("quantity_labels") or []
                multis = [
                    lab for lab in qty_labels if "×" in lab or " x" in lab.lower()
                ]
                if multis:
                    st.markdown("**Duplicates / basics:** " + ", ".join(multis))
                st.write(", ".join(qty_labels))

            st.echarts_chart(
                _per_deck_bars(d, color),
                height=420,
                alt=f"Category scores for {d['name']}",
            )

            raw_tbl = pd.DataFrame(
                [
                    {
                        "Category": CATEGORY_LABELS[k],
                        "Raw signal": round(d["raw"][k], 3),
                        "Base (share of leader)": round(d["category_scores_base"][k], 1),
                        "vs pod ×": round(d["opponent_multipliers"][k], 2),
                        "Adjusted score": round(d["category_scores"][k], 1),
                        "Cards / combos": len(
                            (d.get("category_contributions") or {}).get(k) or []
                        ),
                    }
                    for k in CAT_ORDER
                ]
            )
            st.dataframe(
                raw_tbl,
                hide_index=True,
                width="stretch",
                alt=f"Category breakdown for {d['name']}",
            )

            st.markdown("**What contributed to each category**")
            contribs = d.get("category_contributions") or {}
            for k in CAT_ORDER:
                rows = contribs.get(k) or []
                label = CATEGORY_LABELS[k]
                with st.expander(
                    f"{label} · {len(rows)} "
                    f"{'combo' if k == 'combo' else 'card'}"
                    f"{'' if len(rows) == 1 else 's'}",
                    expanded=False,
                ):
                    if not rows:
                        st.caption("No contributors in this category.")
                        continue
                    if k == "combo":
                        for combo in d.get("combo_details") or []:
                            st.markdown(
                                f"**{combo['produces']}** · weight "
                                f"`{combo['weight']:.4f}` · "
                                f"{combo['n_cards']} cards · MV "
                                f"**{combo['total_mv']:.1f}** · "
                                f"`{combo.get('bracketTag')}` · "
                                f"pop {combo.get('popularity', 0)}"
                            )
                            pieces = combo.get("card_rows") or []
                            if pieces:
                                st.html(
                                    '<div class="contrib-list" style="'
                                    "display:grid;grid-template-columns:"
                                    f"repeat({min(5, len(pieces))},1fr);gap:0.55rem;\">"
                                    + "".join(_combo_piece_html(p) for p in pieces)
                                    + "</div>"
                                )
                            st.divider()
                    else:
                        st.html(_contrib_rows_html(rows))

            if d["unresolved"]:
                st.warning(
                    "Unresolved names: " + ", ".join(d["unresolved"][:30]),
                    icon=":material/help:",
                )
            for note in d["notes"]:
                if "commander" in note.lower():
                    continue  # already surfaced above
                st.caption(note)

    with st.expander("Method notes"):
        st.markdown(
            """
- Tag categories come from Scryfall Tagger slugs on deck `oracle_id`s (`taggings`).
- Combo potential weights each contained `variants` combo by low card count + low total CMC (popularity/bracket secondary).
- Category score = share of the pod leader’s raw signal × 100, then × opponent-pressure (0.75–1.25).
- Overall = weighted average of adjusted category scores (sidebar sliders).
- Read-only MongoDB via `MONGODB_URI`. No writes.
            """
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        st.error("App failed to render.")
        st.code(traceback.format_exc())
