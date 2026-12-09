# Launch note — Pod Rater dashboard

## Run

```bash
cd MTGDATABASESPROJECT
.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

Requires `MONGODB_URI` in `.env` (read-only). Dark theme lives in `.streamlit/config.toml`.

## What shipped

Single-screen dashboard redesign (branch `cursor/dashboard-redesign-2901`):

- **Deck builder** — 2–6 slots with Sample / Paste / Link, status chips, Rate CTA; collapses to a slim strip after rating
- **Leaderboard** — art_crop banners with partner diagonal split, compact vs-pod badges
- **Compare** — radar + category heatmap (direct labels)
- **Deck detail** — category pills → always-visible contributor card grid, hover previews, commander oracle
- **Scoring / Weights** — top-bar dialogs (center + right drawer); scoring logic unchanged

## Verify screenshots

Under `media_banners/redesign/` (also copied to agent store `media/redesign/`):

| Shot | Viewport |
|------|----------|
| `01-empty-builder-*.png` | 1920 / 1366 |
| `02b-pod-ranking-clean-*.png` | 1920 / 1366 |
| `03-compare-*.png` | 1920 / 1366 |
| `04-deck-detail-1920.png` | 1920 |
| `05-detail-hover-*.png` | 1920 / 1366 |
| `06-partner-detail-1920.png` | 1920 |
| `07-import-warning-1920.png` | 1920 |

## Notes

- DB remains read-only.
- Local commits only on this machine unless you push `cursor/dashboard-redesign-2901`.
