# Design notes — Commander pod rating app

## Data model (existing `mtg` DB, read-only)

| Collection | Role | Join keys |
|---|---|---|
| `cards` | Scryfall card docs (~39k) | `oracle_id`, `name` (indexed), `image_uris` |
| `taggings` | Scryfall Tagger links (~240k) | `oracle_id` → card; `tag_id`/`tag_slug` → tag |
| `tags` | Tag metadata (~4.6k) | `_id`/`slug`/`label`, `type=oracle` |
| `variants` | Combo variants (~121k) | `cards[].oracleId`, `produces[]`, `bracketTag`, `popularity` |

**Choice:** treat `oracle_id` as the canonical identity across decklists, tags, and combos. Resolve pasted names via `cards.name` (exact, then case-insensitive / DFC front-face). Duplicate deck lines collapse to quantity; commanders are listed separately and counted in the 100-card total.

**No writes:** all ETL (name cleanup, tag category bucketing, combo subset checks, relative normalization) happens in aggregation pipelines + app code.

## Sample decks

Four official Wizards Commander precons from MTGJSON, stored under `sample_decks/`:
Veloci-Ramp-Tor, Eldrazi Unbound, Food and Fellowship, Quick Draw. Each verified at 100 cards with zero unresolved names against `cards`.

## Category scoring (unchanged method; display is 0–100)

Map gameplay `tag_slug`s into coarse Commander axes. Count **distinct** deck cards tagged in each bucket. Combos use `$setIsSubset` of variant `oracleId`s. Each raw category is **min–max normalized within the submitted pod**, then ×100. Overall = weighted mean of category scores.

See the worker scoring explanation report for exact formulas, tag maps, unused tags, and weaknesses. Scoring logic is frozen pending user feedback.

## App UX

Single-page Streamlit: configure 2–6 decks (default 4), three input modes (sample / paste / URL). Results emphasize **ranked score cards**, **radar**, and **labeled horizontal category bars** — not pairwise or win-share views.

## Secrets

`MONGODB_URI` from `.env` or `st.secrets`; never `MONGODB_URI_WRITE`; never print credentials.
