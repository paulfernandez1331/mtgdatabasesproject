"""Commander pod strength rater — Streamlit entrypoint."""

from __future__ import annotations

import traceback

import altair as alt
import pandas as pd
import streamlit as st

from mtg_app.categories import CATEGORY_LABELS
from mtg_app.db import ConfigError, get_db
from mtg_app.deck_import import ImportError_, deck_from_input
from mtg_app.samples import sample_names, sample_text
from mtg_app.scoring import (
    analyze_deck,
    pairwise_matrix,
    pod_win_probabilities,
    relative_pod_scores,
)

st.set_page_config(
    page_title="Commander pod rater",
    page_icon=":material/swords:",
    layout="wide",
)


@st.cache_resource(show_spinner="Connecting to MongoDB…")
def _cached_ping() -> str:
    db = get_db()
    names = db.list_collection_names()
    return ",".join(sorted(names))


def _init_state() -> None:
    if "n_decks" not in st.session_state:
        st.session_state.n_decks = 4


def main() -> None:
    _init_state()

    st.title("Commander pod rater")
    st.caption(
        "Compare 2–6 decks **relative to each other** using live `mtg` tags and "
        "combo variants from MongoDB (read-only). Scores are never absolute."
    )

    with st.sidebar:
        st.header("Pod setup")
        n = st.slider("Decks in pod", min_value=2, max_value=6, value=st.session_state.n_decks)
        st.session_state.n_decks = n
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
    tabs = st.tabs([f"Deck {i + 1}" for i in range(n)])
    for i, tab in enumerate(tabs):
        with tab:
            default_sample = sample_names()[i % len(sample_names())]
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
                    options=sample_names(),
                    index=i % len(sample_names()),
                    key=f"sample_{i}",
                )
                with st.expander("Preview list"):
                    st.code(sample_text(sample), language="text")
            elif mode == "Paste decklist":
                paste = st.text_area(
                    "Decklist",
                    height=220,
                    placeholder="Commander\n1 Atraxa, Praetors' Voice\n\nDeck\n1 Sol Ring\n...",
                    key=f"paste_{i}",
                )
            else:
                url = st.text_input(
                    "Moxfield or Archidekt URL",
                    placeholder="https://www.moxfield.com/decks/…",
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
            "normalized only against the decks you submit.",
            icon=":material/info:",
        )
        return

    analyses = []
    errors = []
    progress = st.progress(0, text="Analyzing decks…")
    for i, spec in enumerate(deck_inputs):
        progress.progress(i / max(len(deck_inputs), 1), text=f"Analyzing {spec['deck_name']}…")
        try:
            if spec["mode"] == "Paste decklist" and not spec["paste"].strip():
                raise ValueError("Paste a decklist or switch input method.")
            if spec["mode"] == "Import URL" and not spec["url"].strip():
                raise ValueError("Provide a Moxfield or Archidekt URL.")
            mode_key = spec["mode"]
            text = sample_text(spec["sample"]) if mode_key == "Sample" else spec["paste"]
            parsed = deck_from_input(
                mode={"Sample": "sample", "Paste decklist": "paste", "Import URL": "url"}[mode_key],
                paste=spec["paste"],
                url=spec["url"],
                sample_text=text,
                deck_name=spec["deck_name"],
            )
            if mode_key == "Sample" and not parsed.name:
                parsed.name = spec["sample"]
            if not parsed.name:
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
        st.error("Need at least two successfully loaded decks to compare.", icon=":material/error:")
        return

    pod = relative_pod_scores(analyses)
    wins = pod_win_probabilities(pod)
    pairs = pairwise_matrix(pod)

    st.subheader("Pod win outlook")
    st.caption(
        "Estimated share of wins if these decks repeatedly played each other. "
        "Derived from relative category strength — not a tournament forecast."
    )
    win_df = pd.DataFrame(wins)
    metric_cols = st.columns(len(wins))
    for col, row in zip(metric_cols, wins):
        with col:
            st.metric(
                row["name"],
                f"{row['win_probability'] * 100:.1f}%",
                delta=f"strength {row['overall']:.2f}",
            )

    chart_df = win_df.rename(columns={"name": "deck", "win_probability": "p"})
    bar = (
        alt.Chart(chart_df)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            x=alt.X("p:Q", title="Estimated win share", axis=alt.Axis(format="%")),
            y=alt.Y("deck:N", sort="-x", title=None),
            color=alt.Color("deck:N", legend=None),
            tooltip=[
                alt.Tooltip("deck:N"),
                alt.Tooltip("p:Q", format=".1%", title="Win share"),
                alt.Tooltip("overall:Q", format=".2f", title="Strength"),
            ],
        )
        .properties(height=max(160, 48 * len(wins)))
    )
    st.altair_chart(bar, alt="Estimated pod win shares by deck", width="stretch")

    st.subheader("Relative category profile")
    rows = []
    for d in pod:
        for cat, val in d["normalized"].items():
            rows.append(
                {
                    "deck": d["name"],
                    "category": CATEGORY_LABELS[cat],
                    "score": val,
                    "raw": d["raw"].get(cat, 0),
                }
            )
    radar_df = pd.DataFrame(rows)
    line = (
        alt.Chart(radar_df)
        .mark_line(point=True)
        .encode(
            x=alt.X("category:N", title=None, sort=list(CATEGORY_LABELS.values())),
            y=alt.Y("score:Q", title="Pod-relative score (0–1)", scale=alt.Scale(domain=[0, 1])),
            color=alt.Color("deck:N", title="Deck"),
            tooltip=[
                "deck:N",
                "category:N",
                alt.Tooltip("score:Q", format=".2f"),
                alt.Tooltip("raw:Q", format=".2f", title="Raw"),
            ],
        )
        .properties(height=320)
    )
    st.altair_chart(line, alt="Pod-relative category scores by deck", width="stretch")

    heat = (
        alt.Chart(radar_df)
        .mark_rect()
        .encode(
            x=alt.X("category:N", title=None, sort=list(CATEGORY_LABELS.values())),
            y=alt.Y("deck:N", title=None),
            color=alt.Color("score:Q", title="Relative", scale=alt.Scale(scheme="greens")),
            tooltip=[
                "deck:N",
                "category:N",
                alt.Tooltip("score:Q", format=".2f"),
                alt.Tooltip("raw:Q", format=".2f", title="Raw"),
            ],
        )
        .properties(height=max(140, 36 * len(pod)))
    )
    st.altair_chart(heat, alt="Heatmap of pod-relative category scores", width="stretch")

    st.subheader("Head-to-head matchups")
    pair_df = pd.DataFrame(pairs)
    show = pair_df.copy()
    show["P(A beats B)"] = show["p_a_beats_b"].map(lambda x: f"{x * 100:.1f}%")
    show = show.rename(
        columns={
            "deck_a": "Deck A",
            "deck_b": "Deck B",
            "advantage": "Strength edge",
            "reason": "Why",
        }
    )[["Deck A", "Deck B", "P(A beats B)", "Strength edge", "Why"]]
    st.dataframe(show, width="stretch", hide_index=True, alt="Pairwise matchup table")

    # Compact matrix
    names = [d["name"] for d in pod]
    matrix = pd.DataFrame(index=names, columns=names, dtype=float)
    for row in pairs:
        matrix.loc[row["deck_a"], row["deck_b"]] = row["p_a_beats_b"]
    for name in names:
        matrix.loc[name, name] = None
    st.caption("Matrix cells are P(row beats column) in a hypothetical duel informed by pod-relative strength.")
    st.dataframe(
        matrix.style.format(lambda v: "" if pd.isna(v) else f"{v * 100:.0f}%", na_rep="—"),
        width="stretch",
        alt="Pairwise probability matrix",
    )

    st.subheader("Transparent reasoning")
    for d in pod:
        with st.expander(f"{d['name']} — commanders: {', '.join(d['commanders']) or '—'}", expanded=False):
            cmc_bit = (
                f" · Avg CMC: **{d['avg_cmc']:.2f}**"
                if d["avg_cmc"] is not None
                else ""
            )
            st.markdown(
                f"Resolved cards: **{d['resolved_count']}** · "
                f"Mainboard qty: **{d['card_count']}**{cmc_bit}"
            )
            if d["color_identity"]:
                st.caption("Color identity: " + "".join(d["color_identity"]))
            for reason in d["reasons"]:
                st.write(f"- {reason}")
            raw_tbl = pd.DataFrame(
                [
                    {
                        "Category": CATEGORY_LABELS[k],
                        "Raw": d["raw"][k],
                        "Pod-relative": d["normalized"][k],
                    }
                    for k in CATEGORY_LABELS
                ]
            )
            st.dataframe(raw_tbl, hide_index=True, width="stretch", alt=f"Category breakdown for {d['name']}")
            if d["combos"]:
                st.markdown("**Sample contained combos**")
                for combo in d["combos"][:5]:
                    produces = ", ".join((combo.get("produces") or [])[:3]) or "—"
                    pieces = ", ".join(c.get("name", "?") for c in combo.get("cards") or [])
                    st.caption(
                        f"`{combo.get('bracketTag')}` pop={combo.get('popularity', 0)} · "
                        f"{pieces} → {produces}"
                    )
            if d["unresolved"]:
                st.warning(
                    "Unresolved names: " + ", ".join(d["unresolved"][:20]),
                    icon=":material/help:",
                )
            for note in d["notes"]:
                st.caption(note)

    with st.expander("Method notes"):
        st.markdown(
            """
- Tag categories come from Scryfall Tagger slugs on deck `oracle_id`s (`taggings`).
- Combo potential counts `variants` whose piece `oracleId`s are a subset of the deck.
- Each category is **min–max normalized inside this pod only**.
- Pairwise probs use a logistic of overall strength difference; pod win shares use softmax.
- Read-only MongoDB via `MONGODB_URI`. No writes.
            """
        )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        st.error("App failed to render.")
        st.code(traceback.format_exc())
