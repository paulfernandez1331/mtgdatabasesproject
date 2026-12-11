# Design notes — Commander pod rating app

## UI redesign plan (dashboard)

**Goal:** Production-quality, single-screen-oriented dashboard. Keep all scoring/import logic. Kill nested expanders and long scroll.

### Wireframe (1080p)

```
┌─ TOP BAR ─────────────────────────────────────────────────────────────┐
│ ⚔ Pod Rater    [How scoring] [Weights]     Mongo · ready              │
├─ BUILDER (full before rate / slim strip after) ───────────────────────┤
│ [Deck 1 card] [Deck 2] [Deck 3] [Deck 4]  [+ Add]     [ Rate pod ▶ ] │
│  source · status chips · warnings                                       │
├─ LEADERBOARD (banner cards, equal height) ────────────────────────────┤
│ ┌ Rank1 ┐ ┌ Rank2 ┐ ┌ Rank3 ┐ ┌ Rank4 ┐   ← click selects detail    │
│ │ art   │ │ art   │ │ art   │ │ art   │                               │
│ │ SCORE │ │ SCORE │ │ SCORE │ │ SCORE │                               │
├─ WORKSPACE tabs: Compare | Deck detail ───────────────────────────────┤
│ Compare: radar (all decks) | category heatmap (deck×category)         │
│ Detail:  banner · oracle · vs-pod chips · category PILLS              │
│          always-visible contributor CARD GRID (+ combo pieces)         │
│          hover preview retained                                        │
└───────────────────────────────────────────────────────────────────────┘
```

### Components
| Piece | Implementation |
|---|---|
| Top bar | `st.container(horizontal=True)` + dialogs |
| How scoring | `@st.dialog` (center, short) |
| Weights | `@st.dialog(..., position="right")` side drawer |
| Deck builder | bordered cards in `st.columns` / grid; `st.segmented_control` source; status `st.badge` |
| Rate CTA | primary full-width button |
| Post-rate strip | collapsed builder summary + “Edit pod” |
| Leaderboard | equal banner HTML cards + select via `st.pills` or per-card buttons |
| Compare | `st.echarts_chart` radar + heatmap (dark-styled) |
| Detail | category `st.pills`; contributor HTML grid (no expanders) |
| Hover tips | existing portaled CSS/JS tooltips |
| Theme | dark `config.toml` + design tokens; deck accent palette |

### Interaction rules
- No nested expanders for core flows.
- After Rate, focus jumps to leaderboard; builder collapses.
- Selecting a leaderboard deck opens **Deck detail** tab with that deck.
- Category pills switch the contributor grid in-place (fragment when possible).
- Loading: `st.skeleton` / progress during analyze; empty states for unrated / no contributors.

### Stages
1. Theme tokens + design notes (this section)  
2. App shell, builder, session-state flow  
3. Leaderboard + compare charts  
4. Detail panel (oracle, pills, grids, warnings) + polish pass  

## Data model (existing `mtg` DB, read-only)

| Collection | Role | Join keys |
|---|---|---|
| `cards` | Scryfall card docs (oracle-cards **snapshot**) | `oracle_id`, `name`, `cmc`, `image_uris` |
| `taggings` | Scryfall Tagger links | `oracle_id`, `tag_slug` |
| `tags` | Tag metadata | `_id` / `slug` |
| `variants` | Combo variants (Spellbook **snapshot**) | `cards[].oracleId`, `produces`, `bracketTag`, `popularity` |

No database writes from the app. URI from `MONGODB_URI` / Streamlit secrets only.

**Cards coverage:** refreshed 2026-12-10 from Scryfall `oracle_cards` bulk via `scripts/refresh_cards.py` (`MONGODB_URI_WRITE` one-off) → **39,412** oracle docs. Upsert-only (no deletes); existing docs keep their Mongo `_id`. Local rollback: `data/cards_backup_20261210.jsonl` via `scripts/restore_cards_from_backup.py --yes`. Closes the prior variants→cards gap (`Ring of Unity` / `27833a39-…`). Tagger `taggings`/`tags` were **not** refreshed in this pass.

**Combo coverage:** only variants present in Mongo can score. Snapshot refreshed 2026-12-10 from Spellbook bulk `variants.json` v7.6.1 via `scripts/refresh_variants.py` (write URI one-off; app stays on `MONGODB_URI`). Food Chain + Khan (`3519-8294`) is included after that refresh. Rollback: `scripts/restore_variants_from_backup.py --yes` from `data/variants_backup_20261210.jsonl`.

## Sample decks

- **Precons** (MTGJSON official Commander Decks): Veloci-Ramp-Tor, Eldrazi Unbound, Food and Fellowship, Quick Draw.
- **Community** (public Archidekt lists): Kinnan, Kenrith, Atraxa, Korvold, Yuriko, Rhys, Niv-Mizzet, Neyith “GRUUL STAX”, plus bundled **Unshackled by Compassion** (Golgari), **Seven Drop Tribal** (Temur), **The Menagerie** (Mardu), **Stackwarts School of Magecraft and Wizardry** (Simic).
- Manifest order keeps precons + prior community decks first so the default pod (slots 1…N) is unchanged when new samples are appended.
- Each file under `sample_decks/` is verified at **100 cards** with **zero unresolved** names against `cards`.

## Scoring decisions (user feedback)

### Normalization

Per category (GitHub-friendly math):

$$
\mathrm{score} = 100 \times \frac{\mathrm{raw}}{\max_{\mathrm{pod}}(\mathrm{raw})}
$$

(leader = 100). If the pod’s max raw is 0, everyone gets **0** (not 50). **No min–max.**

### Categories

Existing: removal, board wipes, ramp, card draw, tutors, interaction, protection, recursion, combo.  
Added: **stax**, **non-combat damage**, **go-wide / overrun**, **silence / flash hate**.

### Per-card contribution (tag categories)

Tag membership is unchanged (slug → category). The **raw signal is no longer a plain count**.

For each tagged card in a category:

$$
\operatorname{contrib} = \operatorname{clip}(S \times M \times T \times R \times G \times C,\ 0.15,\ 8)
$$

Then `raw(category)` sorts contributions descending. The **first 5** count at full weight; only cards past the 5th diminish:

$$
w_k = 1 \text{ for } k \le 5,\quad
w_k = \frac{1}{1 + \kappa (k - 5)} \text{ otherwise,}
\quad \kappa \approx 0.55
\quad\text{($k$ is 1-based).}
$$

| Factor | Source | Notes |
|--------|--------|-------|
| Specificity | `mtg_app/contribution/weights.yaml` | Tag slug / prefix table (`overrun` > `anthem`, `tutor-card` > `tutor-creature`, …) |
| Magnitude | `contribution/magnitude.py` | Small regex + CMC heuristics (go-wide, ramp, tutors, interaction, removal/wipes, draw, stax, …). **Ramp CMC bands are split:** CMC 0 premium (**×2.2**) &gt; CMC 1 (**×1.55**) &gt; CMC 2 (**×1.2**) &gt; CMC 4+ (**×0.85**). The CMC 0 premium applies only to **net-positive** ramp (adds 2+ mana) or **nonland** 0-cost sources (Mox/Crypt/Petal); lands that merely tap for one mana are not inflated just for being CMC 0. Other categories keep their existing CMC bands unchanged. |
| Tagger weight | Mongo `taggings.weight` | `very_strong` 1.35 … `weak` 0.75 (data-derived; most rows are `median`) |
| Role | `type_line` | e.g. instant removal/interaction ×1.2 |
| Game changer | Mongo `cards.game_changer` | ×1.25 when truthy (no curated name list) |
| Commander | command-zone oracle ids | Default ×2.0; draw 2.3, ramp 2.2, stax 2.1, … (1.5–2.3 band) |

**No hand-curated staples YAML** — magnitudes come from tags, oracle text, CMC, and Mongo flags only.  
Contributor tiles show `+3.2`-style values. Hover tips open a labeled factor table (tag weight / magnitude with the rule that fired / Tagger / role / Game Changer / Commander → product), soft-cap and diminishing-returns notes when applicable, plus a **Commander** badge on the tile. The Scoring dialog leads with the full pipeline formula, legend, and a live worked example.  
Exclusions / manual inclusions still reshape raw (active contributions re-ranked; the new top 5 are full weight). Hover tips only note “counts at X%” for the 6th+ card.

Rationale / prior art: Wizards Game Changers + Brackets, Spellbook bracket tags, Scryfall Tagger weights, Canadian Highlander–style transparent tables, ScrollVault multi-signal brackets — see `docs/card-contribution-reform-proposal.md` in the project store.

Category mapping tweaks:
- **Board wipes** exact slugs: `sweeper`, `multi-removal`, **`sweeper-one-sided`** (so one-sided wipe like All Is Dust counts).
- **Interaction** = stack interaction: `counterspell*` / `hate-counterspell*` prefixes, plus exact **`change-target`** (redirects like Deflecting Swat, Bolt Bend, Imp's Mischief). Not under removal — changing a spell’s target is interaction, not spot removal.
- **Stax** exact slugs include classic taxes/locks (`cast-tax`, `tax*`, `stasis`, `mass-land-denial`, `hatebear`, `hate-*`, `pillowfort`, `rule-of-law`, `lockdown-*`) **plus** Tagger tags that classic spheres/engines actually carry: **`cost-increaser`** (Trinisphere, God-Pharaoh’s Statue, Defense Grid, Sphere of Resistance), **`hate-noncreature`** (Thorn of Amethyst, Ruric Thar), **`draw-hate`** (Narset, Omen Machine; also soft taxes like Smothering Tithe), **`hate-storm`**, **`abyss`** (Smokestack-style), **`graveyard-seal`**, **`hate-tutor`**, **`blood-moon-effect`**, **`null-rod`**.  
  **Not added (too broad / wrong signal):** bare `symmetrical`, `prevent-etb` (Torpor Orb already has `hate-etb`), generic `triggered-ability` / `tapper-*` alone.
- **Protection** still uses `protects-*` plus `gives-protection` / `gains-protection` / `unique-protection`, but **`protects-self` is excluded** (self-only keyword protection, e.g. Stonecoil Serpent, is not board protection).
- **Silence / flash hate** exact slugs only: `silence`, `rule-of-law`, `hate-flash`, `prevent-cast`.  
  Removed `gives-flash`, `gains-flash`, and `synergy-flash` (granting/gaining flash is not silence or flash hate).  
  Not included: `hate-flashback`, `hate-instant` / `hate-sorcery` (already under stax where relevant; not silence timing hate).
- **Tutors** uses an **explicit include list** (no `tutor-*` prefix). Counts card/type/quality searches (`tutor-card`, `tutor-creature*`, `tutor-artifact*`, `tutor-enchantment*`, instants/sorceries, colors, `tutor-mv`, `tutor-cast`, etc.).  
  Excludes land/ramp/fetch tutors (`tutor-land-*`, `tutor-land-basic`, `tutor-artifact-land`), destination-only tags shared with land tutors (`tutor-to-hand` / `battlefield` / `top` / …), `tutor-self`, partner/named-pair tutors (`tutors-by-name`), and targets (`tutored-by-name`).
- **Non-combat damage (drain)** exact slugs: `burn-player`, `burn-player-each`, **`burn-any`**, **`impact-effect`**, **`damage-increaser`**, `opponent-loses-life`, `drain-life`, `pinger`, `blood-artist-ability` (+ `drain-*` prefix).  
  `burn-any` / `impact-effect` catch ETB / trigger burn to any target (Terror of the Peaks, Drakuseth, Omnath, Sarkhan’s Unsealing) that Tagger often never tags as `burn-player`. Still also map under Removal via the `burn-any` prefix.
- **Ramp** adds **`cost-reducer`** (+ `cost-reducer-*` prefix) for Baral / Electromancer-style tax cuts.
- **Card draw** adds **`loot` / `rummage` / `repeatable-loot` / `repeatable-rummage`**, and **`extra-turn`** (closest of the 13 for tempo; no dedicated extra-turn category).
- **Removal** adds exact **`doom-blade`** (Heartless Act–style destroy-target that lacks `spot-removal`).
- **Recursion** expands beyond `reanimate-*` to **`regrowth-*` / `recursion-*`** prefixes plus exact `reanimate`, `regrowth`, `mass-reanimation`, `mass-regrowth`, etc.
- **Go-wide** adds **`creates-creature-tokens`**.
- **Oracle-text fallback** (`mtg_app/oracle_fallback.py`): when a category has **no** Tagger hits for a card, conservative oracle regexes may add synthetic `oracle:…` tags (drain damage, cost reducers, land-ramp spells, draw, extra turns, non-land tutors, counters/redirects, board protection, recursion, stax, creature tokens/anthems, silence). Never writes Mongo; only fills empty membership. Audit helper: `scripts/audit_category_assignments.py`.

### Combo weighting (inside the combo category)

For each contained Spellbook variant:

$$
w = \left(\frac{2}{n_{\mathrm{eff}}}\right)^{2.5}
\cdot e^{-0.22 \cdot \mathrm{MV}}
\cdot \mathrm{bracket}
\cdot \bigl(1 + \ln(1 + \mathrm{pop})\bigr)
\cdot \mathrm{tier}
$$

- **$n$** = non-commander pieces; **$n_{\mathrm{eff}} = \max(n, 2)$** (commander always-available floor).
- **$\mathrm{MV}$** = sum of `cards.cmc` for **all** pieces including the commander.
- **$\mathrm{tier}$** = **max** over `produces` / `produces_all`: S 1.75 (win/damage/turns), A 1.35 (mana/draw/lock), B 1.0 (engines), C 0.65 (lifegain).
- **Combo raw** = sum of weights (no diminishing returns).
- **Combo category score** is **absolute**, not share-of-leader:

$$
100 \cdot \frac{\mathrm{raw}}{\mathrm{raw} + 2}
$$

(Michaelis–Menten). Pod-independent; radar stays 0–100.
- Opponent stax/interaction pressure still reads opponents’ combo scores.
- UI lists **all** `produces` as chips (no “+N more” truncation).

Validation still requires ≥ 2 resolved cards total. Category weight for combo defaults to **1.0**.

### Tagger exclusions & manual inclusions (session)

In **Deck detail → category contributors**, the user can:

- **Exclude** a miscategorized card (or a combo line) from **one category only**.
- **Add cards** (``+``) via a dialog listing the whole deck (searchable); selected cards become **manual** contributors for that category.

Rules for both:

- Excluded rows stay visible (greyed / struck-through + **Excluded** badge) with **Restore**; manual rows show a **Manual** badge and **Remove**.
- Keys: `deck_key` (content hash of commanders + mainboard) + category + `oracle_id` (or combo `variant_id`). Session only; Mongo stays read-only.
- Only cards **in the deck** can be added; cards already contributing to that category are not offered.
- Applied in `relative_pod_scores(..., exclusions_by_deck=…, inclusions_by_deck=…)` so raw signals, share-of-leader, opponent pressure, overall, ranking, and charts recompute. `freeze_exclusions` / `freeze_inclusions` are hashable cache-key companions.
- Session chip / **Reset all** clears exclusions **and** inclusions; category pills / score table mark affected categories as **adjusted**.

### Opponent pressure

After category base scores (share-of-leader for tag cats; absolute MM for combo), multiply selected categories by a **0.75–1.25** factor from mean opponent strengths (e.g. wipes up vs go-wide; interaction/silence/protection up vs combo; recursion up vs wipes/removal; **stax up vs combo only**). Shown as **vs this pod** badges. No win probabilities or head-to-head matrices.

### Overall

Weighted average of adjusted category scores; sidebar sliders (0–2, default 1) with reset.

### Card image quality

Cap browser downscale near **≤2×** to avoid aliasing/ringing on ~150px tiles:

- **Contributor tiles:** `srcset` `small 1x` (146→~160) / `normal 2x` (488→~320). Never `large` on tiles (672→150 is >4×).
- **Combo thumbs (52px):** `small` only (146 covers 1× and 2×).
- **Hover tips (~168px):** `normal 1x` / `large 2x`.
- DFC fronts from `card_faces[0].image_uris`. CSS: integer 152/160/168 × 5:7, ~5% radius, 1px inset mask, slight image overscan to hide JPEG black corners, `contain: paint` (no `translateZ` / `backface` on tiles). Banners stay `art_crop`.

## Tradeoffs

- Share-of-leader is intuitive but makes a weak second-place look like “80” even if absolute gap is small.
- Tag maps are incomplete; stax/silence rely on imperfect Tagger coverage.
- Opponent multipliers are heuristic and bounded so they nudge, not rewrite, rankings.
- Combo MV join depends on `cards` having those oracle ids; missing cmc is imputed.
- Scryfall JPEG large still shows mild compression when a 160px tile is viewed at 2×; PNG would be sharper but much heavier.
