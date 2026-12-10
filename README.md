# Commander Pod Rater

Streamlit dashboard that rates 2–6 Commander decks against each other using a read-only MongoDB (`cards`, `taggings`, `tags`, `variants`).

## Run

```bash
cd MTGDATABASESPROJECT
.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

Requires `MONGODB_URI` in `.env` (read-only). See `LAUNCH.md` for the dashboard redesign notes.

## Combo detection limitation (Commander Spellbook snapshot)

Combo potential is scored from the local Mongo **`variants`** collection (Commander Spellbook export), not a live Spellbook API.

- Lookup is by Scryfall **`oracle_id`** containment (`$setIsSubset`), then Python filters (≥2 concrete cards, color-identity cover, meaningful `produces`).
- **If a Spellbook combo is missing from `variants`, we cannot report it** — even when every card resolves in the deck.
- Example (2026-12): Archidekt [Unshackled by Compassion](https://archidekt.com/decks/25018603/unshackled_by_compassion) includes **Food Chain** + **Khan, Vengeful Heart**, and Spellbook lists [3519-8294](https://commanderspellbook.com/combo/3519-8294/), but this DB has **no** variant `_id` `3519-8294`, **no** `cards.id` `8294`, and **zero** variants mentioning Khan. The pipeline still correctly reports the three fully contained variants that *are* in Mongo (Top/Citadel/Reservoir lines, etc.).
- Refreshing/replacing the `variants` snapshot is an ops/data task (Mongo stays read-only from the app).

See `schema-summary.md` and `design-notes.md` for collection details.
