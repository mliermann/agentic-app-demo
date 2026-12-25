# Developer Diary — Milestone 1.3: Core Variants, Guided Advancement & Offline Ink-Saver Print

**Milestone:** `v1.3` (`ROADMAP.md` Phase 1, sections 1.1–1.4)  
**Scope:** Unified Campaign House-Rules Toggles (`1.1`), Guided Character Advancement (`1.2`), Slot-Based Encumbrance & Coin Weight (`1.3`), and Offline-Safe Typography & Ink-Saver Print Theme (`1.4`).

---

## 1. Architectural Framing & Constraints

Implementing Milestone 1.3 meant weaving cross-cutting rule variants through the entire application stack—declarative data (`data/*.json`), core rules engine (`bfrpg/rules.py`), party builder (`bfrpg/party.py`), pure-Python HTML views (`bfrpg/templates.py`), pure-Python PDF canvas (`bfrpg/pdf.py`), multi-format exporters (`bfrpg/exporters.py`), and HTTP/REST routing (`server.py`)—while preserving four non-negotiable project invariants:

1. **Zero external runtime dependencies** (`dependencies = []` in `pyproject.toml`; pure Python 3.11+ stdlib only).
2. **Zero client-side JavaScript** (no `<script>` tags anywhere; all state changes go through `POST-Redirect-GET` `303` forms or explicit `GET` query parameters).
3. **Strict Kubernetes/Helm read-only vs. writable split** (`BFRPG_DATA_DIR` defaults must stay byte-identical inside `charts/bfrpg-folio/files/data/` while runtime character state lives cleanly under `BFRPG_STORAGE_DIR`).
4. **Backward compatibility** with legacy saved characters, persisted rosters, and older JSON/SQLite snapshots missing newly introduced fields.

Every design choice below reflects balancing OSR tabletop ergonomics against those four invariants.

---

## 2. Design Decisions & Trade-Offs

### 2.1 Consolidating Scattered House Rules via `resolve_house_rules()`

**Problem Observed During Audit:**  
Prior to `v1.3`, two optional rule flags already lived in character records (`max_hp_first` in UI edits and `strict_rules` initialized to `True` in `create_random_character()`), while others (`wis_mental_saves`, coin weight, Descending AC, encumbrance mode) existed only in notes or were absent. Leaving each toggle as a loose top-level character key risked schema drift across `create_random_character()`, `generate_party()`, manual edits, and legacy saved JSON.

**Design Decision:**  
- Added `"house_rule_defaults"` in `data/rules.json` as the single declarative baseline:
  `max_hp_first`, `reroll_hp_1s`, `wis_mental_saves`, `strict_rules`, `include_coin_weight`, `show_descending_ac`, `dac_base` (`19` or `20`), and `encumbrance_mode` (`"weight"` or `"slots"`).
- Implemented `resolve_house_rules(char, game, overrides)` and `apply_house_rules(char, updates, game)` in `bfrpg/rules.py`.
- Resolution follows a deterministic four-layer cascade:
  `Python fallback constants -> data/rules.json defaults -> legacy top-level flags (max_hp_first, strict_rules) -> char["house_rules"] -> explicit per-request overrides`.
- Writes mirror `max_hp_first` and `strict_rules` back to the legacy top-level keys so older callers/tests reading `char["max_hp_first"]` continue working without migration scripts.

**Trade-off Considered (Explicit Checkboxes vs. Partial Patching in Zero-JS Forms):**  
In plain HTML forms without JavaScript, unchecked `<input type="checkbox">` fields are *omitted* from the `application/x-www-form-urlencoded` body. That creates a subtle collision between:
1. Forms that own a complete house-rule panel (`/action/update_house_rules`, `/action/generate_party`), where an omitted checkbox means *"the user unchecked it (`False`)"*, and
2. Quick-action forms on another part of the page (`/action/randomize_character` in the preview rail or sheet toolbar), where an omitted checkbox means *"do not clobber the user's saved campaign house rules"*.

Splitting form parsing by route intent solved this cleanly: `/action/update_house_rules` and `/action/generate_party` treat the checkbox set as authoritative, while `/action/randomize_character` inherits `resolve_house_rules(char, GAME)` and propagates `house_rules` into the newly rolled adventurer.

---

### 2.2 Strict Rules Enforcement vs. Relaxed Advisory Mode

**Decision:**  
Previously, `char["strict_rules"] = True` was purely cosmetic: invalid race/class picks or restricted gear always rendered yellow warnings without stopping the change. With Milestone 1.3:
- `validate_race_class(char, race, cls_data, strict_rules=...)` returns both `issues` (populated when `strict=True`, causing `valid=False`) and `advisories` (prefixed with `[Relaxed]`, keeping `valid=True` when `strict=False`).
- Server POST handlers `/action/update_race_class`, `/action/update_armor`, and `/action/add_weapon` enforce `strict_rules` at mutation time with `kind="warn"` redirect notices explaining why a transition was blocked and pointing to the Campaign House Rules toggle.

**Edge Case Caught During Design:**  
When checking `strict_rules` inside `/action/add_weapon` or `/action/update_armor`, evaluating the *entire* character equipment load could falsely trap a player: if someone disabled `strict_rules`, equipped plate armor on a Magic-User, re-enabled `strict_rules`, and later tried adding a legal Dagger, checking full-character warnings would block the legal Dagger! Instead, `/action/update_armor` validates `{armor_id, shield_id}` independently of weapons, and `/action/add_weapon` validates the newly added weapon independently of legacy armor.

---

### 2.3 Guided Character Advancement (`advance_character_level` & Single-Step Undo)

**Problem Solved:**  
Changing `level` directly inside Section 3 previously either filled missing dice with flat averages (`hd // 2 + 1`) on compute or forced a complete HP re-roll across all levels.

**Design Decision:**  
Implemented `advance_character_level(char, game, rng, target_level=None)` and `revert_character_level(char, game)` with three key properties:
1. **Immutable Prior History:** Advancing from Level $N$ to $N+1$ preserves existing `hp_rolls[:min(N, 9)]` verbatim and only rolls 1 new die on $1..d_{HD}$ (honoring `reroll_hp_1s`, or Level 1 `max_hp_first` if backfilled) for Levels $2..9$, switching to flat `hp_after_9` (without CON modifier, matching BFRPG core rules) at Level $10+$.
2. **Automatic Threshold & Spell Progression:** If `char["xp"]` is below the new level's minimum XP from `classes/*.json`, XP advances automatically to the threshold. Newly unlocked spell levels or expanded Level-1+ spellbooks are populated deterministically (prioritizing foundational spells like *Read Magic* when needed), and milestones (`Retainers eligible at Level 2+`, `Stronghold Followers at Level 9+`, newly unlocked spell tiers) surface directly in the redirect banner.
3. **Auditable Revert (`progression_log`):** Each step records `{from_level, to_level, prev_xp, roll, hp_delta, hp_after, spells_added, milestones}` (capped to the last 25 entries). `revert_character_level()` pops the matching top entry, restores `prev_xp`, trims the appended HP die, removes only `spells_added`, and clamps retainers/followers if the character drops below Level 2 or Level 9—allowing confident experimentation without losing manual edits.

---

### 2.4 Dual Encumbrance Model (Weight in `lbs` vs. Knave/OSE Slots) & Coin Weight

**Design Decision:**  
Added slot metadata directly onto `data/equipment.json` (`"slots"` on armor, shields, weapons, and gear) alongside default rules in `data/rules.json`:
- `coins_per_lb = 10` (standard BFRPG 10 gp/lb when `include_coin_weight` is enabled),
- `coins_per_slot = 100` (`ceil(remaining_gp / 100)` when both `slots` mode and `include_coin_weight` are enabled),
- `slots_light_base = 10`, `slots_heavy_base = 16`, `slots_per_str_mod = 2`, floored at a minimum of `6` light slots so low-STR characters (`STR 3` -> `-3`) remain viable without zero-capacity deadlocks.
- `_item_slots(item, kind)` falls back cleanly via heuristic inference (`heavy/large = 2`, `standard = 1`, `backpack/tiny zero-weight = 0`) so any third-party custom JSON weapon, armor, or plugin item without an explicit `"slots"` field still works seamlessly.

Movement (`move_ft`) and tier labels (`Light Load` / `Heavy Load` / `Overloaded`) branch cleanly inside `compute_sheet()` based on `encumbrance_mode`, while both weight metrics (`total_weight`, `coin_weight`) and slot metrics (`total_slots`, `slots_light`, `slots_heavy`) remain available in JSON exporters and API responses so downstream tools can inspect either model.

---

### 2.5 Descending AC & Optional WIS Mental Saves Math

- **Descending AC (DAC):** Classic B/X & OSE tables frequently map Ascending AC (`AAC`) via either `19 - AAC` (classic Moldvay B/X where unarmored AC 11 = DAC 8 or AD&D-style 20-base where AC 11 = DAC 9) or `20 - AAC` (BFRPG `Attack Bonus + target_AAC >= 20` equivalence). Rather than hardcoding one convention, `dac_base` accepts `19` or `20` and displays `AAC [DAC]` across the preview rail, printable sheets, text exports, and PDF sheets whenever `show_descending_ac` is active.
- **WIS Mental Saves:** Enabled via `wis_mental_saves`, `compute_sheet()` applies `mods["WIS"]` alongside racial save bonuses solely to `"magic_wands"` and `"spells"`, clamped to a minimum target of `2` (never making a roll auto-succeed on a natural 1), and annotates both bonuses distinctly (`+2R, +1W`).

---

### 2.6 Offline-Safe Typography & Ink-Saver Print Mode

**Offline Typography (`BFRPG_ENABLE_WEB_FONTS`):**  
Previously, every rendered HTML response emitted `<link href="https://fonts.googleapis.com/...">`, causing browser stalls in air-gapped Docker/Kubernetes deployments. `templates._web_fonts_links()` now returns `""` by default and only emits the Google Fonts `<link>` tags when `BFRPG_ENABLE_WEB_FONTS=1`, falling back to crisp system serif/monospace font stacks (`Georgia, 'Liberation Serif', serif` and `ui-monospace, 'IBM Plex Mono', monospace`).

**Pure-B&W Ink-Saver Mode (`?print_mode=ink_saver`):**  
Implemented symmetrically across both CSS/HTML and the raw PDF 1.4 generator (`bfrpg/pdf.py`):
- **HTML/CSS:** `<body class="ink-saver">` resets parchment surfaces (`--bg`, `--paper`, `--paper-2`) to `#FFFFFF`, strips box shadows and cream background fills, converts colored pills/accents to crisp monochrome hairlines, and sets `.ink-hide { display: none !important; }` (while omitting crest/banner `<img>` tags on standalone/ink-saver exports).
- **PDF 1.4 Vector Canvas (`_PdfCanvas(ink_saver=True)`):** Instead of sprinkling `if ink_saver:` branches across every coordinate call in `pdf.py`, `_PdfCanvas` owns semantic palette attributes (`clr_accent`, `clr_ink`, `clr_muted`, `clr_border`, `clr_fill_box`, `clr_fill_tint`, `clr_fill_alt`). In ink-saver mode, box fills become `None` (no `rg ... re f` background rectangles emitted at all—zero toner coverage on tables/boxes) and crimson rules/headers become pure black `(0.0, 0.0, 0.0)`.

---

## 3. Verification & Lessons Learned

- **Parity Guard Saved Silent Helm Drift:** Syncing `data/{rules,equipment}.json` immediately to `charts/bfrpg-folio/files/data/` ensured the existing `test_chart_json_files_match_live_data_directory` contract remained green.
- **Python 3.11 f-String Quoting:** Reusing single quotes inside nested f-strings fails pre-3.12 Python parsers; pre-computing conditional suffixes outside `f"""..."""` templates keeps HTML rendering clean under Python 3.11 CI runtimes.
- **End-to-End Parity Across 5 Export Formats:** Keeping `?print_mode=ink_saver`, `[DAC X]`, slot totals, and WIS save breakdowns consistent across Web UI, `/sheet`, PDF, Text, CSV, and REST JSON prevents discrepancies when GMs print packets from saved rosters while players inspect the live JSON API.

---

# Developer Diary — Milestone 1.4 (In Progress): Funnel Play, Race Supplements & Quasi-Classes

**Milestone:** `v1.4` (`ROADMAP.md` Phase 2; `ADR-0001` PR 2.1 & `ADR-0002` PR 2.2)  
**Scope:** Level-0 Funnel Play (`2.1`), Optional Race Supplement Bundles, Level-0/Language/Link Stability Fixes, and Declarative Quasi-Classes Overlay (`2.2`).

---

## 4. ADR-0001 & PR 2.1 — Level-0 Funnel Generator & 4-Up Peon Sheets

### 4.1 Design & Implementation Decisions
- **ADR Planning First (`docs/ADR-0001-milestone-1.4-supplements-and-funnel-play.md`):** Broke Milestone 1.4 into four discrete PRs (2.1 Funnel Play, 2.2 Quasi-Classes, 2.3 Mechanical Backgrounds & Cantrips, 2.4 Point-Buy / Gold Shop / Monsters-as-PCs) so each variant could be reviewed and shipped safely without breaking core invariants.
- **Occupation Table (`data/random_tables/funnel_occupations.json`):** Implemented via the existing `RandomTableHandler` with `purpose: "funnel_occupation"` so tradesfolk occupations, improvised weapons, trade gear, and pocket change stay 100% declarative JSON and **never** leak onto Level-1+ characters.
- **Level-0 Math (`bfrpg/rules.py`):**
  - Enabled `level = 0` (`is_peon`) in `create_random_character()` and `compute_sheet()`: `1d4 + CON mod` HP (floor 1), Attack Bonus `+0`, Normal Man saves (`17`), no class features, spell slots, thief skills, turn undead, magic items, or retainers/followers.
  - Added `graduate_funnel_character(char, target_class_id, game, rng)` to promote a surviving peon to Level 1 while preserving ability scores, occupation history (`plugin_data["funnel_occupations"]`), and recording a `0 -> 1` entry in `progression_log` (honoring `strict_rules`, `reroll_hp_1s`, and assigning starter spells for casters).
- **4-Up Compact Print Grid & Party Flow (`bfrpg/party.py`, `bfrpg/pdf.py`, `bfrpg/templates.py`, `server.py`):**
  - Added `generate_funnel_squad()` and `build_funnel_bundle()`, `/api/funnel` (`GET`/`POST`), `/action/generate_funnel`, `/action/graduate_peon`, and 4-up quarter-page PDF/HTML printouts (`2 x 2` on US Letter, standard and ink-saver).

### 4.2 Race Supplement Bundles & Stability Fixes
- **Official BFRPG Race Supplements (disabled by default):** Added `plugins/supplement_dokkalfar/` (`dokkalfar`), `plugins/supplement_half_humans/` (`half_elf`, `half_ogre`, `half_orc`), and `plugins/supplement_new_races/` (`bisren`, `canein`, `chelonian`, `faun`, `phaerim`), with racial `hit_die_step` support wired into `effective_hit_die()` so stepped Hit Dice (e.g., Half-Ogre/Bisren Fighter `d10`, Phaerim Fighter `d6` / Magic-User `d3`) work purely from JSON.
- **Level-0 Generator Regressions Fixed:** Ensured `/action/update_identity`, `/action/randomize_character`, `/action/random_name`, `/action/update_house_rules`, `/action/roll_hp`, `/action/update_race_class`, and `advance_character_level()` handle Level-0 peons cleanly (`1d4` HP, Level 0 -> Level 1 graduation rather than skipping to Level 2, clean warning on `level_down`).
- **Bonus Languages Retention & Display Fixed:** Normalized duplicate/innate entries case-insensitively in `bfrpg/rules.py` (`"Orcish"` -> `"Orc"` in `half_orc.json`), exposed `bonus_languages_active` / `bonus_languages_inactive`, prevented silent truncation in `/action/update_languages`, added `clear_inactive=1`, disabled language checkboxes at `INT < 13`, and surfaced active/open/inactive bonus languages in the live preview rail.
- **Broken Encounters Link Fixed:** Corrected the `Manage Encounter Plugins` link on `/encounters` from `/extensions{sid_q}` to `/extensions?sid={sid_q}` with a regression test.

---

## 5. ADR-0002 & PR 2.2 — Declarative Quasi-Classes Overlay (`quasi_classes/*.json`)

### 5.1 Design Refinement & User Review Decisions
Drafting `docs/ADR-0002-pr-2.2-quasi-classes.md` caught two design risks before any code was written:
1. **Double-Penalty XP Bug Avoided:** `ADR-0001` originally suggested adjusting both `xp_pct` and `xp_next`, which would compound penalties (`0.90 / 1.10 ≈ 0.818x` effective progression). Approved **Option A** keeps `xp_pct` strictly for *earned XP bonuses/penalties* (Race + Prime Requisite, including Half-Human `+5%`), while flat `xp_surcharge_pct` inflates `xp_next = int(round(base_xp_next * (1.0 + xp_surcharge_pct / 100.0)))` separately.
2. **Duplicate Barbarian Avoided:** Because `plugins/supplement_barbarian/` already exists as a standalone class plugin, the approved curated roster includes **7 overlays** (**Archer, Bard, Holy, Militia, Mystic, Scout, Swashbuckler**) and omits **Barbarian**.

All six ADR-0002 review decisions were locked in:
- Combined curated 7-overlay bundle (`plugins/supplement_quasi_classes/`, disabled by default).
- Option A flat `xp_surcharge_pct` on `xp_next` (no `xp_surcharge_tiers` in PR 2.2).
- Stacking preserved cleanly between `xp_pct` and `xp_surcharge_pct`.
- `strict_rules=True` blocks ineligible quasi-classes (`allowed_base_classes`, `ability_min`, `ability_max`, Level-0 peon); `strict_rules=False` permits with `[Relaxed]` advisories.
- `/extensions` provides **read-only discovery** (table for loaded overlays from `plugins/<id>/quasi_classes/*.json` and optional `custom_data/quasi_classes/*.json`, with no CRUD UI or save/delete methods).
- Quasi-class selection restricted to the standard Character Sheet editor post-graduation (disabled on Level-0 peons, omitted from the Level-0 graduation form, defaulting to `None` in random/funnel generation).

### 5.2 Stack Changes & Verification
- **`bfrpg/plugins.py` & `bfrpg/data_loader.py`:** Added `validate_quasi_class_def()`, `PluginRegistry.quasi_classes`, `JsonPluginFactory` discovery of `quasi_classes/*.json`, `provides_summary()` reporting (`"7 quasi-classes"`), and read-only loading of optional `custom_data/quasi_classes/*.json`.
- **`bfrpg/rules.py`:** Added `validate_quasi_class()`, extended `check_equipment_restrictions()` for `allowed_armor_additions`, `allow_shield`, and `bonus_weapons` (always keeping racial `no_large_weapons`), updated `compute_sheet()` with Option A `xp_next` math and non-blocking missing-plugin advisory fallback (`quasi_class_missing_id`).
- **`server.py`, `bfrpg/templates.py`, `bfrpg/exporters.py`, `bfrpg/pdf.py`, `bfrpg/metrics.py`:** Added `quasi_classes` to `/api/options`, validated `quasi_class_id` in `/api/character` and `/action/update_race_class`, passed active quasi-class into armor/weapon checks, added conditional `_render_quasi_class_selector()` and read-only `_render_extensions_quasi_classes_table()`, updated JSON/Text/CSV (`Quasi_Class`, `XP_Surcharge_Pct`)/Party/PDF outputs, and added the `bfrpg_loaded_quasi_classes` Prometheus gauge.
- **Verification:** Expanded `test_plugins_and_data.py`, `test_rules.py`, `test_exporters_and_storage.py`, and `test_server_api.py` — **101/101 tests passing**, clean build and lint, zero `<script>` tags, zero external dependencies.

### 5.3 Lessons Learned
- **Split-Storage Path Discipline in Tests:** `GameData(work)` defaults `custom_quasi_classes_dir` to `data/quasi_classes`, whereas split deployments (`storage_dir=...`) mount `custom_data/quasi_classes`. Tests should explicitly exercise `storage_dir` when validating Kubernetes PVC overlay paths.
- **Conditional UI Keeps Core Flows Clean:** Hiding the quasi-class selector and `/extensions` table when no quasi-class plugin is enabled ensures default BFRPG character creation has zero visual clutter.
- **ADR Checkpoints Pay Off:** Resolving the XP double-penalty math, Barbarian overlap, `/extensions` CRUD scope, and post-graduation placement in `ADR-0002` before coding eliminated rework during PR 2.2 implementation.

