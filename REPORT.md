# Final Project Report — Commander Pod Rater

**Course:** Database systems project (MongoDB + ETL + derived analytics + app)  
**Date:** December 11, 2026  
**Repo:** https://github.com/paulfernandez1331/mtgdatabasesproject (`main`)  
**Live app:** https://mtgdatabasesproject.streamlit.app/

---

## 1. Introduction and problem

Commander (EDH) pods are usually judged by feel: “this looks like a high-power combo deck,” “that one is staxy,” “this precon is fair.” Players lack a transparent, comparable score when four strangers sit down with Archidekt links.

**Commander Pod Rater** answers: *given 2–6 decks, how do they profile against each other across gameplay dimensions, and which cards drive those scores?* The deployed dashboard is at **https://mtgdatabasesproject.streamlit.app/**.

The system:

1. Loads public Magic data into **MongoDB Atlas** (`cards`, `taggings`, `tags`, `variants`).
2. Resolves decklists to Scryfall `oracle_id`s and runs aggregations for tags and combos.
3. Derives **category raw scores** (removal, ramp, combo, …), normalizes them in-pod, applies opponent-pressure multipliers, and shows the result in a **Streamlit** dashboard.

Rubric alignment:

| Rubric area | Weight | Where addressed |
|---|---|---|
| Database design & querying | 30% | §3 |
| ETL | 25% | §4 |
| Derived information | 20% | §5 |
| Application | 15% | §6 |
| (Remainder: testing, limitations, setup) | — | §7–§9 |

---

## 2. Architecture overview

```mermaid
flowchart LR
  subgraph sources [Public sources]
    SF[Scryfall oracle-cards bulk]
    TG[Scryfall Tagger]
    SB[Commander Spellbook variants.json]
  end

  subgraph atlas [MongoDB Atlas — mtg DB]
    C[(cards)]
    T[(taggings)]
    G[(tags)]
    V[(variants)]
  end

  subgraph app [Streamlit app — read-only]
    UI[streamlit_app.py]
    SCORE[mtg_app.scoring]
    CAT[categories + oracle_fallback]
    UI --> SCORE
    SCORE --> CAT
    SCORE -->|find / aggregate| C
    SCORE --> T
    SCORE --> V
  end

  SF -->|refresh_cards.py| C
  TG -->|initial load / snapshot| T
  TG --> G
  SB -->|refresh_variants.py| V
```

**Access pattern:** the running app uses only `MONGODB_URI` (read-only user). ETL refresh scripts use a separate `MONGODB_URI_WRITE` and are never imported by Streamlit. No deck edits, exclusions, or weights are persisted to Mongo — they live in Streamlit session state.

---

## 3. Database design and querying (30%)

### 3.1 Why a document model

Magic cards, tags, and combos are **nested, irregular, and join-light**:

- A card carries `oracle_text`, `type_line`, `image_uris`, `color_identity`, optional `card_faces`, and flags such as `game_changer`.
- A combo variant embeds its piece list (`cards[{name, oracleId}]`) plus `produces` and `bracketTag`.
- Tag membership is a high-volume many-to-many best stored as denormalized link documents (`taggings`) keyed by `oracle_id` + `tag_slug`.

Relational normalization would force many joins for every deck analyze. MongoDB lets the app fetch a deck’s cards, group taggings by slug, and run `$setIsSubset` combo containment in a few round-trips. Atlas M0 (512 MB) is enough for these four collections with careful upsert/backup discipline.

### 3.2 Collections and linkage

```mermaid
erDiagram
  CARDS ||--o{ TAGGINGS : "oracle_id"
  TAGS ||--o{ TAGGINGS : "tag_id / tag_slug"
  CARDS ||--o{ VARIANTS_PIECES : "oracle_id = cards.oracleId"

  CARDS {
    string oracle_id PK
    string name
    float cmc
    string oracle_text
    string type_line
    object image_uris
    bool game_changer
  }
  TAGGINGS {
    string oracle_id
    string tag_slug
    string tag_id
    string weight
  }
  TAGS {
    string _id PK
    string slug
    string label
    string type
  }
  VARIANTS {
    string _id PK
    string identity
    float popularity
    string bracketTag
    array produces
    array cards
  }
```

| Collection | ~Count (2026-12-10) | Role |
|---|---|---|
| `cards` | 39,412 | One Scryfall oracle doc per `oracle_id` |
| `taggings` | ~240,058 | Card↔tag links with Tagger `weight` |
| `tags` | ~4,601 | Tag metadata (label, hierarchy); scoring uses denormalized `tag_slug` on `taggings` |
| `variants` | 132,686 | Spellbook combo variants |

**Join key:** Scryfall `oracle_id` (UUID string) threads `cards` ↔ `taggings` ↔ `variants.cards.oracleId`.

### 3.3 Indexes

| Collection | Indexes |
|---|---|
| `cards` | `_id_`, `oracle_id_1`, `name_1`, text index on `name` + `oracle_text` |
| `variants` | `_id_`, `cards.oracleId_1` |
| `taggings` | queried with `$in` on `oracle_id` (deck-sized lists) |

Name resolution uses the `name` index for batch exact matches, then light regex fallbacks for double-faced cards.

### 3.4 Sample queries used by the app

**Resolve names → cards** (`resolve_card_names`):

```python
db.cards.find(
    {"name": {"$in": ["Terror of the Peaks", "Sol Ring", ...]}},
    {"oracle_id": 1, "name": 1, "cmc": 1, "oracle_text": 1,
     "type_line": 1, "image_uris": 1, "game_changer": 1},
)
```

**Tag membership for a deck** (`tag_counts_for_oracle_ids`):

```javascript
db.taggings.aggregate([
  { $match: { oracle_id: { $in: [<deck oracle_ids>] } } },
  { $group: { _id: "$tag_slug", oracle_ids: { $addToSet: "$oracle_id" } } }
])
```

Example: for Seven Drop Tribal, slug `burn-any` returns the oracle ids for Terror of the Peaks, Drakuseth, Omnath, and Sarkhan’s Unsealing — the cards that populate **Non-combat damage** after category mapping.

**Combos fully contained in a deck** (`find_combos_in_deck`):

```javascript
db.variants.aggregate([
  { $match: { "cards.oracleId": { $in: oid_set } } },
  { $addFields: { /* pieceCount, filtered oracleIds */ } },
  { $match: { $expr: { /* 2–5 pieces, all oracleIds non-empty */ } } },
  { $match: { $expr: { $setIsSubset: ["$oracleIds", oid_set] } } },
  { $sort: { popularity: -1, pieceCount: 1 } },
  { $limit: 60 }
])
```

`$setIsSubset` is the core derived join: every combo piece must be present in the deck’s oracle set. Python then filters color identity and meaningful `produces`.

**Read-only pattern:** `MongoClient` is constructed from `MONGODB_URI` only inside `mtg_app/db.py`. Refresh scripts open a different client from `MONGODB_URI_WRITE` and are not part of the app import graph.

---

## 4. ETL (25%)

### 4.1 Sources and provenance

| Source | Endpoint / product | Target collection | Last refresh |
|---|---|---|---|
| Scryfall | `oracle_cards` bulk (`api.scryfall.com/bulk-data`) | `cards` | 2026-12-10 → **39,412** docs |
| Scryfall Tagger | Community tag graph (snapshot) | `taggings`, `tags` | Loaded earlier; **not** refreshed on 2026-12-10 |
| Commander Spellbook | `json.commanderspellbook.com/variants.json` v7.6.1 | `variants` | 2026-12-10 → **132,686** docs (was 120,989) |

### 4.2 Data-flow diagram

```mermaid
flowchart TB
  subgraph extract [Extract]
    A1[Download Scryfall oracle_cards gzip]
    A2[Tagger snapshot / prior load]
    A3[Download Spellbook variants.json]
  end

  subgraph transform [Transform]
    B1[Keep oracle fields: oracle_id, name, cmc, text, images, …]
    B2[Normalize tag_slug, weight, oracle_id]
    B3[Filter status OK · map to _id, identity, popularity, bracketTag, produces, cards]
  end

  subgraph load [Load — write URI only]
    C1[Local JSONL backup]
    C2[Quota check Atlas M0]
    C3[Bulk upsert ReplaceOne]
    C4[Validate counts / orphan oracle_ids]
  end

  A1 --> B1 --> C1 --> C2 --> C3 --> C4
  A2 --> B2
  A3 --> B3 --> C1
```

### 4.3 Extract → transform → load

**Cards** (`scripts/refresh_cards.py`):

1. **Extract:** resolve Scryfall bulk-data metadata → download `oracle_cards` dump.
2. **Transform:** project the fields the app needs; preserve `oracle_id` as the natural key.
3. **Load:** upsert-only (`ReplaceOne` / insert). Existing Mongo `_id` values are kept so foreign references stay stable. **No deletes.**
4. **Guardrails:** requires a verified local JSONL backup (`data/cards_backup_YYYYMMDD.jsonl`) before `--apply`; soft quota ceiling (~490 MB of data+index) under Atlas M0’s 512 MB limit.
5. **Validate:** document count; zero orphan `taggings.oracle_id` values relative to `cards`.

**Variants** (`scripts/refresh_variants.py`):

1. **Extract:** Spellbook `variants.json`.
2. **Transform:** keep `status ∈ {OK}`; map to the six app fields (`_id`, `identity`, `popularity`, `bracketTag`, `produces`, `cards`).
3. **Load:** upsert-only; old-only rows retained (685 after the Dec 10 refresh) so historical ids are not wiped.
4. **Backup / restore:** local JSONL (`data/variants_backup_20261210.jsonl`); `scripts/restore_variants_from_backup.py --yes`. On-cluster staging was skipped because M0 could not hold a second full copy.

**Taggings / tags:** community Tagger data was loaded as a snapshot earlier in the project. The Dec 10 pass deliberately left them unchanged so card/variant refreshes stayed within quota. Live scoring reads `taggings.tag_slug` and `taggings.weight` directly.

### 4.4 Operational constraints

- **M0 quota:** no dual on-cluster backup + live copy for `variants`; rollback is always the local JSONL.
- **Secrets:** write URI never printed; app never sees it.
- **Idempotency:** dry-run modes preview insert/update counts before apply.

---

## 5. Derived information (20%)

Scoring does not store precomputed leaderboards. Each “Rate pod” run derives signals from Mongo snapshots + in-memory formulas (`FORMULA_VERSION = contrib-v5-2026-12-11-category-oracle`).

### 5.1 Category mapping

Scryfall Tagger slugs map into **13 categories** (`mtg_app/categories.py`): Removal, Board wipes, Ramp, Card draw, Tutors, Interaction, Protection, Recursion, Stax, Non-combat damage, Go-wide/overrun, Silence/flash hate, Combo potential.

Examples:

- `spot-removal`, `removal-*`, `doom-blade`, `burn-any` → Removal  
- `burn-any`, `impact-effect`, `damage-increaser`, `burn-player`, … → Non-combat damage  
- `cost-reducer*` → Ramp  
- Explicit tutor slug allow-list (excludes land/fetch tutors)  
- Combo is **computed** from `variants`, not from tags  

**Oracle-text fallback** (`mtg_app/oracle_fallback.py`): if a card has **no** tag hits for a category, conservative regexes may add synthetic `oracle:…` tags (e.g. opponent-facing burn, cost reducers, creature tokens). Fallback never overrides existing tags and never writes Mongo.

### 5.2 Per-card contribution (tag categories)

For each card in a category:

$$
\operatorname{contrib} = \operatorname{clip}(S \times M \times T \times R \times G \times C,\ 0.15,\ 8)
$$

| Factor | Meaning |
|---|---|
| $S$ | Tag specificity (`weights.yaml`; e.g. `impact-effect` 1.3) |
| $M$ | Magnitude from oracle text / CMC heuristics |
| $T$ | Tagger weight (`very_strong` … `weak`) |
| $R$ | Role (e.g. instant removal ×1.2) |
| $G$ | Game Changer flag ×1.25 |
| $C$ | Commander boost (~1.5–2.3 by category) |

Category **raw** is a diminishing sum of contributions: the top 5 keep full weight; thereafter

$$
w_k = \frac{1}{1 + \kappa (k - 5)}
\quad\text{with}\quad
\kappa \approx 0.55
\quad\text{($k$ is 1-based).}
$$

### 5.3 Worked example — Seven Drop Tribal, Non-combat damage

Deck: bundled sample **Seven Drop Tribal**. After mapping `burn-any` / `impact-effect` into drain, four cards contribute:

| Card | Tags | $S$ | $M$ | Product → contrib |
|---|---|---|---|---|
| Terror of the Peaks | `impact-effect`, `burn-any` | 1.30 | 1.625 | **+2.11** |
| Drakuseth, Maw of Flames | `burn-any` | 1.25 | 1.625 | **+2.03** |
| Omnath, Locus of Rage | `burn-any` | 1.25 | 1.625 | **+2.03** |
| Sarkhan’s Unsealing | `burn-any` | 1.25 | 1.625 | **+2.03** |

All four sit in the top-5 full-weight band, so:

$$
\operatorname{raw}_{\mathrm{drain}} \approx 2.11 + 2.03 + 2.03 + 2.03 = 8.21
$$

(Previously these cards were Removal-only because Tagger used `burn-any` instead of `burn-player` — a mapping bug fixed in the category-oracle pass.)

### 5.4 Combo scoring

For each Spellbook variant fully in the deck:

$$
w = \left(\frac{2}{n_{\mathrm{eff}}}\right)^{2.5}
\cdot e^{-0.22 \cdot \mathrm{MV}}
\cdot \mathrm{bracket}
\cdot \bigl(1 + \ln(1 + \mathrm{pop})\bigr)
\cdot \mathrm{tier}
$$

- $n_{\mathrm{eff}} = \max(n_{\mathrm{noncmd}},\, 2)$ where $n_{\mathrm{noncmd}}$ is the count of non-commander pieces  
- $\mathrm{MV}$ = sum of piece CMCs (including commander)  
- $\mathrm{tier}$ = max over `produces`: S 1.75 / A 1.35 / B 1.0 / C 0.65  

Combo **category score** uses an absolute Michaelis–Menten scale

$$
100 \cdot \frac{\mathrm{raw}}{\mathrm{raw} + 2}
$$

(not share-of-leader), so combo density is comparable across pods. Radar stays 0–100.

### 5.5 Pod-relative scoring and opponent pressure

- **Tag categories** (share-of-leader; leader = 100; all-zero → 0):

$$
\mathrm{score} = 100 \times \frac{\mathrm{raw}}{\max_{\mathrm{pod}}(\mathrm{raw})}
$$

- **Opponent multipliers:** after base scores, selected categories are scaled in the band $0.75$–$1.25$ from mean opponent strengths (e.g. interaction/silence up vs high combo; stax up vs combo only).  
- **Overall:** weighted mean of adjusted category scores (UI sliders $0$–$2$, default $1$).

---

## 6. Application (15%)

**Live:** https://mtgdatabasesproject.streamlit.app/

Stack: **Streamlit** + PyMongo + ECharts (radar/heatmap) + custom HTML contributor tiles.

![Full pod overview](docs/screenshots/01-pod-overview-1920.png)

### 6.1 Features

| Area | Behavior |
|---|---|
| Deck builder | 2–6 slots; Sample / Paste / Archidekt link; status chips; Rate CTA |
| Leaderboard | Banner cards with art crop; click selects deck detail |
| Compare | Radar (all decks) + category heatmap |
| Deck detail | Category pills → contributor grid; commander oracle text |
| Combos | Contained variants with piece thumbs and **all** `produces` chips |
| Edits | Exclude / add cards per category; Reset category / deck / all edits |
| Dialogs | Scoring (formula + worked example); Weights drawer |

![Compare view](docs/screenshots/09-compare-radar-1920.png)

![Deck detail contributors](docs/screenshots/03-deck-detail-1920.png)

![Scoring dialog](docs/screenshots/04-scoring-dialog-1920.png)

![Contributor hover tip](docs/screenshots/05-contributor-tip-1920.png)

![Add cards dialog](docs/screenshots/07-add-cards-dialog-1920.png)

![Weights drawer](docs/screenshots/08-weights-dialog.png)

### 6.2 Sample decks

Sixteen verified 100-card lists under `sample_decks/` (official precons + public Archidekt community lists), including Unshackled by Compassion, Seven Drop Tribal, The Menagerie, and Stackwarts. Manifest order keeps the default four-pod precon set stable.

---

## 7. Testing

```bash
.\.venv\Scripts\python.exe -m pytest tests -q
```

**100 tests** covering: deck parse, category slug maps, stax/interaction regressions, contribution math, combo validation / commander weighting / reform, Seven Drop drain membership, exclusions/inclusions + diminishing returns, weight persistence, hover-tip cleanup, UI wiring / formula version refresh, sample-deck smoke, and Archidekt token handling. Integration tests require `MONGODB_URI`.

---

## 8. Limitations and future work

**Limitations (honest):**

- Tagger coverage is incomplete; oracle fallback is conservative and will miss fringe templates (e.g. some investigate/Clue draw, abbreviated populate text).
- Share-of-leader normalization makes a weak second place look “high” when the leader is mediocre.
- Opponent multipliers are heuristic nudges, not a game-theory model — no win probabilities.
- Atlas M0 constrains refresh strategy (local JSONL backups; no dual on-cluster copies).
- Tagger collections were not refreshed with the Dec 10 cards/variants pass.
- DFC documents with empty single-face `oracle_text` weaken text heuristics (tags still work).
- Hosting is **not** deployed yet (pending repo/publishing decision).

**Future work:**

- Hosted Streamlit (or similar) with secrets-managed read-only URI  
- Periodic Tagger refresh within quota  
- Optional absolute scales for more tag categories (combo already absolute)  
- Richer land-vs-spell ramp separation in the UI  

---

## 9. Setup and environment (no secret values)

### Run the app

```bash
cd MTGDATABASESPROJECT
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

### Environment variables

| Variable | Used by | Privilege |
|---|---|---|
| `MONGODB_URI` | Streamlit app, pytest | **Read-only** (required) |
| `MONGODB_URI_WRITE` | `scripts/refresh_*.py`, restore scripts | Read/write (optional; ETL only) |

Example `.env` shape (placeholders only):

```env
MONGODB_URI=mongodb+srv://READONLY_USER:PASSWORD@CLUSTER/mtg?retryWrites=true&w=majority
# MONGODB_URI_WRITE=mongodb+srv://WRITE_USER:PASSWORD@CLUSTER/mtg?retryWrites=true&w=majority
```

Never commit `.env`. Never point the app at a write-capable URI.

### Key dependencies

See `requirements.txt`: `streamlit`, `pymongo`, `python-dotenv`, `pandas`, `altair`, `requests`, `PyYAML`.

---

## Appendix — screenshot index

| File | Content |
|---|---|
| `docs/screenshots/01-pod-overview-1920.png` | Rated pod / leaderboard |
| `docs/screenshots/02-heatmap-1920.png` | Category heatmap crop |
| `docs/screenshots/03-deck-detail-1920.png` | Deck detail + contributors |
| `docs/screenshots/04-scoring-dialog-1920.png` | Scoring formula dialog |
| `docs/screenshots/05-contributor-tip-1920.png` | Factor hover tip |
| `docs/screenshots/06-combo-chips.png` | Combo produces chips |
| `docs/screenshots/07-add-cards-dialog-1920.png` | Manual inclusion dialog |
| `docs/screenshots/08-weights-dialog.png` | Category weights drawer |
| `docs/screenshots/09-compare-radar-1920.png` | Compare / radar |
| `docs/screenshots/10-radar-tooltip.png` | Radar axis labels tip |

Further design detail: `design-notes.md`, `schema-summary.md`. Category audit: store doc `docs/category-assignment-audit.md`.
