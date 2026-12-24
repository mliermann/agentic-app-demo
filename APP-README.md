# Basic Fantasy Folio

A native Python character, party, and encounter generator with archival printable sheets for the **Basic Fantasy RPG** (https://bfsrd.opengamingnetwork.com/), built with zero external dependencies and zero client-side JavaScript.

## Highlights

- **Pure Python standard library & zero JavaScript:** Runs with `python3 server.py` using only built-in Python 3.11 modules—no Node, npm, pip packages, cookies, or `<script>` tags required.
- **Flexible ability score rolling:** `3d6 in order`, `3d6 assign`, `4d6 drop lowest` (assign or in order), `3d6 reroll 1s`, `2d6 + 6`, Standard Array (`15, 14, 13, 12, 10, 8`), and manual entry—with full die-by-die breakdowns, swapping, class-based auto-assignment, random race-appropriate naming, and one-click random character generation.
- **Full Level 1–20 rules engine:**
  - Core races (Human, Dwarf, Elf, Halfling), core classes (Cleric, Fighter, Magic-User, Thief), and Elf combination classes (Fighter/Magic-User, Magic-User/Thief).
  - Flat post-Level-9 HP gains (no CON modifier after Level 9), Level 1–6 spell slots and spell lists, scaling Turn Undead and Thief skills, racial saving throw bonuses, encumbrance, and movement rates.
  - Level-scaled classic B/X random magic items (**10% per level above 1** per class-appropriate item slot, e.g., Fighter weapons/armor/potions/misc vs. arcane wands/scrolls/rings/misc).
  - Optional **Retainers & Stronghold Followers** during character generation (retainers at **Level 2+** capped by Charisma at up to half the employer's level; **Level 9+** stronghold followers such as `3d6` Fighter, `2d8` Cleric, `2d6` Thief, or `1d8` Magic-User).
- **Balanced party generator & packets:** Generate parties of 3–10 adventurers across Levels 1–6 (`40–60%` fighters, `20–30%` spellcasters, remainder thieves & specialists), complete with a **Party Overview & Summary Sheet** cover page, per-member **Select All** / **Clear** controls, and multi-selected **Saved Roster** party exports.
- **Human & humanoid encounter generator:** Roll frontier caravans, mercenary bands, pilgrims, refugees, vagabonds, soldiers, bandits, explorers, raiders, or goblin/hobgoblin/orc warbands across road, wilderness, borderland, dungeon, and settlement terrains—complete with leader stats, retainers, wagons/mounts, morale, disposition, treasure, and printable overviews.
- **Declarative JSON plugin system:**
  - Add core JSON definitions under `data/races/`, `data/classes/`, or `data/encounters/`.
  - Drop toggleable JSON plugin bundles under `plugins/<bundle_id>/` (instantiated by `JsonPluginFactory` without per-supplement Python code). Built-in bundles include Basic Fantasy download supplements (`assassin`, `barbarian`, `druid`, `necromancer`, `rangers_paladins`, `gnome`), **B/X Race-as-Class** (`dwarf_bx` L1–12, `elf_bx` L1–10 with arcane spells, `halfling_bx` L1–8; enabled by default), optional **AD&D Hit Dice Rules** (`d12` barbarian, `d10` fighter/ranger, `d8` cleric/druid, `d6` thief/assassin/bard, `d4` mage/illusionist/necromancer; disabled by default and toggleable on **Data & Plugins**), and encounter packs (`frontier_folk`, `wilderness_tribes`, `border_raiders`).
  - Optional Python hook plugins under `plugins/*.py` (e.g., `backgrounds_quirks.py`) for procedural origins, keepsakes, and quirks.
  - See [docs/PLUGIN_ARCHITECTURE.md](docs/PLUGIN_ARCHITECTURE.md) for schemas and authoring instructions.
- **Print & export (including native PDF):** Archival US Letter `@media print` character sheets, multi-page party packets, and encounter overviews, plus direct zero-dependency **PDF**, **JSON**, **Plain Text**, **self-contained HTML**, and **CSV** downloads.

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

## Container & Kubernetes (Docker + Helm)

Build the `uv`-packaged non-root image:

```bash
docker build -t bfrpg-folio:1.2.0 .
docker run --rm -p 3000:3000 -v bfrpg_data:/var/lib/bfrpg/storage bfrpg-folio:1.2.0
```

Deploy the multi-replica Helm chart (creates per-pod JSON ConfigMaps, `PersistentVolume` + `PersistentVolumeClaim`, `Service`, `PodDisruptionBudget`, and Helm integration tests):

```bash
helm upgrade --install bfrpg ./charts/bfrpg-folio
helm test bfrpg
```

## JSON REST API

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/api` | `GET` | API index and endpoint summary |
| `/api/options` | `GET` | Active races, classes, roll methods, encounter types, and plugin states |
| `/api/character` | `GET` / `POST` | Random or parameterized character generation (supports `seed`, `level`, `race_id`, `class_id`) |
| `/api/party` | `GET` / `POST` | Balanced random party generation (supports `size`, `min_level`, `max_level`, `seed`) |
| `/api/encounter` | `GET` / `POST` | Random or filtered human/humanoid encounter generation (supports `encounter_id`, `category`, `terrain`, `scale`, `seed`) |
| `/api/rosters` | `GET` / `POST` | List persisted saved rosters or persist a named roster from `members` or `character_ids` |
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

Test modules under `tests/`:
- `test_rules.py` — ability rolling, modifiers, post-L9 HP, B/X race-as-class caps & non-double-counted saves, starter packs, validation, and deterministic generation.
- `test_plugins_and_data.py` — `JsonPluginFactory`, `PluginRegistry`, malformed bundle isolation, `adnd_hit_dice` overrides & race HD cap bypass, split ConfigMap/PVC storage overlay, and custom race/class/encounter CRUD.
- `test_magic_items_and_party.py` — level-scaled magic item probabilities/profiles and balanced party role composition.
- `test_encounters.py` — dice/HD helpers, reaction clamping, filtering, dungeon vs. wilderness distances, and encounter totals.
- `test_exporters_and_storage.py` — JSON/Text/CSV exports, atomic JSON & SQLite WAL `Storage`, Saved Rosters CRUD, concurrent write safety, and zero-`<script>` HTML verification.
- `test_metrics_and_logging.py` — Prometheus text exposition, histogram buckets, JSON/logfmt formatting, and `/metrics` integration checks.
- `test_server_api.py` — `PooledThreadingHTTPServer` concurrency bursts, `/api/rosters`, `/export/saved_roster/*`, JSON REST API, print CSS, and zero-`<script>` integration tests.
- `test_packaging_and_helm.py` — `pyproject.toml` (`uv`), `Dockerfile`, `charts/bfrpg-folio/` template structure, ConfigMap/PV/PVC validation, and Helm test verification.

See [PROMPTS.md](PROMPTS.md) for the chronological prompt log and design decisions behind this project.
