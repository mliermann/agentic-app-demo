# ADR 0001: Milestone 1.4 Implementation Plan — Supplements, Level-0 Funnel Play, Quasi-Classes, Cantrips & Point-Buy

* **Status:** Proposed / Under Review
* **Date:** 2026-12-24
* **Milestone:** v1.4 (`docs/ROADMAP.md` Phase 2, sections 2.1–2.4)
* **Author:** Engineering Team

---

## 1. Context & Background

Basic Fantasy Folio has successfully implemented Milestone 1.3 (`v1.3`), delivering unified campaign house rules, guided character advancement (`+1 Level` / Undo), slot-based encumbrance, coin weight, offline-safe typography, and ink-saver print modes. 

Reviewing Phase 2 of `docs/ROADMAP.md` (**Milestone 1.4**), our objective is to introduce advanced OSR and official Basic Fantasy supplement mechanics:
1. **Level-0 "Funnel" Play & 4-Up Peon Sheets:** DCC/OSR-inspired peasant funnels where players roll 4 disposable Level-0 commoners with randomized occupations, improvised weapons, 1d4 HP, Normal Man saves, and a 4-up compact grid sheet with a survivor promotion ("Graduate to Level 1") button.
2. **Declarative Quasi-Classes Overlay (`quasi_classes/*.json`):** Layering orthogonal archetypes (*Archer*, *Scout*, *Swashbuckler*, *Mystic*) onto any base class with an XP% surcharge and feature modifications.
3. **Mechanical Backgrounds / Secondary Skills & 0-Level Cantrips:** Adding optional mechanical check bonuses (`+5` or `2-in-6`) to background random tables and supporting Level-0 spells (Cantrips/Orisons) in spell slot calculations and spellbook references.
4. **Point-Buy Ability Methods, Interactive Gold Shop & Monsters-as-PCs Schema:** Supporting OSR flat point-buy allocations, item-by-item gold purchasing/selling ledgers (`POST /action/buy_item`), and expanded race schemas (`natural_ac`, `natural_attacks`, `ecl_offset`) for *Monsters as Player Characters*.

Per user instructions, **this ADR plans the architecture and design decisions for Milestone 1.4 without writing implementation code yet.**

---

## 2. Architectural Decisions & Detailed Design

### 2.1 Level-0 "Funnel" Generator & 4-Up Peon Grid
- **Data Model (`data/random_tables/funnel_occupations.json`):**
  - Implemented as an extensible JSON random table via `RandomTableHandler` with `purpose: "funnel_occupation"`.
  - Entries define occupation title, improvised weapon (e.g., `Pitchfork 1d6`, `Cleaver 1d4`, `Sling`), starting trade gear, and copper/silver coin bundles (`[[1d4]]` cp).
- **Rules Engine (`bfrpg/rules.py`):**
  - Allow `level = 0` in `compute_sheet()` and `create_random_character(..., level=0)`.
  - Level-0 character math: `1d4 + CON mod` HP (minimum 1), Attack Bonus `+0`, Saving Throws set to `Normal Man` baseline (`17`), no class special abilities or spell slots, and a specialized `graduate_funnel_character(char, target_class_id, game, rng)` function that promotes a surviving peon to Level 1 while preserving their remaining attributes, gear, and background history.
- **Exporters & Templates (`bfrpg/templates.py`, `bfrpg/pdf.py`, `server.py`):**
  - Add **Funnel Squad (4 Peons)** mode on `/party` and `/api/funnel`.
  - Render a dedicated **4-Up Compact Grid** sheet layout (`2 x 2` quarter-page character cards on a single US Letter/A4 page) optimized for printing 4 peons per player.

### 2.2 Declarative Quasi-Classes Overlay (`quasi_classes/*.json`)
- **Plugin Architecture (`bfrpg/plugins.py`, `bfrpg/data_loader.py`):**
  - Extend `JsonPluginFactory` and `PluginRegistry` to discover and validate `quasi_classes/*.json` files within plugin bundles (`plugins/<bundle_id>/quasi_classes/*.json`).
  - Schema: `id`, `name`, `allowed_base_classes`, `xp_surcharge_pct`, `bonus_weapons`, `allowed_armor_additions`, `features`, and `ability_min` prerequisites.
- **Rules Integration (`bfrpg/rules.py`):**
  - Add an optional `"quasi_class_id"` key to character state.
  - `compute_sheet()` merges quasi-class restrictions, features, and `xp_surcharge_pct` into the character sheet, adjusting `xp_pct` (adding the surcharge penalty) and augmenting allowed gear without duplicating base class tables.

### 2.3 Mechanical Backgrounds / Secondary Skills & 0-Level Cantrips
- **Random Tables (`bfrpg/random_tables.py`):**
  - Extend `RandomTableHandler` schema to support optional `"mechanical_effect"` or `"skill_bonus"` metadata on table entries (e.g., `+5 bonus on tracking or wilderness survival checks`).
  - Render these in a highlighted **Secondary Skills & Specialties** box on character sheets and text/PDF exports.
- **Cantrips / Orisons (`bfrpg/rules.py`, `data/spells.json`):**
  - Extend `get_spell_slots()` and `data/spells.json` schema to recognize spell level `"0"` (Cantrips / Orisons).
  - Unlock 0-level spell slots for arcane/divine casters via toggleable supplement bundles (e.g., `plugins/supplement_cantrips/`), displaying prepared cantrips on spell reference sheets.

### 2.4 Point-Buy Ability Methods, Interactive Gold Shop & Monsters-as-PCs Schema
- **Point-Buy Attribute Methods (`bfrpg/rules.py`, `data/rules.json`):**
  - Add `point_buy_osr` (baseline `10`s across all abilities with `8` discretionary build points, max score `16`) and `point_buy_standard` (`27-pt point-buy allocation matrix`).
  - Zero-JS `+1 / -1` increment/decrement buttons in the ability score editor when point-buy method is selected.
- **Interactive Gold Shop Ledger (`server.py`, `bfrpg/templates.py`):**
  - Add `POST /action/buy_item` and `POST /action/sell_item` allowing players to purchase weapons, armor, and gear piece-by-piece against their remaining `gp` budget and encumbrance limits.
- **Monsters as Player Characters (`bfrpg/data_loader.py`, `bfrpg/rules.py`):**
  - Extend race JSON schema with optional `hit_die_override`, `natural_ac`, `natural_attacks` (e.g., `Bite 1d6`), and `ecl_offset` (Experience Level Adjustment) so monster races (Goblin, Kobold, Bugbear, Minotaur/Bisren) function as playable character races entirely from JSON.

---

## 3. Consequences & Trade-Offs

- **Pros:**
  - Dramatically broadens tabletop rules coverage (funnel play, tactical quasi-classes, mechanical backgrounds, cantrips, point-buy, gold economy, and monster PCs) while strictly preserving the zero-dependency Python stdlib and zero-JS invariants.
  - Maintains clean separation between core engine code (`bfrpg/rules.py`) and declarative expansion packs (`plugins/`).
- **Cons / Risks:**
  - Expanding character JSON schema (`quasi_class_id`, `funnel_stats`, gold ledger) increases state serialization footprint, requiring robust default fallbacks for older saved characters and API clients.

---

## 4. Implementation & Verification Roadmap

When implementation is authorized, work will proceed in four discrete PRs matching roadmap sections 2.1–2.4:
1. **PR 2.1:** Level-0 Funnel Generator, Normal Man saves, graduation workflow, and 4-up peon PDF/HTML grid.
2. **PR 2.2:** Declarative Quasi-Classes factory, schema validation, and XP surcharge math.
3. **PR 2.3:** Mechanical background skill bonuses and Level-0 cantrips schema/slots support.
4. **PR 2.4:** Point-buy rolling methods, interactive gold purchase/sale ledger, and monster-as-PC race schema extensions.
5. **Verification Gate:** Expand `test_rules.py`, `test_plugins_and_data.py`, and `test_server_api.py` to cover all new variant mechanics.
