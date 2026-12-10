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

See `schema-summary.md` and `design-notes.md` for collection details.
