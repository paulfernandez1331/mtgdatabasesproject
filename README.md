# Commander Pod Rater

Streamlit dashboard that rates 2–6 Commander decks against each other using a read-only MongoDB (`cards`, `taggings`, `tags`, `variants`).

## Run

```bash
cd MTGDATABASESPROJECT
.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

Requires `MONGODB_URI` in `.env` (read-only). See `LAUNCH.md` for the dashboard redesign notes.

## Combo detection (Commander Spellbook snapshot)

Combo potential is scored from Mongo **`variants`** (Commander Spellbook bulk export), not a live API call from the app.

- Lookup is by Scryfall **`oracle_id`** containment (`$setIsSubset`), then Python filters (≥2 concrete cards, color-identity cover, meaningful `produces`).
- Combo weight: compactness × `e^(-0.22·MV)` × bracket × popularity × **max result tier** among `produces` (S/A/B/C). Category score is absolute `100·raw/(raw+2)` (not share-of-leader); radar stays 0–100.
- The Streamlit app uses **`MONGODB_URI` only** (read-only). Never point the app at the write URI.

### Refreshing `variants`

One-off script (not imported by the app):

```bash
# Preview counts only
.\.venv\Scripts\python.exe scripts\refresh_variants.py --dry-run

# Apply (Atlas free tier: dump backup locally first, then --apply-direct)
.\.venv\Scripts\python.exe scripts\refresh_variants.py --apply-direct --bulk-file %TEMP%\spellbook_variants.json
```

- **Source:** `https://json.commanderspellbook.com/variants.json` (status `OK` only).
- **Last refresh:** 2026-12-10 (Spellbook export timestamp `2026-12-10T22:17:18Z`, version `7.6.1`) → **132,686** docs (was 120,989). Upsert-only (old-only rows retained: 685).
- **Local rollback dump:** `data/variants_backup_20261210.jsonl` (pre-refresh). Restore with `scripts/restore_variants_from_backup.py --yes` using `MONGODB_URI_WRITE`.
- Atlas M0 could not keep an on-cluster `variants_backup_*` copy alongside staging (512 MB quota); the JSONL dump is the rollback source.

### Refreshing `cards`

One-off script (not imported by the app):

```bash
# Local JSONL backup (required before apply; verifies line count)
.\.venv\Scripts\python.exe scripts\refresh_cards.py --backup-only

# Preview insert/update counts only
.\.venv\Scripts\python.exe scripts\refresh_cards.py --dry-run

# Upsert from Scryfall oracle-cards bulk (no deletes; quota-checked)
.\.venv\Scripts\python.exe scripts\refresh_cards.py --apply
```

- **Source:** Scryfall `oracle_cards` bulk (`https://api.scryfall.com/bulk-data`).
- **Last refresh:** 2026-12-10 → **39,412** docs (was 39,287; +125 inserts, in-place updates for existing oracle ids).
- **Local rollback dump:** `data/cards_backup_20261210.jsonl`. Restore with `scripts/restore_cards_from_backup.py --yes` using `MONGODB_URI_WRITE` (upsert-only; does not delete post-backup inserts).
- Atlas M0: no on-cluster backup copy; script refuses apply without the verified local JSONL and stays under a soft data+index ceiling.

Category membership is primarily Scryfall Tagger slugs (`mtg_app/categories.py`), with a conservative oracle-text fallback (`mtg_app/oracle_fallback.py`) when a category has no tag hits for a card. Audit helper: `scripts/audit_category_assignments.py`. See `design-notes.md` for the full mapping.

See `schema-summary.md` and `design-notes.md` for collection details.
