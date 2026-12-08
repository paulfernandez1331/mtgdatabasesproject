"""Commander pod strength rater — Streamlit entrypoint."""

from __future__ import annotations

import traceback

import pandas as pd
import streamlit as st

from mtg_app.categories import CATEGORY_LABELS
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
CAT_ORDER = list(CATEGORY_LABELS.keys())
CAT_LABELS_ORDERED = [CATEGORY_LABELS[k] for k in CAT_ORDER]


def _inject_css() -> None:
    # User-requested visual polish beyond theme tokens.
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
  border: 1px solid #cbbfaa;
  border-radius: 16px;
  padding: 1rem 1.1rem 1.15rem;
  background: rgba(255,255,255,0.78);
  min-height: 220px;
}
.score-card .rank {
  font-size: 0.85rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #78716c;
  font-weight: 700;
}
.score-card .score {
  font-family: Fraunces, serif;
  font-size: 3.4rem;
  line-height: 1;
  font-weight: 700;
  margin: 0.2rem 0 0.35rem;
}
.score-card .name {
  font-size: 1.2rem;
  font-weight: 700;
  margin: 0;
}
.score-card .cmd {
  color: #57534e;
  font-size: 0.98rem;
  margin: 0.15rem 0 0.55rem;
}
.score-card img.cmd-art {
  width: 100%;
  height: 88px;
  object-fit: cover;
  border-radius: 10px;
  margin-bottom: 0.55rem;
  border: 1px solid #d6cbb8;
}
div[data-testid="stMarkdown"] strong { color: #1c1917; }
</style>
"""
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
            "textStyle": {"fontSize": 14, "fontWeight": 600},
        },
        "radar": {
            "indicator": indicators,
            "radius": "62%",
            "center": ["50%", "48%"],
            "axisName": {
                "color": "#1c1917",
                "fontSize": 14,
                "fontWeight": 700,
            },
            "splitArea": {"areaStyle": {"color": ["#f7f3eb", "#efe7da"]}},
            "axisLine": {"lineStyle": {"color": "#cbbfaa"}},
            "splitLine": {"lineStyle": {"color": "#d6cbb8"}},
        },
        "series": [
            {
                "type": "radar",
                "data": series_data,
                "symbolSize": 7,
            }
        ],
    }


def _per_deck_bars(d: dict, color: str) -> dict:
    rows = [["category", "score"]]
    for c in CAT_ORDER:
        rows.append([CATEGORY_LABELS[c], round(d["category_scores"][c], 1)])
    return {
        "color": [color],
        "dataset": {"source": rows},
        "tooltip": {"trigger": "item", "formatter": "{b}: {c}"},
        "grid": {"left": 130, "right": 56, "top": 8, "bottom": 8},
        "xAxis": {
            "type": "value",
            "max": 100,
            "axisLabel": {"fontSize": 12},
            "splitLine": {"lineStyle": {"color": "#e7dece"}},
        },
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisLabel": {"fontSize": 13, "fontWeight": 600},
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "series": [
            {
                "type": "bar",
                "encode": {"x": "score", "y": "category"},
                "barMaxWidth": 16,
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


def main() -> None:
    if "n_decks" not in st.session_state:
        st.session_state.n_decks = 4
    _inject_css()

    st.html(
        """
<div class="hero-band">
  <h1>Commander pod rater</h1>
  <p>Compare 2–6 decks <strong>relative to each other</strong> using live MongoDB tags and combo variants. Scores are pod-relative (0–100), never absolute.</p>
</div>
"""
    )

    with st.sidebar:
        st.header("Pod setup")
        n = st.slider(
            "Decks in pod",
            min_value=2,
            max_value=6,
            key="n_decks",
        )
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
                st.caption(
                    f"Official precon · {meta.get('code')} · {meta.get('total_cards')} cards · "
                    f"Commander(s): {', '.join(meta.get('commanders') or [])}"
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
            "Configure each deck tab, then rate the pod. Category and overall scores "
            "are normalized only against the decks you submit.",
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

    pod = relative_pod_scores(analyses)
    colors = [DECK_COLORS[i % len(DECK_COLORS)] for i in range(len(pod))]

    st.subheader("Pod ranking")
    st.caption(
        "Overall score is a weighted blend of pod-relative category scores (0–100). "
        "The strongest deck in a quiet pod can look high — that only means it led this group."
    )

    rank_cols = st.columns(len(pod))
    for idx, (col, d, color) in enumerate(zip(rank_cols, pod, colors), start=1):
        with col:
            img = (d.get("commander_images") or [None])[0]
            img_html = (
                f'<img class="cmd-art" src="{img}" alt="Art for {d["name"]}"/>'
                if img
                else ""
            )
            cmds = ", ".join(d["commanders"]) or "—"
            st.html(
                f"""
<div class="score-card" style="border-top: 6px solid {color};">
  {img_html}
  <div class="rank">Rank {idx}</div>
  <div class="score" style="color:{color};">{d["overall"]:.0f}</div>
  <p class="name">{d["name"]}</p>
  <p class="cmd">{cmds}</p>
</div>
"""
            )

    left, right = st.columns((1.15, 1), gap="large")
    with left:
        st.subheader("Category radar")
        st.caption("Each axis is that category’s score relative to this pod (0–100).")
        st.echarts_chart(
            _radar_option(pod, colors),
            height=520,
            alt="Radar chart of pod-relative category scores for each deck",
        )
    with right:
        st.subheader("At a glance")
        overview = pd.DataFrame(
            [
                {
                    "Deck": d["name"],
                    "Score": round(d["overall"], 1),
                    "Cards": d["card_count"],
                    "Resolved": d["resolved_count"],
                    "Combos": len(d["combos"]),
                    "Avg CMC": None if d["avg_cmc"] is None else round(d["avg_cmc"], 2),
                }
                for d in pod
            ]
        )
        st.dataframe(overview, hide_index=True, width="stretch", alt="Pod overview table")
        st.markdown("**How to read scores**")
        st.markdown(
            "- **100** in a category = highest raw signal in this pod\n"
            "- **0** = lowest in this pod\n"
            "- If everyone ties, all decks get **50** in that category"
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
                    "fontSize": 12,
                    "fontWeight": 700,
                },
                "barGap": "20%",
                "barMaxWidth": 14,
            }
        )
    grouped = {
        "color": colors,
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
        "legend": {
            "top": 0,
            "textStyle": {"fontSize": 14, "fontWeight": 600},
        },
        "grid": {"left": 150, "right": 48, "top": 48, "bottom": 24},
        "xAxis": {
            "type": "value",
            "max": 100,
            "axisLabel": {"fontSize": 13},
            "splitLine": {"lineStyle": {"color": "#e7dece"}},
        },
        "yAxis": {
            "type": "category",
            "data": CAT_LABELS_ORDERED,
            "inverse": True,
            "axisLabel": {"fontSize": 14, "fontWeight": 700},
            "axisTick": {"show": False},
            "axisLine": {"show": False},
        },
        "series": series,
    }
    st.echarts_chart(
        grouped,
        height=max(420, 56 * len(CAT_ORDER)),
        alt="Grouped horizontal bar chart of category scores by deck",
    )

    st.subheader("Deck details")
    for i, d in enumerate(pod):
        color = colors[i]
        with st.expander(
            f"#{i + 1} · {d['name']} · score {d['overall']:.0f}",
            expanded=(i == 0),
        ):
            top = st.container(horizontal=True, gap="large")
            with top:
                if d.get("commander_images"):
                    for img in d["commander_images"][:2]:
                        st.image(img, width=280, alt=f"Commander art for {d['name']}")
                meta_box = st.container()
                with meta_box:
                    st.markdown(
                        f"**Commanders:** {', '.join(d['commanders']) or '—'}  \n"
                        f"**Color identity:** {''.join(d['color_identity']) or '—'}  \n"
                        f"**Cards counted:** {d['card_count']} · "
                        f"**Unique resolved:** {d['resolved_count']}"
                        + (
                            f" · **Avg CMC:** {d['avg_cmc']:.2f}"
                            if d["avg_cmc"] is not None
                            else ""
                        )
                    )
                    for reason in d["reasons"]:
                        st.write(f"- {reason}")

            st.echarts_chart(
                _per_deck_bars(d, color),
                height=340,
                alt=f"Category scores for {d['name']}",
            )

            raw_tbl = pd.DataFrame(
                [
                    {
                        "Category": CATEGORY_LABELS[k],
                        "Raw signal": round(d["raw"][k], 2),
                        "Pod score (0–100)": round(d["category_scores"][k], 1),
                    }
                    for k in CAT_ORDER
                ]
            )
            st.dataframe(
                raw_tbl,
                hide_index=True,
                width="stretch",
                alt=f"Raw and scored categories for {d['name']}",
            )

            if d["combos"]:
                st.markdown("**Contained combo variants**")
                for combo in d["combos"][:6]:
                    produces = ", ".join((combo.get("produces") or [])[:3]) or "—"
                    pieces = ", ".join(
                        c.get("name", "?") for c in combo.get("cards") or []
                    )
                    st.caption(
                        f"`{combo.get('bracketTag')}` · pop {combo.get('popularity', 0)} · "
                        f"{pieces} → {produces}"
                    )
            if d["unresolved"]:
                st.warning(
                    "Unresolved names: " + ", ".join(d["unresolved"][:30]),
                    icon=":material/help:",
                )
            for note in d["notes"]:
                st.caption(note)

    with st.expander("Method notes"):
        st.markdown(
            """
- Tag categories come from Scryfall Tagger slugs on deck `oracle_id`s (`taggings`).
- Combo potential counts `variants` whose piece `oracleId`s are a subset of the deck.
- Each category is **min–max normalized inside this pod only**, then scaled to 0–100.
- Overall score is a **weighted average** of those category scores.
- Read-only MongoDB via `MONGODB_URI`. No writes.
            """
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        st.error("App failed to render.")
        st.code(traceback.format_exc())
