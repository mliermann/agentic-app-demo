# Product & Architecture Roadmap — Basic Fantasy Folio

This roadmap pairs **real-world Basic Fantasy RPG (BFRPG) and OSR character-creation research** with an **architectural audit of Basic Fantasy Folio** to prioritize high-value rules variants, player/GM workflows, VTT integrations, and operational improvements.

All proposed enhancements preserve the project's core invariants:
- **Zero external Python runtime dependencies** (`dependencies = []`, Python 3.11+ standard library only).
- **Zero client-side JavaScript** (zero `<script>` tags, HTTP GET + `POST-Redirect-GET` `303` forms, cookie-free `?sid=` and query parameters).
- **Declarative JSON extensibility first** (`data/` + `plugins/<id>/` via `JsonPluginFactory` and `RandomTableHandler`), reserving `plugins/*.py` for dynamic state-aware hooks.
- **Container & multi-replica Kubernetes compatibility** (`BFRPG_DATA_DIR` read-only ConfigMap vs. `BFRPG_STORAGE_DIR` writable PVC overlay, plus `json` RWX-safe vs. `sqlite` WAL backends).

---

## 1. Real-World Research Findings: Variants & User Requirements

Web research across the **Basic Fantasy RPG SRD**, the official **Basic Fantasy Downloads** archive (`basicfantasy.org/downloads.html`), **4th Edition** updates, VTT ecosystems (**Foundry VTT**, **Roll20**), and **OSR (`r/osr`)** generator wishlists highlights consistent user needs that extend beyond Basic Fantasy Folio's current feature set:

| Category | Real-World Tabletop Variants & Community Requests | Current Gap in Basic Fantasy Folio |
|---|---|---|
| **Official BFRPG Supplements** | **Quasi-Classes** (R. Kevin Smoot: layering archetypes like *Archer*, *Scout*, *Swashbuckler* onto base classes for an XP% surcharge); **Monsters as PCs** (Bugbear, Goblin, Minotaur/Bisren with HD/ECL rules); **0-Level Spells (Cantrips)** & *Libram Magica* spellbooks; **Equipment Emporium** packs & mounts; **Backgrounds & Specialties** (+5 or 2-in-6 ability-check bonuses). | Single `class_id` model (only hardcoded multi-classes); no quasi-class overlay or XP penalty field; `spells.json` only spans Levels `1–6`; `backgrounds_quirks` emits narrative text without optional mechanical check bonuses. |
| **Core & 4e Optional Rules** | **Wisdom modifier on mental saves** (`Magic Wands`/`Spells`); **Descending AC (DAC)** alongside Ascending AC (`AAC`) for OSE/B/X compatibility; **Demi-human optional level caps** & split multi-class XP; **Max HP at Level 1**, **Reroll HP 1s**, and **CON-score L1 HP** survivability variants. | `data/rules.json` notes `"Mental saves (GM option)"` on WIS, but `compute_sheet()` does not apply `WIS` mod to saves; `max_hp_first` is only a manual sheet edit flag (not in random/party/API); `strict_rules` is stored in character JSON (`bfrpg/rules.py`) but unused; no DAC toggle on character sheets. |
| **OSR Creation & Inventory** | **0-Level "Funnel" Play** (4 random peasants/tradesfolk per player, 1d4 HP, improvised tool, 4-up printable grid); **Slot-based / Knave encumbrance** (`10 + STR` or `STR` slots, 100-gp bundles); **Coin weight** (`10 coins = 1 lb`); **Point-buy** (`8–10 pt` OSR flat budget or `27-pt` heroic). | `level` clamps to `1–20` (no Level `0` mode); `compute_sheet()` only computes lbs encumbrance and omits `remaining_gp` weight; `roll_ability_set()` has Standard Array but no point-buy methods. |
| **Player & GM UX** | Guided **Level-Up** preserving prior HP rolls; **Printable Spellbook / Prepared Spell Reference Sheet**; **Shop / Spend Gold** gear builder; **Shareable read-only character URLs** (`/c/<id>`) and **bookmarkable seed URLs**; **Open-table party kits** (marching order, watch rotation, shared supplies). | Editing `level` either rerolls *all* HP or fills missing dice with fixed averages (`hd // 2 + 1`); no interactive gear purchase/sale ledger; `?sid=` is mutable rather than shareable read-only; Party generator clamps levels to `1–6` and omits marching/watch tables. |
| **VTT, Print & Offline** | **Foundry VTT (`bfrpg` system) Actor JSON** export; **Markdown / Obsidian** statblocks; **A4 paper** (`595 x 842 pt`), **2-up / 4-up** card sheets, and **ink-saver B&W** print modes; zero external font dependencies for offline play. | `bfrpg/pdf.py` hardcodes US Letter (`612 x 792 pt`); exporters cover JSON/Text/CSV/HTML/PDF without Foundry Actor or Markdown formats; `templates.py` loads Google Fonts CDN (`fonts.googleapis.com`). |

---

## 2. Architectural Audit of the Current Codebase

Examining `server.py`, `bfrpg/`, `data/`, `plugins/`, and `charts/bfrpg-folio/` shows a remarkably clean core engine (`rules.py`, `plugins.py`, `random_tables.py`, `pdf.py`), alongside specific structural friction points as the codebase has grown:

1. **Monolithic UI & Router Modules:**
   - `bfrpg/templates.py` (4,394 lines) and `server.py` (3,007 lines) combine layout chrome, 7 distinct UI views, printable sheets, form action dispatch, export streaming, and JSON REST APIs in two files. Splitting these into focused sub-modules will significantly reduce merge conflicts and cognitive load as new views and exports are added.
2. **Half-Wired Rule Flags & Unmodeled Mechanics:**
   - `char["strict_rules"]` is initialized in `create_random_character()` (`bfrpg/rules.py:395`) but never read or toggled.
   - `char["max_hp_first"]` exists in manual sheet editing (`bfrpg/templates.py:1062`) and `roll_hit_points()`, but is omitted from random generation, `generate_party()`, and `GET|POST /api/{character,party}`.
   - `remaining_gp` is subtracted from `starting_gold` (`bfrpg/rules.py:979`) without adding coin weight to `total_weight`.
3. **Storage Scaling & Session Lifecycle (`bfrpg/storage.py`):**
   - Ephemeral `sessions/`, `parties/`, and `encounter_sessions/` records have no TTL or automated pruning, which will grow PVCs and SQLite files over time.
   - `list_saved_characters()`, `list_rosters()`, and `/health` (`Storage.info()`) perform $O(N)$ directory scans and full JSON parses on disk in `json` mode, and `SQLite` operations acquire a single process-wide `threading.RLock()` and reconnect on every single read (`_db_conn()`).
4. **Multi-Replica Config/Plugin Synchronization (`bfrpg/data_loader.py` & `charts/`):**
   - In a 3-replica Helm deployment backed by a shared RWX PVC, toggling a plugin or saving custom JSON on Pod A writes to `BFRPG_STORAGE_DIR/plugins_config.json` or `custom_data/`, but Pods B and C retain stale in-memory `GameData` snapshots until a manual reload or pod restart.
   - Furthermore, `custom_data/` supports custom JSON races, classes, encounters, and random tables, but there is no `custom_plugins/` directory inside `BFRPG_STORAGE_DIR` for full custom JSON bundles (`plugins/<id>/`).

---

## 3. Proposed Roadmap & Implementation Plan

### Phase 1 — High-ROI Rules Variants & Quick UX Wins (`v1.3` — Completed)

#### 1.1 Unified Campaign House-Rules Toggles & Existing Flag Wiring
- **User Need:** Tables routinely enable BFRPG optional rules (Max HP at L1, Reroll 1s on HP, Wisdom bonus on mental saves, Descending AC reference, Coin Weight, Relaxed Race/Class restrictions).
- **Proposed Change:** Consolidate house rules into a structured `house_rules` configuration (defaults in `data/rules.json`, per-character overrides, plus Masthead/Party presets) and wire all half-implemented flags.
- **Implementation:**
  - **`data/rules.json`:** Add `"house_rule_defaults"` (`max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `strict_rules`, `include_coin_weight`, `show_descending_ac`, `dac_base` = `19` or `20`).
  - **`bfrpg/rules.py`:**
    - Pass `max_hp_first` and `reroll_hp_1s` into `roll_hit_points()` and `create_random_character()`.
    - When `wis_mental_saves` is active, apply `mods["WIS"]` bonus alongside racial bonuses on `magic_wands` and `spells` (or mind-affecting note annotation) in `compute_sheet()`.
    - When `include_coin_weight` is active, add `remaining_gp / 10.0` (standard BFRPG `10 coins = 1 lb`) to `total_weight`.
    - Compute `ac_desc = dac_base - ac` when `show_descending_ac` is enabled.
    - Enforce or relax `validate_race_class()` / `check_equipment_restrictions()` severity based on `strict_rules` (blocking vs. advisory warning).
  - **`bfrpg/templates.py` & `server.py`:** Expose house-rule checkboxes in Randomize / Party / Sheet controls and add query/JSON params (`max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `show_dac`) to `/api/character` and `/api/party`.

#### 1.2 Guided Character Advancement ("Level Up +1")
- **User Need:** Players using the app across ongoing sessions want to advance an existing character from Level $N$ to $N+1$ without wiping earlier HP die rolls or manually calculating XP and spell unlocks.
- **Proposed Change:** Add an explicit **Level Up (+1)** action that preserves existing `hp_rolls`, rolls only the new level's die (or adds flat `hp_after_9` for L10+), sets XP to the new threshold if below it, unlocks newly available spell slots/spells, notifies newly unlocked Retainer (`L2`) or Stronghold (`L9`) milestones, and records an advancement entry.
- **Implementation:**
  - **`bfrpg/rules.py`:** Implement `advance_character_level(char, game, rng, target_level=None)` storing `progression_log` entries (`{"level", "hp_gained", "die_roll", "new_slots"}`). Add `revert_character_level()` for safe single-step undo.
  - **`server.py` & `bfrpg/templates.py`:** Add `POST /action/level_up` and `POST /action/level_down` buttons in Section 2 & Sheet header. Ensure `compute_sheet()` uses exact `hp_rolls` without overwriting manual progression history.

#### 1.3 Slot-Based Encumbrance (Knave / OSE Variant)
- **User Need:** Many OSR tables replace granular pound-by-pound weight math with item-slot encumbrance (`STR` or `10 + STR mod` slots; bulky gear = 2 slots; 100 coins = 1 slot).
- **Proposed Change:** Support toggling `"encumbrance_mode": "weight" | "slots"` per character or house-rule preset.
- **Implementation:**
  - **`data/equipment.json` & `bfrpg/plugins.py`:** Allow optional `"slots"` integer on armor, shields, weapons, and gear (default inference: plate/heavy/two-handed = `2`, standard = `1`, tiny/flint/chalk = `0` bundled).
  - **`bfrpg/rules.py`:** Add `_compute_slot_encumbrance()` returning `slots_used`, `slots_max`, and movement tier (`Unencumbered` / `Encumbered` / `Overloaded`).
  - **`bfrpg/templates.py`, `bfrpg/exporters.py`, `bfrpg/pdf.py`:** Render either `lbs` or `Slots (used / max)` depending on `encumbrance_mode`.

#### 1.4 Offline-Safe Typography & Ink-Saver Print Theme
- **User Need:** Air-gapped Docker/Helm clusters fail or stall fetching `fonts.googleapis.com`, and tabletop players printing dozens of pre-gens want a low-toner pure-B&W layout.
- **Proposed Change:** Remove unconditional external font links and add an **Ink-Saver Print Mode**.
- **Implementation:**
  - **`bfrpg/templates.py` & `bfrpg/styles.py`:** Gate Google Fonts behind `BFRPG_ENABLE_WEB_FONTS=1` (default off or optional local `static/fonts/` WOFF2 assets) using crisp system serif/mono stacks (`Georgia, 'Liberation Serif', serif` / `'IBM Plex Mono', ui-monospace, monospace`).
  - **`bfrpg/styles.py` & `bfrpg/pdf.py`:** Support `?print_mode=ink_saver` to strip background shading (`CLR_BG_BOX` -> white) and drop decorative images for toner-friendly sheets.

---

### Phase 2 — Deeper BFRPG Supplements & OSR Generation Modes (`v1.4` — In Progress)

> Tracking plan: `docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md`. Additional optional race supplement bundles (`supplement_dokkalfar`, `supplement_half_humans`, `supplement_new_races`) with racial `hit_die_step` support are also shipped disabled-by-default.

#### 2.1 Level-0 "Funnel" Generator & 4-Up Peon Sheets (`PR 2.1` — Completed)
- **User Need:** Open-table and DCC-inspired OSR groups love rolling 4 disposable Level-0 commoners per player, running a lethal starter dungeon, and promoting the survivor to Level 1.
- **Implemented:**
  - **`data/random_tables/funnel_occupations.json`:** Declarative `RandomTableHandler` table (`purpose: "funnel_occupation"`) encoding occupation, improvised weapon, trade gear, and pocket change, isolated from Level-1+ characters.
  - **`bfrpg/rules.py`:** `level = 0` (`is_peon`) support in `compute_sheet()` and `create_random_character(..., level=0)` (`1d4 + CON mod` HP, `AB +0`, Normal Man saves `17`, no class features), plus `graduate_funnel_character(char, target_class_id, game, rng)` preserving history in `progression_log`.
  - **`bfrpg/party.py`, `bfrpg/pdf.py`, `bfrpg/templates.py`, `server.py`:** Funnel Squad (4 Peons) mode in `/party`, `/api/funnel`, `/action/generate_funnel`, `/action/graduate_peon`, and 4-Up Compact Grid PDF/HTML print layouts (standard & ink-saver).

#### 2.2 Declarative Quasi-Classes Overlay (`quasi_classes/*.json`) (`PR 2.2` — Completed per `docs/ADR-0002-pr-2.2-quasi-classes.md`)
- **User Need:** Official BFRPG *Quasi-Classes* layer concepts (e.g., *Archer*, *Bard*, *Holy*, *Militia*, *Mystic*, *Scout*, *Swashbuckler*) onto eligible base classes in exchange for an XP surcharge.
- **Implemented:**
  - **`bfrpg/plugins.py` & `bfrpg/data_loader.py`:** `validate_quasi_class_def()`, `PluginRegistry.quasi_classes`, `JsonPluginFactory` discovery of `quasi_classes/*.json`, and read-only loading from optional `custom_data/quasi_classes/*.json` (read-only table on `/extensions`; no CRUD forms).
  - **`bfrpg/rules.py`:** Option A flat `xp_surcharge_pct` multiplier on `xp_next` (keeping `xp_pct` solely for Race + Prime Requisite bonuses to avoid double penalty), `strict_rules` vs. `[Relaxed]` advisory validation, equipment restriction overrides preserving racial `no_large_weapons`, missing-plugin advisory fallback, and post-graduation-only selection (disabled on Level-0 peons, omitted from graduation form).
  - **Built-in Bundle:** Optional, disabled-by-default `plugins/supplement_quasi_classes/` containing 7 curated overlays (`archer`, `bard`, `holy`, `militia`, `mystic`, `scout`, `swashbuckler`; `barbarian` omitted to avoid duplicating `plugins/supplement_barbarian/`).
  - **API, Exports & Metrics:** Added `/api/options` list, `/api/character` validation, JSON/Text/CSV (`Quasi_Class`, `XP_Surcharge_Pct`)/Party/PDF output, conditional generator selector, and `bfrpg_loaded_quasi_classes` metric.

#### 2.3 Mechanical Backgrounds / Secondary Skills & 0-Level Cantrips (`PR 2.3` — Completed per `docs/ADR-0003-pr-2.3-mechanical-backgrounds-and-cantrips.md`)
- **User Need:** BFRPG *Backgrounds & Specialties* grant mechanical bonuses (`+5` on relevant d20 ability checks), and *0-Level Spells (Cantrips)* give low-level casters utility tricks without unbalancing combat.
- **Implemented:**
  - Extended `RandomTableHandler` (`bfrpg/random_tables.py`) with optional `"mechanical_effect"` / `"skill_bonus"` informational badges and added opt-in `plugins/supplement_secondary_skills/` (disabled by default) plus trailing `Secondary_Skills` CSV column.
  - Extended `get_spell_slots()` (`bfrpg/rules.py`), `PluginRegistry.cantrip_slot_rules`, and `spells.json` schema for Level `"0"` cantrips/orisons stored separately in `char["cantrips_known"]` (Option B), shipped via `plugins/supplement_cantrips/` (4 traditions: `magic_user`, `cleric` with 1 Orison at L1, `druid`, `necromancer`). Level-0 peons receive neither.

#### 2.4 Point-Buy Ability Methods, Interactive Gold Shop & Monsters-as-PCs Schema
- **User Need:** Players want OSR-friendly point buy alongside rolled methods, a way to spend starting gold piece-by-piece in the UI, and support for *Monsters as Player Characters*.
- **Implementation:**
  - **`bfrpg/rules.py` & `data/rules.json`:** Add `point_buy_osr` (baseline `10`s + `8` discretionary points, cap `16`) and `point_buy_standard` (`27-pt` allocation) with zero-JS `+1 / -1` increment buttons on the ability score cards when selected.
  - **`server.py` & `bfrpg/templates.py`:** Add `POST /action/buy_item` and `POST /action/sell_item` with budget validation and remaining `gp` ledger.
  - **`bfrpg/data_loader.py` & `bfrpg/rules.py`:** Extend race JSON schema with optional `hit_die_override`, `natural_ac`, `natural_attacks`, and `ecl_offset` so *Monsters as PCs* bundles (e.g., Goblin, Kobold, Bugbear, Bisren) work purely from JSON.

---

### Phase 3 — VTT Interoperability, Shareable Sheets & GM Kits (`v1.5`)

#### 3.1 Optional Printable Spell Reference Companion Sheet (`?spell_sheet=1`)
- **User Need:** Spellcasters hate flipping through PDFs mid-combat for range, duration, and save rules of prepared/known spells.
- **Proposed Change:** Mirror the optional Retinue & Stronghold Followers companion sheet pattern with a conditional **Spellbook & Prepared Spells Companion Sheet** whenever `spells_known` or `spell_slots` is non-empty.
- **Implementation:**
  - **`bfrpg/exporters.py`, `bfrpg/pdf.py`, `bfrpg/templates.py`:** Add `_render_spell_reference_article()`, `_draw_spell_sheet_on_canvas()`, and `export_spell_text_sheet()`, looking up full spell metadata (`range`, `duration`, `desc`) from `GAME.spells` and adding prepared-slot checkboxes (`[ ]`). Wire `?spell_sheet=1|0` into `/sheet`, `/export/*`, and party packets.

#### 3.2 VTT & Campaign Exports (Foundry VTT Actor JSON, Markdown, A4 & 2-Up PDF)
- **User Need:** Online groups run BFRPG in Foundry VTT / Obsidian / Discord, and international players print on **A4** paper instead of US Letter.
- **Proposed Change:** Add new export endpoints and parameterized PDF page geometry.
- **Implementation:**
  - **`bfrpg/exporters.py` & `server.py`:**
    - `export_foundry_actor_json(char, game)` served at `GET /export/foundry` (mapping `system.abilities`, `system.hp`, `system.ac`, `system.saves`, and embedded `items` for weapons, armor, gear, and spells compatible with Foundry's `bfrpg` system schema).
    - `export_markdown(char, game)` served at `GET /export/markdown` (clean Markdown + YAML frontmatter for Obsidian TTRPG vaults and Discord).
  - **`bfrpg/pdf.py` & `bfrpg/styles.py`:** Refactor `PAGE_WIDTH` / `PAGE_HEIGHT` out of module constants into a `PageSpec` (`letter`: `612 x 792`, `a4`: `595 x 842`) selected via `?paper=letter|a4` (or `BFRPG_DEFAULT_PAPER`), and add a **2-Up Half-Page Card** layout for retainers, NPCs, and familiar cards.

#### 3.3 Read-Only Shareable Character Links & Deterministic Seed URLs
- **User Need:** Players want to share a permanent read-only URL with their GM or party without exposing mutable `?sid=` session editing, and bookmark/re-share specific generated characters or parties by seed.
- **Implementation:**
  - **`bfrpg/storage.py` & `server.py`:** Add read-only routes `GET /c/<char_id>` (renders printable/view-only sheet for any character in `saved_characters` without `?sid=`) and `GET /r/<roster_id>` (read-only roster overview + packet download links).
  - **`server.py` & `bfrpg/templates.py`:** Support deterministic query replay `GET /?seed=<val>&level=...&race_id=...&class_id=...` and display a read-only copyable `<input readonly value="...">` permalink box on saved characters.

#### 3.4 GM Open-Table Party Kit Enhancements
- **User Need:** GMs running West Marches or dungeon crawls need marching order, watch rotation, shared party light/ration burn tracking, and broader level ranges.
- **Implementation:**
  - **`bfrpg/party.py`:** Lift the `1–6` level cap to `0–20` (preserving `1–6` as default), add optional `include_retainers` and `max_hp_first` toggles on `/party` and `/api/party`, and auto-generate a suggested **Marching Order (Front / Middle / Rear)** and **4-Watch Camp Schedule** on the Party Overview cover sheet (`bfrpg/templates.py`, `bfrpg/pdf.py`).

---

### Phase 4 — Architectural Refactoring, Storage Scaling & Multi-Replica Ops (`v2.0`)

#### 4.1 Package Modularization (`bfrpg/ui/` and `bfrpg/routes/`)
- **Problem:** `bfrpg/templates.py` (4,394 lines) and `server.py` (3,007 lines) have become large monoliths covering every UI route, form action, and REST endpoint.
- **Proposed Change:** Split cleanly into cohesive stdlib subpackages without changing external URLs, CLI entrypoints (`server:main`), or test imports:
  - `bfrpg/ui/` (`common.py`, `generator.py`, `sheet.py`, `party.py`, `encounters.py`, `roster.py`, `extensions.py`) with thin re-exports in `bfrpg/templates.py` for backward compatibility.
  - `bfrpg/routes/` (`actions.py`, `exports.py`, `api.py`) wired into `FolioHandler` in `server.py`.

#### 4.2 Storage Scalability, Session TTL Pruning & SQLite Concurrency (`bfrpg/storage.py`)
- **Problem:** Ephemeral sessions grow unboundedly; `json` mode parses all saved files on every list/`/health` call; `sqlite` mode serializes concurrent reads through a single `RLock` and opens a fresh connection per call.
- **Proposed Change & Implementation:**
  - **Session TTL Cleanup:** Add `Storage.prune_ephemeral(max_age_hours)` (triggered lazily every $N$ writes or on a lightweight background timer thread, controlled by `BFRPG_SESSION_TTL_HOURS=72`).
  - **Metadata Indexing (`json` backend):** Maintain a lightweight atomic `_index.json` summary (`id`, `name`, `race`, `class`, `level`, `saved_at`) for `saved_characters` and `saved_rosters`, and query `SELECT COUNT(*)` in `Storage.info()` on `sqlite` so `/health` stays $O(1)$.
  - **Connection Reuse / Read Concurrency (`sqlite` backend):** Use thread-local `sqlite3.Connection` instances (`threading.local()`) so concurrent `GET` reads execute in parallel under WAL mode without blocking behind a global `RLock`.

#### 4.3 Multi-Replica Hot-Reload Sync & Writable Custom Plugin Bundles (`bfrpg/data_loader.py`, `charts/`)
- **Problem:** In multi-replica Kubernetes deployments (`replicaCount: 3`), updating `plugins_config.json` or saving custom JSON on Pod A leaves Pods B and C with stale in-memory `GameData` snapshots; additionally, custom JSON bundles (`plugins/<id>/`) cannot currently live on the writable PVC.
- **Proposed Change & Implementation:**
  - **Automatic Version/Mtime Sync:** Add `GAME.ensure_fresh()` checking the `st_mtime_ns` of `plugins_config.json` and a lightweight `.reload_stamp` marker inside `BFRPG_STORAGE_DIR` (written on every custom save/delete/plugin toggle) under `RLock`. Cost is a single fast `stat()` per request, keeping all Helm replicas consistent automatically.
  - **Writable `custom_plugins/` Overlay:** Scan `BFRPG_STORAGE_DIR/custom_plugins/<id>/plugin.json` alongside read-only `plugins/`, enabling upload/import of custom JSON plugin bundles in Kubernetes without rebuilding container images.
  - **Helm Hardening (`charts/bfrpg-folio/`):** Add optional `NetworkPolicy` template, `readOnlyRootFilesystem: true` support (mounting `/tmp` `emptyDir`), and a multi-pod cross-replica reload integration check in `charts/bfrpg-folio/templates/tests/`.

---

## 4. Suggested Release Sequence & Verification Strategy

| Milestone | Scope | Key Deliverables | Verification Gate (`tests/`) |
|---|---|---|---|
| **v1.3 — Core Variants & Advancement** | Phase 1 (1.1–1.4) **Completed** | House-rule toggles (`max_hp_first`, `wis_mental_saves`, `show_dac`, `strict_rules`, coin weight), Level-Up workflow, Slot encumbrance, Offline fonts & Ink-Saver print | Covered in `test_rules.py`, `test_exporters_and_storage.py`, `test_server_api.py` |
| **v1.4 — Supplements & Funnel Play** | Phase 2 (2.1–2.3 **Completed**, 2.4 Planned) | Level-0 Funnel squad + 4-up sheets (`ADR-0001`), race & class supplement bundles (`extra_classes`, `illusionist`, `thug`, `warlock_bfrpg`, `witch_bfrpg`), `quasi_classes/*.json` (`ADR-0002`), mechanical secondary skills & `0`-level cantrips (`ADR-0003`), Spell Lists Manager & Print/PDF, point-buy, gold shop, Monsters-as-PCs schema | 118/118 tests passing |
| **v1.5 — VTT, Spells & GM Kits** | Phase 3 (3.1–3.4) Planned | Optional Spell Reference sheet, Foundry VTT & Markdown exports, A4 PDF geometry, `/c/<id>` & `/r/<id>` permalinks, marching order & watch schedules | Expand `test_exporters_and_storage.py` and `test_server_api.py` (Foundry JSON schema, A4 page boxes, read-only permalink isolation) |
| **v2.0 — Modularity & Multi-Pod Scale** | Phase 4 (4.1–4.3) Planned | `bfrpg/ui/` + `bfrpg/routes/` refactor, TTL session pruning, indexed JSON & thread-local SQLite, cross-replica `ensure_fresh()`, `custom_plugins/` PVC overlay | Full `unittest` regression suite + `test_packaging_and_helm.py` + multi-worker concurrent read/write & cross-instance reload tests |
