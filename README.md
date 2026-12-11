# Commander Pod Rater

[![Live app](https://img.shields.io/badge/Live_app-Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://mtgdatabasesproject.streamlit.app/)

**Live app:** https://mtgdatabasesproject.streamlit.app/  
**GitHub:** https://github.com/paulfernandez1331/mtgdatabasesproject

Streamlit app that rates **2–6 Commander decks** against each other using a **read-only** MongoDB Atlas database. Decks are scored across gameplay categories (removal, ramp, combo, stax, …), then compared with radar charts, a category heatmap, and per-card contributor breakdowns.

This is a course database project: MongoDB design + querying, ETL from public Magic data sources, derived scoring, and a Streamlit front end. Full writeup: **[REPORT.md](REPORT.md)**.

![Pod overview](docs/screenshots/01-pod-overview-1920.png)

## Features

- **Deck import:** paste a list, load a bundled sample, or pull a public Archidekt deck by URL/ID
- **Pod comparison:** overall ranking, radar, deck×category heatmap, opponent-pressure badges
- **Deck detail:** category pills, contributor tiles with factor hover tips, combo lines with result chips
- **Session edits:** exclude miscategorized cards, manually add cards to a category, reset controls
- **Weights / Scoring dialogs:** adjust category importance; inspect the live formula

![Compare radar](docs/screenshots/09-compare-radar-1920.png)

## Requirements

- Python 3.11+ (developed with 3.13)
- MongoDB Atlas cluster with the `mtg` database already loaded (see [REPORT.md](REPORT.md) for ETL)
- A **read-only** connection string

## Setup

```bash
cd MTGDATABASESPROJECT
python -m venv .venv
.\.venv\Scripts\activate          # Windows
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
```

Create a `.env` in the project root (never commit real secrets):

```env
# App / Streamlit — READ ONLY. Do not use a write-capable URI here.
MONGODB_URI=mongodb+srv://<readonly-user>:<password>@<cluster>/<db>?retryWrites=true&w=majority
```

Optional (ETL / refresh scripts only — **never** used by the Streamlit app):

```env
MONGODB_URI_WRITE=mongodb+srv://<write-user>:<password>@<cluster>/<db>?retryWrites=true&w=majority
```

You can also set `MONGODB_URI` via Streamlit secrets (`.streamlit/secrets.toml`) instead of `.env`.

## Run

```bash
# Option A — Streamlit secrets (recommended; same shape as Cloud)
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
# edit .streamlit/secrets.toml with your read-only URI

# Option B — .env
copy .env.example .env
# edit .env

.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

Open the local URL Streamlit prints (usually `http://localhost:8501`).

**Deploy:** see **[DEPLOY.md](DEPLOY.md)** for Streamlit Community Cloud (public GitHub repo, Secrets paste, Atlas `0.0.0.0/0`).

## Data (read-only at runtime)

| Collection | Role | Approx. size |
|---|---|---|
| `cards` | Scryfall oracle cards | ~39.4k |
| `taggings` | Scryfall Tagger card↔tag links | ~240k |
| `tags` | Tagger metadata | ~4.6k |
| `variants` | Commander Spellbook combo variants | ~132.7k |

The app **never writes** to Mongo. Refresh scripts under `scripts/` use `MONGODB_URI_WRITE` as a separate one-off path.

## Tests

```bash
.\.venv\Scripts\python.exe -m pytest tests -q
```

Expect **100** passing tests (requires `MONGODB_URI` for integration cases that hit Atlas).

## Project layout

```
streamlit_app.py          # UI
mtg_app/                  # scoring, DB access, categories, contribution formula
sample_decks/             # verified 100-card sample lists
scripts/                  # ETL refresh / restore / audit helpers
tests/                    # pytest suite
docs/screenshots/         # UI captures for the report
REPORT.md                 # final project report
design-notes.md           # scoring / UI design detail
schema-summary.md         # collection field notes
```

## License / data attribution

Card data © Wizards of the Coast; Scryfall and Commander Spellbook provide the bulk APIs used for snapshots. This project is for coursework and personal use; redistribute data according to those providers’ terms.
