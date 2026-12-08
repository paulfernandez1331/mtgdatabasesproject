# Design notes — Commander pod rating app

## Data model (existing `mtg` DB, read-only)

| Collection | Role | Join keys |
|---|---|---|
| `cards` | Scryfall card docs (~39k) | `oracle_id`, `name` (indexed) |
| `taggings` | Scryfall Tagger links (~240k) | `oracle_id` → card; `tag_id`/`tag_slug` → tag |
| `tags` | Tag metadata (~4.6k) | `_id`/`slug`/`label`, `type=oracle` |
| `variants` | Combo variants (~121k) | `cards[].oracleId`, `produces[]`, `bracketTag`, `popularity` |

**Choice:** treat `oracle_id` as the canonical identity across decklists, tags, and combos. Resolve pasted names via `cards.name` (exact, then case-insensitive). Duplicate deck lines collapse to quantity; commanders are named separately and counted in the pool.

**No writes:** all ETL (name cleanup, tag category bucketing, combo subset checks, relative normalization) happens in aggregation pipelines + app code.

## Category scoring

Map gameplay `tag_slug`s into coarse Commander axes (removal, board wipes, ramp, draw, tutors, interaction, protection, recursion). Count distinct deck cards tagged in each bucket (not raw tagging rows) so multi-tagged cards don't inflate a category unfairly beyond “this card contributes.”

Combos: aggregation `$setIsSubset` of variant `cards.oracleId` against the deck’s oracle set (prefilter `$in` for index-friendly scan). Prefer smaller / higher-`popularity` / stronger `bracketTag` combos when summarizing.

## Relative (pod) scoring

Each raw category count is **min–max normalized within the submitted pod only** (never vs a global baseline). Ties and zero-spread → mid score `0.5` so a quiet pod doesn’t invent fake leaders.

Overall strength = weighted mean of normalized categories (combo weight highest, then interaction/removal/ramp/draw). Pairwise advantage = logistic of overall strength delta; pod win probabilities = softmax of strengths (equal share if flat).

**Tradeoff:** tag coverage is incomplete / Scryfall-tagger-biased; missing tags understate niche strategies. Combos without all pieces resolved (unknown card names) are skipped — reported as unresolved cards rather than false negatives claimed as “no combos.”

## Query choices

- Resolve names with one `$in` on `name` + fallback regex / aggregation; cache client in `st.cache_resource`.
- Tag counts: one `taggings` aggregation `$match oracle_id $in` + `$group` by slug, then map in Python (keeps category mapping editable without redeploying pipelines).
- Combos: `$match cards.oracleId $in` then `$expr $setIsSubset` — avoids loading all 120k variants; caps reported combos for UI.

Indexes already present (`oracle_id`, `name`, text) are sufficient for these access patterns; no schema changes allowed.

## App UX

Single-page Streamlit: configure 2–6 decks (default 4), three input modes (sample / paste / URL). Results emphasize **radar of relative categories**, **pairwise matrix**, and **pod win probs** with short reasons — not a global leaderboard.

## Secrets

`MONGODB_URI` from `.env` or `st.secrets`; never `MONGODB_URI_WRITE`; never print credentials.
