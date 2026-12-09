# Design notes — Commander pod rating app

## Data model (existing `mtg` DB, read-only)

| Collection | Role | Join keys |
|---|---|---|
| `cards` | Scryfall card docs | `oracle_id`, `name`, `cmc`, `image_uris` |
| `taggings` | Scryfall Tagger links | `oracle_id`, `tag_slug` |
| `tags` | Tag metadata | `_id` / `slug` |
| `variants` | Combo variants | `cards[].oracleId`, `produces`, `bracketTag`, `popularity` |

No database writes. URI from `MONGODB_URI` / Streamlit secrets only.

## Sample decks

- **Precons** (MTGJSON official Commander Decks): Veloci-Ramp-Tor, Eldrazi Unbound, Food and Fellowship, Quick Draw.
- **Community** (public Archidekt lists): Kinnan, Kenrith, Atraxa, Korvold, Yuriko, Rhys, Niv-Mizzet, Neyith “GRUUL STAX”, etc.
- Each file under `sample_decks/` is verified at **100 cards** with **zero unresolved** names against `cards`.

## Scoring decisions (user feedback)

### Normalization

Per category: `score = 100 × raw / max_raw_in_pod` (leader = 100).  
If the pod’s max raw is 0, everyone gets **0** (not 50). **No min–max.**

### Categories

Existing: removal, board wipes, ramp, card draw, tutors, interaction, protection, recursion, combo.  
Added: **stax**, **non-combat damage**, **go-wide / overrun**, **silence / flash hate**.  
Raw tag signal = count of **distinct** deck cards with a matching `tag_slug`.

Category mapping tweaks:
- **Board wipes** exact slugs: `sweeper`, `multi-removal`, **`sweeper-one-sided`** (so one-sided wipe like All Is Dust counts).
- **Protection** still uses `protects-*` plus `gives-protection` / `gains-protection` / `unique-protection`, but **`protects-self` is excluded** (self-only keyword protection, e.g. Stonecoil Serpent, is not board protection).
- **Silence / flash hate** exact slugs only: `silence`, `rule-of-law`, `hate-flash`, `prevent-cast`.  
  Removed `gives-flash`, `gains-flash`, and `synergy-flash` (granting/gaining flash is not silence or flash hate).  
  Not included: `hate-flashback`, `hate-instant` / `hate-sorcery` (already under stax where relevant; not silence timing hate).
- **Tutors** uses an **explicit include list** (no `tutor-*` prefix). Counts card/type/quality searches (`tutor-card`, `tutor-creature*`, `tutor-artifact*`, `tutor-enchantment*`, instants/sorceries, colors, `tutor-mv`, `tutor-cast`, etc.).  
  Excludes land/ramp/fetch tutors (`tutor-land-*`, `tutor-land-basic`, `tutor-artifact-land`), destination-only tags shared with land tutors (`tutor-to-hand` / `battlefield` / `top` / …), `tutor-self`, partner/named-pair tutors (`tutors-by-name`), and targets (`tutored-by-name`).

### Combo weighting (inside the combo category)

For each contained variant:

`weight = (2/n_cards)^2.5 × exp(-0.40 × total_MV) × bracket × (1 + ln(1+popularity))`

`total_MV` = sum of `cards.cmc` joined by `oracleId` (missing cmc treated as 3).  
Cheap 2-card combos (e.g. Thassa’s Oracle + Demonic Consultation, MV≈3) dominate; expensive 5-card piles (MV≈18) are tiny.  
**Category weight for combo defaults to 1.0** (equal to other categories); users can change all weights in the sidebar.

### Opponent pressure

After share-of-leader scores, multiply selected categories by a **0.75–1.25** factor from mean opponent strengths (e.g. wipes up vs go-wide; interaction/silence/protection up vs combo; recursion up vs wipes/removal; stax up vs ramp). Shown as **vs this pod** badges. No win probabilities or head-to-head matrices.

### Overall

Weighted average of adjusted category scores; sidebar sliders (0–2, default 1) with reset.

## Tradeoffs

- Share-of-leader is intuitive but makes a weak second-place look like “80” even if absolute gap is small.
- Tag maps are incomplete; stax/silence rely on imperfect Tagger coverage.
- Opponent multipliers are heuristic and bounded so they nudge, not rewrite, rankings.
- Combo MV join depends on `cards` having those oracle ids; missing cmc is imputed.
