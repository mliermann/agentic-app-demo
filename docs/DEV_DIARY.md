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
