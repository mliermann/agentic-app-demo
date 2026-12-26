# Basic Fantasy Folio

A native Python character, party, and encounter generator with archival printable sheets for the **Basic Fantasy RPG** (https://bfsrd.opengamingnetwork.com/), built with zero external dependencies and zero client-side JavaScript.

## Highlights

- **Pure Python standard library & zero JavaScript:** Runs with `python3 server.py` using only built-in Python 3.11 modules—no Node, npm, pip packages, cookies, or `<script>` tags required.
- **Flexible ability score rolling:** `3d6 in order`, `3d6 assign`, `4d6 drop lowest` (assign or in order), `3d6 reroll 1s`, `2d6 + 6`, Standard Array (`15, 14, 13, 12, 10, 8`), and manual entry—with full die-by-die breakdowns, swapping, class-based auto-assignment, random race-appropriate naming, and one-click random character generation.
- **Full Level 0–20 rules engine & house rules:**
  - Core races (Human, Dwarf, Elf, Halfling), core classes (Cleric, Fighter, Magic-User, Thief), and Elf combination classes (Fighter/Magic-User, Magic-User/Thief), plus optional racial `hit_die_step` (`+1`/`-1`) scaling along `[3, 4, 6, 8, 10, 12]` for supplement races such as Half-Ogre, Bisren, and Phaerim.
  - **Level-0 Funnel play (`PR 2.1`):** Generate individual Level-0 peons (`1d4 + CON` min 1 HP, AB `+0`, Normal Man `17` saves, isolated `data/random_tables/funnel_occupations.json` table) or **Funnel Squads** on `/party#funnel` with printable **4-Up Compact Grid** (`2 × 2` quarter-page cards on US Letter) HTML/PDF exports and inline **Graduate to Level 1** forms preserving ability scores, gear, and former trade history.
  - **Campaign house rules & guided advancement:** Per-character toggles (`max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `strict_rules` vs. relaxed advisories, `include_coin_weight`, `show_descending_ac` base 19/20, `encumbrance_mode` weight vs. slots), guided Level Up / Undo with `progression_log`, and `?print_mode=ink_saver` monochrome print views.
  - Flat post-Level-9 HP gains (no CON modifier after Level 9), Level 1–6 spell slots and spell lists, scaling Turn Undead and Thief skills, racial saving throw bonuses, encumbrance, and movement rates.
  - Level-scaled classic B/X random magic items (**10% per level above 1** per class-appropriate item slot, e.g., Fighter weapons/armor/potions/misc vs. arcane wands/scrolls/rings/misc).
  - Optional **Retainers & Stronghold Followers** during character generation (retainers at **Level 2+** capped by Charisma `1..7` at up to half the employer's level, `Loyalty 7 + CHA mod`, `1/2 XP` and `15%` treasure share; **Level 9+** stronghold followers such as `3d6` Fighter, `2d8` Cleric, `2d6` Thief, or `1d8` Magic-User led by a named lieutenant), plus interactive Section 5 rolling/dismissal controls and an **optional Retinue & Stronghold Followers companion sheet** selectable via zero-JS checkbox across PDF, printable HTML, JSON, Plain Text, and CSV exports whenever present.
- **Balanced party generator & packets:** Generate parties of 3–10 adventurers across Levels 1–20 with a customizable **Fighters : Spellcasters : Specialists** composition ratio (defaults to `5 : 2 : 2`, set `0` to exclude a role), complete with a **Party Overview & Summary Sheet** cover page, per-member **Select All** / **Clear** controls (`?select=all` / `?select=none`), member-filtered exports/saving, optional retinue companion sheets, and multi-selected **Saved Roster** party packets.
- **Human & humanoid encounter generator:** Roll frontier caravans, mercenary bands, pilgrims, refugees, vagabonds, soldiers, bandits, explorers, raiders, or goblin/hobgoblin/orc warbands across road, wilderness, borderland, dungeon, and settlement terrains—complete with leader stats, retainers, wagons/mounts, morale, disposition, treasure, and printable overviews.
- **Declarative JSON plugin & random-table system:**
  - Add core JSON definitions under `data/races/`, `data/classes/`, `data/encounters/`, or `data/random_tables/`.
  - Drop toggleable JSON plugin bundles under `plugins/<bundle_id>/` (instantiated by `JsonPluginFactory` without per-supplement Python code). Built-in bundles include Basic Fantasy download class supplements (`assassin`, `barbarian`, `druid`, `illusionist`, `necromancer`, `rangers_paladins`, `thug`, `warlock_bfrpg`, `witch_bfrpg`, plus `supplement_extra_classes`), optional race supplements (`gnome`, **`supplement_dokkalfar`**, **`supplement_half_humans`**, **`supplement_new_races`**), **B/X Race-as-Class** (`dwarf_bx`, `elf_bx`, `halfling_bx`), optional **Quasi-Classes** (`supplement_quasi_classes`, disabled by default), optional **0-Level Cantrips & Orisons** (`supplement_cantrips`), optional **Secondary Skills & Specialties** (`supplement_secondary_skills`, disabled by default), optional **AD&D Hit Dice Rules** (disabled by default), encounter packs (`frontier_folk`, `wilderness_tribes`, `border_raiders`), and **Origins & Curiosities (`backgrounds_quirks`)**—powered by `bfrpg/random_tables.py` (`RandomTableHandler`).
  - Functional Python hook plugin example (`plugins/class_familiars.py`): optionally summons a class-appropriate familiar with level-scaled HP and telepathic link range for eligible caster classes via the generator UI (`Familiar (Casters)` checkbox / `Summon Familiar` / `Dismiss Familiar`) or `/api/character?include_familiar=true`.
  - **Spell Lists Manager (`/spells`):** View, create, clone, edit, import (JSON paste or multipart `.json` upload), delete overlays, and print/export single or all spell lists (`PDF`, `HTML`, `JSON`, with `?print_mode=ink_saver`). Core lists (`data/spells.json`: 48 Cleric, 69 Magic-User) and plugin lists are never mutated on disk; edits write to writable overlays.
  - See [docs/PLUGIN_ARCHITECTURE.md](PLUGIN_ARCHITECTURE.md) for schemas and authoring instructions.
- **Print & export (including native PDF):** Archival US Letter `@media print` character sheets, ink-saver variants (`?print_mode=ink_saver`), printable spell list reference sheets, 4-Up Level-0 Funnel grids, optional Retinue & Stronghold Followers companion sheets, multi-page party packets, and encounter overviews, plus a pure-Python PDF 1.4 generator (`bfrpg/pdf.py`) and zero-dependency **PDF**, **JSON**, **Plain Text**, **self-contained HTML**, and **CSV** downloads (single-character `/export/csv?scope=character` or full roster).

## Running Standalone (Zero Node / JS)

Run directly with Python 3.11 or manage/run the packaged CLI with [`uv`](https://docs.astral.sh/uv/):

```bash
# Standard Python
python3 server.py --port 3000 --host 0.0.0.0 --workers 64

# Or via uv (pyproject.toml)
uv run bfrpg-folio --port 3000 --host 0.0.0.0 --storage-backend sqlite
```

Then open `http://localhost:3000` in any web browser (even with JavaScript disabled).

## Persistent Storage & Concurrency

- **Bounded Thread-Pool Server (`PooledThreadingHTTPServer`):** Serves concurrent HTTP and JSON REST API requests using a `concurrent.futures.ThreadPoolExecutor` (`BFRPG_MAX_WORKERS`, default `max(32, min(128, cpu_count * 16))`) and configurable socket listen backlog (`BFRPG_LISTEN_BACKLOG=256`).
- **Named Saved Rosters & Selectable Storage Backends (`bfrpg/storage.py`):**
  - Persist individual **Saved Characters** and named **Persisted Rosters** (multi-character parties saved to durable storage and exportable as HTML packets, JSON, Text, or CSV).
  - `BFRPG_STORAGE_BACKEND=json` (default) uses thread-locked atomic writes (`os.replace` + `fcntl.flock`), safe across multi-pod `ReadWriteMany` volumes.
  - `BFRPG_STORAGE_BACKEND=sqlite` uses Python's built-in SQLite in WAL mode (`busy_timeout=10000`) for transactional single-node persistence.
  - Split `BFRPG_DATA_DIR` (read-only ConfigMap JSON rules) from `BFRPG_STORAGE_DIR` (writable persistent volume for characters, rosters, plugin toggles, and custom JSON overlays).

## Container, Kubernetes & CI/CD (Docker + Helm)

Build and run the `uv`-packaged non-root image locally (or pull published images from `ghcr.io/mliermann/bfrpg-folio`):

```bash
docker build -t bfrpg-folio:1.2.0 .
docker run --rm -p 3000:3000 -v bfrpg_data:/var/lib/bfrpg/storage bfrpg-folio:1.2.0
```

Deploy the multi-replica Helm chart (creates per-pod JSON ConfigMaps, `PersistentVolume` + `PersistentVolumeClaim`, `Service`, `PodDisruptionBudget`, and Helm integration tests):

```bash
helm upgrade --install bfrpg ./charts/bfrpg-folio
helm test bfrpg
```

`.github/workflows/build-and-publish.yml` runs `unittest`, lints `charts/bfrpg-folio`, builds the multi-arch/tagged Docker image to GHCR, and packages/publishes the OCI Helm chart and GitHub Release archive.

## JSON REST API & Export Endpoints

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/api` | `GET` | API index and endpoint summary |
| `/api/options` | `GET` | Active races, classes, roll methods, encounter types, and plugin states |
| `/api/character` | `GET` / `POST` | Random or parameterized character generation (`seed`, `level` 0–20, `race_id`, `class_id`, `roll_method`, `include_magic_items`, `include_retainers`, `retainer_count`, `include_familiar`, house-rule flags) |
| `/api/party` | `GET` / `POST` | Balanced or custom-ratio random party generation (`size`, `min_level` 1–20, `max_level` 1–20, `role_ratio` `'f:c:s'` / object or `ratio_fighter`/`ratio_spellcaster`/`ratio_specialist`, `roll_method`, `include_magic_items`, house-rule flags, `seed`) |
| `/api/funnel` | `GET` / `POST` | Level-0 Funnel squad generation (`count` 1–10, `roll_method`, house-rule flags, `seed`) |
| `/api/encounter` | `GET` / `POST` | Random or filtered human/humanoid encounter generation (`encounter_id`, `category`, `terrain`, `scale`, `seed`) |
| `/api/random_tables` | `GET` / `POST` | List active JSON random table sets or roll by `table_id`, `purpose`, and optional `seed` |
| `/api/rosters` | `GET` / `POST` | List persisted saved rosters or persist a named roster from `members` or `character_ids` |
| `/api/spells` | `GET` / `POST` | List/read active spell lists (optional `?list_id=` / `?level=`) or create/import custom spell list overlays |
| `/spells`, `/export/spells/{json,html,pdf}` | `GET` | Spell Lists Manager UI plus single/all JSON, printable HTML (`?print_mode=ink_saver`), and PDF downloads |
| `/sheet`, `/export/{pdf,html,json,text,csv}` | `GET` | Single-character printable sheet and downloads (add `?scope=character` for single-character CSV, `?funnel_idx=<n>` for funnel members, `?print_mode=ink_saver`; toggle companion sheet via `?retinue_sheet=1\|0`) |
| `/export/{party,roster/party,saved_roster}/{pdf,html,json,text,csv}` | `GET` | Multi-character party & saved-roster packet exports (optional `?retinue_sheet=1\|0` companion sheets, `?print_mode=ink_saver`) |
| `/export/funnel/{pdf,html,json}` | `GET` | 4-Up Level-0 Funnel squad compact grid PDF, printable HTML (`?print_mode=ink_saver`), and JSON |
| `/export/encounter/{html,json,text}` | `GET` | Printable encounter overview (`?print_mode=ink_saver`), JSON, and Plain Text exports |
| `/health` | `GET` | Health probe reporting active storage backend, saved character count, and saved roster count |
| `/metrics` | `GET` | Prometheus-compatible metrics exposition (`text/plain; version=0.0.4`) |

## Observability & Logging

- **Prometheus metrics:** Scrape `GET /metrics` for HTTP request counters and latency histograms (`bfrpg_http_requests_total`, `bfrpg_http_request_duration_seconds`, `bfrpg_http_requests_in_flight`, `bfrpg_http_workers_max`), generation/export counters (`bfrpg_characters_generated_total`, `bfrpg_parties_generated_total`, `bfrpg_encounters_generated_total`, `bfrpg_exports_total`, `bfrpg_plugin_reloads_total`), and live inventory gauges (`bfrpg_loaded_races`, `bfrpg_loaded_classes`, `bfrpg_loaded_encounters`, `bfrpg_loaded_plugins_enabled`, `bfrpg_saved_characters`, `bfrpg_saved_rosters`, `bfrpg_data_load_errors`, `bfrpg_adnd_hit_dice_enabled`, `bfrpg_process_uptime_seconds`).
- **Structured request logs:** Writes single-line JSON records to `stdout` by default (`ts`, `level`, `logger`, `event`, `method`, `path`, `route`, `status`, `duration_ms`, `response_bytes`, `client_ip`, `user_agent`) suitable for Promtail/Loki, Fluent Bit, Vector, and Cloud Logging. Set `LOG_FORMAT=logfmt` for key=value output or `LOG_LEVEL=WARNING` to adjust verbosity.

## Running Tests

The automated test suite uses Python's built-in `unittest` module (zero extra dependencies) and runs isolated from live `data/` files:

```bash
python3 -m unittest discover -s tests -v
```

Test modules under `tests/` (122 tests total):
- `test_rules.py` — ability rolling, modifiers, post-L9 HP, B/X race-as-class caps & non-double-counted saves, house rules & strict/relaxed validation, guided level-up/revert, Level-0 Funnel peons & graduation, racial `hit_die_step` (`+1`/`-1`), starter packs, retainer/stronghold follower eligibility & generation, and deterministic generation.
- `test_plugins_and_data.py` — `JsonPluginFactory`, `PluginRegistry`, `RandomTableHandler` (weighted/ranged/`[[NdS]]` dice/`{{ref}}` validation and character note hooks), extended JSON `backgrounds_quirks` & `pocket_curiosities` bundles, official new race supplement bundles (`supplement_dokkalfar`, `supplement_half_humans`, `supplement_new_races`), `class_familiars.py` Python hook eligibility/traditions/level-scaling/toggling, malformed bundle isolation, `adnd_hit_dice` overrides & race HD cap bypass, split ConfigMap/PVC storage overlay, and custom race/class/encounter/random-table CRUD.
- `test_magic_items_and_party.py` — level-scaled magic item probabilities/profiles and balanced party role composition.
- `test_encounters.py` — dice/HD helpers, reaction clamping, filtering, dungeon vs. wilderness distances, and encounter totals.
- `test_exporters_and_storage.py` — JSON/Text/CSV/PDF exports, optional Retinue & Followers companion sheet rendering across all formats, atomic JSON & SQLite WAL `Storage`, Saved Rosters CRUD, concurrent write safety, and zero-`<script>` HTML verification.
- `test_metrics_and_logging.py` — Prometheus text exposition, histogram buckets, JSON/logfmt formatting, and `/metrics` integration checks.
- `test_server_api.py` — `PooledThreadingHTTPServer` concurrency bursts, `/api/rosters`, `/api/random_tables`, `/api/funnel`, `/export/funnel/*`, Level-0 generator web-action regressions, Milestone 1.3 house rules/level-up/ink-saver flows, `include_familiar` & `/action/roll_background` familiar workflows, `/extensions` UI roll controls, `Select All` / `Clear` UI controls, PDF downloads, retainer/follower web actions, optional companion-sheet export toggles, `/export/saved_roster/*`, JSON REST API, print CSS, and zero-`<script>` integration tests.
- `test_packaging_and_helm.py` — `pyproject.toml` (`uv`), `Dockerfile`, `charts/bfrpg-folio/` template structure, ConfigMap/PV/PVC validation, live `data/` parity, and Helm test verification (Python 3.10+ compatible).

See [../README.md](../README.md) for CI/published artifacts and [PROMPTS.md](PROMPTS.md) for the chronological prompt log, architectural decisions, and retrospective single-shot agentic blueprint.
