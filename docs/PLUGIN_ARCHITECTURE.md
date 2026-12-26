# Basic Fantasy Folio — Plugin System Architecture & Guide

Basic Fantasy Folio separates **core SRD data** (`data/`) from **optional supplements and extensions** (`plugins/`). Content supplements—races, classes, spells, encounters, extensible random tables (character backgrounds, trinkets, encounter hooks), starter packs, weapons, gear, and rolling methods—are defined purely as **declarative JSON files** matching the standard schemas and instantiated through `JsonPluginFactory` and `RandomTableHandler`. Python hook files (`plugins/*.py`) remain supported as an optional escape hatch for bespoke runtime callbacks.

---

## 1. Architecture Overview

```
data/
  rules.json              Core ability mods, saves, encumbrance, roll methods
  equipment.json          Base armor, shields, weapons, gear, starter packs
  spells.json             Core Magic-User & Cleric spells (Levels 1–6)
  names.json              Race-specific random name pools
  races/*.json            Core SRD races (Human, Dwarf, Elf, Halfling)
  classes/*.json          Core SRD classes (Fighter, Cleric, MU, Thief, multi)
  encounters/*.json       Core human & humanoid encounter tables
  random_tables/*.json    Core or custom extensible JSON random tables
  plugins_config.json     Toggle state: { "enabled_plugins": [...] }

plugins/
  <bundle_id>/            Declarative JSON supplement bundle (zero Python!)
    plugin.json           Required manifest
    classes/*.json        Optional class definitions (same schema as data/classes/)
    quasi_classes/*.json  Optional quasi-class overlay definitions (ADR-0002)
    races/*.json          Optional race definitions (same schema as data/races/)
    encounters/*.json     Optional encounter definitions (same schema as data/encounters/)
    random_tables/*.json  Optional random table sets handled by RandomTableHandler
    random_tables.json    Optional JSON array of random table sets
    hit_dice_overrides.json Optional {class_id: hit_die_int} overrides (disables race HD cap)
    cantrip_slots.json    Optional 0-level cantrip/orison slot tables (ADR-0003)
    spells.json           Optional spellbooks keyed by spell_type -> level -> list
    starter_packs.json    Optional starter packs keyed by class_id
    weapons.json          Optional array of extra weapon definitions
    gear.json             Optional array of extra gear definitions
    roll_methods.json     Optional array of extra ability-roll method definitions
  <hook_id>.py            Optional Python hook plugin (e.g. class_familiars.py) for dynamic rules/callbacks
```

Custom editable spell list overlays live under `BFRPG_STORAGE_DIR/custom_data/spells/` in split-storage deployments (or `data/custom_spells/` when storage and data directories coincide) and layer over `data/spells.json` and plugin spell lists without mutating read-only files.

### Runtime Loading Pipeline

```
discover_and_load_plugins(plugins_dir, config_path)
  │
  ├── Reads enabled IDs from data/plugins_config.json
  │
  ├── Scans plugins/<dir>/plugin.json
  │     └── JsonPluginFactory.from_directory(dir)
  │           ├── Validates manifest & safe paths
  │           ├── Loads races/*.json, classes/*.json, encounters/*.json
  │           ├── Loads & validates random_tables/*.json and random_tables.json
  │           │   via RandomTableHandler
  │           ├── Loads optional spells.json, starter_packs.json,
  │           │   weapons.json, gear.json, roll_methods.json
  │           └── Returns JsonSupplementPlugin instance
  │                 └── If enabled -> plugin.register(registry)
  │                       └── Random tables with include_in_notes=true auto-bind
  │                           to background_rollers + note_hooks
  │
  └── Scans plugins/*.py  (skipping filenames beginning with "_")
        └── Loads module with importlib, reads PLUGIN_INFO
              └── If enabled -> module.register(registry)

GameData.reload() merges data/ and PluginRegistry into the live rules snapshot:
  ├── Races, Classes (with automatic race.allowed_classes eligibility wiring)
  ├── Encounters & Random Tables (data/ + PVC custom_data/ + enabled bundles)
  ├── Starter packs, Weapons, Gear
  ├── Spell lists (merged per spell_type and spell level)
  ├── Roll methods (deduplicated by id)
  └── Background rollers & note hooks
```

Every part of the application—`rules.py`, `party.py`, `templates.py`, `exporters.py`, and `server.py`—reads from the unified `GameData` snapshot, so a JSON plugin class behaves identically to a core SRD class across character generation, leveling (1–20), spell selection, Turn Undead, Thief skills, party balancing, and printable sheet exports.

---

## 2. Core Components (`bfrpg/plugins.py`)

### `PluginRegistry`
In-memory collector populated during `GameData.reload()`:

| Method | Purpose |
| --- | --- |
| `register_race(race)` | Adds/replaces a race definition keyed by `race["id"]`. |
| `register_class(cls_data)` | Adds/replaces a class definition keyed by `cls_data["id"]`. |
| `register_encounter(encounter)` | Adds/replaces an encounter archetype keyed by `encounter["id"]`. |
| `register_random_table(table_set)` | Validates & registers an extensible JSON random table set; auto-binds character roller & note hook callbacks when `include_in_notes` is `true`. |
| `register_hit_dice_override(class_id, hit_die, source)` | Overrides a class's hit die (e.g. AD&D Hit Dice) and bypasses racial HD cap. |
| `register_starter_pack(class_id, pack)` | Attaches a default equipment pack for a class. |
| `register_spells(spell_type, level, spells)` | Registers spells for a spell list (e.g. `"druid"`, `"3"`). |
| `register_weapon(weapon)` | Appends a weapon entry to equipment options. |
| `register_gear(item)` | Appends a gear entry to equipment options. |
| `register_roll_method(method)` | Adds a rolling method if its `id` is not already present. |
| `register_background_roller(plugin_id, label, fn, *, optional=False, opt_in_label="", clear_label="", eligible_fn=None)` | Adds a button & RNG roller in Section 3 (auto-wired by `register_random_table` or Python hooks). Supports `fn(rng)`, `fn(rng, character)`, or `fn(rng, character, game)`, optional opt-in generation checkboxes (`optional=True`), dismiss controls (`clear_label`), and class/character gating (`eligible_fn`). |
| `register_note_hook(plugin_id, fn)` | Adds computed note lines to sheets/exports; supports `fn(character, rng)` or `fn(character, rng, game)`. |

### `JsonPluginFactory`
Generic factory class that constructs a `JsonSupplementPlugin` from any valid bundle folder without per-supplement Python code.

```python
from pathlib import Path
from bfrpg.plugins import JsonPluginFactory, PluginRegistry

plugin = JsonPluginFactory.from_directory(Path("plugins/supplement_druid"))
registry = PluginRegistry()
plugin.register(registry)
```

Safety & validation performed by `JsonPluginFactory`:
- **Path traversal guard**: `_safe_child()` verifies every loaded file resolves inside the bundle directory.
- **ID validation**: `plugin.json` IDs must match `^[a-z0-9][a-z0-9_-]{0,63}$`.
- **Schema checks**: Every race/class JSON must be an object containing `id` and `name`; every class must define a non-empty `levels` object.
- **Fault isolation**: A malformed plugin records an error in `meta["error"]` (displayed on the **Data & Plugins** page) without preventing other plugins or the server from loading.
- **Ignore prefix**: Subdirectories or files starting with `_` or `.` are ignored.

### `JsonSupplementPlugin`
Lightweight runtime object returned by `JsonPluginFactory.from_directory(...)`:
- `plugin.info` — normalized metadata dictionary from `plugin.json`
- `plugin.provides_summary()` — human-readable summary shown in **Data & Plugins** (e.g. `1 class, 1 spell list, 1 pack`)
- `plugin.register(registry)` — populates `PluginRegistry` and fills a default `"source"` label if omitted on individual JSON files

### `RandomTableHandler` (`bfrpg/random_tables.py`)
Generic validator, roller, and formatter powering both JSON plugin table sets and `data/random_tables/*.json`:
- **Multipurpose `purpose` metadata:** Supports `character_notes` / `character_background` (defaults `include_in_notes: true`), `treasure_trinket`, `encounter_hook`, `general`, or custom purpose strings queryable on `/api/random_tables?purpose=...`.
- **Flexible entry weighting:** Accepts plain strings (equal weight `1`), `{"text": "...", "weight": N}`, die-range syntax `{"range": "1-4", "text": "..."}`, or numeric bounds `{"min": 5, "max": 6, "text": "..."}`.
- **Optional sub-tables & procedural interpolation:** Supports per-subtable `chance_pct` (`1..100`), inline `[[NdM]]` / `[[NdM+K]]` dice resolution, and `{{subtable_key}}` cross-references.
- **Character plugin bridge:** `build_table_set_plugin_hooks()` synthesizes zero-boilerplate `(roller_fn, note_hook_fn)` callbacks so any `include_in_notes: true` JSON table automatically populates character `plugin_data[table_id]`, generator roll buttons, and character sheet `plugin_notes` (while preserving backward compatibility with legacy character keys).

---

## 3. Built-In Supplement Bundles

| Bundle Directory | Plugin ID | Type | Contents |
| --- | --- | --- | --- |
| `plugins/supplement_assassin/` | `supplement_assassin` | JSON Bundle | Assassin class (L1–20), starter pack |
| `plugins/supplement_barbarian/` | `supplement_barbarian` | JSON Bundle | Barbarian class (L1–20), starter pack |
| `plugins/supplement_cantrips/` | `supplement_cantrips` | JSON Bundle | 0-Level Cantrips & Orisons (`magic_user`, `cleric`, `druid`, `necromancer`) + `cantrip_slots.json` |
| `plugins/supplement_dokkalfar/` | `supplement_dokkalfar` | JSON Bundle | Dokkalfar race |
| `plugins/supplement_druid/` | `supplement_druid` | JSON Bundle | Druid class (L1–20), Druid spells (L1–6), starter pack |
| `plugins/supplement_extra_classes/` | `supplement_extra_classes` | JSON Bundle | Atlantean System extra races (3: `druas`, `nethermen`, `zephyr`) & classes (28) |
| `plugins/supplement_gnome/` | `supplement_gnome` | JSON Bundle | Gnome race |
| `plugins/supplement_half_humans/` | `supplement_half_humans` | JSON Bundle | Half-Elf, Half-Ogre & Half-Orc races (3) |
| `plugins/supplement_illusionist/` | `supplement_illusionist` | JSON Bundle | Illusionist class (L1–20), 60 Illusionist spells (L1–6), starter pack |
| `plugins/supplement_necromancer/` | `supplement_necromancer` | JSON Bundle | Necromancer class (L1–20), Necromancer spells (L1–6), starter pack |
| `plugins/supplement_new_races/` | `supplement_new_races` | JSON Bundle | Bisren, Canein, Chelonian, Faun & Phaerim races (5) |
| `plugins/supplement_quasi_classes/` | `supplement_quasi_classes` | JSON Bundle | 7 curated quasi-class overlays (`archer`, `bard`, `holy`, `militia`, `mystic`, `scout`, `swashbuckler`) |
| `plugins/supplement_rangers_paladins/` | `supplement_rangers_paladins` | JSON Bundle | Ranger & Paladin classes (L1–20), starter packs |
| `plugins/supplement_secondary_skills/` | `supplement_secondary_skills` | JSON Bundle | Opt-in Secondary Skills & Specialties random table with informational badges |
| `plugins/supplement_thug/` | `supplement_thug` | JSON Bundle | Thug class (L1–20), starter pack |
| `plugins/supplement_warlock_bfrpg/` | `supplement_warlock_bfrpg` | JSON Bundle | Warlock (BFRPG) class (L1–20), 52 spells (L1–6, no *Read Magic*), starter pack |
| `plugins/supplement_witch_bfrpg/` | `supplement_witch_bfrpg` | JSON Bundle | Witch (BFRPG) class (L1–20), 66 spells (L1–6, incl. *Read Magic*), starter pack |
| `plugins/bx_race_as_class/` | `bx_race_as_class` | JSON Bundle | B/X Dwarf (L1–12), Elf (L1–10, arcane spells L1–5), Halfling (L1–8) |
| `plugins/adnd_hit_dice/` | `adnd_hit_dice` | JSON Bundle | Optional AD&D Hit Dice overrides (12 classes) |
| `plugins/encounter_wilderness_tribes/` | `encounter_wilderness_tribes` | JSON Bundle | Gnoll Pack, Kobold Scouts, Bugbear Band encounters |
| `plugins/encounter_frontier_folk/` | `encounter_frontier_folk` | JSON Bundle | Nomads, Northern Berserkers, Wandering Cultists encounters |
| `plugins/encounter_border_raiders/` | `encounter_border_raiders` | JSON Bundle | Lizardfolk Marsh-Raiders & Ogre Toll-Keepers encounters |
| `plugins/backgrounds_quirks/` | `backgrounds_quirks` | JSON Bundle | Extended Origins (24), Keepsakes (20), Quirks (16) & Motives (12) + `pocket_curiosities` treasure/trinket tables |
| `plugins/class_familiars.py` | `class_familiars` | Python Hook | Optional class-appropriate familiars for Magic-Users, Necromancers, Druids, Illusionists & Elven casters (level-scaled HP & link range) |

---

## 4. JSON Schema Reference

### `plugin.json` (Required)
```json
{
  "id": "supplement_illusionist",
  "name": "Supplement: Illusionist",
  "version": "1.0",
  "description": "Adds the Illusionist arcane specialist (Levels 1–20).",
  "author": "Basic Fantasy Downloads"
}
```

### `classes/<class_id>.json` (Matches `data/classes/*.json`)
```json
{
  "id": "illusionist",
  "name": "Illusionist",
  "role": "spellcaster",
  "source": "Plugin: Illusionist Supplement",
  "description": "Arcane specialist in phantasms, light, and misdirection.",
  "hit_die": 4,
  "hp_after_9": 1,
  "prime_requisites": ["INT"],
  "ability_min": { "INT": 11, "DEX": 9 },
  "armor_allowed": ["none"],
  "shield_allowed": false,
  "weapon_restriction": "mu_only",
  "turn_undead": false,
  "spellcaster": "illusionist",
  "allowed_races": ["human", "elf", "gnome"],
  "features": [
    "No Armor or Shields: Restricted to dagger, cudgel, and staff.",
    "Post-9th Level HP: Gains +1 HP per level after Level 9 (no CON modifier)."
  ],
  "levels": {
    "1": {
      "xp": 0,
      "attack_bonus": 0,
      "saves": {
        "death_ray_poison": 13,
        "magic_wands": 14,
        "paralysis_petrify": 13,
        "dragon_breath": 16,
        "spells": 15
      },
      "spells_l1": 1,
      "spell_slots": { "1": 1 }
    }
  }
}
```

Notable optional class fields:
- `role`: `"fighter"`, `"spellcaster"`, or `"specialist"` — used by the balanced **Party Generator** (`40–60%` fighters, `20–30%` spellcasters, remainder specialists).
- `hp_after_9`: flat HP gained per level beyond Level 9 with **no Constitution modifier** (typically `2` for martial/thief classes, `1` for spellcasters).
- `allowed_races`: optional list of race IDs permitted to pick this class; omit to allow all races.
- `spell_slots`: object inside each level entry mapping spell level (`"1"`..`"6"`) to slot count.
- `thief_skills`: object keyed by class level (`"1"`..`"20"`) mapping skill names to integer percentages.
- `turn_undead` & `turn_undead_table`: set `"turn_undead": true` and provide `"turn_undead_table"` keyed by class level (`"1"`..`"20"`) with entries like `"13"`, `"T"`, `"D"`, or `"No"`.

### `races/<race_id>.json` (Matches `data/races/*.json`)
```json
{
  "id": "gnome",
  "name": "Gnome",
  "source": "Plugin: Gnome Supplement",
  "description": "Inventive subterranean folk smaller than dwarves.",
  "ability_min": { "INT": 9 },
  "ability_max": { "STR": 17 },
  "max_hit_die": 6,
  "allowed_classes": ["cleric", "fighter", "magic_user", "thief"],
  "xp_bonus_pct": 0,
  "base_languages": ["Common", "Gnomish"],
  "saving_throw_bonuses": {
    "death_ray_poison": 4,
    "magic_wands": 4,
    "paralysis_petrify": 4,
    "dragon_breath": 3,
    "spells": 4
  },
  "attack_bonuses": { "melee": 0, "ranged": 0 },
  "initiative_bonus": 0,
  "ac_bonus_vs_large": 1,
  "weapon_restrictions": "no_large_weapons",
  "traits": [
    "Darkvision: 60 feet range."
  ]
}
```

### `spells.json` (Optional)
```json
{
  "illusionist": {
    "1": [
      {
        "name": "Color Spray",
        "range": "20'",
        "duration": "Instant",
        "desc": "Cone of vivid light stuns or blinds creatures."
      }
    ]
  }
}
```

### `starter_packs.json` (Optional)
```json
{
  "illusionist": {
    "label": "Illusionist Pack",
    "armor": "none",
    "shield": "none",
    "weapons": ["dagger", "quarterstaff"],
    "gear": ["backpack", "spellbook", "lantern", "oil_flask", "rations_dry", "waterskin"]
  }
}
```

### `encounters/<encounter_id>.json` (Optional)
```json
{
  "id": "river_smugglers",
  "name": "River Smugglers",
  "category": "human",
  "weight": 8,
  "terrains": ["road", "swamp", "forest", "settlement"],
  "summary": "Skiff-men moving untaxed cargo under hooded lanterns.",
  "alignment_weights": { "Lawful": 0, "Neutral": 60, "Chaotic": 40 },
  "reaction_mod": -1,
  "scale_tiers": {
    "small": { "group_dice": "1d4+1", "label": "Lookout Skiff" },
    "standard": { "group_dice": "2d4+2", "label": "Smuggling Crew" },
    "large": { "group_dice": "3d6+4", "label": "River Ring" }
  },
  "base_units": [
    {
      "role": "Oarsman / Cutpurse",
      "count_expr": "remaining",
      "ac": 13,
      "ac_desc": 6,
      "hd": "1",
      "hp_avg": 4,
      "attack": "+1 (Short Sword 1d6 or Dagger 1d4)",
      "move": "30' (10')",
      "morale": 7,
      "save_as": "T1",
      "xp": 25,
      "equipment": "Leather jerkin, boat hook, hooded lantern"
    }
  ],
  "leaders": [
    {
      "title": "Crew Boss",
      "class_id": "thief",
      "min_group_size": 1,
      "level_range": [2, 3],
      "count_dice": "1",
      "morale": 8,
      "role_note": "Bribes or bluffs patrols before drawing steel."
    }
  ],
  "mounts_and_vehicles": ["2 flat-bottomed skiffs draped in dark tarpaulins"],
  "activities": ["Hauling oilskin crates up a muddy riverbank."],
  "motives": ["Bypassing the harbor toll before dawn."],
  "hooks": ["Will ferry the party secretly past a blockaded bridge for 20 gp."],
  "treasure_notes": ["Contraband spices (80 gp) and 2d10 gp in silver."]
}
```

### `random_tables/<table_id>.json` or `random_tables.json` (Optional)
```json
{
  "id": "tavern_rumors",
  "name": "Tavern Rumors & Wayfarer Hooks",
  "purpose": "encounter_hook",
  "include_in_notes": false,
  "button_label": "Roll Tavern Rumor",
  "description": "Quick rumors overheard at roadside inns or waystations.",
  "tables": [
    {
      "key": "rumor",
      "label": "Overheard Rumor",
      "chance_pct": 100,
      "entries": [
        { "range": "1-3", "text": "A sunken shrine [[1d4+1]] miles east glows after midnight." },
        { "range": "4-5", "text": "Merchants pay [[2d6]] gp per guard for safe bridge escort." },
        { "text": "A retired dwarf left a ciphered map behind the hearth.", "weight": 2 }
      ]
    },
    {
      "key": "patron",
      "label": "Source",
      "chance_pct": 75,
      "entries": [
        "A mud-spattered courier nursing spiced cider",
        "A taciturn lantern-maker counting bent silver"
      ]
    }
  ]
}
```
Set `"purpose": "character_notes"` (or `"include_in_notes": true`) when the table set should automatically add a roll button in the character generator and attach labeled note lines onto generated character sheets and exports.

---

## 5. Step-by-Step: Adding a New JSON Supplement

1. Create a folder under `plugins/`, e.g. `plugins/supplement_monk/`.
2. Add `plugins/supplement_monk/plugin.json` with `id`, `name`, `version`, `description`, and `author`.
3. Add entity JSON files under `classes/`, `races/`, `encounters/`, and/or `random_tables/` using the standard schemas above.
4. Optionally add `random_tables.json`, `hit_dice_overrides.json`, `spells.json`, `starter_packs.json`, `weapons.json`, `gear.json`, or `roll_methods.json`.
5. Open **Data & Plugins** in the web UI, click **Reload Data & Plugins**, and toggle your new bundle **Enable** (or add its `id` to `data/plugins_config.json`).

No Python code edits and no server restart are required.

---

## 6. Authoring a Procedural Python Hook Plugin

Use a single `.py` file directly inside `plugins/` when you need character-aware logic, custom calculations, or eligibility rules that go beyond static JSON tables (see `plugins/class_familiars.py` for the built-in reference implementation):

```python
import random
from typing import Any

PLUGIN_INFO = {
    "id": "my_hooks",
    "name": "My Custom Hooks",
    "version": "1.0",
    "description": "Adds an optional class-aware hook during character generation.",
    "provides": "Optional Character Hook",
    "author": "Custom",
}

def is_eligible(character: dict[str, Any], game: Any = None) -> bool:
    cls_id = str(character.get("class_id", "")).lower()
    spellcaster = (game.classes.get(cls_id, {}).get("spellcaster") if game else None) or ""
    return cls_id == "magic_user" or bool(spellcaster)

def roll_hook(rng: random.Random, character: dict[str, Any], game: Any = None) -> dict[str, Any]:
    return {"charm": rng.choice(["Silver Bell", "Amber Prism"])}

def on_notes(character: dict[str, Any], rng: random.Random, game: Any = None) -> list[str]:
    if not is_eligible(character, game):
        return []
    data = (character.get("plugin_data") or {}).get("my_hooks") or {}
    return [f"Arcane Charm: {data['charm']}"] if data.get("charm") else []

def register(registry) -> None:
    registry.register_background_roller(
        "my_hooks",
        "Roll Charm",
        roll_hook,
        optional=True,
        opt_in_label="Arcane Charm",
        clear_label="Clear Charm",
        eligible_fn=is_eligible,
    )
    registry.register_note_hook("my_hooks", on_notes)
```

- Setting `optional=True` keeps the hook out of automatic default generation unless opted in via the generator checkbox (`include_optional_plugins`), `/api/character?include_familiar=true`, or clicked manually on the Character Forge.
- Simpler callbacks (`roll_fn(rng)` and `on_notes(character, rng)`) remain fully supported via automatic signature inspection.

---

## 7. Enabling, Disabling, and Troubleshooting

- **Toggle state**: Stored in `data/plugins_config.json` as `{"enabled_plugins": [...]}`.
- **Hot reload**: Clicking **Reload Data & Plugins** (or toggling any plugin) re-runs `GameData.reload()` immediately.
- **Load errors**: If a JSON file has invalid syntax or misses required fields (`id`, `name`, or `levels` for classes), the error appears inline beside that plugin on **Data & Plugins** while keeping the rest of the application running.
- **Core vs. Plugin**: Files in `data/races/` and `data/classes/` are always active; plugin bundles in `plugins/<id>/` and Python hook modules in `plugins/*.py` can be toggled on and off cleanly at any time.

---

## 8. Automated Verification

Run the plugin and data loader tests (using Python's stdlib `unittest`—no extra packages required) after adding or editing any JSON bundle or Python hook:

```bash
python3 -m unittest tests.test_plugins_and_data -v
```

These tests verify zero load errors across `data/` and `plugins/`, manifest/schema validation, `RandomTableHandler` weighted/ranged/`[[NdS]]` dice evaluation and `backgrounds_quirks` JSON bundle hooks, `class_familiars.py` tradition matching/level-scaling/eligibility checks, `hit_dice_overrides.json` safety checks, fault isolation for malformed bundles, and temporary-copy toggling of `adnd_hit_dice`, `backgrounds_quirks`, and `class_familiars` without modifying your live `data/plugins_config.json`.

