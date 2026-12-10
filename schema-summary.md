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

## `variants` (~132,686 as of 2026-12-10 refresh)

Combo variants: `_id`, `identity` (color string), `popularity`, `bracketTag` (`E/S/R/O/P/B/C`), `cards[{name, oracleId, id}]`, `produces[str]`.

**Indexes:** `_id_`, `cards.oracleId_1`.

Most combos are 3–4 cards. **App use:** `$setIsSubset` of piece `oracleId`s against a deck’s oracle set to score combo potential.

**Provenance:** Commander Spellbook bulk JSON (`json.commanderspellbook.com/variants.json`), status `OK` only, mapped to the fields above. Refresh via `scripts/refresh_variants.py` with `MONGODB_URI_WRITE` (never used by the app). Pre-refresh dump: `data/variants_backup_20261210.jsonl`.

## Linkage

`cards.oracle_id` ↔ `taggings.oracle_id` ↔ `variants.cards.oracleId`; `taggings.tag_id` ↔ `tags._id`.
