# Project Prompts & Design Decisions — Basic Fantasy Folio

This document records the chronological prompts used to build **Basic Fantasy Folio** alongside the key architectural, rules, data-model, and design decisions taken during development.

---

## Prompts Used to Build This Project

### 1. Core Basic Fantasy RPG Character Generator (Native Python, Zero JS/Node)
> Create a character generator webapp for the Basic Fantasy RPG (https://bfsrd.opengamingnetwork.com/ ) that allows users to roll attributes using various options (366 in order, 3d6 assign, 4d6 drop lowest, etc.), select class and race options, etc. Design the program and its data model in such a way that additional class and race options can easily be added by expanding data files, adding a plugin system, or updating JSON config files. Use Python as the programming language, and generate a web UI that, if possible, runs in native Python and does not require Node, JS, or similar. Add an option to export generated characters or print a character sheet.

### 2. Random Names & Full Random Character Generation
> Add an option to randomise names, as well as an option to fully randomly generate a character.

### 3. Supplement Classes (Basic Fantasy Downloads)
> Add plugins for some of the additional classes listed on the Basic Fantasy downloads page (https://basicfantasy.org/downloads.html) - especially assassins, barbarians,  druids, necromancers, rangers and paladins.

### 4. Level Selection (1–20), Full Progression Tables & Random Party Generator
> Expand the character generator so that the character's level can be selected at character creation time; update hit point, spell, and ability calculations to reflect level. On random character creation, allow level selection. Expand all data files for classes, including plugins, to reflect full level range of abilities from Basic Fantasy SRD and supplements. Also allow export of a generated random party of 3-10 individuals from a selected level range (1-6), with an appropriate mix of classes (40-60% fighters, 20-30% spellcasters, remainder thieves & specialists).

### 5. Party Overview & Summary Sheet + Saved Roster Party Export
> Add a party overview and summary sheet to the exported character sheet packet for a random party. Also allow export of a similar printable party sheet packet for a party selected from the saved roster.

### 6. Declarative JSON Plugin Bundles & Generic Factory Architecture
> Implement the new classes and races in the plugins directory as JSON files as per the standard classes together with a generic factory class rather than dedicated Python files for each supplement, and add a document describing the architecture and usage of the plugin system.

### 7. JSON REST API & Level-Scaled Random Magic Items
> Implement an API to access the random character and party generation options of the program, returning a JSON object. Also implement a 10% per level above 1 chance of class-appropriate random magical items, so that a 3rd-level fighter has a 20% chance per item of owning a random magic weapon, armor, 1-2 potions, and a miscellaneous item, while a 4th-level magic-user has a 30% chance per item of a random wand, 2-4 scrolls, a ring, and a miscellaneous item. Look for suitable random tables on the web using searches for "basic Dungeons & Dragons" or "B/X Dungeons & Dragons / D&D" if needed.

### 8. Human & Humanoid Encounter Generator (Extensible via Plugins)
> Add an option to randomly generate various humanoid encounters - a mercenary band, a merchant caravan, pilgrims, refugees, vagabonds, soldiers, an orc or goblin warband, raiders, explorers, and the like - and export a printable overview. Perform web searches for human and humanoid random encounters to populate encounter types. Implement this so that additional encounter options can be added via a system similar to plugins.

### 9. B/X Race-as-Class Options & Optional AD&D Hit Dice Rules
> Add race-as-class options: halfling ,  dwarf, and elf as per B/X D&D, in addition to the current options. Also implement the option to use AD&D hit dice (d12 for barbarian, d10 for fighter and ranger, d8 for cleric and druid, d6 for tief, assassin and bard; d4 for mage, illusionist, and necromancer). implement all these options as plugins as per the existing plugin implementation.

### 10. Project Prompt & Decision Log
> Add a PROMPTS.md in the root directory that lists the prompts used to create this project as well as the decisions you took to create this project.

### 11. Unit Tests & Documentation Updates
> Add unit tests and test code where appropriate. Update documentation where required.

### 12. Prometheus Metrics & Scrape-Friendly Logging
> Add a metrics endpoint to the server that emits metrics in a Prometheus-compatible format. Also enable logging in a format suitable for scraping.

### 13. Persistent Storage, Thread-Pool Concurrency, uv Packaging, Docker & Multi-Replica Helm Chart
> Add a persistent storage option for saved characters and rosters. Add threading to support larger number of HTTP and API requests. Add a Dockerfile and a Helm chart for the project, as well as Helm tests; the chart should allow a multi-replica deployment, implement a config map per pod for JSON data, and create any persistent volumes and volume claims required for storage. Use uv to manage and package the Python server application.

### 14. Prompt Log Consolidation & Optimal Agentic Prompt Blueprint
> Update PROMPTS.md to reflect the new prompts used since its additional generation and the decisions taken based on these prompts. Add a section to PROMPTS.md in which an optimal prompt based on the prompts used and decisions taken to produce the current state of that application is provided and explained so that this project can serve as an example of agentic application development.

### 15. Grounding the Optimal Blueprint Prompt in Authoritative SRD & Supplement Sources
> I am concerned that the optimal single-shot agentic prompt you have generated does not reference any of the domain-specific data provided by the Basic Fantasy SRD and document links provided in prompts 1 and 3.

### 16. UI Select All Controls & Direct PDF Export
> Add a select all option to the UI for party generation and export. Also add an option to export a character sheet or printable party packet directly to PDF.

### 17. Level-Eligible Retainers & Stronghold Followers
> Add the option to generate retainers and followers for characters of eligible level during character generation.

### 18. Optional Retinue & Stronghold Followers Export Sheet
> If a generated character has followers and a retinue, add an optional retinue and followers sheet to all character sheet export options.

### 19. Prompt Ledger, CI/Docs Sync & Optimised Prompt Update
> Update PROMPTS.md to include the most recently used prompts in both the prompt-by-prompt history and decision summary, and the optimised prompt presented at the end of PROMPTS.md. Update APP-README.md if required to reflect current functionality and implementation details.

### 20. Extensible JSON Random Table Handler & JSON Origins & Curiosities Bundle
> The Origins & Curiosities plugin is currently handled as Python code with data baked in. Instead, implement a handler to use JSON data files to provide extensible random tables for various purposes and provide their output via a plugin. Create an extended version of the current backgrounds & quirks tables as a JSON-format plugin using the new handler, and extend the unit tests and documentation as required.

### 21. Example Python Hook Plugin for Optional Class-Appropriate Familiars
> Add an example .py hook plugin to optionally create a random class-appropriate familiar for eligible classes, so that there is still a functional example for .py hook plugin in the project. Update documentation and tests.

### 22. Decisions Retrospective
> Add a decisions retrospective section to PROMPTS.md where you discuss any decisions taken based on prompts that later needed to be fundamentally changed, challenged, or that turned out to be wrong. Point out situations where ambiguity, lack of context, or lack of long-term design context in the prompt caused poor or incorrect decisions. The aim here is to arrive at a blueprint of sorts for the optimal design prompt for an app of this type and use case.

### 23. Character-Creation Variants Research & Roadmap
> Conduct an in-depth web search for real-world character-creation variants and user requirements, and examine the project architecture. Generate ROADMAP.md with proposed changes and improvements, and their proposed implementation.

### 24. Milestone 1.3 Implementation & Dev Diary
> Implement the proposed changes for milestone 1.3 from ROADMAP.md. Add a dev diary in DEV_DIARY.md documenting the design decisions and designs behind this change.

### 25. Documentation Consolidation & Postmortem
> Move documentation other than README.md into the docs subdirectory; link all documentation files from README.md and update it as required. Update PROMPTS.md both with recent prompt history and an updated optimal prompt and decision history. Also add POSTMORTEM.md in which you analyse the development process to date, describing what went well and what did not, with an eye on this project's intent as a best practices case study for the agentic development of a custom application implementing business rules and logic documented as text rather than code or formulae.

### 26. Python 3.10 Compatibility Fix for `tomllib`
> I have a failed test when running the current test suite (`test_packaging_and_helm`: `ModuleNotFoundError: No module named 'tomllib'`).

### 27. Milestone 1.4 Architecture Decision Record (ADR)
> Plan the implementation of milestone 1.4 per docs/ROADMAP.md, but do not implement it yet; write an ADR for the proposed changes in the docs directory so that I can review it.

### 28. Development Process & Reference-Document Reflection
> At the risk of anthropomorphism, how would you describe your experience of the development process and the user interaction it entailed? Would it have helped the development process if you had considered the reference documents more thoroughly to ask follow-up questions on prompts where the longer-term design concerns were unclear? Append any technically relevant findings you make to docs/POSTMORTEM.md and docs/PROMPTS.md as required as well as briefly summarising them in chat.

### 29. Milestone 1.4 PR 2.1: Level-0 Funnel & 4-Up Compact Grid
> Implement PR 2.1 as described in the ADR you prepared for the implementation of milestone 1.4.

### 30. Level-0 Character Generation Bug Fix
> There seem to be issues with the app; selecting level 0 during character generation caused an error.

### 31. Official Supplement New Races JSON Plugins
> Implement JSON format plugins for the new races listed on the Basic Fantasy downloads page in the supplements section (https://basicfantasy.org/downloads/BF-Dokkalfar-r1.odt, https://basicfantasy.org/downloads/BF-Half-Humans-Supplement-r5.odt, https://basicfantasy.org/downloads/BF-New-Races-Supplement-r3.odt). Update PROMPTS.md with recent prompt history, add these documents to optimised prompt alongside other references in the main file, update DOCS/APP_README.md to reflect new functionality, and add unit tests.

---

## Key Decisions Taken

### 1. Pure Python Standard Library & Zero-JavaScript Web UI
- **Runtime:** Built `server.py` and the `bfrpg/` package entirely with Python 3.11 standard library modules (no pip packages, no Node/npm runtime dependency for the app itself). The application runs standalone via `python3 server.py --port 3000 --host 0.0.0.0`.
- **Zero `<script>` tags:** Every HTML page, printable character sheet, party packet, and encounter overview is rendered server-side (`bfrpg/templates.py`, `bfrpg/exporters.py`, `bfrpg/styles.py`). All interactive actions use standard HTML `<form>` submissions (`POST /action/...`) with HTTP `303` redirects.
- **Cookie-free session handling:** Active drafts, generated parties, and encounters are persisted as JSON files under `data/sessions/`, `data/parties/`, and `data/encounter_sessions/`, and tracked via a `?sid=<id>` query parameter so sessions work reliably inside iframes and browsers without cookies or JavaScript.
- **Hosted shell preservation:** Existing Vite/React template files (`src/`, `vite.config.ts`) were left untouched while routing the live server on port `3000`.

### 2. Data-Driven Core Model (`data/`)
- Core SRD content lives in standalone JSON files so rules can be expanded without touching Python code:
  - `data/rules.json` — ability modifiers, rolling methods, encumbrance, and language tables.
  - `data/equipment.json` — armor, shields, weapons, gear, and starter packs.
  - `data/spells.json` — Magic-User and Cleric spells (Levels 1–6).
  - `data/magic_items.json` — classic B/X-style magic item tables by category.
  - `data/names.json` — race-specific name pools for randomized naming.
  - `data/races/` — 4 core races (`human`, `dwarf`, `elf`, `halfling`).
  - `data/classes/` — 6 core classes (`fighter`, `cleric`, `magic_user`, `thief`, `fighter_magic_user`, `magic_user_thief`).
  - `data/encounters/` — 13 core human and humanoid encounter definitions (`bandits`, `border_tax_collectors`, `explorers`, `goblin_warband`, `hobgoblin_patrol`, `mercenary_band`, `merchant_caravan`, `orc_warband`, `pilgrims`, `raiders`, `refugees`, `soldiers`, `vagabonds`).
  - `data/plugins_config.json` — persistent list of enabled plugin IDs.

### 3. Generic JSON Plugin Factory (`bfrpg/plugins.py`)
- Replaced per-supplement Python modules with **declarative JSON plugin bundles** under `plugins/<bundle_id>/`, loaded by a single `JsonPluginFactory` into `JsonSupplementPlugin` instances.
- Each bundle requires only `plugin.json` and may optionally include `classes/*.json`, `races/*.json`, `encounters/*.json`, `random_tables/*.json`, `random_tables.json`, `hit_dice_overrides.json`, `spells.json`, `starter_packs.json`, `weapons.json`, `gear.json`, and `roll_methods.json`—using the same schemas as `data/`.
- Kept Python plugins (`.py` files directly in `plugins/`) strictly as an optional escape hatch for bespoke procedural callbacks (previously used for `plugins/backgrounds_quirks.py` before Prompt #20 migrated it to `RandomTableHandler` + JSON).
- Added path-traversal protection (`_safe_child()`), strict plugin ID regex validation, required-field schema checks, fault isolation (errors surface on the **Data & Plugins** page without crashing the server), and hot reloading via `GameData.reload()`.
- Documented the architecture, schemas, and authoring workflow in `docs/PLUGIN_ARCHITECTURE.md`.

### 4. Built-In Plugins & Default Enable State
- **Enabled by default** (in `data/plugins_config.json`):
  - `supplement_assassin`, `supplement_barbarian`, `supplement_druid`, `supplement_necromancer`, `supplement_rangers_paladins` — Basic Fantasy supplement classes with full L1–20 tables, spell lists where applicable, and starter packs.
  - `bx_race_as_class` — B/X-style Dwarf, Elf, and Halfling race-as-class options.
  - `encounter_frontier_folk` and `encounter_wilderness_tribes` — additional encounter archetype bundles.
  - `backgrounds_quirks` — JSON Bundle (`plugins/backgrounds_quirks/`, migrated from Python in Prompt #20) powered by `RandomTableHandler`, providing extended Origins, Keepsakes, Quirks, and Motives plus `pocket_curiosities`.
  - `class_familiars` — Python Hook (`plugins/class_familiars.py`, added in Prompt #21) optionally summoning a class-appropriate familiar with level-scaled HP and link range for eligible spellcasting classes.
- **Available and disabled by default** (toggleable in **Data & Plugins**):
  - `adnd_hit_dice` — kept off by default so core Basic Fantasy RPG Hit Dice remain the baseline until opted in.
  - `supplement_gnome` — optional Gnome race bundle.
  - `encounter_border_raiders` — optional Lizardfolk Marsh-Raiders & Ogre Toll-Keepers encounter bundle.

### 5. Rules Engine, Progressions & Level Handling (`bfrpg/rules.py`, `bfrpg/data_loader.py`)
- **Full Level 1–20 support:** Expanded core and supplement classes with full XP thresholds, ascending attack bonuses, saving throws, scaling Thief skills, Turn Undead tables, and spell slots/lists (Levels 1–6).
- **Post-9th-level HP:** Applied flat `hp_after_9` HP bonuses per level beyond Level 9 with **no Constitution modifier**, matching Basic Fantasy / B/X rules.
- **Attribute rolling:** Supported `3d6 in order`, `3d6 assign`, `4d6 drop lowest` (assign or in order), `3d6 reroll 1s`, `2d6 + 6`, Standard Array (`15, 14, 13, 12, 10, 8`), and manual entry, plus die-by-die history, score swapping, and class-based auto-assignment.
- **B/X race-as-class fidelity:**
  - Enforced class-level caps: `dwarf_bx` (max L12, `d8`, `+3` flat HP after L9), `elf_bx` (max L10, `d6`, `+2` flat HP after L9, arcane spell slots L1–5), and `halfling_bx` (max L8, `d6`, `+0` flat HP after L9).
  - Restricted each B/X class to its matching race (`allowed_races`) and clamped randomized levels and lookups to the class's `max_level` (instead of falling back to Level 1).
  - Added `ignore_racial_save_bonuses: true` on B/X race-as-class definitions because B/X Dwarf and Halfling saving throw tables already incorporate their racial bonuses, preventing double-subtraction with core BFRPG racial save bonuses.
- **AD&D Hit Dice overrides (`hit_dice_overrides.json`):**
  - Applied overrides **after** core and plugin classes are merged in `GameData.reload()`, setting `barbarian: d12`, `fighter/ranger: d10`, `cleric/druid: d8`, `thief/assassin/bard: d6`, and `magic_user/mage/illusionist/necromancer: d4`.
  - Added `ignore_race_hd_cap: true` so `effective_hit_die()` does not silently clamp overridden classes back down to a race's `max_hit_die` (for example, allowing a Human Fighter to use `d10` and a Human Barbarian to use `d12` rather than being capped at Human's core `d8`).
  - Displayed active Hit Die override source and level-cap indicators in the generator UI and `computed` API data.

### 6. Balanced Party Generator & Printable Packets (`bfrpg/party.py`, `bfrpg/exporters.py`)
- Generated parties of 3–10 characters across a selectable level range (1–6) using each class's `role` tag (`fighter`, `spellcaster`, `specialist`) to maintain the target mix (`40–60%` fighters, `20–30%` spellcasters, remainder thieves/specialists).
- Prepended an archival **Party Overview & Summary Sheet** cover page to printable HTML party packets (and included structured summaries in JSON, plain text, and CSV exports).
- Reused the same packet renderer for custom parties multi-selected from the **Saved Roster** (`/export/roster/party/...`).

### 7. Level-Scaled Classic Magic Items (`bfrpg/magic_items.py`)
- Implemented a `(level - 1) * 10%` independent roll per class-appropriate item slot (so L1 = 0%, L3 = 20%, L4 = 30%, etc.), organized by class profile (e.g., martial weapons/armor/1–2 potions/misc vs. arcane wand/2–4 scrolls/ring/misc).
- Populated `data/magic_items.json` from classic B/X Dungeons & Dragons style item categories and exposed manual re-rolling in the generator as well as automatic inclusion in API responses and exports.

### 8. Extensible Human & Humanoid Encounter Generator (`bfrpg/encounters.py`)
- Built encounters from JSON archetypes supporting terrain filtering, small/standard/large scaling tiers, alignment weights, reaction modifiers, morale, base units, leveled leaders (using real class/race data and random names), mounts/vehicles, activities, motives, adventure hooks, and treasure notes.
- Wired encounter definitions into the same plugin pipeline (`plugins/<id>/encounters/*.json`) so new encounter packs can be dropped in and toggled identically to class/race supplements.
- Provided printable HTML overview plus JSON and plain text exports (`/export/encounter/...`).

### 9. JSON REST API & Export Endpoints (`server.py`)
- Exposed JSON endpoints returning live rules metadata and generated objects (with optional `seed` support for deterministic output):
  - `GET /api` — API index and endpoint summary.
  - `GET /api/options` — active races, classes (reflecting enabled plugins and Hit Dice overrides), rolling methods, encounter types, and plugin states.
  - `GET /api/character` and `POST /api/character` — random or parameterized character generation.
  - `GET /api/party` and `POST /api/party` — balanced random party generation.
  - `GET /api/encounter` — random or filtered human/humanoid encounter generation.
- Export routes for single characters (`/export/json`, `/export/text`, `/export/csv`, printable `/sheet`), random parties (`/export/party/...`), saved roster parties (`/export/roster/party/...`), and encounters (`/export/encounter/...`).

### 10. Visual Styling & Print Output (`bfrpg/styles.py`, `bfrpg/templates.py`)
- Designed an archival print-friendly aesthetic with dedicated `@media print` CSS formatted for US Letter so individual character sheets, multi-page party packets (with cover summary), and encounter overviews print cleanly straight from the browser with zero JavaScript.

### 11. Zero-Dependency Automated Test Suite (`tests/`)
- Built an expanding standard-library `unittest` suite (`python3 -m unittest discover -s tests -v`, growing across milestones to 77 tests) to preserve the zero-pip-package constraint.
- Covered core rules, B/X race-as-class math & retainer/follower rules (`test_rules.py`), `JsonPluginFactory` validation & `adnd_hit_dice` overrides + split ConfigMap/PVC overlays (`test_plugins_and_data.py`), level-scaled magic items & party balancing (`test_magic_items_and_party.py`), encounter generation (`test_encounters.py`), JSON/Text/CSV/PDF exporters, optional retinue companion sheets, JSON & SQLite storage, concurrency & zero-`<script>` HTML views (`test_exporters_and_storage.py`), Prometheus metrics & structured logging (`test_metrics_and_logging.py`), end-to-end pooled HTTP/REST API bursts, Select All controls, and retinue web/API workflows (`test_server_api.py`), and `uv`/Docker/Helm chart validation & live `data/` parity (`test_packaging_and_helm.py`).
- Isolated all write-path tests (`Storage`, custom CRUD, plugin config toggles, and server tests) inside `tempfile.TemporaryDirectory` so running tests never mutates live `data/` files or active sessions.

### 12. Stdlib Prometheus Metrics & Structured Logging (`bfrpg/metrics.py`)
- Exposed `GET /metrics` emitting Prometheus text exposition format `0.0.4` (`text/plain; version=0.0.4; charset=utf-8`) with zero external dependencies, keeping the web UI completely free of telemetry or log displays.
- Normalized variable paths (`/assets/:file`, query strings stripped) to prevent high-cardinality Prometheus label explosion while emitting HTTP request counters, latency histograms, in-flight gauge, character/party/encounter generation counters, export counters, plugin reload count, and live inventory/health gauges.
- Replaced silent `log_message()` with a thread-safe single-line structured logger writing JSON Lines to `stdout` by default (`LOG_FORMAT=json`), with optional `LOG_FORMAT=logfmt` and `LOG_LEVEL` env-var controls for log scrapers such as Promtail/Loki, Fluent Bit, and Vector.

### 13. Persistent Storage, Pooled Threading, `uv`, Docker & Helm Chart (`bfrpg/storage.py`, `server.py`, `pyproject.toml`, `Dockerfile`, `charts/bfrpg-folio/`)
- **Persistent Saved Characters & Named Rosters (`bfrpg/storage.py`):** Added named **Saved Rosters** (`save_roster`, `get_roster`, `list_rosters`, `delete_roster`), selectable `BFRPG_STORAGE_BACKEND` (`json` vs. `sqlite`), web actions (`/action/{save_roster,load_roster,delete_roster}`), `/export/saved_roster/*` routes, and `GET|POST /api/rosters` (accepting either raw character objects, `{character, computed}` member envelopes from `/api/party`, or `character_ids`).
- **Backend Selection by Deployment Topology:** Defaulted single-container `Dockerfile` runs to `sqlite` WAL mode (`busy_timeout=10000`) for fast transactional writes, while defaulting multi-replica Helm deployments on shared `ReadWriteMany` storage to `json` atomic writes (`os.replace` + `fcntl.flock`) to avoid cross-node SQLite `-shm` locking hazards over network filesystems.
- **Split Read-Only Data vs. Writable Storage (`bfrpg/data_loader.py`):** Separated `BFRPG_DATA_DIR` (mounted read-only from Kubernetes ConfigMaps) from `BFRPG_STORAGE_DIR` (backed by a PVC), automatically seeding `plugins_config.json` and routing custom JSON race/class/encounter additions to `<storage_dir>/custom_data/`.
- **Bounded Thread-Pool HTTP Server (`server.py`):** Implemented `PooledThreadingHTTPServer` backed by `concurrent.futures.ThreadPoolExecutor` (`BFRPG_MAX_WORKERS`, `BFRPG_LISTEN_BACKLOG=256`, `socket timeout=30`, `HTTP/1.0` request completion) and protected `GameData` reloads and plugin config toggles with `RLock`s so concurrent bursts return threads quickly to the pool without unbounded OS thread creation.
- **`uv` Packaging & Container (`pyproject.toml`, `Dockerfile`, `.dockerignore`):** Packaged the zero-dependency application with PEP 621 / `setuptools` (`bfrpg-folio = "server:main"`), `[tool.uv] package = true`, and a `uv sync --no-dev --no-editable` non-root `Dockerfile` with a `/health` probe.
- **Multi-Replica Helm Chart & Helm Tests (`charts/bfrpg-folio/`):** Created a v2 Helm chart defaulting to `replicaCount: 3`, per-pod JSON ConfigMaps (`perPodIsolated: true` creating `<fullname>-pod-N-json-{core,races,classes,encounters}`), a `ReadWriteMany` `PersistentVolume` + `PersistentVolumeClaim`, `PodDisruptionBudget`, optional `Ingress`/`HPA`, and a `helm.sh/hook: test` Pod verifying `/health`, `/metrics`, `/api/*`, persisted roster roundtrips, and `ThreadPoolExecutor` concurrency bursts. Synced live `data/` JSON files into `charts/bfrpg-folio/files/data/` and added `tests/test_packaging_and_helm.py` to enforce parity and template correctness even without `helm`/`docker`/`uv` installed locally.

### 14. Documentation & Optimal Blueprint Distillation (`PROMPTS.md`)
- Kept `PROMPTS.md` synchronized with all incremental prompts and architectural trade-offs and distilled the conversation into a single reusable specification prompt (below) so future developers or agents can study how incremental constraints compose into a cohesive system.

### 15. Grounding the Blueprint Prompt in Primary Rules Sources (`PROMPTS.md`)
- Revised the Optimal Single-Shot Agentic Prompt below to explicitly include the primary **Basic Fantasy RPG SRD** (`https://bfsrd.opengamingnetwork.com/`), **Basic Fantasy Downloads** (`https://basicfantasy.org/downloads.html`), and web-research directives for **Basic / B/X D&D** magic item and humanoid encounter tables so an agent reproducing the app from scratch relies on canonical tabletop data rather than invented stats.

### 16. Zero-JS Select All Controls & Pure-Python PDF Engine (`bfrpg/pdf.py`, `bfrpg/templates.py`, `server.py`)
- **Zero-JS Select All / Clear:** Added query-driven `Select All` / `Clear` controls (`?select=all` / `?select=none`) on both the **Party Generator** (`member_idx` + `filter_selected=1` across exports and `Save Selected to Roster`) and the **Saved Character Roster** (`id` selection + `All as PDF Packet`) while keeping `<script>` tags completely absent.
- **Pure-Python PDF 1.4 Generator (`bfrpg/pdf.py`):** Implemented a zero-dependency PDF 1.4 engine using compressed Flate streams, US Letter coordinates, Base-14 Type1 fonts with `WinAnsiEncoding`, vector tables, pagination, and Cover Summary + Member Sheet packets served over `/export/pdf`, `/export/party/pdf`, `/export/roster/party/pdf`, and `/export/saved_roster/pdf`.

### 17. Level-Eligible Retainers & Stronghold Followers (`data/rules.json`, `bfrpg/rules.py`, `bfrpg/templates.py`, `bfrpg/exporters.py`, `bfrpg/pdf.py`)
- **Authoritative BFRPG Rules (`data/rules.json`):** Added `retinue_rules` specifying Level 2+ eligibility for adventuring retainers (capped by Charisma max retainers `1..7` and half-employer max level `floor(level / 2)`, with Loyalty `7 + CHA mod`, `1/2 XP share`, and `15% treasure share`) and Level 9+ ("name level") Stronghold Followers by class (`3d6` Fighter/Barbarian/Ranger/Paladin/Dwarf B/X, `2d8` Cleric/Druid, `2d6` Thief/Assassin/combination classes, `1d8` Magic-User/Necromancer), plus a named lieutenant and upkeep notes.
- **Generator UI, API & Exports:** Added a `Retainers & Followers (Lvl 2+/9+)` option to the random character generator (`include_retainers`), interactive **Section 5: Retainers & Stronghold Followers** actions (`/action/roll_retainers`, `/action/roll_followers`, `/action/remove_retainer`, `/action/clear_retinue`), and `include_retainers` / `retainer_count` support on `/api/character`.

### 18. Optional Retinue & Followers Companion Sheet Across All Exports (`bfrpg/exporters.py`, `bfrpg/pdf.py`, `bfrpg/templates.py`, `bfrpg/styles.py`, `server.py`)
- **Conditional Companion Sheet:** Whenever a character has hired retainers and/or stronghold followers (`has_retinue_data`), all character sheet export formats—PDF (`_draw_retinue_sheet_on_canvas`), Printable HTML (`/sheet` & `/export/html` via `_render_retinue_sheet_article`), JSON (`/export/json` `"retinue_and_followers_sheet"` block), Plain Text (`export_retinue_text_sheet`), and CSV (`Retainers_Sheet`/`Followers_Sheet` columns, including single-character `/export/csv?scope=character`)—as well as multi-character Party & Saved Roster packets support an optional **Retinue & Stronghold Followers Companion Sheet**. Characters without retainers or followers omit both the companion sheet and extra UI clutter.
- **Zero-JS Toggle & Packet Isolation:** Implemented a pure-HTML `<form>` checkbox (`retinue_option=1` + `retinue_sheet=1`, checked by default when eligible) resolved server-side in `_resolve_retinue_sheet()` across `/sheet`, the generator preview rail, `/party`, and `/roster`, and passed `include_retinue_sheet=False` inside `_render_sheet_article()` so party HTML packets never duplicate or leak companion sheets when toggled off. Also kept `data/encounters/border_tax_collectors.json` synchronized with `charts/bfrpg-folio/files/data/`.

### 19. CI/CD Publishing Workflow & Repository Documentation Split (`.github/workflows/build-and-publish.yml`, `README.md`, `APP-README.md`, `PROMPTS.md`, `LICENSE.md`, `charts/bfrpg-folio/values.yaml`)
- **CI & Artifact Registry Setup:** Configured `.github/workflows/build-and-publish.yml` to run `unittest`, `helm lint charts/bfrpg-folio`, build/push the Docker image (`ghcr.io/mliermann/bfrpg-folio`), and package/publish the Helm chart (`oci://ghcr.io/mliermann/charts/bfrpg-folio`) and GitHub Release archives, with `LICENSE.md` declaring CC BY 4.0.
- **Documentation Separation:** Focused root `README.md` on project framing, CI/CD usage, and OCI chart installation while housing full application, API, persistence, Helm, and test documentation in `APP-README.md` and synchronizing `PROMPTS.md` across Prompts 1–19.

### 20. Extensible JSON Random Table Handler & `backgrounds_quirks` JSON Migration (`bfrpg/random_tables.py`, `plugins/backgrounds_quirks/`, `server.py`, `bfrpg/templates.py`)
- **Generic `RandomTableHandler` (`bfrpg/random_tables.py`):** Replaced hardcoded Python tables in `plugins/backgrounds_quirks.py` with a general-purpose, schema-validated JSON random-table engine supporting multiple purposes (`character_notes`, `character_background`, `treasure_trinket`, `encounter_hook`, `general`), equal-weight strings, explicit `"weight"`, die `"range": "1-4"`, `"min"/"max"` bounds, sub-table `chance_pct`, inline `[[NdM]]`/`[[NdM+K]]` dice evaluation, and `{{subtable_key}}` cross-references.
- **Zero-Boilerplate Plugin Integration (`bfrpg/plugins.py`, `bfrpg/data_loader.py`):** Extended `JsonPluginFactory` (`random_tables/*.json` and `random_tables.json`) and `GameData` (`data/random_tables/` plus PVC-backed `custom_data/random_tables/`) so any table set with `include_in_notes: true` automatically registers `background_rollers` and `note_hooks` callbacks on `PluginRegistry`, while general-purpose tables remain independently queryable and rollable.
- **Extended JSON Bundle (`plugins/backgrounds_quirks/`):** Replaced `plugins/backgrounds_quirks.py` with a declarative JSON bundle preserving the `backgrounds_quirks` plugin ID for backward compatibility while expanding it to **24 Origins**, **20 Keepsakes**, **16 Quirks**, and **12 Motives** (with inline `[[NdS]]` details), plus a general `pocket_curiosities` treasure/trinket table demonstrating ranged/weighted/`chance_pct` syntax.
- **Web UI, REST API & Observability (`bfrpg/templates.py`, `server.py`, `bfrpg/metrics.py`):** Added a **Loaded Random Tables** section with zero-JS **Roll Sample** and custom JSON CRUD forms on `/extensions`, added `GET|POST /api/random_tables` (cataloging and rolling by `table_id`, `purpose`, and `seed`) plus `/api/options` metadata and `/metrics` route normalization, and expanded `tests/` alongside `docs/PLUGIN_ARCHITECTURE.md` and `APP-README.md`.

### 21. Example Python Hook Plugin for Class-Appropriate Familiars (`bfrpg/plugins.py`, `plugins/class_familiars.py`, `server.py`, `bfrpg/templates.py`)
- **Optional, Class-Aware Hook Interface (`bfrpg/plugins.py`, `bfrpg/rules.py`):** Extended `PluginRegistry.register_background_roller` with `optional`, `opt_in_label`, `clear_label`, and `eligible_fn` options plus signature-inspecting helpers (`invoke_background_roller`, `invoke_note_hook`, `is_roller_eligible`) so `.py` hook plugins can inspect `(character, game)` while remaining 100% backward compatible with 1-arg/2-arg callbacks.
- **Built-In `.py` Hook Reference (`plugins/class_familiars.py`):** Added an enabled-by-default Python hook plugin providing tradition-matched familiars (`arcane` for Magic-User, Elf B/X, Fighter/Magic-User, Magic-User/Thief, and custom arcane casters; `necromantic` for Necromancer; `sylvan` for Druid) with caster-level-scaled familiar HP and telepathic link range (`120' + 60'/level`), cleanly excluding Clerics and martial/specialist classes.
- **UI & API Integration:** Rendered generic opt-in checkboxes (`Familiar (Casters)`), targeted `Summon Familiar` / `Dismiss Familiar` buttons in Section 3 only for eligible classes, and added `?include_familiar=true` / `include_optional_plugins` support on `/api/character` alongside documentation updates and unit/integration tests (77 tests total).

### 22. Milestone 1.3 House Rules, Guided Level-Up & Ink-Saver Print (`Prompts #23–#25`)
- **Per-Character House Rules & Strict vs. Relaxed Modes:** Added configurable campaign toggles (`max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `strict_rules`, `include_coin_weight`, `show_descending_ac`, `dac_base` 19/20, and `encumbrance_mode` weight vs. slots) with guided level-up/revert (`progression_log`) and ink-saver printable HTML/PDF modes (`?print_mode=ink_saver`), documented in `docs/DEV_DIARY.md` and `docs/POSTMORTEM.md`.

### 23. Level-0 Funnel Squad & Generator Bug Fixes (`Prompts #27, #29–#30`)
- **Level-0 Peon Rules & 4-Up Grid:** Implemented `data/random_tables/funnel_occupations.json` (`include_in_notes: false` so Level-1+ characters stay isolated), Level-0 peon computation (`1d4 + CON` min 1 HP, AB `+0`, Normal Man `17` saves), `graduate_funnel_character()`, `funnel_sessions` storage (JSON + SQLite), `/api/funnel`, `/export/funnel/{pdf,html,json}` 2×2 US Letter compact cards, and inline graduation forms on `/party#funnel`.
- **Level-0 Generator Fixes:** Fixed `RandomTableHandler.roll_table_set()` usage in `/action/update_identity`, removed `1..20` clamping in `/action/randomize_character` and `/action/random_name`, kept Level-0 HP re-rolls on `1d4`, fixed `roll_single_hp_die()` keyword arguments in `/action/update_house_rules`, delegated `level_up` `0 → 1` to `graduate_funnel_character()`, and switched `generate_funnel_squad()` to `forced_race_id=None` so every peon meets at least one legal race/class pairing.

### 24. Official New Race Supplement JSON Plugins & Racial `hit_die_step` (`Prompt #31`)
- **Three Optional JSON Race Bundles (Disabled by Default, Toggleable on `/extensions`):**
  - `plugins/supplement_dokkalfar/` (`BF-Dokkalfar-r1.odt`) — **Dokkalfar** (dark elf subspecies: INT 9+, CON max 17, `max_hit_die: 6`, Darkvision 60', light sensitivity, +2 vs. Wands/Spells, +1 vs. Paralysis/Petrify).
  - `plugins/supplement_half_humans/` (`BF-Half-Humans-Supplement-r5.odt`) — **Half-Elf** (no elven HD cap, Darkvision 30', +5% XP single-class, +1 vs. Wands/Spells), **Half-Ogre** (STR/CON 13+, INT/WIS max 15, Fighter/Cleric only, `hit_die_step: +1`, Darkvision 30', +5% XP, +1 feats of strength), and **Half-Orc** (CON 9+, INT max 17, Darkvision 60', +5% XP, +1 humanoid reaction).
  - `plugins/supplement_new_races/` (`BF-New-Races-Supplement-r3.odt`) — **Bisren** (STR/CON 11+, DEX/INT max 17, `hit_die_step: +1`, horn gore 1d6, -10% deft thief skills), **Canein** (CON 9+, INT max 17, keen scent, Common only), **Chelonian** (CON 11+, DEX max 17, +2 vs. Death Ray/Poison, aquatic vision/breath), **Faun** (CON 9+, Darkvision 30', dwarf-like saves, Elvish/Halfling/Common), and **Phaerim** (DEX 9+, CHA 11+, STR max 15, `hit_die_step: -1`, limited flight, fey stealth, elf-like saves, no large weapons, +1 AC vs. large).
- **Racial Hit Die Stepping (`bfrpg/rules.py`):** Extended `effective_hit_die()` to honor optional integer `hit_die_step` (`+1`/`-1`) along `[3, 4, 6, 8, 10, 12]` so Half-Ogre/Bisren step up (`d8→d10`, `d6→d8`) and Phaerim step down (`d8→d6`, `d6→d4`, `d4→d3`).

---

## Decisions Retrospective: Reversals, Challenges & Prompt Gaps

Looking back across Prompts #1–#21, several architectural and rules decisions had to be fundamentally reworked, challenged, or repaired after subsequent prompts introduced new capabilities or operational realities. Almost every costly refactor traced back to one of three prompt defects: **ambiguity in extension boundaries**, **missing authoritative domain/rules context**, or **missing long-term architectural and deployment context**.

### 1. Per-Supplement Python Plugins -> Declarative JSON Bundles (`Prompts #1, #3 -> #6`)
- **Initial decision:** Prompt #1 asked broadly for *"expanding data files, adding a plugin system, or updating JSON config files,"* and Prompt #3 asked to *"add plugins for some of the additional classes."* Without a prescribed boundary between data and code, the supplement classes initially took shape as dedicated Python modules per supplement.
- **Why it was challenged & reversed:** Each new class supplement repeated near-identical table structures inside Python code, coupling static tabletop rules to executable modules and making non-programmer authoring impossible. Prompt #6 reversed this by requiring all classes and races to be pure JSON bundles loaded by a single generic `JsonPluginFactory`.
- **Prompt gap:** *Ambiguity & missing long-term extensibility context.* Saying "add plugins" without stating that content schemas (classes, races, encounters, hit dice) must be declarative data while Python modules are reserved strictly for behavioral logic invites code duplication on the first pass.

### 2. Static Tables Baked Into `.py` Hook Plugins -> `RandomTableHandler` + Class-Aware Hook Contract (`Prompts #6 -> #20 -> #21`)
- **Initial decision:** After Prompt #6 separated JSON bundles from `.py` hooks, the *Origins & Curiosities* plugin (`plugins/backgrounds_quirks.py`) remained a Python file with hardcoded lists (`ORIGINS`, `KEEPSAKES`, `QUIRKS`) registered via a minimal one-argument `fn(rng)` background roller hook.
- **Why it turned out wrong:** Two distinct flaws surfaced in sequence:
  1. **Conflating random data with code:** Baking static roll tables into `.py` defeated extensibility—users could not add new weighted/ranged random tables or inspect them via the UI/API. Prompt #20 forced a clean split: creating `RandomTableHandler` (`bfrpg/random_tables.py`), migrating `backgrounds_quirks` to a schema-validated JSON bundle (`plugins/backgrounds_quirks/`), and exposing `/api/random_tables` plus **Data & Plugins** table rolling/CRUD.
  2. **Under-designed Python hook interface:** Once `backgrounds_quirks.py` moved to JSON, zero `.py` hook plugins remained, and adding a real stateful hook (`plugins/class_familiars.py` in Prompt #21) revealed that the original `register_background_roller(fn(rng))` signature could not check a character's class or level, support optional opt-in checkboxes, or provide targeted summon/dismiss actions. `bfrpg/plugins.py` had to be upgraded with signature inspection `(rng, character, game)`, `optional`, `opt_in_label`, `clear_label`, and `eligible_fn`.
- **Prompt gap:** *Category ambiguity & short-term hook design.* Early prompts did not distinguish **declarative random tables** from **character-aware procedural hooks**, nor anticipate that hooks would later inspect character state and expose opt-in UI controls.

### 3. Level-1 Assumptions & Unstated Cross-Edition Rule Interactions (`Prompts #1–#3 -> #4, #9`)
- **Initial decision:** Prompt #1 centered on ability rolling, race/class selection, and single character export without specifying full Level 1–20 progressions, level caps, or variant ruleset precedence.
- **Why it caused silent bugs later:** When Prompt #4 added Levels 1–20 and Prompt #9 added B/X race-as-class and AD&D Hit Dice overrides, two hidden assumptions broke:
  - **Double-subtracted racial saves:** Core BFRPG applies racial save modifiers dynamically on top of class save tables, whereas B/X Dwarf and Halfling save tables already bake those bonuses in. Without explicit override metadata, B/X characters received double bonuses, and levels above `max_level` risked falling back to Level 1 until `ignore_racial_save_bonuses: true` and `max_level` clamping were added.
  - **Silently clamped Hit Dice:** `effective_hit_die()` enforced each race's `max_hit_die` (e.g., Human `d8`), which silently downgraded AD&D `d10` Fighters/Rangers and `d12` Barbarians back to `d8` until `ignore_race_hd_cap: true` was introduced and applied post-merge.
- **Prompt gap:** *Missing long-term domain & invariant context.* Tabletop rulesets interact non-orthogonally (race caps vs. class overrides; baked-in B/X bonuses vs. additive BFRPG bonuses). Without declaring full 1–20 scaling and override precedence upfront, initial code hardcodes single-ruleset assumptions.

### 4. Over-Compressed Blueprint Prompt Lacking Authoritative Sources (`Prompt #14 -> #15`)
- **Initial decision:** When consolidating the project history into an Optimal Single-Shot Prompt in Prompt #14, the blueprint focused on architecture and endpoints while omitting the exact SRD URL (`https://bfsrd.opengamingnetwork.com/`), supplement archive (`https://basicfantasy.org/downloads.html`), and B/X web-research instructions from Prompts #1, #3, #7, and #8.
- **Why it was challenged:** Prompt #15 correctly flagged that without explicit canonical references, another agent executing the blueprint prompt from scratch could invent plausible-looking but non-canonical XP thresholds, Thief skills, magic items, or encounter compositions.
- **Prompt gap:** *Loss of domain grounding during prompt abstraction.* An agentic blueprint must treat authoritative source URLs and research verification steps as first-class constraints, not disposable background chatter.

### 5. "No JS / Native Python" Under-Specified Against Rich UX & Direct PDF Export (`Prompts #1, #5 -> #16, #18`)
- **Initial decision:** Prompt #1 phrased the UI constraint conditionally (*"a web UI that, if possible, runs in native Python and does not require Node, JS, or similar"*) alongside basic printing. Standard multi-select UX (`Select All`), direct PDF download, and conditional export toggles were not mentioned until Prompts #16 and #18.
- **Why it required non-obvious rework:** Maintaining a strict zero-`<script>`, zero-pip-dependency architecture meant every late UX convenience required server-side engineering rather than a few lines of DOM JavaScript or `weasyprint`:
  - `Select All` / `Clear` had to be implemented as stateless query-driven server roundtrips (`?select=all|none`).
  - Direct PDF export required authoring a pure-Python stdlib PDF 1.4 Flate/Type1 vector renderer (`bfrpg/pdf.py`) rather than relying on browser `window.print()` or third-party PDF wheels.
  - Conditional companion sheets required dual-parameter HTML `<form>` semantics (`retinue_option=1` + `retinue_sheet=1`) and explicit `include_retinue_sheet=False` guards inside `_render_sheet_article()` so party packets would not leak duplicate companion sheets.
- **Prompt gap:** *Hard constraints stated without the full interaction & export matrix.* When prohibiting client-side JS and external packages, the prompt must enumerate batch selection, binary PDF output, and conditional print options upfront so the HTTP/form contract and rendering pipeline are designed for them from day one.

### 6. Single-Node Local `data/` Files vs. Multi-Replica Kubernetes Topology (`Prompts #1 -> #13`)
- **Initial decision:** Early persistence stored sessions, saved characters, `plugins_config.json`, and custom JSON inside a single local writable `data/` directory under an ordinary `HTTPServer`.
- **Why it broke under container & Helm requirements:** Prompt #13's shift to high concurrency, `uv` Docker packaging, and a 3-replica Helm chart with per-pod ConfigMaps and shared PVCs exposed three structural flaws at once:
  1. **Concurrency model:** Unbounded or single-threaded request handling had to be replaced with `PooledThreadingHTTPServer` (`ThreadPoolExecutor`, bounded backlog/timeouts) and `RLock` synchronization around `GameData` reloads.
  2. **Database locking over RWX storage:** SQLite WAL mode is fast in single-container Docker (`Dockerfile`), but SQLite `-shm` shared-memory files can corrupt or deadlock across pods sharing a `ReadWriteMany` Kubernetes PVC—requiring dual selectable backends (`sqlite` vs. `json` with `os.replace` + `fcntl.flock`).
  3. **Read-only ConfigMaps vs. runtime mutations:** Mounting `data/` from Kubernetes ConfigMaps is read-only, which broke in-place edits to `plugins_config.json` and custom JSON additions—forcing the `BFRPG_DATA_DIR` (read-only) vs. `BFRPG_STORAGE_DIR` (PVC-backed seeding + `custom_data/`) split.
- **Prompt gap:** *Missing operational & deployment target context.* Designing file layout without knowing whether the app targets a single local folder or multi-pod containers guarantees storage and config-mount rework later.

### 7. Incremental Sub-Features Without Export-Matrix or Repo-Doc Boundaries (`Prompts #17 -> #18`, `Prompts #10/#14 -> #19`)
- **Initial decision:** Prompt #17 requested generating retainers and stronghold followers *"during character generation"* without mentioning exports; Prompt #18 then required an optional Retinue & Followers companion sheet across **every** character export option. Similarly, early repo docs mixed end-user instructions, prompt history, and deployment docs until CI/GHCR/Helm publishing triggered the split between `README.md` (repo/CI/chart distribution) and `APP-README.md` (application/API/operations).
- **Why it caused retroactive touches across modules:** Adding a companion sub-resource only to generation/UI meant `bfrpg/exporters.py`, `bfrpg/pdf.py`, `bfrpg/templates.py`, `bfrpg/styles.py`, and `server.py` all had to be revisited across 5 formats (PDF, HTML, JSON, Text, CSV) plus Party and Saved Roster packets.
- **Prompt gap:** *Vertical feature slicing without a horizontal lifecycle checklist.* Any new character sub-entity (magic items, random tables, familiars, retainers) affects generation, persistence, REST API serialization, and **all** export formats simultaneously.

---

### Blueprint Synthesis: Prompt Design Rules for This Class of Application

| Prompt Defect | Consequence Observed in This Project | Blueprint Principle for the Optimal Prompt |
|---|---|---|
| **Ambiguous extension mechanism** ("add plugins") | Per-supplement `.py` boilerplate; static random tables baked into Python | Explicitly partition **declarative JSON bundles** (`JsonPluginFactory`), **generic random tables** (`RandomTableHandler`), and **stateful `.py` hooks** with full character-context signatures |
| **Omitted canonical sources** (abstract domain wording) | Risk of invented XP, save, magic-item, or encounter tables | Pin exact authoritative URLs (SRD, supplement downloads) and require verification searches for supplemental tables |
| **Single-level / single-ruleset framing** | Double-applied racial save bonuses; clamped AD&D Hit Dice overrides | Specify Level 1–20 scaling, post-9th-level flat HP, and explicit rule-precedence flags upfront |
| **Partial constraint & UX specification** ("native Python" + late PDF/Select All) | Late retrofits for `?select=all`, pure-stdlib `pdf.py`, and zero-JS export checkboxes | Pair strict runtime constraints (stdlib-only, zero `<script>`, no cookies) with the complete export and batch-UI matrix on day one |
| **Missing deployment topology** (local files assumed) | Read-only ConfigMap vs. writable storage collision; SQLite RWX lock hazard | Declare `BFRPG_DATA_DIR` vs. `BFRPG_STORAGE_DIR`, dual `sqlite`/`json` backends, and bounded thread pools at project inception |
| **Generation-only feature prompts** (no export/doc matrix) | Retrofitting 5 exporters + party packets for retainers; splitting `README.md`/`APP-README.md` | Require every character sub-feature to define schema, REST params, UI toggle, and all 5 export representations together |

---

## Optimal Single-Shot Agentic Prompt (Retrospective Blueprint)

If starting from scratch with an AI coding agent and wanting to arrive at the current **Basic Fantasy Folio** architecture cleanly—without mid-project refactors—the following consolidated prompt captures the authoritative domain references, functional requirements, rules invariants, operational constraints, and verification expectations learned across Prompts 1–21:

```text
Build "Basic Fantasy Folio", a production-grade Basic Fantasy RPG (BFRPG) character, party, and human/humanoid encounter generator web application, JSON REST API, and Kubernetes-ready service.

1. Runtime & UI Constraints
- Language & Dependencies: Pure Python 3.11+ standard library only (`dependencies = []` in `pyproject.toml`, managed and packaged via `uv` with console entrypoint `bfrpg-folio = "server:main"`). Do not use Node.js, npm, Flask/FastAPI, pip runtime packages, cookies, or any `<script>` tags in rendered HTML.
- Server-Rendered Zero-JS Web UI: Use HTTP GET + POST-Redirect-GET (`303`, `Content-Length: 0`) HTML `<form>` actions and `?sid=<id>` query-string session tracking so every workflow functions inside sandboxes and iframes without JavaScript, including server-side `Select All` / `Clear` (`?select=all|none`) controls and zero-JS export checkboxes (`retinue_option=1` + `retinue_sheet=1`).
- Print & Export: Design clean archival US Letter `@media print` stylesheets plus a pure-Python stdlib PDF 1.4 generator (`bfrpg/pdf.py` using compressed Flate streams and Base-14 Type1 fonts) for direct PDF downloads of single character sheets, optional Retinue & Followers companion sheets, and multi-page party packets (Overview cover + member sheets + optional companion sheets), alongside self-contained HTML, JSON, Plain Text, and CSV (single character via `?scope=character` or full roster).

2. Authoritative Domain Sources, Research & Data Model (`data/`)
- Basic Fantasy RPG Core Rules (`https://bfsrd.opengamingnetwork.com/`): Consult the Basic Fantasy SRD to populate authentic Level 1–20 JSON tables in `data/` for:
  - Core races (`human`, `dwarf`, `elf`, `halfling`), ability requirements, racial saving throw bonuses, languages, and race Hit Die caps.
  - Core classes (`fighter`, `cleric`, `magic_user`, `thief`) and Elf combination classes (`fighter_magic_user`, `magic_user_thief`) with exact Level 1–20 XP thresholds, ascending attack bonuses, saving throws, Turn Undead tables, Thief skill percentages, and Level 1–6 Cleric/Magic-User spell slots and spell lists.
  - Ability score modifiers, encumbrance tiers, movement rates, weapons, armor/shields, equipment, and starting gold starter packs.
- Official BFRPG Supplements (`https://basicfantasy.org/downloads.html`): Consult the Basic Fantasy Downloads supplements (and research exact Level 1–20 class tables, race traits, special abilities, and spell lists) to author declarative JSON bundles for:
  - Optional classes: `assassin`, `barbarian`, `druid`, `necromancer`, `rangers_paladins` (Ranger and Paladin).
  - Optional races: `gnome`, **Dokkalfar** (`https://basicfantasy.org/downloads/BF-Dokkalfar-r1.odt`), **Half-Humans** (`https://basicfantasy.org/downloads/BF-Half-Humans-Supplement-r5.odt` — Half-Elf, Half-Ogre, Half-Orc), and **New Races** (`https://basicfantasy.org/downloads/BF-New-Races-Supplement-r3.odt` — Bisren, Canein, Chelonian, Faun, Phaerim), supporting racial `hit_die_step` (`+1`/`-1`) along `[3, 4, 6, 8, 10, 12]` inside `effective_hit_die()`.
- Classic Basic / B/X D&D & AD&D References (perform web searches as needed to verify tables):
  - Magic Items (`data/magic_items.json`): Search "basic Dungeons & Dragons" / "B/X D&D magic items" to populate classic item tables across potions, scrolls, rings, wands/staves/rods, magic armor/shields, magic weapons, and miscellaneous magic items.
  - Human & Humanoid Encounters (`data/encounters/` & encounter plugins): Search classic B/X / OSR human & humanoid random encounter tables to populate mercenaries, merchant caravans, pilgrims, refugees, vagabonds, soldiers, bandits, tax collectors, raiders, explorers, and orc/goblin/hobgoblin warbands.
  - Variant Rules Plugins: Use B/X D&D progressions for `dwarf_bx` (L1–12), `elf_bx` (L1–10 with arcane spells), and `halfling_bx` (L1–8), plus AD&D 1e class Hit Dice (`d12` barbarian, `d10` fighter/ranger, `d8` cleric/druid, `d6` thief/assassin/bard, `d4` magic-user/mage/illusionist/necromancer).

3. Core Rules Engine & Generators (`bfrpg/rules.py`, `bfrpg/magic_items.py`, `bfrpg/party.py`, `bfrpg/encounters.py`)
- Character Generator: Support ability rolling (`3d6 in order`, `3d6 assign`, `4d6 drop lowest` assign/in-order, `3d6 reroll 1s`, `2d6 + 6`, Standard Array `15/14/13/12/10/8`, and manual entry) with die-by-die breakdowns, score swapping, class auto-assignment, random race-appropriate naming, and one-click random generation across Levels 1–20. Apply flat `hp_after_9` HP gains above Level 9 with no CON modifier.
- Level-Scaled Magic Items: Roll an independent `(level - 1) * 10%` chance per class-appropriate item slot (e.g., L3 Fighter has 20% per slot for magic weapon, armor, 1–2 potions, misc; L4 Magic-User has 30% per slot for wand, 2–4 scrolls, ring, misc).
- Retainers & Stronghold Followers: Offer optional generation during character creation for eligible levels—Level 2+ retainers capped by CHA (`1..7`) at `<= floor(level / 2)` with BFRPG Loyalty (`7 + CHA mod`), `1/2 XP`, and `15%` treasure share, plus Level 9+ class-specific stronghold followers (`3d6` Fighter, `2d8` Cleric, `2d6` Thief, `1d8` Magic-User) led by a named lieutenant—with interactive per-count rolling and dismissal controls. When present, provide a zero-JS toggleable Retinue & Stronghold Followers companion sheet across all export formats (PDF, Printable HTML, JSON, Plain Text, and CSV, as well as party and roster packets).
- Balanced Party Generator: Generate parties of 3–10 characters across a selectable level range (1–6) maintaining ~40–60% martial fighters, ~20–30% spellcasters, and the remainder specialists; support `Select All` / `Clear` member filtering, prepend a Party Overview & Summary Sheet cover page, and export printable/PDF packets from both random parties and Saved Rosters.
- Extensible Encounter Generator: Generate scaled encounters (small/standard/large) with terrain/category filters, surprise, morale, reaction rolls, leveled leaders built from active class/race data, hooks, and treasure notes.

4. Declarative JSON Plugin, Random Tables & Python Hook Architecture (`bfrpg/plugins.py`, `bfrpg/random_tables.py`, `docs/PLUGIN_ARCHITECTURE.md`)
- Implement a single generic `JsonPluginFactory` loading toggleable bundles under `plugins/<bundle_id>/` (driven by `plugin.json` plus optional `races/*.json`, `classes/*.json`, `encounters/*.json`, `random_tables/*.json`, `random_tables.json`, `hit_dice_overrides.json`, `spells.json`, and `starter_packs.json`), alongside `.py` hook modules (`plugins/*.py`) supporting optional opt-in generation, `eligible_fn` class gating, clear/dismiss controls, and `(character, game)` context injection for dynamic procedural logic.
- Implement `RandomTableHandler` (`bfrpg/random_tables.py`) to validate, roll, and format extensible JSON random table sets across multiple purposes (`character_notes`, `treasure_trinket`, `encounter_hook`, `general`) supporting weighted entries, `"range"`/`"min"`-`"max"` bounds, `chance_pct`, inline `[[NdM]]` dice interpolation, and `{{key}}` cross-references; automatically wire `include_in_notes: true` tables into character `background_rollers` and `note_hooks`, and ship an extended `plugins/backgrounds_quirks/` JSON bundle (`backgrounds_quirks` + `pocket_curiosities`).
- Ship `plugins/class_familiars.py` as a functional `.py` hook plugin example that optionally summons a tradition-matched familiar (`arcane`, `necromantic`, or `sylvan`) with level-scaled HP and link range only for eligible spellcasters (excluding martial classes and Clerics).
- Model `bx_race_as_class` with `ignore_racial_save_bonuses: true` (preventing double-subtraction where B/X Dwarf and Halfling saves already include racial bonuses) and clamp lookups/rolls to `max_level`. Model `adnd_hit_dice` (disabled by default) with `ignore_race_hd_cap: true` so race `max_hit_die` limits do not clamp overridden class dice (e.g., Human Fighter `d10`, Human Barbarian `d12`).
- Enforce path-traversal checks, isolate broken plugin JSON/Python without crashing the server, support UI toggles, sample random-table rolling, and custom JSON CRUD (races, classes, encounters, random tables) on `/extensions`, and document schemas and Python hooks in `docs/PLUGIN_ARCHITECTURE.md`.

5. Persistence, HTTP Concurrency & JSON REST API (`bfrpg/storage.py`, `server.py`)
- Bounded Concurrency: Serve HTTP/API requests with a `ThreadPoolExecutor`-backed `HTTPServer` (`BFRPG_MAX_WORKERS`, `BFRPG_LISTEN_BACKLOG=256`, socket timeout 30s) and guard `GameData` reloads and plugin toggles with re-entrant locks.
- Selectable Persistent Storage: Support `BFRPG_STORAGE_BACKEND=json` (thread-locked temp-file + `os.replace` + `fcntl.flock` for RWX network storage) and `sqlite` (WAL mode + `busy_timeout=10000` for single-node durability). Persist draft sessions, saved characters, and named Saved Rosters, and split read-only `BFRPG_DATA_DIR` from writable `BFRPG_STORAGE_DIR` (custom JSON overlays + seeded `plugins_config.json`).
- Endpoints: Expose `GET /health`, `GET /api`, `GET /api/options`, `GET|POST /api/{character,party,encounter,random_tables,rosters}` (supporting `include_retainers`, `retainer_count`, and `include_familiar` on `/api/character` and `table_id`/`purpose`/`seed` on `/api/random_tables`), `GET /sheet`, `/export/{pdf,html,json,text,csv}`, `/export/party/{pdf,html,json,text,csv}`, `/export/roster/party/{pdf,html,json,text,csv}`, `/export/saved_roster/{pdf,html,json,text,csv}` (all honoring `?retinue_sheet=1|0`), and `/export/encounter/{html,json,text}`.

6. Observability, Containerization, Helm Chart & CI/CD
- Observability (`bfrpg/metrics.py`): Expose stdlib Prometheus metrics on `GET /metrics` (`text/plain; version=0.0.4`) with normalized low-cardinality routes and single-line JSON (`LOG_FORMAT=json`) or `logfmt` request logs to stdout, keeping UI pages free of telemetry displays.
- Container, Kubernetes & CI: Provide a non-root `uv` `Dockerfile` (`EXPOSE 3000`, `HEALTHCHECK`), a Helm v2 chart (`charts/bfrpg-folio/`) supporting multi-replica deployments (`replicaCount: 3`), per-pod JSON ConfigMaps (`perPodIsolated: true` synced with `data/`), `PersistentVolume` + `PersistentVolumeClaim`, `PodDisruptionBudget`, and a `helm.sh/hook: test` Pod verifying `/health`, `/metrics`, REST APIs, roster persistence, and concurrent request bursts, plus a GitHub Actions workflow (`.github/workflows/build-and-publish.yml`) running tests, linting the chart, and publishing Docker images and OCI Helm charts.

7. Tests & Project Documentation
- Build a comprehensive stdlib `unittest` suite (`tests/`) isolated via `tempfile.TemporaryDirectory` covering rules, SRD/supplement data integrity, `RandomTableHandler` & JSON `backgrounds_quirks` bundle loading/validation/notes, `class_familiars.py` `.py` hook eligibility/traditions/level-scaling, B/X caps, AD&D Hit Dice overrides, magic items, party mix, encounters, PDF stream & multi-page packet output, retainer/follower & optional companion-sheet toggles, `Select All` controls, JSON + SQLite concurrency, split ConfigMap/PVC storage, `/api/random_tables` & pooled API bursts, zero-`<script>` HTML checks, and packaging/Helm parity validation.
- Maintain `README.md` (project/CI overview linking all docs), `docs/APP-README.md` (application, API, persistence, Helm, and test docs), `docs/PROMPTS.md` (chronological prompts, decisions, and retrospective prompt blueprint), `docs/PLUGIN_ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/DEV_DIARY.md`, `docs/POSTMORTEM.md`, `docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md`, and `LICENSE.md`.
```

### Why This Prompt Works as an Example of Agentic Application Development

1. **Grounds Domain Logic in Authoritative Primary Sources:** Explicitly pointing the agent to the Basic Fantasy SRD (`https://bfsrd.opengamingnetwork.com/`), the Basic Fantasy Downloads archive (`https://basicfantasy.org/downloads.html`), and web research for classic B/X tables anchors every XP threshold, saving throw, Turn Undead row, spell list, magic item table, and encounter archetype in real tabletop rules rather than improvised placeholder data.
2. **Establishes Non-Negotiable Architectural Boundaries First:** By stating "Python 3.11 standard library only", "zero `<script>` tags", and "POST-Redirect-GET with `?sid=`", the prompt eliminates an entire class of speculative dependency sprawl (React state wrappers, ORMs, Prometheus client wheels, cookie banners) before a single file is written.
3. **Separates Domain Data from Engine Mechanics Early:** In this project's real history, class supplements were initially imagined as Python code before Prompt #6 refactored them into declarative JSON bundles with `JsonPluginFactory`, and Prompt #8 extended that same pattern to encounters. Specifying the generic factory pattern upfront prevents duplicated per-supplement code and makes B/X race-as-class and AD&D Hit Dice trivial data additions rather than invasive code rewrites.
4. **Captures Subtle Rule Interactions as Explicit Invariants:** Two real rules bugs surfaced naturally during iterative builds: B/X Dwarf/Halfling saving throw tables already included racial bonuses (causing double-subtraction unless `ignore_racial_save_bonuses` existed), and AD&D Hit Dice overrides (`d10`/`d12`) were silently clamped by Human's `max_hit_die: 8` unless `ignore_race_hd_cap` existed. Naming such invariants in a blueprint prompt ensures edge-case correctness on the first pass.
5. **Designs Infrastructure Around Deployment Topology Trade-Offs:** Rather than asking abstractly for "persistence and a Helm chart," the optimal prompt connects *how* storage behaves under different topologies—WAL-mode SQLite for single containers versus `os.replace` + `fcntl.flock` JSON files across `ReadWriteMany` Kubernetes PVCs, plus separating read-only ConfigMap paths (`BFRPG_DATA_DIR`) from writable PVC paths (`BFRPG_STORAGE_DIR`).
6. **Embeds Automated Self-Verification Loops:** Requiring isolated `unittest` coverage, live HTTP concurrency bursts, `/health` probes, and Helm test hooks gives the coding agent concrete pass/fail oracles it can execute iteratively without corrupting live data or skipping edge cases.
