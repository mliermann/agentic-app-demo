# Postmortem & Case Study: Agentic Development of Text-Documented Business Rules and Logic

**Project:** Basic Fantasy Folio (Basic Fantasy RPG / OSR Character & Party Generator)  
**Scope:** Retrospective analysis of the agentic development lifecycle across 21 iterative prompts (Prompts #1–#21), evaluating successes, architectural friction points, and lessons learned for building software driven by textual SRDs and tabletop rules documents rather than pre-written formulae or proprietary APIs.

---

## 1. Executive Summary

Basic Fantasy Folio was conceived as an end-to-end testbed for agentic software engineering: taking complex, highly nuanced tabletop roleplaying game (TTRPG) business rules—documented entirely as human-readable text on the **Basic Fantasy SRD** and official **Basic Fantasy Downloads** supplement archive—and translating them into a robust, scalable, zero-dependency, containerized, and Kubernetes-ready web application and REST API.

Over 21 progressive feature prompts, the application evolved from a simple local character attribute roller into a multi-class supplement engine, B/X race-as-class ruleset, level-scaled magic item roller, human/encounter generator, persistent JSON/SQLite storage service, Prometheus metrics exporter, pure-Python PDF 1.4 canvas engine, and multi-replica Helm chart. 

This postmortem analyzes what worked exceptionally well, where architectural and prompt design fell short, and what principles should guide future agentic projects implementing complex domain logic documented as text.

---

## 2. What Went Well (Successes)

### 2.1 Zero-Dependency Python Standard Library Architecture
- **Decision:** Committing strictly to Python 3.11+ standard library modules (`dependencies = []` in `pyproject.toml`) eliminated third-party package vulnerabilities, complex build steps, and version drift.
- **Impact:** The application boots instantly, packages cleanly into a lightweight non-root `uv` container, and runs reliably in any environment from local air-gapped developer laptops to high-security Kubernetes clusters.

### 2.2 Declarative JSON First, Procedural Code Second
- **Decision:** Rather than hardcoding supplement classes (`assassin`, `barbarian`, `druid`, `necromancer`, `rangers_paladins`) or random encounter tables into Python modules, we implemented a generic `JsonPluginFactory` (`bfrpg/plugins.py`) and `RandomTableHandler` (`bfrpg/random_tables.py`) driven by declarative JSON bundles under `data/` and `plugins/`.
- **Impact:** Adding new races, classes, rule supplements, and extensible random tables (such as `backgrounds_quirks` and `pocket_curiosities`) became pure data authoring tasks, keeping the core engine (`rules.py`) clean and extensible without custom code per supplement.

### 2.3 Pure-Python Vector PDF Engine & Server-Rendered HTML Forms
- **Decision:** Rejecting client-side JavaScript (`<script>` tags forbidden) and third-party PDF binaries in favor of server-side `POST-Redirect-GET` `303` forms and a custom pure-Python stdlib PDF 1.4 generator (`bfrpg/pdf.py`).
- **Impact:** The UI works flawlessly inside sandboxed iframe previews, browser extensions, and curl scripts. The PDF engine produces precise multi-page US Letter character sheets and party packets with vector tables, pagination, and ink-saver B&W print modes without relying on external browser print rendering.

### 2.4 Isolated Unit Testing Suite (84 Passing Tests)
- **Decision:** Maintaining a comprehensive `unittest` suite (`tests/`) where every write-path test (`Storage`, custom CRUD, plugin config toggles) operates inside a `tempfile.TemporaryDirectory`.
- **Impact:** Catching subtle rules regressions—such as B/X saving throw bonuses, post-9th-level flat HP calculations, slot encumbrance limits, and multi-format exporter parity—takes less than 3 seconds (`python3 -m unittest discover -s tests -v`).

### 2.5 Flexible Storage Backends & Kubernetes Readiness
- **Decision:** Providing dual storage backends (`BFRPG_STORAGE_BACKEND=sqlite` for single-container speed vs. `json` with `os.replace` + `fcntl.flock` for RWX multi-replica shared storage), separating read-only `BFRPG_DATA_DIR` from writable `BFRPG_STORAGE_DIR`, and delivering a complete Helm v2 chart (`charts/bfrpg-folio/`) with tests.
- **Impact:** The application transitions seamlessly from a standalone Python command (`python3 server.py`) to an enterprise multi-pod Kubernetes deployment with zero code changes.

---

## 3. What Did Not Go Well / Challenges Faced

### 3.1 Incremental Refactoring Debt (Evolving Architecture Across Prompts)
- **Challenge:** Because features were requested incrementally (e.g., Prompt #1 requested general expansion; Prompt #3 added supplements as initial Python files; Prompt #6 refactored them to declarative JSON; Prompt #20 refactored `backgrounds_quirks` from Python to `RandomTableHandler`), early architectural abstractions were necessarily incomplete and required major restructuring.
- **Root Cause:** In agentic development without an exhaustive upfront specification, the agent naturally builds the simplest immediate solution for prompt $N$, only to refactor it when prompt $N+k$ introduces broader generalization requirements.

### 3.2 Non-Orthogonality of Rulesets (Hidden Domain Interactions)
- **Challenge:** Combining core BFRPG rules with B/X race-as-class and AD&D Hit Dice overrides exposed silent logic bugs. For example:
  - B/X Dwarf and Halfling saving throw tables already incorporate racial bonuses, leading to double-subtraction when combined with core BFRPG racial save modifiers (requiring `ignore_racial_save_bonuses: true`).
  - Human race max hit dice (`max_hit_die: 8`) silently clamped AD&D `d10` Fighters and `d12` Barbarians back down to `d8` until `ignore_race_hd_cap: true` was introduced.
- **Root Cause:** Text-documented rulesets often contain implicit domain preconditions that do not compose cleanly unless explicit override precedence flags are modeled in the data schema from the start.

### 3.3 Zero-JS Form State Management & Checkbox Omission
- **Challenge:** In standard HTML forms without JavaScript, unchecked checkboxes are completely omitted from the HTTP POST body. This caused bugs where updating a quick action inadvertently cleared saved campaign house rules because omitted checkboxes were interpreted as `False` rather than inherited.
- **Root Cause:** Designing stateless server-side forms requires distinct parsing strategies for forms representing *full configuration state* (`/action/update_house_rules`) versus *quick action triggers* (`/action/randomize_character`).

### 3.4 Multi-Format Feature Slicing Overhead
- **Challenge:** When Prompt #17 added retainers and stronghold followers, and Prompt #18 required an optional companion sheet, every new character sub-entity had to be implemented simultaneously across 5 distinct export formats (PDF vector canvas, Printable HTML, JSON REST payload, Plain Text, and CSV columns) plus Party and Saved Roster packets.
- **Root Cause:** Building features vertically (UI -> backend -> 1 format) rather than horizontally (UI -> backend -> all export formats) resulted in repeated touch-ups across `exporters.py`, `pdf.py`, `templates.py`, and `server.py`.

---

## 4. Best Practices Case Study: Agentic Development of Text-Documented Business Rules

Based on the lived experience of building Basic Fantasy Folio, we propose the following **Agentic Development Playbook** for applications driven by text-documented business logic:

### Principle 1: Ground the Agent in Authoritative Primary Sources Upfront
* **Anti-Pattern:** Telling the agent *"Build a D&D character generator with some classes and rules."* The agent will invent plausible-looking stats, XP tables, and magic items that deviate from official SRDs.
* **Best Practice:** Provide precise source URLs (e.g., SRD links, official supplement archives) in the opening prompt and require the agent to consult them as canonical constraints.

### Principle 2: Model Business Rules as Declarative Data Before Writing Engine Code
* **Anti-Pattern:** Hardcoding domain variants (classes, spells, item tables) into executable code modules.
* **Best Practice:** Force the agent to design schema-validated JSON data formats (`data/` or `plugins/`) and generic factory/interpreter engines first. When rules change or supplements are added, the agent edits data rather than refactoring code.

### Principle 3: Enforce Horizontal Feature Slicing Across All Output Interfaces
* **Anti-Pattern:** Implementing a feature only in the web UI, leaving exports and API serialization for later prompts.
* **Best Practice:** Require every domain entity or sub-feature to define its data schema, REST API representation, UI controls, and *all* export formats (PDF, HTML, JSON, Text, CSV) in the same implementation iteration.

### Principle 4: Anticipate Cross-Ruleset Interactions and Override Precedence
* **Anti-Pattern:** Assuming different sourcebooks or optional rulesets share identical precedence hierarchies.
* **Best Practice:** Explicitly instruct the agent to model override flags (`ignore_racial_save_bonuses`, `ignore_race_hd_cap`, `strict_rules`) into core calculation pipelines so variant rules compose safely without edge-case corruption.

### Principle 5: Couple Code Changes with Automated Stdlib Tests and Helm Parity
* **Anti-Pattern:** Relying solely on manual browser inspection or visual verification.
* **Best Practice:** Require the agent to write robust standard-library unit tests (`unittest`) isolated in temporary directories, run them automatically (`compile_applet`, `unittest`), and maintain data parity files (e.g., Helm chart file sync) on every build pass.
