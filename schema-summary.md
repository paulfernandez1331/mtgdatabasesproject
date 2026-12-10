# Schema summary (`mtg` database)

Read-only inspection via `MONGODB_URI`. Counts are approximate (`estimatedDocumentCount`).

## `cards` (~39,287)

Scryfall card documents. Useful fields: `id`, `oracle_id`, `name`, `mana_cost`, `cmc`, `type_line`, `oracle_text`, `colors`, `color_identity`, `keywords`, `legalities`, `edhrec_rank`.

**Indexes:** `_id`, `oracle_id`, `name`, text on `name`+`oracle_text`.

**App use:** resolve decklist names → `oracle_id` for joining tags/combos.

## `taggings` (~240,058)

Links tags to cards: `tag_id`, `tag_slug`, `tag_label`, `oracle_id`, `weight`, `annotation`.

**App use:** aggregate by deck `oracle_id`s; map `tag_slug` into gameplay categories (e.g. `spot-removal`, `ramp`, `draw-engine`, `multi-removal`, `sweeper`, `tutor-*`, `counterspell*`).

## `tags` (~4,601)

Tagger metadata: `_id`/`id`, `label`, `slug`, `type` (mostly `oracle`), `description`, `parent_ids`/`child_ids`, `aliases`, embedded `taggings` samples.

**App use:** documentation / future enrichment; live scoring primarily uses denormalized `tag_slug` on `taggings`.

## `variants` (~120,989)

Combo variants: `_id`, `identity` (color string), `popularity`, `bracketTag` (`E/S/R/O/P/B/C`), `cards[{name, oracleId, id}]`, `produces[str]`.

Most combos are 3–4 cards. **App use:** `$setIsSubset` of piece `oracleId`s against a deck’s oracle set to score combo potential.

**Snapshot caveat:** this collection is a frozen Spellbook export, not live. Combos involving cards added after the snapshot (or never ingested) will not appear even when the decklist resolves those cards in `cards`. Observed: `cards.id` spans ~1–8350 in-sample, but specific modern combos such as Spellbook `3519-8294` (Food Chain + Khan, Vengeful Heart) are absent (`_id` missing; Khan oracle/name unused in any variant).

## Linkage

`cards.oracle_id` ↔ `taggings.oracle_id` ↔ `variants.cards.oracleId`; `taggings.tag_id` ↔ `tags._id`.
