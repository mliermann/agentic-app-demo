# Summary: Illusionist Supplement & Expanded Druid / Necromancer Spell Lists

## Overview
This update introduces the **Illusionist** specialist caster class as an enabled JSON plugin bundle (`plugins/supplement_illusionist/`), wires `illusionist` into core spellbook and stronghold rules in `bfrpg/rules.py`, and substantially expands the **Druid** and **Necromancer** spell lists across Levels 1–6 with appropriate shared spells from the core **Cleric** and **Magic-User** lists.

> **Source Availability Note:** A direct download of `https://basicfantasy.org/downloads/BF-Illusionist-Supplement-r9.odt` returned a 5,139-byte HTML page rather than a binary `.odt` archive in this environment. The Illusionist bundle therefore implements published Basic Fantasy Illusionist Supplement conventions aligned with this repository's existing `docs/PLUGIN_ARCHITECTURE.md` Illusionist schema, `data/classes/magic_user.json` progression, `plugins/adnd_hit_dice/hit_dice_overrides.json` (`illusionist: 4`), and `plugins/class_familiars.py` (`ARCANE_SPELLCASTERS` already includes `"illusionist"`).

---

## 1. New Plugin Bundle: `plugins/supplement_illusionist/`

Added and enabled in `data/plugins_config.json` (all previously disabled optional supplements remain disabled):

| File | Description |
| --- | --- |
| `plugins/supplement_illusionist/plugin.json` | Manifest (`id: "supplement_illusionist"`, `version: "1.0"`). |
| `plugins/supplement_illusionist/classes/illusionist.json` | Complete Levels 1–20 class definition: `hit_die: 4`, `hp_after_9: 1`, `prime_requisites: ["INT"]`, `ability_min: {"INT": 11, "DEX": 9}`, `armor_allowed: ["none"]`, `shield_allowed: false`, `weapon_restriction: "mu_only"`, `spellcaster: "illusionist"`, `+2` saves vs. illusions/phantasms feature, Magic-User XP/AB/saves/spell-slot progression, and stronghold `followers` (`Mirage Tower or Theater-Sanctum`). `allowed_races` is omitted to match `druid.json` and `necromancer.json` so core and optional races (such as Gnomes) work seamlessly. |
| `plugins/supplement_illusionist/spells.json` | **60 Illusionist spells** across Levels 1–6 (L1: 13, L2: 12, L3: 11, L4: 9, L5: 8, L6: 7), starting with `Read Magic` at Level 1 and combining classic illusion/glamer/phantasm/shadow spells with key shared Magic-User/Cleric utility spells (`Detect Magic`, `Detect Invisible`, `Light`, `Mirror Image`, `Ventriloquism`, `Invisibility`, `Read Languages`, `Dispel Magic`, `Confusion`, `Dimension Door`, `True Seeing`). |
| `plugins/supplement_illusionist/starter_packs.json` | `Illusionist Pack`: no armor/shield, dagger, quarterstaff, and standard caster gear (backpack, spellbook, lantern, oil, rations, waterskin, flint & steel, chalk). |

### Core Rules Update (`bfrpg/rules.py`)
- Added `"illusionist"` stronghold follower template alongside `"druid"` and `"necromancer"`.
- Added `"illusionist"` to all three arcane `Read Magic` starter checks (`("magic_user", "necromancer", "illusionist")`) covering:
  1. Character generation (`create_character`),
  2. Starter pack spellbook alignment (`apply_starter_pack`), and
  3. Level-0 Peon graduation (`graduate_peon`).
- Existing integration points (`bfrpg/magic_items.py` arcane scroll profile, `plugins/class_familiars.py` arcane familiar eligibility, and `plugins/adnd_hit_dice/hit_dice_overrides.json`) already supported `"illusionist"`.

---

## 2. Expanded Druid Spell List (`plugins/supplement_druid/spells.json`)

Expanded from **22 → 58 spells** (all 22 original spells preserved; zero duplicate names across levels):

| Level | Count | Newly Added Spells (Shared Sources Noted) |
| --- | --- | --- |
| 1 | 8 → 14 | Animal Friendship, Create Water, **Detect Magic** *(Cleric / Magic-User)*, **Light** *(Cleric / Magic-User)*, Predict Weather, **Resist Cold** *(Cleric)* |
| 2 | 4 → 12 | **Detect Evil** *(Cleric)*, **Find Traps** *(Cleric)*, **Hold Person** *(Cleric)*, Obscuring Mist, Produce Flame, **Silence 15' Radius** *(Cleric)*, Slow Poison, Warp Wood |
| 3 | 3 → 10 | **Cure Disease** *(Cleric)*, **Locate Object** *(Cleric)*, Plant Growth, **Remove Curse** *(Cleric)*, Snare, Speak with Plants, Water Breathing |
| 4 | 3 → 9 | Call Woodland Beings, Control Temperature 10' Radius, **Ice Storm** *(Magic-User)*, **Neutralize Poison** *(Cleric)*, **Polymorph Self** *(Magic-User)*, **Protection from Evil 10' Radius** *(Cleric)* |
| 5 | 2 → 7 | Anti-Plant Shell, **Commune** *(Cleric — Commune with Nature)*, Control Winds, Reincarnate, Wall of Thorns |
| 6 | 2 → 6 | Anti-Animal Shell, Control Weather, **Heal** *(Cleric)*, **Speak with Monsters** *(Cleric)* |

---

## 3. Expanded Necromancer Spell List (`plugins/supplement_necromancer/spells.json`)

Expanded from **21 → 58 spells** (all 21 original spells preserved; zero duplicate names across levels):

| Level | Count | Newly Added Spells (Shared Sources Noted) |
| --- | --- | --- |
| 1 | 9 → 15 | **Charm Person** *(Magic-User)*, **Detect Evil** *(Cleric)*, **Light** *(Magic-User / Cleric, reversible to Darkness)*, **Read Languages** *(Magic-User)*, **Shield** *(Magic-User)*, **Ventriloquism** *(Magic-User)* |
| 2 | 3 → 11 | **Detect Invisible** *(Magic-User)*, **Hold Person** *(Cleric)*, **Invisibility** *(Magic-User)*, **Knock** *(Magic-User)*, **Levitate** *(Magic-User)*, **Mirror Image** *(Magic-User)*, Ray of Enfeeblement, **Silence 15' Radius** *(Cleric)* |
| 3 | 3 → 10 | **Cure Disease** *(Cleric, reversible to Cause Disease)*, Feign Death, **Fly** *(Magic-User)*, **Haste** *(Magic-User)*, Hold Undead, **Locate Object** *(Cleric)*, **Remove Curse** *(Cleric, reversible to Bestow Curse)* |
| 4 | 2 → 8 | **Confusion** *(Magic-User)*, Contagion, **Dimension Door** *(Magic-User)*, **Neutralize Poison** *(Cleric, reversible to Poison)*, Phantasmal Killer, **Polymorph Self** *(Magic-User)* |
| 5 | 2 → 8 | **Commune** *(Cleric — Commune with Spirits)*, Magic Jar, **Raise Dead** *(Cleric, reversible to Slay Living)*, **Telekinesis** *(Magic-User)*, **Teleport** *(Magic-User)*, **True Seeing** *(Cleric)* |
| 6 | 2 → 6 | **Anti-Magic Shell** *(Magic-User)*, **Disintegrate** *(Magic-User)*, **Speak with Monsters** *(Cleric)*, **Stone to Flesh** *(Magic-User)* |

---

## 4. Compatibility & Invariants
- No core `data/*.json` files other than `data/plugins_config.json` were modified, preserving Helm chart parity tests.
- `plugins/supplement_cantrips/` was left untouched to preserve the existing 4-spell-list contract test.
- Added comprehensive unit tests in `tests/test_plugins_and_data.py` (`TestIllusionistAndExpandedSpells`) covering Illusionist class/spell/pack loading, `Read Magic` handling, arcane familiar & magic item scroll integration, `adnd_hit_dice` compatibility, and expanded Druid/Necromancer shared spell coverage and uniqueness.

---

## 5. Subsequent Core Alignment Note
After `data/spells.json` was populated with the full core BFRPG lists (**Cleric**: 48 spells L1–L6; **Magic-User**: 69 spells L1–L6) and `supplement_thug`, `supplement_warlock_bfrpg`, and `supplement_witch_bfrpg` were added:
- Necromancer's Level 6 spell originally listed above as *Stone to Flesh* was renamed to canonical **Flesh to Stone** (reversible to *Stone to Flesh*).
- Current leveled spell counts (excluding optional Level-0 cantrips from `supplement_cantrips`): **Druid** 63 (`14/14/11/10/8/6`), **Illusionist** 60 (`13/12/11/9/8/7`), **Necromancer** 58 (`15/11/10/8/8/6`), **Warlock (BFRPG)** 52 (`10/10/9/8/8/7`, no *Read Magic*), **Witch (BFRPG)** 66 (`14/14/12/10/8/8`, includes *Read Magic*).
- The three `Read Magic` checks in `bfrpg/rules.py` now cover `("magic_user", "necromancer", "illusionist", "witch_bfrpg")`, explicitly excluding `"warlock_bfrpg"`.
