# AGENT-HANDOVER.md — Basic Fantasy Folio

**Audience:** Autonomous coding agents resuming development in this repository.  
**Purpose:** Single self-contained technical briefing covering the current repository state, scope, non-negotiable architectural invariants and decisions (with rationale), module map, core subsystems, data models, HTTP/REST surface, plugin inventory, storage & deployment architecture, known source/test caveats, and **suggested functional improvements and refactorings** (*no new features proposed*).

---

## 1. Executive Summary & Live State Snapshot

**Basic Fantasy Folio** is a zero-dependency, zero-JavaScript, container- and Kubernetes-ready web application, JSON REST API, and pure-Python PDF 1.4 generator implementing **Basic Fantasy RPG (BFRPG)** and **B/X** tabletop rules: character generation (Levels `0–20`), Level-0 Funnel squads, house rules, guided advancement, slot/weight encumbrance, retainers & stronghold followers, balanced party packets, human/humanoid encounters, declarative JSON plugins, random tables, spell list management & printing, persistent JSON/SQLite storage, and Prometheus observability.

### Current Runtime Snapshot (verified live)

| Metric | Value | Notes |
| --- | --- | --- |
| **Language / Runtime** | Python 3.11+ stdlib (`dependencies = []` in `pyproject.toml`) | CLI entrypoint `bfrpg-folio` -> `server:main`. `package.json` exists only for container dev runner tooling (`"dev": "python3 server.py --port 3000 --host 0.0.0.0"`). |
| **Codebase Size** | **21,948 lines** across 25 `.py` files | Core app + plugins + unit tests (see §2). |
| **Core Data (`data/`)** | 4 races, 6 classes, 13 encounters, 1 random table (`funnel_occupations`), 48 Cleric spells (L1–L6), 69 Magic-User spells (L1–L6) | Always loaded from `BFRPG_DATA_DIR` (read-only safe). |
| **Plugins Discovered** | **24 total** (**18 enabled**, **6 disabled**) | `data/plugins_config.json` is mutable runtime state (see §8). Zero `load_errors`. |
| **Active Loaded Totals** | 8 races, 47 classes, 0 quasi-classes, 21 encounters, 3 random tables, 7 spell lists | Reflects the 18 currently enabled plugins; changes whenever `plugins_config.json` is toggled. |
| **Active Spell Lists** | `cleric` 54 (`48+6 L0`), `druid` 69 (`63+6 L0`), `illusionist` 60, `magic_user` 75 (`69+6 L0`), `necromancer` 64 (`58+6 L0`), `warlock_bfrpg` 52, `witch_bfrpg` 66 | L0 cantrips/orisons (`6` each on `cleric`, `druid`, `magic_user`, `necromancer`) come from `supplement_cantrips`. |
| **Test Suite** | **118 tests** (`tests/`, `unittest` stdlib) | **115/118 passing** right now; the 3 failures (`test_bundles_discovered_without_errors_and_disabled_by_default`, `test_bundles_disabled_by_default_and_manifest_clean`, `test_secondary_skills_and_cantrips_web_and_api`) assert that `supplement_dokkalfar` and `supplement_cantrips` are disabled in live `data/plugins_config.json`, which is currently toggled ON in this workspace (see §10 #5). |
| **Completed Milestones** | v1.3 (`Phase 1.1–1.4`), v1.4 `PR 2.1` (`ADR-0001`), `PR 2.2` (`ADR-0002`), `PR 2.3` (`ADR-0003`), Extra Classes, Illusionist & Spell Alignment, Spell Lists Manager + Print/PDF, Thug / Warlock (BFRPG) / Witch (BFRPG) | See `docs/ROADMAP.md` and `docs/DEV_DIARY.md`. |

### Live Entrypoints & Commands

```sh
# Local server (default port 3000)
python3 server.py --host 0.0.0.0 --port 3000

# Packaged CLI via uv
uv run bfrpg-folio --port 3000 --host 0.0.0.0 --storage-backend json

# Full isolated stdlib test suite
python3 -m unittest discover -s tests -v

# Helm chart lint (requires Helm)
helm lint charts/bfrpg-folio
```

---

## 2. Repository Map & Module Sizes

| Path | Lines | Responsibility |
| --- | ---: | --- |
| `bfrpg/templates.py` | 4,394 | All server-rendered zero-JS HTML views (`layout`, `/`, `/sheet`, `/party`, `/encounters`, `/roster`, `/spells`, `/extensions`), printable HTML sheets (character, retinue, party overview, 4-up funnel, encounter, spell lists), quasi-class selector, and shared escaping helper `e()`. |
| `server.py` | 3,007 | `PooledThreadingHTTPServer` (`ThreadPoolExecutor`), `FolioHandler` (`do_GET`, `do_POST`), `?sid=` session handling, 303 PRG form actions, multipart `.json` upload parsing, REST API (`/api/*`), export streaming (`/export/*`), `/health`, `/metrics`, and `main()`. |
| `bfrpg/rules.py` | 1,957 | Pure BFRPG/B/X rules engine: ability rolling & auto-assign, hit dice & post-L9 flat HP, `get_spell_slots()` (incl. L0 cantrips), `compute_sheet()`, house rules, strict/relaxed validation, `validate_quasi_class()`, slot/weight encumbrance, retainers & stronghold followers (`_FOLLOWER_ARCHETYPE_STATS`), guided `advance_character_level()` / `revert_character_level()`, starter packs, Level-0 peons, `generate_funnel_squad()`, `graduate_funnel_character()`, `build_funnel_bundle()`. |
| `bfrpg/styles.py` | 1,903 | Embedded CSS stylesheet served at `/static/style.css` and inlined into printable HTML exports (includes `@media print` archival US Letter layout and `ink_saver` monochrome theme). |
| `bfrpg/pdf.py` | 1,297 | Zero-dependency pure-Python PDF 1.4 vector canvas (`_PdfCanvas`, WinAnsi encoding, text wrapping/truncation) generating character, retinue, party overview, 4-up funnel grid, and spell list reference PDFs (standard & `ink_saver`). |
| `bfrpg/data_loader.py` | 960 | `GameData` snapshot loader merging read-only `data/`, writable overlay dirs (`custom_data/` / `custom_spells/` / `quasi_classes/`), and `PluginRegistry`. Provides CRUD helpers for custom races, classes, encounters, random tables, and spell list overlays (create, meta update, clone, JSON import, save/delete spell, export). |
| `bfrpg/plugins.py` | 732 | `PluginRegistry`, `JsonSupplementPlugin`, `JsonPluginFactory`, `validate_quasi_class_def()`, `validate_cantrip_slots_def()`, `discover_and_load_plugins()`, `read_enabled_plugins()`, `write_enabled_plugins()`, and background-roller/note-hook invocation helpers (`_positional_param_count()`). |
| `bfrpg/exporters.py` | 666 | `export_json`, `export_text`, `export_csv`, `export_retinue_text_sheet`, `export_party_json`, `export_party_text`, `export_encounter_json`, `export_encounter_text`, and filename sanitization. |
| `bfrpg/storage.py` | 504 | Dual-backend `Storage` class (`json` with `os.replace` + `fcntl.flock` vs. `sqlite` WAL with `busy_timeout=10000`) persisting `sessions`, `saved_characters`, `saved_rosters`, `parties`, `funnel_sessions`, and `encounter_sessions`. |
| `bfrpg/encounters.py` | 485 | Human & humanoid encounter generation (dice parsing, terrain/category/scale filtering, morale, disposition, leader stats, mounts/wagons, treasure). |
| `bfrpg/random_tables.py` | 415 | `RandomTableHandler` validating and rolling declarative JSON tables (weights, die ranges, `[[NdS]]` dice expressions, `{{ref}}` cross-references, `chance_pct`, optional `mechanical_effect` / `skill_bonus` badges) and `build_table_set_plugin_hooks()`. |
| `bfrpg/metrics.py` | 381 | Thread-safe `MetricsRegistry`, Prometheus text exposition (`0.0.4`), `EXACT_ROUTES` cardinality guard (`normalize_route_path()`), and JSON/`logfmt` structured stdout logging (`configure_logger()`, `log_event()`). |
| `plugins/class_familiars.py` | 345 | Only Python hook plugin in `plugins/`. Optional class-appropriate familiars for eligible casters (Magic-User, Necromancer, Druid, Illusionist, Elf B/X, F/MU, MU/T, custom arcane/sylvan classes) with level-scaled HP & link range. |
| `bfrpg/magic_items.py` | 264 | Classic B/X level-scaled magic item generation (`10%` per level above 1 per class-profile slot). |
| `bfrpg/party.py` | 192 | Balanced adventuring party composition (3–10 members, Levels 1–6 default, role ratios). |
| `tests/` | 5,196 | 8 `unittest` modules (`test_server_api.py` 1,332; `test_plugins_and_data.py` 1,267; `test_rules.py` 746; `test_exporters_and_storage.py` 544; `test_magic_items_and_party.py` 154; `test_packaging_and_helm.py` 150; `test_metrics_and_logging.py` 147; `test_encounters.py` 104). |
| `charts/bfrpg-folio/` | — | Helm v2 chart (`replicaCount: 3`, `perPodIsolated: true`, RWX PV/PVC, PDB, optional HPA/Ingress, `/health` probes, Prometheus annotations, `tests/test-connection.yaml` burst test). |
| `.github/workflows/build-and-publish.yml` | 120 | Runs `unittest` (Python 3.11), `helm lint`, Docker Buildx -> GHCR, Helm OCI package/push, and GitHub Release asset upload on `v*.*.*` tags. |
| `resources/` | — | Reference source PDFs/files: `bfrpg-spells-core.pdf`, `extra-classes.pdf`, `BF-Thug-Supplement-r2.pdf`, `BF-Warlock-Supplement-r2.pdf`, `BF-Witch-Supplement-r2.pdf`, and `Basic-Fantasy-RPG-Rules-r142.odt` (see §10 caveats!). |

*(Other non-Python root files: `Dockerfile`, `.dockerignore`, `pyproject.toml`, `README.md`, `LICENSE.md`, `app/` & `src/` / `index.html` / `vite.config.ts` / `tsconfig.json` / `package.json` from the hosting template.)*

---

## 3. Non-Negotiable Architectural Invariants & Key Decisions

Every change **must** preserve these four invariants unless explicitly instructed otherwise:

1. **Zero external Python runtime dependencies.** `pyproject.toml` sets `dependencies = []`. Use only Python 3.11+ standard library modules. (Rationale: air-gapped reliability, instant startup, minimal container surface, zero dependency drift — `docs/POSTMORTEM.md` §2.1.)
2. **Zero client-side JavaScript.** No `<script>` tags anywhere in rendered HTML or print exports (enforced by tests in `test_exporters_and_storage.py` and `test_server_api.py`). All mutations use HTML forms with `POST-Redirect-GET` (`303`) and cookie-free `?sid=<id>` query parameters. (Rationale: iframe safety, curl/scriptability, browser-agnostic reliability — `docs/POSTMORTEM.md` §2.3 & §3.3.)
   - *Form parsing trap:* Unchecked checkboxes are omitted from POST bodies. Full-config forms (e.g. `/action/update_house_rules`, `/action/update_spells`) treat omitted boxes as `False`; quick-action forms (e.g. `/action/randomize_character`) must **inherit** existing values rather than wiping them.
3. **Read-only rules vs. writable storage split for Kubernetes.** `BFRPG_DATA_DIR` holds immutable ConfigMap/image JSON rules; `BFRPG_STORAGE_DIR` holds writable PVC state (`plugins_config.json`, `custom_data/`, sessions, saved characters/rosters, parties, funnel/encounter sessions). Never mutate `data/spells.json`, `data/classes/*.json`, `data/races/*.json`, or `plugins/**` from user-triggered HTTP routes.
4. **Backward compatibility with persisted data.** Legacy characters, saved rosters, and older JSON/SQLite snapshots may omit newer keys (`house_rules`, `progression_log`, `quasi_class_id`, `cantrips_known`, `plugin_data`, `retainers`, `followers`, `familiar`). All reads must default safely without crashing or mutating unrelated fields.

### Major Approved Design Decisions (ADRs & Session Conventions)

| Area | Decision & Rationale | Reference |
| --- | --- | --- |
| **Declarative JSON First** | Races, classes, quasi-classes, encounters, random tables, hit-dice overrides, cantrip slots, spells, and starter packs are defined in JSON and loaded by `JsonPluginFactory` + `RandomTableHandler`. Python hook plugins (`plugins/*.py`) are reserved strictly for dynamic runtime callbacks (e.g. `class_familiars.py`). | `docs/PLUGIN_ARCHITECTURE.md`, `docs/POSTMORTEM.md` §2.2 |
| **Cross-Ruleset Override Flags** | `ignore_racial_save_bonuses: true` prevents double-applying racial saves on B/X Dwarf/Halfling tables. `ignore_race_hd_cap: true` lets AD&D Hit Dice overrides (`d10`, `d12`) bypass Human `max_hit_die: 8`. `hit_die_step` (`+1`/`-1`) shifts HD along `[3, 4, 6, 8, 10, 12]`. | `docs/POSTMORTEM.md` §3.2, `bfrpg/data_loader.py:309-315` |
| **Level-0 Funnel Play (`PR 2.1`)** | `level = 0` (`is_peon`): `1d4 + CON` (min 1) HP, AB `+0`, Normal Man saves `17`, no class features/spells/cantrips/secondary skills/quasi-classes. Occupations come from isolated `data/random_tables/funnel_occupations.json`. `graduate_funnel_character()` promotes to L1 preserving abilities, gear, and occupation in `progression_log`. | `docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md`, `bfrpg/rules.py:1816` |
| **Quasi-Classes (`PR 2.2`)** | **Option A:** flat `xp_surcharge_pct` multiplier applied directly to `xp_next` (keeps `xp_pct` purely for Race + Prime Requisite bonuses so penalties never double-stack). Curated 7 overlays (`barbarian` omitted to avoid duplicating `supplement_barbarian`). Read-only discovery on `/extensions` (no CRUD UI). Post-graduation only (never on L0 peons). Missing plugin produces advisory fallback without corrupting saved chars. | `docs/ADR-0002-pr-2.2-quasi-classes.md`, `bfrpg/plugins.py:65` |
| **Secondary Skills & Cantrips (`PR 2.3`)** | **Option B:** separate `char["cantrips_known"]` field (keeping `char["spells_known"]` strictly for leveled spells `1–6`, immune to the 60-spell cap). Clerics gain `1` Orison at Level 1. All 4 original traditions (`magic_user`, `cleric`, `druid`, `necromancer`) have L0 lists in `supplement_cantrips`. `supplement_secondary_skills` is opt-in / manual roll (disabled by default); bonuses are informational/reference badges (no AB/AC/save math) with trailing `Secondary_Skills` CSV column. L0 peons receive neither. | `docs/ADR-0003-pr-2.3-mechanical-backgrounds-and-cantrips.md` |
| **Spell Lists Overlay Model** | Core `data/spells.json` and plugin `spells.json` remain read-only. User edits/imports write standalone `<list_id>.json` overlay files in `custom_spells_dir` (see §5.2 path asymmetry caveat!). Deleting an overlay reverts a core/plugin list back to base or fully removes a custom-only list. `spell_list_meta[sid]["name"]` prefers `self.classes[sid]["name"]` when a matching class exists (`bfrpg/data_loader.py:255-260`). | `bfrpg/data_loader.py:273-303, 569-949` |
| **BFRPG Naming Disambiguation** | When an imported supplement class name overlaps an existing class (`witch_warlock` / `"Witch / Warlock"` from `supplement_extra_classes`), append `(BFRPG)` / `_bfrpg` (`warlock_bfrpg` / `"Warlock (BFRPG)"`, `witch_bfrpg` / `"Witch (BFRPG)"`). Non-overlapping `thug` / `"Thug"` keeps its clean name. | `plugins/supplement_warlock_bfrpg/`, `plugins/supplement_witch_bfrpg/`, `plugins/supplement_thug/` |
| **Warlock (BFRPG) *Read Magic* Exception** | Per `BF-Warlock-Supplement-r2.pdf` p. 1, Warlocks do **not** get *Read Magic*. The three `Read Magic` checks in `bfrpg/rules.py` (`530`, `1342`, `1869`) explicitly target `("magic_user", "necromancer", "illusionist", "witch_bfrpg")`. | `bfrpg/rules.py:530, 1342, 1869` |
| **Offline-Safe Fonts & Ink-Saver** | External Google Fonts are gated behind `BFRPG_ENABLE_WEB_FONTS=1` (default off). All printable views and PDFs accept `?print_mode=ink_saver` to strip box fills and decorative shading. | `bfrpg/templates.py:34-35`, `bfrpg/styles.py`, `bfrpg/pdf.py` |
| **Multi-Pod RWX vs. Single-Node SQLite** | Default `BFRPG_STORAGE_BACKEND=json` uses atomic `os.replace` + `fcntl.flock` (safe on RWX PVCs across Helm replicas). `sqlite` enables WAL + `busy_timeout=10000` for fast single-node transactional storage. | `bfrpg/storage.py` |

---

## 4. Core Subsystems & Design Elements

### 4.1 Rules Engine (`bfrpg/rules.py`)
- **Ability rolling:** `3d6 in order`, `3d6 assign`, `4d6 drop lowest` (assign / in order), `3d6 reroll 1s`, `2d6 + 6`, Standard Array (`15, 14, 13, 12, 10, 8`), and manual entry; full per-die breakdowns preserved in `ability_rolls`.
- **HP & Leveling:** `effective_hit_die()` respects racial `max_hit_die`, `hit_die_step`, and `ignore_race_hd_cap`. Post-Level-9 levels add flat `hp_after_9` (no CON mod). `advance_character_level()` preserves prior `hp_rolls`, records `progression_log` entries, updates XP floor and spell slots, and alerts L2/L9 retinue milestones; `revert_character_level()` safely pops one step.
- **House Rules (`char["house_rules"]`):** Defaults live in `data/rules.json` (`house_rule_defaults`): `max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `strict_rules` (blocking vs. `[Relaxed]` advisory), `include_coin_weight` (`10 coins = 1 lb`), `show_descending_ac` (`dac_base` `19`/`20`), and `encumbrance_mode` (`"weight"` or `"slots"`).
- **Retainers & Stronghold Followers:** Retainers at Level `2+` (CHA-capped `1..7`, max half employer level, `Loyalty 7 + CHA mod`, `1/2 XP`, `15%` treasure). Stronghold followers at Level `9+` via `_FOLLOWER_ARCHETYPE_STATS` (`bfrpg/rules.py`) and `data/rules.json`'s `retinue_rules.stronghold_followers`. Note minor key divergence documented in §11.
- **Sheet Computation (`compute_sheet(char, game)`):** Single source of truth consumed by HTML templates, exporters, PDF canvas, and REST APIs. Computes modifiers, saves (racial + optional WIS mental save), AAC/DAC, AB, Turn Undead, Thief skills, slot/weight encumbrance, spell slots (incl. L0 from `cantrip_slot_rules`), XP surcharge from `quasi_class_id`, `plugin_notes`, and validation advisories.

### 4.2 Data Loader & Overlay Resolution (`bfrpg/data_loader.py`)
`GameData(root_dir, data_dir=None, plugins_dir=None, storage_dir=None, plugins_config=None)` resolves:
1. Core JSONs from `self.data_dir`: `rules.json`, `equipment.json`, `spells.json`, `names.json`, `magic_items.json`, `races/*.json`, `classes/*.json`, `encounters/*.json`, `random_tables/*.json`.
2. Custom overlays **if** `storage_dir.resolve() != data_dir.resolve()` (split ConfigMap/PVC mode):
   - `custom_races_dir` -> `<storage>/custom_data/races`
   - `custom_classes_dir` -> `<storage>/custom_data/classes`
   - `custom_encounters_dir` -> `<storage>/custom_data/encounters`
   - `custom_random_tables_dir` -> `<storage>/custom_data/random_tables`
   - `custom_quasi_classes_dir` -> `<storage>/custom_data/quasi_classes`
   - `custom_spells_dir` -> `<storage>/custom_data/spells`
   - `plugins_config` -> `<storage>/plugins_config.json` (auto-seeded from `data_dir/plugins_config.json` if absent)
3. Co-located mode (`storage_dir == data_dir`):
   - Races/classes/encounters/random_tables share `data/<kind>/`.
   - `custom_quasi_classes_dir` -> `data/quasi_classes`.
   - **`custom_spells_dir` -> `data/custom_spells`** *(asymmetric vs. split mode's `custom_data/spells` — see §11)*.
4. Enabled plugins discovered via `discover_and_load_plugins(self.plugins_dir, self.plugins_config)`: merges races, classes (auto-wiring `race.allowed_classes`), quasi-classes, encounters, random tables, spells, `cantrip_slot_rules`, starter packs, weapons, gear, roll methods, and `hit_dice_overrides`.
5. Writable spell overlays layered **last** on top of core + plugin spells (`bfrpg/data_loader.py:274-303`), tracking `origin` (`"core"`, `"plugin"`, `"core+plugin"`, `"custom"`) and `has_override: bool`.

### 4.3 Plugin & Random Table Engine (`bfrpg/plugins.py`, `bfrpg/random_tables.py`)
- `JsonPluginFactory.from_directory(bundle_dir)` enforces `_safe_child()` path-traversal checks, plugin ID regex `^[a-z0-9][a-z0-9_-]{0,63}$`, required `id`/`name`/`levels` validation, and fault isolation (`meta["error"]` surfaced on `/extensions` without blocking server startup).
- Subfolders/files starting with `_` or `.` are skipped.
- `RandomTableHandler` supports weighted entries, die-range tables, nested `[[NdS]]` dice formulas, `{{table_ref}}` cross-references, `chance_pct`, and optional `mechanical_effect` / `skill_bonus` badges. When `include_in_notes: true`, `build_table_set_plugin_hooks()` automatically registers Section 3 rollers and sheet `note_hooks`.
- `PluginRegistry.register_background_roller(...)` supports `fn(rng)`, `fn(rng, char)`, or `fn(rng, char, game)`, plus `optional=True`, `opt_in_label`, `clear_label`, and `eligible_fn` gating (used by `plugins/class_familiars.py`).

### 4.4 Spell Lists Manager & Print/PDF (`/spells`, `/api/spells`, `/export/spells/*`)
- Full zero-JS CRUD UI in `render_spells_page()` (`bfrpg/templates.py:3791`): sidebar grouped/ordered by origin (`core` -> `plugin` -> `custom`) and display name; view/filter levels `0–6`; create list, update metadata, clone, import (raw JSON paste or multipart `.json` file upload), raw JSON editor, delete overlay/revert, add/edit/delete individual spells.
- Print/PDF toolbar mirrors other documents: Single List or All Lists, Standard or Ink-Saver (`?print_mode=ink_saver`), served via `/export/spells/html` (`render_spell_list_print_html()`, `bfrpg/templates.py:4261`) and `/export/spells/pdf` (`export_spells_pdf()`, `bfrpg/pdf.py:1267`).
- Also supports `/export/spells/json` (single `?list_id=` or full bundle) and REST `GET|POST /api/spells`.

### 4.5 Party, Funnel & Encounter Subsystems (`bfrpg/party.py`, `bfrpg/encounters.py`)
- **Parties:** 3–10 balanced adventurers (default L1–6, `40–60%` fighters, `20–30%` casters, remainder thieves/specialists), cover summary sheet, `?select=all|none` member filtering, optional `?retinue_sheet=1|0`, and multi-character **Saved Rosters**.
- **Funnel Squads:** Lives on `/party#funnel` (`funnel_sessions` storage). 1–10 Level-0 peons, 4-Up compact `2 × 2` US Letter HTML/PDF grid (`/export/funnel/*`), inline **Graduate to Level 1** form (`/action/graduate_peon`).
- **Encounters:** Filters by `encounter_id`, `category`, `terrain` (road, wilderness, borderland, dungeon, settlement), `scale`, and `seed`; printable HTML, JSON, and Plain Text exports.

### 4.6 Pure-Python PDF Engine (`bfrpg/pdf.py`) & Exporters (`bfrpg/exporters.py`)
- `_PdfCanvas` emits raw PDF 1.4 objects with WinAnsi encoding (`_to_winansi_bytes`), approximate glyph width tables, line wrapping, headers/footers, and `ink_saver` styling — hardcoded to US Letter (`612 × 792 pt`).
- Exports:
  - Character: PDF, HTML, JSON, Text, CSV (`?scope=character` or full roster).
  - Party / Roster Party / Saved Roster: PDF, HTML, JSON, Text, CSV (optional `?retinue_sheet=1|0`).
  - Funnel Squad: PDF (4-up), HTML (4-up), JSON.
  - Encounters: HTML, JSON, Text.
  - Spell Lists: PDF, HTML, JSON.
- **CSV columns (base, 29 cols):**
  `Name,Race,Class,Level,Alignment,HP,AC,Move_ft,STR,INT,WIS,DEX,CON,CHA,Melee_AB,Ranged_AB,Gold_Remaining,Weight_lbs,Languages,Magic_Items,Retainers_Count,Followers_Count,AC_Desc,Encumbrance_Mode,Total_Slots,House_Rules,Quasi_Class,XP_Surcharge_Pct,Secondary_Skills`  
  *(When any exported character has retainers/followers and retinue sheet export is enabled, appends `Retainers_Sheet,Followers_Sheet` — 31 cols total.)*

### 4.7 Concurrency, Storage & Observability (`server.py`, `bfrpg/storage.py`, `bfrpg/metrics.py`)
- `PooledThreadingHTTPServer` uses `concurrent.futures.ThreadPoolExecutor` (`BFRPG_MAX_WORKERS`, default `max(32, min(128, cpu_count * 16))`) and socket listen backlog `BFRPG_LISTEN_BACKLOG` (default `256`).
- `Storage` creates/manages 6 collections (SQLite tables / JSON subdirectories): `sessions`, `saved_characters`, `saved_rosters`, `parties`, `funnel_sessions`, `encounter_sessions`.
- Prometheus `GET /metrics` exposes:
  - HTTP: `bfrpg_http_requests_total`, `bfrpg_http_request_duration_seconds`, `bfrpg_http_requests_in_flight`, `bfrpg_http_workers_max`
  - Activity counters: `bfrpg_characters_generated_total`, `bfrpg_parties_generated_total`, `bfrpg_encounters_generated_total`, `bfrpg_exports_total`, `bfrpg_plugin_reloads_total`
  - Inventory gauges: `bfrpg_loaded_races`, `bfrpg_loaded_classes`, `bfrpg_loaded_quasi_classes`, `bfrpg_loaded_encounters`, `bfrpg_loaded_plugins_total`, `bfrpg_loaded_plugins_enabled`, `bfrpg_data_load_errors`, `bfrpg_saved_characters`, `bfrpg_saved_rosters`, `bfrpg_process_start_time_seconds`, `bfrpg_process_uptime_seconds` *(plus `bfrpg_adnd_hit_dice_enabled`)*
  - Route labels are cardinality-capped via `EXACT_ROUTES` (`bfrpg/metrics.py:29`).
- Structured logs default to single-line JSON on `stdout` (`LOG_FORMAT=json|logfmt`, `LOG_LEVEL=INFO`).

---

## 5. Data Models & Schema Reference

### 5.1 Character Record (JSON / Session / `saved_characters`)
Core fields (new fields must always default safely when loading legacy snapshots):
- Identity & progression: `id`, `name`, `race_id`, `class_id`, `level` (`0–20`), `xp`, `alignment`, `age`, `height`, `weight`, `gender`, `deity`, `background`, `notes`, `languages` (`list[str]`), `progression_log` (`list[dict]`).
- Abilities & HP: `abilities` (`STR,INT,WIS,DEX,CON,CHA`), `ability_rolls` (die breakdowns), `hp_rolls` (`list[int]`), `hp_current` / `hp_max` (optional overrides), `max_hp_first` (legacy mirror), `is_peon` (`bool`, when `level == 0`).
- House rules: `house_rules` (`max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `strict_rules`, `include_coin_weight`, `show_descending_ac`, `dac_base`, `encumbrance_mode`).
- Quasi-class (`PR 2.2`): `quasi_class_id` (`str | None`), adding flat `xp_surcharge_pct` to `xp_next`.
- Equipment & wealth: `starting_gold`, `remaining_gp`, `armor_id`, `shield_id`, `weapons` (`list[str]`), `gear` (`list[str]`), `magic_items` (`list[dict]`).
- Spells (`PR 2.3` Option B): `spells_known` (`list[str]`, strictly leveled spells `1–6`), `cantrips_known` (`list[str]`, strictly Level `0` cantrips/orisons).
- Retinue & plugins: `retainers` (`list[dict]`), `followers` (`dict | list`), `plugin_data` (`dict[str, Any]` keyed by `table_id` or plugin id, e.g. `secondary_skills`, `backgrounds_quirks`, `familiar`).

### 5.2 Plugin & Data File Schemas (canonical details in `docs/PLUGIN_ARCHITECTURE.md`)
- **`plugins/<id>/plugin.json`:** `id` (`^[a-z0-9][a-z0-9_-]{0,63}$`), `name`, `version`, `description`, `author`.
- **`races/*.json`:** `id`, `name`, `ability_min`/`ability_max`, `allowed_classes`, `save_bonuses`, `special_abilities`, `languages`, `hit_die_step` (optional), `max_hit_die` (optional), `no_large_weapons` (optional).
- **`classes/*.json`:** `id`, `name`, `prime_requisites`, `ability_min`, `hit_die`, `hp_after_9`, `armor_allowed`, `shield_allowed`, `weapon_restriction`, `spellcaster` (optional spell list id), `ignore_racial_save_bonuses` (optional), `ignore_race_hd_cap` (optional), `levels` (`"1".."20"` dict with `xp`, `ab`, `saves`, `slots`, `turn_undead`, `thief_skills`, etc.).
- **`quasi_classes/*.json`:** Validated by `validate_quasi_class_def()` (`bfrpg/plugins.py:65`) — `id`, `name`, `xp_surcharge_pct`, `eligible_classes`, `ability_min`/`max`, `armor_allowed`, `shield_allowed`, `weapon_restriction`, `features`.
- **`cantrip_slots.json`:** Validated by `validate_cantrip_slots_def()` (`bfrpg/plugins.py:21`) — `default_by_level` + `by_spell_type` supporting range keys like `"1-3": 2`.
- **`spells.json` / `custom_spells/<id>.json`:** Keyed by `list_id -> level ("0".."6") -> [{name, range, duration, desc, reversible?, ...}]`. Overlay files also carry metadata (`id`, `name`, `description`).
- **`random_tables/*.json`:** `id`, `name`, `purpose`, `include_in_notes`, `tables` (weighted / ranged entries supporting `[[NdS]]`, `{{ref}}`, `chance_pct`, `mechanical_effect`, `skill_bonus`).
- **SQLite tables (`bfrpg/storage.py:90-148`):** `sessions`, `saved_characters`, `saved_rosters`, `parties`, `funnel_sessions`, `encounter_sessions` — each stores JSON payload plus indexed ID/timestamp metadata.

---

## 6. HTTP Routes, Actions & REST API Surface (`server.py`)

### `GET` Pages, Assets & Diagnostics
`/` (Generator), `/sheet` (printable character sheet), `/party` (Party & `#funnel`), `/encounters`, `/roster` (Saved Characters & Rosters), `/spells` (Spell Lists Manager), `/extensions` (Data, Plugins & read-only Quasi-Classes discovery), `/static/style.css`, `/assets/*`, `/favicon.ico`, `/health`, `/metrics`.

### `GET` / `POST` JSON REST API
`/api` (`GET` index), `/api/options` (`GET`), `/api/character` (`GET|POST`), `/api/party` (`GET|POST`), `/api/funnel` (`GET|POST`), `/api/encounter` (`GET|POST`), `/api/random_tables` (`GET|POST`), `/api/rosters` (`GET|POST`), `/api/spells` (`GET|POST`).

### `GET` Exports
- Character: `/export/csv`, `/export/json`, `/export/text`, `/export/html`, `/export/pdf`
- Party / Saved Roster: `/export/party/{pdf,html,json,text,csv}`, `/export/roster/party/{pdf,html,json,text,csv}`, `/export/saved_roster/{pdf,html,json,text,csv}`
- Funnel: `/export/funnel/{pdf,html,json}`
- Encounter: `/export/encounter/{html,json,text}`
- Spell Lists: `/export/spells/{json,html,pdf}`

### `POST` PRG Form Actions (`303 See Other`)
- **Character & Abilities:** `/action/new`, `/action/randomize_character`, `/action/roll_abilities`, `/action/update_abilities`, `/action/auto_assign_class`, `/action/swap_abilities`, `/action/update_race_class`, `/action/update_house_rules`, `/action/level_up`, `/action/level_down`, `/action/update_identity`, `/action/random_name`, `/action/roll_hp`, `/action/roll_gold`, `/action/roll_background`
- **Equipment, Spells & Retinue:** `/action/starter_pack`, `/action/clear_gear`, `/action/update_armor`, `/action/add_weapon`, `/action/remove_weapon`, `/action/add_gear`, `/action/remove_gear`, `/action/update_spells`, `/action/roll_magic_items`, `/action/update_languages`, `/action/roll_retainers`, `/action/roll_followers`, `/action/remove_retainer`, `/action/clear_retinue`
- **Storage, Party, Funnel & Encounters:** `/action/save`, `/action/load_saved`, `/action/delete_saved`, `/action/save_roster`, `/action/load_roster`, `/action/delete_roster`, `/action/generate_party`, `/action/save_party`, `/action/load_party_member`, `/action/generate_funnel`, `/action/graduate_peon`, `/action/load_funnel_member`, `/action/save_funnel_member`, `/action/generate_encounter`
- **Data, Plugins & Random Tables:** `/action/reload_data`, `/action/toggle_plugin`, `/action/add_race`, `/action/add_class`, `/action/add_encounter`, `/action/add_random_table`, `/action/roll_random_table`, `/action/delete_race`, `/action/delete_class`, `/action/delete_encounter`, `/action/delete_random_table`
- **Spell Lists Manager:** `/action/create_spell_list`, `/action/update_spell_list_meta`, `/action/clone_spell_list`, `/action/import_spell_list` (handles multipart `.json` upload), `/action/save_spell_list_json`, `/action/delete_spell_list`, `/action/save_spell`, `/action/delete_spell`

*(All non-action routes are registered in `EXACT_ROUTES` in `bfrpg/metrics.py:29`.)*

---

## 7. Environment Variables & Configuration Matrix

| Variable | Default | Used In | Purpose |
| --- | --- | --- | --- |
| `BFRPG_HOST` / `HOST` | `0.0.0.0` | `server.py:2965` | Bind host. |
| `BFRPG_PORT` / `PORT` | `3000` | `server.py:2966` | Bind port. |
| `BFRPG_MAX_WORKERS` | `max(32, min(128, cpu*16))` | `server.py:103` | ThreadPool worker count (`4..256`). |
| `BFRPG_LISTEN_BACKLOG` | `256` | `server.py:104` | Socket accept backlog (`32..1024`). |
| `BFRPG_DATA_DIR` | `<root>/data` | `server.py:106`, `bfrpg/data_loader.py:33` | Read-only rules/data directory. |
| `BFRPG_PLUGINS_DIR` | `<root>/plugins` | `bfrpg/data_loader.py:34` | Plugin discovery directory. |
| `BFRPG_STORAGE_DIR` | `BFRPG_DATA_DIR` | `server.py:107`, `bfrpg/data_loader.py:35` | Writable PVC/state overlay directory. |
| `BFRPG_PLUGINS_CONFIG` | `<storage>/plugins_config.json` | `bfrpg/data_loader.py:36` | Explicit plugin toggle file path. |
| `BFRPG_STORAGE_BACKEND` | `json` | `server.py:108`, `bfrpg/storage.py:43` | `json` (RWX-safe atomic files) or `sqlite` (WAL). |
| `BFRPG_ENABLE_WEB_FONTS` | `0` | `bfrpg/templates.py:35` | Set `1`/`true`/`yes`/`on` to enable external Google Fonts links. |
| `LOG_FORMAT` | `json` | `server.py:2993`, `bfrpg/metrics.py:357` | `json` or `logfmt` stdout logs. |
| `LOG_LEVEL` | `INFO` | `bfrpg/metrics.py:360` | Python log level. |

---

## 8. Built-In Plugins Inventory (24 Total)

Current state in `data/plugins_config.json` (**mutable runtime state** — verify live before assuming):

### Enabled (18)
| Plugin ID | Kind | Ver | Provides |
| --- | --- | --- | --- |
| `backgrounds_quirks` | JSON Bundle | 2.0 | 2 random table sets (24 Origins, 20 Keepsakes, 16 Quirks, 12 Motives + `pocket_curiosities`) |
| `bx_race_as_class` | JSON Bundle | 1.0 | 3 classes (`dwarf_bx`, `elf_bx`, `halfling_bx`), 3 starter packs |
| `class_familiars` | Python Hook | 1.0 | Optional class-appropriate familiars for eligible casters |
| `encounter_border_raiders` | JSON Bundle | 1.0 | 2 encounters (Lizardfolk, Ogre Toll-Band) |
| `encounter_frontier_folk` | JSON Bundle | 1.0 | 3 encounters (Nomads, Berserkers, Cult Acolytes) |
| `encounter_wilderness_tribes` | JSON Bundle | 1.0 | 3 encounters (Gnoll, Kobold, Bugbear) |
| `supplement_assassin` | JSON Bundle | 2.0 | 1 class, 1 starter pack |
| `supplement_barbarian` | JSON Bundle | 2.0 | 1 class, 1 starter pack |
| `supplement_cantrips` | JSON Bundle | 1.0 | 4 L0 spell lists (`cleric`, `druid`, `magic_user`, `necromancer`) + `cantrip_slots.json` |
| `supplement_dokkalfar` | JSON Bundle | 1.0 | 1 race (`dokkalfar`) |
| `supplement_druid` | JSON Bundle | 2.0 | 1 class, 1 spell list (63 L1–L6), 1 starter pack |
| `supplement_extra_classes` | JSON Bundle | 1.0.0 | 3 races (`druas`, `nethermen`, `zephyr`), 28 classes (incl. `witch_warlock`) |
| `supplement_illusionist` | JSON Bundle | 1.0 | 1 class, 1 spell list (60 L1–L6), 1 starter pack |
| `supplement_necromancer` | JSON Bundle | 2.0 | 1 class, 1 spell list (58 L1–L6), 1 starter pack |
| `supplement_rangers_paladins` | JSON Bundle | 2.0 | 2 classes (`ranger`, `paladin`), 2 starter packs |
| `supplement_thug` | JSON Bundle | 2.0 | 1 class (`thug`), 1 starter pack |
| `supplement_warlock_bfrpg` | JSON Bundle | 2.0 | 1 class (`warlock_bfrpg`), 1 spell list (52 L1–L6, **no *Read Magic***), 1 starter pack |
| `supplement_witch_bfrpg` | JSON Bundle | 2.0 | 1 class (`witch_bfrpg`), 1 spell list (66 L1–L6, incl. *Read Magic*), 1 starter pack |

### Disabled by Default (6)
| Plugin ID | Kind | Ver | Provides |
| --- | --- | --- | --- |
| `adnd_hit_dice` | JSON Bundle | 1.0 | 12 AD&D Hit Dice overrides (bypasses racial HD caps) |
| `supplement_gnome` | JSON Bundle | 1.0 | 1 race (`gnome`) |
| `supplement_half_humans` | JSON Bundle | 1.0 | 3 races (Half-Elf, Half-Ogre, Half-Orc) |
| `supplement_new_races` | JSON Bundle | 1.0 | 5 races (Bisren, Canein, Chelonian, Faun, Phaerim) |
| `supplement_quasi_classes` | JSON Bundle | 1.0 | 7 curated quasi-classes (`archer`, `bard`, `holy`, `militia`, `mystic`, `scout`, `swashbuckler`) |
| `supplement_secondary_skills` | JSON Bundle | 1.0 | 1 random table set (opt-in / manual roll, informational badges) |

---

## 9. Existing Documentation Index

All project docs are synced with the current codebase state (updated alongside this handover):

- `README.md` — Top-level overview, quick start, CI/Helm summary, full docs index.
- `docs/APP-README.md` — Feature summary, API/export table, storage/observability, 118-test breakdown.
- `docs/PLUGIN_ARCHITECTURE.md` — Complete JSON schemas, `JsonPluginFactory`, `RandomTableHandler`, all 24 built-in plugins, authoring guide.
- `docs/ROADMAP.md` — Historical research, architectural audit (updated line counts), v1.3/v1.4 status, planned future phases.
- `docs/DEV_DIARY.md` — Engineering rationale, mathematical invariants, and zero-JS form patterns for Milestones 1.3–1.4 (`ADR-0001`–`ADR-0002`).
- `docs/POSTMORTEM.md` — Retrospective on building text-documented TTRPG rules agentically (worth reading before adding rulesets!).
- `docs/PROMPTS.md` — Chronological build history (#1–#21) and design decisions.
- `docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md` — Level-0 Funnel & Milestone 1.4 plan.
- `docs/ADR-0002-pr-2.2-quasi-classes.md` — Quasi-classes design & approved choices.
- `docs/ADR-0003-pr-2.3-mechanical-backgrounds-and-cantrips.md` — Secondary skills & cantrips design (Option B wording reconciled).
- `docs/SUMMARY-illusionist-and-expanded-spells.md` — Illusionist supplement + Druid/Necromancer expansion + post-alignment note (`Flesh to Stone`, updated counts, `warlock_bfrpg` *Read Magic* exclusion).
- `plugins/README.md` — Short pointer into `docs/PLUGIN_ARCHITECTURE.md` (lists only the original 6 bundles; rely on `docs/PLUGIN_ARCHITECTURE.md` §3 for the full 24).

---

## 10. Source Document & Test Contract Caveats

1. **Corrupted / non-binary reference files:**
   - `resources/Basic-Fantasy-RPG-Rules-r142.odt` is actually a **151 KB Wayback Machine HTML page** (`<!DOCTYPE html>`), NOT an `.odt` zip archive.
   - `https://basicfantasy.org/downloads/BF-Illusionist-Supplement-r9.odt` returned a 5,139-byte HTML page rather than a binary `.odt` archive (`docs/SUMMARY-illusionist-and-expanded-spells.md`).
   - `resources/bfrpg-spells-core.pdf` is a **27-page excerpt** (printed pp. 11–37) containing the full Cleric & Magic-User index tables and full entries from *Animate Dead* through *Telekinesis*; the final 9 alphabetical entries (*Teleport*–*Word of Recall*) reflect standard BFRPG core definitions.
2. **Test contract trap — `supplement_cantrips`:** `tests/test_plugins_and_data.py` asserts `plugins/supplement_cantrips/` provides `"4 spell lists"`. Do **not** add additional traditions to `plugins/supplement_cantrips/spells.json` without updating that test contract.
3. **Helm chart data drift (caught during handover audit):**
   - `charts/bfrpg-folio/files/data/spells.json` != `data/spells.json`
   - `charts/bfrpg-folio/files/data/plugins_config.json` != `data/plugins_config.json`
   - `tests/test_packaging_and_helm.py:104-115` currently verifies only **filenames** for root `data/*.json` and only checks JSON content parity for `races/`, `classes/`, and `encounters/`.
4. **Occasional unseeded test flake:** `test_class_familiars_python_hook_web_and_api` in `tests/test_plugins_and_data.py` was previously observed to flake once on an unseeded random character roll with `STR < 9`.
5. **Live `data/plugins_config.json` coupling in 3 tests:** `test_bundles_discovered_without_errors_and_disabled_by_default`, `test_bundles_disabled_by_default_and_manifest_clean` (`tests/test_plugins_and_data.py:626, 778`), and `test_secondary_skills_and_cantrips_web_and_api` (`tests/test_server_api.py:1025`) assert directly against the live workspace `data/plugins_config.json`. Because `supplement_dokkalfar` and `supplement_cantrips` were enabled in the live workspace via the UI, those 3 tests fail until either toggled off or decoupled from live runtime state.

---

## 11. Suggested Functional Improvements & Refactorings (*No New Features*)

These strictly address code quality, correctness, consistency, maintainability, performance, and test reliability in **existing** functionality:

### High Priority (Correctness & Drift)
1. **Sync Helm chart `data/spells.json` & tighten parity test** (`charts/bfrpg-folio/files/data/`, `tests/test_packaging_and_helm.py:104-116`).
   - Sync `charts/bfrpg-folio/files/data/spells.json` with `data/spells.json` and extend `test_chart_json_files_match_live_data_directory()` to compare parsed JSON content for `rules.json`, `equipment.json`, `magic_items.json`, `names.json`, and `spells.json` (and decide explicitly whether `plugins_config.json` should be pinned to a canonical default rather than drifting with local runtime toggles).
2. **Reconcile `_FOLLOWER_ARCHETYPE_STATS` vs. `data/rules.json`** (`bfrpg/rules.py:137`, `data/rules.json`).
   - Currently `_FOLLOWER_ARCHETYPE_STATS` contains `illusionist`, `thug`, `warlock_bfrpg`, `witch_bfrpg` (absent from `data/rules.json`'s `retinue_rules.stronghold_followers`), while `data/rules.json` contains `elf_bx`, `fighter_magic_user`, `magic_user_thief` (absent from `_FOLLOWER_ARCHETYPE_STATS`). Consolidate to a single authoritative source (prefer `data/rules.json` with minimal fallback default) so followers behave consistently.
3. **Unify `custom_spells_dir` path resolution across split & co-located modes** (`bfrpg/data_loader.py:55-64`).
   - Split storage uses `<storage>/custom_data/spells`, whereas co-located storage uses `<data>/custom_spells`. Standardizing (with backward-compatible read fallback) avoids confusion for operators and tests switching between `BFRPG_STORAGE_DIR` layouts.
4. **Deduplicate `Read Magic` starter-spell initialization** (`bfrpg/rules.py:530-539`, `1342-1348`, `1869-1877`).
   - Extract a single helper (e.g. `_assign_initial_spells(spell_type, spell_slots, game, rng, ...)`), removing the three duplicated `("magic_user", "necromancer", "illusionist", "witch_bfrpg")` tuples so future caster classes or exceptions (like `warlock_bfrpg`) only update one place.
5. **Deduplicate spell-list sort key helper** (`bfrpg/pdf.py:1284-1285`, `bfrpg/templates.py:4281-4282`).
   - Both modules repeat `{"core": 0, "plugin": 1, "custom": 2}.get(..., 3)` sorting; move into a shared helper on `GameData` (e.g. `ordered_spell_list_ids()`).
6. **Decouple plugin-default tests from mutable runtime state & improve determinism** (`tests/test_plugins_and_data.py`, `tests/test_server_api.py`).
   - Isolate the 3 tests currently reading live `data/plugins_config.json` (lines `626`, `778`, `1025`) so user UI toggles do not break the suite, and give `test_class_familiars_python_hook_web_and_api` a deterministic seed or explicit ability scores instead of relying on unseeded RNG rolls to satisfy class minimums.

### Medium Priority (Modularity & Maintainability)
7. **Split monolithic UI & server modules without changing public URLs/imports:**
   - Extract `bfrpg/templates.py` (4,394 lines) into `bfrpg/ui/` (`common.py`, `generator.py`, `sheet.py`, `party.py`, `encounters.py`, `roster.py`, `spells.py`, `extensions.py`) while keeping thin re-exports in `bfrpg/templates.py` for full backward compatibility.
   - Extract `server.py` (3,007 lines) route handlers into `bfrpg/routes/` (`actions.py`, `exports.py`, `api.py`, `spells.py`), keeping `FolioHandler` and `server:main` unchanged.
   - Consider splitting `bfrpg/styles.py` (1,903 lines) by sheet/view sections or loading a single static CSS file to keep Python edits concise.
8. **Update `plugins/README.md`** to link directly to `docs/PLUGIN_ARCHITECTURE.md` §3 instead of maintaining a stale 6-bundle subset list.

### Operational & Scaling Refactors (Multi-Replica & Storage)
9. **Storage lifecycle & read concurrency** (`bfrpg/storage.py`):
   - Add TTL pruning for ephemeral `sessions`, `parties`, `funnel_sessions`, and `encounter_sessions` so PVCs/SQLite files do not grow unboundedly.
   - Replace $O(N)$ directory scans and full JSON parses in `list_saved_characters()`, `list_rosters()`, and `/health` (`Storage.info()`) with a compact `_index.json` (in `json` mode) and `SELECT COUNT(*)` (in `sqlite` mode).
   - Switch SQLite reads to thread-local connections (`threading.local()`) so concurrent `GET` requests run in parallel under WAL instead of serializing behind a single global `RLock` and reconnecting per call.
10. **Cross-replica `GameData` freshness** (`bfrpg/data_loader.py`):
    - In multi-replica Helm deployments (`replicaCount: 3`), toggling a plugin or editing custom JSON/spell overlays on Pod A leaves Pods B and C with stale in-memory `GameData` until reload/restart. Add a lightweight `st_mtime_ns` / `.reload_stamp` check (`ensure_fresh()`) inside `BFRPG_STORAGE_DIR` under `RLock` so every replica stays coherent automatically.
11. **Minor `metrics.py` check:** Ensure `bfrpg_adnd_hit_dice_enabled` documentation in `docs/APP-README.md` matches the exact metric names emitted by `bfrpg/metrics.py` (the live check found `bfrpg_http_*`, `bfrpg_characters_generated_total`, `bfrpg_loaded_*`, `bfrpg_saved_*`, `bfrpg_process_*`; verify whether `bfrpg_adnd_hit_dice_enabled` is still emitted in the unlabeled header line around lines 280–300).

---

*Verify every code edit with `python3 -m unittest discover -s tests -q`. Keep `data/*.json` read-only from runtime routes, keep zero `<script>` tags, keep `dependencies = []`, and keep `charts/bfrpg-folio/files/data/` in sync when modifying core `data/` files.*
