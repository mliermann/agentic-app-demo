"""Basic Fantasy RPG character generation rules, dice rolling, and derived stats."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Any

from .data_loader import GameData
from .magic_items import magic_item_chance_pct, roll_magic_items
from .plugins import invoke_background_roller, invoke_note_hook, is_roller_eligible
from .random_tables import RandomTableHandler

ABILITY_KEYS = ["STR", "INT", "WIS", "DEX", "CON", "CHA"]

HOUSE_RULE_DEFAULTS: dict[str, Any] = {
    "max_hp_first": False,
    "reroll_hp_1s": False,
    "wis_mental_saves": False,
    "strict_rules": True,
    "include_coin_weight": False,
    "show_descending_ac": False,
    "dac_base": 19,
    "encumbrance_mode": "weight",
}


def _to_bool(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if val is None or val == "":
        return default
    s = str(val).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return default


def resolve_house_rules(
    char: dict[str, Any] | None,
    game: GameData,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge rules.json house_rule_defaults, character overrides, and legacy top-level flags."""
    defaults = dict(HOUSE_RULE_DEFAULTS)
    cfg_defaults = game.rules.get("house_rule_defaults")
    if isinstance(cfg_defaults, dict):
        defaults.update(cfg_defaults)

    merged = dict(defaults)
    raw_hr = (char.get("house_rules") if isinstance(char, dict) else None) or {}
    if isinstance(char, dict):
        # Respect legacy top-level flags if house_rules does not override them
        for legacy_key in ("max_hp_first", "strict_rules"):
            if legacy_key in char and legacy_key not in raw_hr:
                merged[legacy_key] = _to_bool(char[legacy_key], bool(merged[legacy_key]))
        if isinstance(raw_hr, dict):
            for k, v in raw_hr.items():
                if k in merged:
                    merged[k] = v

    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if k in merged and v is not None:
                merged[k] = v

    # Normalize value types and bounds
    for bk in (
        "max_hp_first",
        "reroll_hp_1s",
        "wis_mental_saves",
        "strict_rules",
        "include_coin_weight",
        "show_descending_ac",
    ):
        merged[bk] = _to_bool(merged.get(bk), bool(defaults[bk]))

    try:
        dac_base = int(merged.get("dac_base", 19))
    except (TypeError, ValueError):
        dac_base = 19
    merged["dac_base"] = 20 if dac_base == 20 else 19

    enc_mode = str(merged.get("encumbrance_mode", "weight")).strip().lower()
    merged["encumbrance_mode"] = "slots" if enc_mode == "slots" else "weight"
    return merged


def apply_house_rules(
    char: dict[str, Any],
    updates: dict[str, Any],
    game: GameData,
) -> dict[str, Any]:
    """Update char['house_rules'] and mirrored legacy top-level flags cleanly."""
    merged = resolve_house_rules(char, game, overrides=updates)
    char["house_rules"] = merged
    char["max_hp_first"] = bool(merged["max_hp_first"])
    char["strict_rules"] = bool(merged["strict_rules"])
    return merged

RANDOM_NAMES = {
    "human": ["Aldric", "Rowan", "Maren", "Garrick", "Tessa", "Bram", "Isolde", "Corwin", "Nadia", "Hal"],
    "dwarf": ["Thorin", "Breda", "Dain", "Krag", "Helga", "Gimli", "Orin", "Nora", "Balin", "Sigrid"],
    "elf": ["Sylva", "Thaelen", "Lirael", "Aeris", "Caelum", "Elowen", "Faelar", "Mira", "Orion", "Vael"],
    "halfling": ["Pip", "Rosie", "Milo", "Bess", "Tobias", "Tansy", "Odo", "Cora", "Willem", "Nora"],
    "gnome": ["Bimpnottin", "Zanna", "Nib", "Tilly", "Pock", "Mina", "Gimble", "Orla"],
}

_RETAINER_DEMEANORS = [
    "Loyal shield-mate who watches the flanks",
    "Methodical lantern-bearer with steady nerves",
    "Former frontier guard seeking steady coin",
    "Soft-spoken scout who packs extra rations",
    "Practical veteran who tests every flagstone",
    "Devout initiate eager to prove their mettle",
    "Sharp-eyed lookout who sleeps lightly on watch",
    "Stout-hearted sell-sword loyal to fair shares",
]

_FOLLOWER_ARCHETYPE_STATS = {
    "fighter": {"ac": 15, "hd": "1d8", "hp_each": 5, "attack": "+1 (Spear/Sword 1d6/1d8)", "equip": "Chain mail, shield, spear or longsword"},
    "barbarian": {"ac": 13, "hd": "1d8", "hp_each": 6, "attack": "+1 (Battleaxe/Javelin 1d8/1d6)", "equip": "Hide armor, round shield, axe & javelins"},
    "ranger": {"ac": 14, "hd": "1d8", "hp_each": 5, "attack": "+1 (Longbow/Sword 1d6/1d8)", "equip": "Leather armor, longbow, 20 arrows, cloak"},
    "paladin": {"ac": 15, "hd": "1d8", "hp_each": 5, "attack": "+1 (Longsword/Crossbow 1d8)", "equip": "Chain mail, surcoat, shield, longsword"},
    "dwarf_bx": {"ac": 15, "hd": "1d8", "hp_each": 6, "attack": "+1 (Battleaxe/Crossbow 1d8/1d6)", "equip": "Chain mail, shield, battleaxe, miner's gear"},
    "cleric": {"ac": 14, "hd": "1d6", "hp_each": 4, "attack": "+0 (Mace 1d6)", "equip": "Chain mail or leather, mace, holy symbol"},
    "druid": {"ac": 13, "hd": "1d6", "hp_each": 4, "attack": "+0 (Sling/Staff 1d4/1d6)", "equip": "Leather armor, oak staff, sling, mistletoe"},
    "thief": {"ac": 13, "hd": "1d4", "hp_each": 3, "attack": "+0 (Shortsword/Dagger 1d6/1d4)", "equip": "Leather armor, shortsword, thieves' tools"},
    "assassin": {"ac": 13, "hd": "1d4", "hp_each": 3, "attack": "+0 (Dagger/Crossbow 1d4/1d6)", "equip": "Dark leather, light crossbow, twin daggers"},
    "magic_user": {"ac": 12, "hd": "1d4", "hp_each": 3, "attack": "+0 (Staff/Dagger 1d6/1d4)", "equip": "Robes or leather guard gear, staff, spell-notes"},
    "necromancer": {"ac": 12, "hd": "1d4", "hp_each": 3, "attack": "+0 (Dagger/Club 1d4)", "equip": "Cowl, lantern, iron-shod staff, scroll case"},
    "illusionist": {"ac": 12, "hd": "1d4", "hp_each": 3, "attack": "+0 (Dagger/Staff 1d4/1d6)", "equip": "Cloak, mirrored brooch, dagger, theatrical pouch"},
    "thug": {"ac": 14, "hd": "1d6", "hp_each": 4, "attack": "+1 (Club/Shortsword 1d4/1d6)", "equip": "Leather or chain, club, crowbar, rope"},
    "warlock_bfrpg": {"ac": 12, "hd": "1d4", "hp_each": 3, "attack": "+0 (Dagger/Staff 1d4/1d6)", "equip": "Hooded mantle, rite-pouch, dagger, tallow candles"},
    "witch_bfrpg": {"ac": 12, "hd": "1d4", "hp_each": 3, "attack": "+0 (Dagger/Staff 1d4/1d6)", "equip": "Shawl, herb satchel, dagger, silver charm"},
    "default": {"ac": 14, "hd": "1d6", "hp_each": 4, "attack": "+0 (Spear/Shortsword 1d6)", "equip": "Leather armor, shield, spear, bedroll"},
}


def ability_mod(score: int, game: GameData) -> int:
    score = max(3, min(18, int(score)))
    for row in game.rules.get("ability_modifiers", []):
        if row["min"] <= score <= row["max"]:
            return int(row["mod"])
    return 0


def ability_charisma_details(score: int, game: GameData) -> tuple[int, int]:
    score = max(3, min(18, int(score)))
    for row in game.rules.get("ability_modifiers", []):
        if row["min"] <= score <= row["max"]:
            return int(row.get("retainers", 4)), int(row.get("loyalty", 7))
    return 4, 7


def fmt_mod(val: int) -> str:
    return f"+{val}" if val > 0 else str(val)


def roll_single_ability(method: str, rng: random.Random) -> dict[str, Any]:
    if method in ("4d6_drop_lowest", "4d6_drop_lowest_order"):
        dice = [rng.randint(1, 6) for _ in range(4)]
        dropped_idx = dice.index(min(dice))
        total = sum(v for i, v in enumerate(dice) if i != dropped_idx)
        return {"dice": dice, "dropped_index": dropped_idx, "bonus": 0, "total": total, "formula": "4d6 drop lowest"}
    if method == "3d6_reroll_1s":
        dice = [rng.randint(2, 6) for _ in range(3)]
        return {"dice": dice, "dropped_index": None, "bonus": 0, "total": sum(dice), "formula": "3d6 reroll 1s"}
    if method == "2d6_plus_6":
        dice = [rng.randint(1, 6) for _ in range(2)]
        return {"dice": dice, "dropped_index": None, "bonus": 6, "total": sum(dice) + 6, "formula": "2d6 + 6"}
    dice = [rng.randint(1, 6) for _ in range(3)]
    return {"dice": dice, "dropped_index": None, "bonus": 0, "total": sum(dice), "formula": "3d6"}


def roll_ability_set(method: str, rng: random.Random | None = None) -> tuple[dict[str, int], dict[str, dict[str, Any]]]:
    rng = rng or random.Random()
    if method == "standard_array":
        values = [15, 14, 13, 12, 10, 8]
        scores = dict(zip(ABILITY_KEYS, values))
        breakdowns = {
            k: {"dice": [], "dropped_index": None, "bonus": 0, "total": v, "formula": "Standard array"}
            for k, v in scores.items()
        }
        return scores, breakdowns

    scores: dict[str, int] = {}
    breakdowns: dict[str, dict[str, Any]] = {}
    for key in ABILITY_KEYS:
        res = roll_single_ability(method, rng)
        scores[key] = res["total"]
        breakdowns[key] = res
    return scores, breakdowns


def auto_assign_for_class(scores: dict[str, int], cls_data: dict[str, Any]) -> dict[str, int]:
    """Assign current six ability values prioritizing the selected class's prime requisites."""
    pool = sorted((int(scores.get(k, 10)) for k in ABILITY_KEYS), reverse=True)
    primes = [p for p in cls_data.get("prime_requisites", []) if p in ABILITY_KEYS]
    priority = list(primes)
    for k in ["CON", "DEX", "STR", "WIS", "INT", "CHA"]:
        if k not in priority:
            priority.append(k)
    return {k: pool[i] for i, k in enumerate(priority)}


def effective_hit_die(race: dict[str, Any], cls_data: dict[str, Any]) -> int:
    hd = int(cls_data.get("hit_die", 6))
    step = int(race.get("hit_die_step", 0) or 0)
    if step != 0:
        ladder = [3, 4, 6, 8, 10, 12]
        idx = ladder.index(hd) if hd in ladder else min(range(len(ladder)), key=lambda i: abs(ladder[i] - hd))
        hd = ladder[max(0, min(len(ladder) - 1, idx + step))]
        if cls_data.get("ignore_race_hd_cap") or step > 0:
            return hd
        return min(hd, int(race.get("max_hit_die", 8)))
    if cls_data.get("ignore_race_hd_cap"):
        return hd
    return min(hd, int(race.get("max_hit_die", 8)))


def roll_single_hp_die(
    hd: int,
    is_first: bool = False,
    max_first: bool = False,
    reroll_1s: bool = False,
    rng: random.Random | None = None,
) -> int:
    rng = rng or random.Random()
    if is_first and max_first:
        return hd
    if reroll_1s and hd >= 2:
        return rng.randint(2, hd)
    return rng.randint(1, hd)


def roll_hit_points(
    level: int,
    hd: int,
    con_mod: int,
    max_first: bool = False,
    hp_after_9: int = 2,
    rng: random.Random | None = None,
    reroll_1s: bool = False,
) -> tuple[int, list[int]]:
    """Roll hit points using BFRPG rules: HD+CON for levels 1-9, flat hp_after_9 (no CON) for 10-20."""
    rng = rng or random.Random()
    lvl_clamped = max(1, min(20, int(level)))
    hd_levels = min(lvl_clamped, 9)
    flat_levels = max(0, lvl_clamped - 9)
    rolls: list[int] = []
    total = 0
    for lvl in range(1, hd_levels + 1):
        r = roll_single_hp_die(hd, is_first=(lvl == 1), max_first=max_first, reroll_1s=reroll_1s, rng=rng)
        rolls.append(r)
        total += max(1, r + con_mod)
    total += flat_levels * max(0, int(hp_after_9))
    return max(1, total), rolls


def calculate_hp(
    level: int,
    hd: int,
    con_mod: int,
    hp_rolls: list[int],
    hp_after_9: int = 2,
) -> int:
    """Compute total HP from stored level 1-9 die rolls plus flat post-level-9 bonus (no CON mod)."""
    lvl_clamped = max(1, min(20, int(level)))
    hd_levels = min(lvl_clamped, 9)
    flat_levels = max(0, lvl_clamped - 9)
    total = sum(max(1, int(r) + con_mod) for r in hp_rolls[:hd_levels])
    total += flat_levels * max(0, int(hp_after_9))
    return max(1, total)


def get_spell_slots(
    cls_data: dict[str, Any],
    level: int,
    *,
    cantrip_rules: dict[str, dict[str, int]] | None = None,
    game: GameData | None = None,
) -> dict[str, int]:
    """Return unlocked spell slots per spell level (e.g. {'0': 2, '1': 3}) for the given class level."""
    if level <= 0:
        return {}
    lvl_table = cls_data.get("levels", {})
    lvl_data = lvl_table.get(str(level))
    if lvl_data is None and lvl_table:
        numeric = sorted(int(k) for k in lvl_table.keys() if str(k).isdigit())
        below = [n for n in numeric if n <= level]
        pick = str(max(below)) if below else str(numeric[0])
        lvl_data = lvl_table.get(pick) or {}
    lvl_data = lvl_data or {}
    raw = lvl_data.get("spell_slots")
    slots: dict[str, int] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                cnt = int(v)
            except (TypeError, ValueError):
                continue
            if cnt > 0:
                slots[str(int(k))] = cnt
    else:
        l1 = int(lvl_data.get("spells_l1", 0) or 0)
        if l1 > 0:
            slots["1"] = l1

    rules_map = cantrip_rules if cantrip_rules is not None else (getattr(game, "cantrip_slot_rules", None) if game is not None else None)
    spell_type = str(cls_data.get("spellcaster") or "").strip().lower()
    if spell_type and isinstance(rules_map, dict) and rules_map:
        has_book = True if game is None else bool((game.spells.get(spell_type) or {}).get("0"))
        if has_book:
            st_map = rules_map.get(spell_type) or {}
            def_map = rules_map.get("default") or {}
            c_cnt = int(st_map.get(str(level), def_map.get(str(level), 0)) or 0)
            if c_cnt > 0:
                slots["0"] = c_cnt

    return dict(sorted(slots.items(), key=lambda kv: int(kv[0])))


def roll_starting_gold(game: GameData, rng: random.Random | None = None) -> tuple[int, list[int]]:
    rng = rng or random.Random()
    dice = [rng.randint(1, 6) for _ in range(3)]
    mult = int(game.rules.get("starting_gold", {}).get("multiplier", 10))
    return sum(dice) * mult, dice


def generate_random_name(
    race_id: str,
    game: GameData | None = None,
    rng: random.Random | None = None,
    current_name: str = "",
    include_surname: bool = True,
) -> str:
    """Pick a fresh race-appropriate name (given + optional surname) from data/names.json."""
    rng = rng or random.Random()
    names_data = game.names if game and game.names else {}
    pool = names_data.get(race_id) or names_data.get("default")
    if isinstance(pool, dict) and pool.get("first"):
        first_list = list(pool["first"])
        surname_list = list(pool.get("surname") or [])
    else:
        first_list = list(RANDOM_NAMES.get(race_id, RANDOM_NAMES["human"]))
        surname_list = []

    current_clean = (current_name or "").strip()
    for _ in range(8):
        first = rng.choice(first_list)
        if include_surname and surname_list:
            candidate = f"{first} {rng.choice(surname_list)}"
        else:
            candidate = first
        if candidate != current_clean:
            return candidate
    return f"{rng.choice(first_list)} {rng.choice(surname_list)}" if (include_surname and surname_list) else rng.choice(first_list)


def _random_age_height_weight(race: dict[str, Any], rng: random.Random) -> tuple[str, str, str]:
    rid = race.get("id", "human")
    ranges = {
        "human": ((17, 38), (62, 74), (125, 215)),
        "dwarf": ((40, 120), (48, 54), (130, 175)),
        "elf": ((95, 260), (57, 66), (95, 145)),
        "halfling": ((22, 65), (33, 40), (55, 85)),
        "gnome": ((55, 170), (36, 42), (60, 90)),
    }
    age_r, ht_r, wt_r = ranges.get(rid, ((18, 40), (60, 72), (115, 200)))
    age = f"{rng.randint(*age_r)}"
    inches = rng.randint(*ht_r)
    height = f"{inches // 12}'{inches % 12}\""
    weight = f"{rng.randint(*wt_r)} lbs"
    return age, height, weight


def _pick_random_valid_race_class(
    scores: dict[str, int],
    assignable: bool,
    game: GameData,
    rng: random.Random,
    allowed_class_ids: list[str] | None = None,
) -> tuple[str, str, dict[str, int]]:
    """Choose a random legal (race, class) pair for the rolled ability scores."""
    race_ids = list(game.races.keys())
    class_ids = [cid for cid in game.classes.keys() if (allowed_class_ids is None or cid in allowed_class_ids)]
    if not class_ids:
        class_ids = list(game.classes.keys())

    candidates: list[tuple[str, str, dict[str, int]]] = []
    for rid in race_ids:
        race = game.races[rid]
        allowed = race.get("allowed_classes") or list(game.classes.keys())
        for cid in class_ids:
            if cid not in allowed:
                continue
            cls_data = game.classes[cid]
            assigned = auto_assign_for_class(scores, cls_data) if assignable else dict(scores)
            check = validate_race_class({"ability_scores": assigned}, race, cls_data)
            if check["valid"]:
                candidates.append((rid, cid, assigned))

    if candidates:
        return rng.choice(candidates)

    # Graceful fallback for very low "in order" rolls (e.g. every score < 9)
    fallback_rid = "human" if "human" in game.races else race_ids[0]
    fallback_cid = class_ids[0] if class_ids else ("fighter" if "fighter" in game.classes else next(iter(game.classes)))
    cls_data = game.classes[fallback_cid]
    assigned = auto_assign_for_class(scores, cls_data) if assignable else dict(scores)
    return fallback_rid, fallback_cid, assigned


def create_random_character(
    game: GameData,
    rng: random.Random | None = None,
    method: str | None = None,
    level: int = 1,
    allowed_class_ids: list[str] | None = None,
    forced_race_id: str | None = None,
    include_magic_items: bool = True,
    magic_chance_override_pct: int | None = None,
    include_retainers: bool = False,
    retainer_count: int | None = None,
    include_optional_plugins: set[str] | list[str] | tuple[str, ...] | bool | None = None,
    house_rules: dict[str, Any] | None = None,
    max_hp_first: bool | None = None,
    reroll_hp_1s: bool | None = None,
) -> dict[str, Any]:
    """Generate a complete, ready-to-play random Basic Fantasy RPG character."""
    rng = rng or random.Random()
    hr_overrides = dict(house_rules or {})
    if max_hp_first is not None:
        hr_overrides["max_hp_first"] = bool(max_hp_first)
    if reroll_hp_1s is not None:
        hr_overrides["reroll_hp_1s"] = bool(reroll_hp_1s)
    resolved_hr = resolve_house_rules(None, game, overrides=hr_overrides)

    roll_methods = game.rules.get("roll_methods", [])
    valid_ids = {m["id"]: m for m in roll_methods if m["id"] != "manual"}
    chosen_method = method if method in valid_ids else "4d6_drop_lowest"
    method_obj = valid_ids.get(chosen_method, {"assignable": True})
    assignable = bool(method_obj.get("assignable", True))

    scores, breakdowns = roll_ability_set(chosen_method, rng)
    if forced_race_id and forced_race_id in game.races:
        race_id = forced_race_id
        race = game.races[race_id]
        if allowed_class_ids:
            cid_pool = [c for c in allowed_class_ids if c in game.classes]
        else:
            allowed = race.get("allowed_classes") or list(game.classes.keys())
            cid_pool = [c for c in allowed if c in game.classes] or list(game.classes.keys())
        class_id = rng.choice(cid_pool)
        cls_data = game.classes[class_id]
        final_scores = auto_assign_for_class(scores, cls_data) if assignable else dict(scores)
    else:
        race_id, class_id, final_scores = _pick_random_valid_race_class(
            scores, assignable, game, rng, allowed_class_ids=allowed_class_ids
        )
        race = game.races[race_id]
        cls_data = game.classes[class_id]

    if assignable:
        roll_history = {
            k: {
                "dice": [],
                "dropped_index": None,
                "bonus": 0,
                "total": final_scores[k],
                "formula": method_obj.get("label", chosen_method),
            }
            for k in ABILITY_KEYS
        }
    else:
        roll_history = breakdowns

    class_max_lvl = int(cls_data.get("max_level") or 20)
    level = max(0, min(class_max_lvl, int(level)))
    is_peon = level == 0
    con_mod = ability_mod(final_scores["CON"], game)
    if is_peon:
        hd = 4
        hp_after_9 = 0
        die_roll = rng.randint(1, 4)
        if resolved_hr["reroll_hp_1s"] and die_roll == 1:
            die_roll = rng.randint(2, 4)
        hp_rolls = [die_roll]
        hp = max(1, die_roll + con_mod)
        gold_dice = [rng.randint(1, 4)]
        gold = 0
    else:
        hd = effective_hit_die(race, cls_data)
        hp_after_9 = int(cls_data.get("hp_after_9", 2))
        hp, hp_rolls = roll_hit_points(
            level,
            hd,
            con_mod,
            max_first=bool(resolved_hr["max_hp_first"]),
            hp_after_9=hp_after_9,
            rng=rng,
            reroll_1s=bool(resolved_hr["reroll_hp_1s"]),
        )
        gold, gold_dice = roll_starting_gold(game, rng)
    age, height, weight = _random_age_height_weight(race, rng)
    alignment = rng.choice(["Lawful", "Neutral", "Chaotic"])

    # Bonus languages from positive INT modifier
    base_langs = set(race.get("base_languages", ["Common"]))
    lang_slots = max(0, ability_mod(final_scores["INT"], game))
    lang_pool = [l for l in game.rules.get("bonus_languages", []) if l not in base_langs]
    bonus_languages = rng.sample(lang_pool, min(lang_slots, len(lang_pool))) if lang_slots else []

    # Populate cantrips (Option B: separate cantrips_known) and leveled spells (1-6)
    cantrips_known: list[str] = []
    spells_known: list[str] = []
    spell_type = None if is_peon else cls_data.get("spellcaster")
    spell_slots = {} if is_peon else get_spell_slots(cls_data, level, game=game)
    if spell_type:
        sp_book = game.spells.get(spell_type) or {}
        c0_slots = int(spell_slots.get("0", 0))
        if c0_slots > 0:
            c0_list = [sp["name"] for sp in sp_book.get("0", [])]
            if c0_list:
                cantrips_known.extend(rng.sample(c0_list, min(c0_slots, len(c0_list))))
        if spell_type in ("magic_user", "necromancer", "illusionist", "witch_bfrpg"):
            l1_list = [sp["name"] for sp in sp_book.get("1", [])]
            if "Read Magic" in l1_list:
                spells_known.append("Read Magic")
                others = [sp for sp in l1_list if sp != "Read Magic"]
                want_extra = max(1, int(spell_slots.get("1", 1)))
                if others:
                    spells_known.extend(rng.sample(others, min(want_extra, len(others))))
            elif l1_list:
                spells_known.extend(rng.sample(l1_list, min(max(2, int(spell_slots.get("1", 1))), len(l1_list))))
            for sp_lvl, count in spell_slots.items():
                if sp_lvl in ("0", "1"):
                    continue
                sp_list = [sp["name"] for sp in sp_book.get(sp_lvl, [])]
                if sp_list:
                    spells_known.extend(rng.sample(sp_list, min(count, len(sp_list))))
        else:
            for sp_lvl, count in spell_slots.items():
                if sp_lvl == "0":
                    continue
                sp_list = [sp["name"] for sp in sp_book.get(sp_lvl, [])]
                if sp_list:
                    spells_known.extend(rng.sample(sp_list, min(count, len(sp_list))))

    xp = 0 if is_peon else int((cls_data.get("levels", {}).get(str(level), {}) or {}).get("xp", 0))

    plugin_data: dict[str, Any] = {}
    if is_peon and "funnel_occupations" in game.random_tables:
        try:
            rolled_funnel = RandomTableHandler.roll_table_set(game.random_tables["funnel_occupations"], rng)
            if rolled_funnel:
                plugin_data["funnel_occupations"] = rolled_funnel
        except Exception:
            pass

    char: dict[str, Any] = {
        "id": uuid.uuid4().hex[:10],
        "name": generate_random_name(race_id, game, rng, include_surname=True),
        "player": "",
        "alignment": alignment,
        "deity": "",
        "age": age,
        "height": height,
        "weight": weight,
        "gender": "",
        "level": level,
        "xp": xp,
        "roll_method": chosen_method,
        "strict_rules": bool(resolved_hr["strict_rules"]),
        "max_hp_first": bool(resolved_hr["max_hp_first"]),
        "house_rules": resolved_hr,
        "progression_log": [],
        "ability_scores": final_scores,
        "roll_history": roll_history,
        "race_id": race_id,
        "class_id": class_id,
        "quasi_class_id": None,
        "hp_rolls": hp_rolls,
        "hp_override": None,
        "hp": hp,
        "starting_gold": gold,
        "gold_dice": gold_dice,
        "armor_id": "none",
        "shield_id": "none",
        "weapons": [],
        "gear": [],
        "cantrips_known": cantrips_known,
        "spells_known": spells_known,
        "bonus_languages": bonus_languages,
        "magic_items": [],
        "magic_item_roll": {},
        "include_retainers": False if is_peon else bool(include_retainers),
        "retainers": [],
        "followers": None,
        "notes": "",
        "plugin_data": plugin_data,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    # Equip starter pack fitting budget & race/class rules (skip for Level-0 peons)
    if not is_peon:
        apply_starter_pack(char, game)

    # Roll class-appropriate magic items (10% per level above 1 per item slot)
    if include_magic_items and not is_peon:
        magic_items, magic_summary = roll_magic_items(
            race, cls_data, level, game, rng=rng, chance_override_pct=magic_chance_override_pct
        )
        char["magic_items"] = magic_items
        char["magic_item_roll"] = magic_summary

    opt_all = include_optional_plugins is True
    opt_set = (
        {str(x) for x in include_optional_plugins}
        if isinstance(include_optional_plugins, (set, list, tuple))
        else set()
    )
    if opt_all and not is_peon:
        char["include_optional_plugins"] = [
            br["plugin_id"] for br in game.registry.background_rollers if br.get("optional")
        ]
    elif opt_set and not is_peon:
        char["include_optional_plugins"] = sorted(opt_set)

    # Roll plugin backgrounds (and opted-in optional plugin hooks) if enabled
    for roller in game.registry.background_rollers:
        pid = roller["plugin_id"]
        if roller.get("optional") and (is_peon or not (opt_all or pid in opt_set)):
            continue
        if not is_roller_eligible(roller, char, game):
            continue
        try:
            rolled_plugin = invoke_background_roller(roller["fn"], rng, char, game)
            if isinstance(rolled_plugin, dict) and rolled_plugin:
                char["plugin_data"][pid] = rolled_plugin
        except Exception:
            pass

    # Roll retainers (Level 2+) and stronghold followers (Level 9+) if requested
    if include_retainers and not is_peon:
        elig = retinue_eligibility(level, final_scores["CHA"], cls_data, game)
        if elig["retainer_eligible"]:
            rets, _ = generate_character_retainers(char, game, count=retainer_count, rng=rng)
            char["retainers"] = rets
        if elig["follower_eligible"]:
            fols, _ = generate_character_followers(char, game, rng=rng)
            char["followers"] = fols

    return char


def _parse_dice_formula(formula: str, rng: random.Random) -> tuple[list[int], int]:
    """Parse simple dice formulas like '3d6', '2d8', or '2d6+2' into individual rolls & flat bonus."""
    raw = (formula or "2d6").strip().lower().replace(" ", "")
    bonus = 0
    if "+" in raw:
        dice_part, bonus_part = raw.split("+", 1)
        try:
            bonus = int(bonus_part)
        except ValueError:
            bonus = 0
    else:
        dice_part = raw
    if "d" in dice_part:
        cnt_s, sides_s = dice_part.split("d", 1)
        try:
            count = max(1, min(20, int(cnt_s or 1)))
        except ValueError:
            count = 2
        try:
            sides = max(2, min(100, int(sides_s)))
        except ValueError:
            sides = 6
    else:
        count, sides = 2, 6
    rolls = [rng.randint(1, sides) for _ in range(count)]
    return rolls, bonus


def retinue_eligibility(
    level: int, cha_score: int, cls_data: dict[str, Any], game: GameData
) -> dict[str, Any]:
    """Return BFRPG eligibility rules for hiring retainers (L2+) and attracting stronghold followers (L9+)."""
    cfg = game.rules.get("retinue_rules") or {}
    ret_min = int(cfg.get("retainer_min_level", 2))
    fol_min = int(cfg.get("follower_min_level", 9))
    xp_share = str(cfg.get("retainer_xp_share", "1/2 XP share"))
    treasure_share = str(cfg.get("retainer_treasure_share", "15% share + upkeep"))

    class_max_lvl = int(cls_data.get("max_level") or 20)
    eff_level = max(1, min(class_max_lvl, int(level)))
    max_retainers, loyalty = ability_charisma_details(cha_score, game)

    ret_eligible = eff_level >= ret_min
    max_ret_lvl = max(1, eff_level // 2) if ret_eligible else 0
    fol_eligible = eff_level >= fol_min

    sh_map = cfg.get("stronghold_followers") or {}
    cid = str(cls_data.get("id", "fighter"))
    spec = dict(
        cls_data.get("followers")
        or sh_map.get(cid)
        or sh_map.get("default")
        or {
            "dice": "2d6",
            "stronghold": "Frontier Stronghold",
            "title": "Loyal Stronghold Followers",
            "roles": ["Man-at-Arms", "Scout", "Archer", "Steward"],
            "lieutenant": "Trusted Lieutenant",
        }
    )

    return {
        "effective_level": eff_level,
        "retainer_min_level": ret_min,
        "retainer_eligible": ret_eligible,
        "max_retainers": max_retainers,
        "max_retainer_level": max_ret_lvl,
        "loyalty": loyalty,
        "retainer_xp_share": xp_share,
        "retainer_treasure_share": treasure_share,
        "follower_min_level": fol_min,
        "follower_eligible": fol_eligible,
        "follower_spec": spec,
    }


def generate_character_retainers(
    char: dict[str, Any],
    game: GameData,
    count: int | None = None,
    rng: random.Random | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Generate BFRPG retainers (level <= employer_level // 2, count <= CHA cap) for eligible characters."""
    rng = rng or random.Random()
    cls_data = game.classes.get(char.get("class_id", "fighter")) or next(iter(game.classes.values()))
    cha_score = int((char.get("ability_scores") or {}).get("CHA", 10))
    level = int(char.get("level", 1))
    elig = retinue_eligibility(level, cha_score, cls_data, game)

    if not elig["retainer_eligible"]:
        return [], f"Level {elig['effective_level']} characters cannot hire retainers yet (requires Level {elig['retainer_min_level']}+)."

    cap = elig["max_retainers"]
    if count is None:
        target_count = rng.randint(1, cap)
    else:
        target_count = max(1, min(cap, int(count)))

    max_ret_lvl = elig["max_retainer_level"]
    base_loyalty = elig["loyalty"]
    share_label = f"{elig['retainer_xp_share']} · {elig['retainer_treasure_share']}"
    employer_align = str(char.get("alignment") or "Neutral")

    # Prefer classic adventuring races & classes for hired retainers
    race_pool = [r for r in ("human", "human", "dwarf", "elf", "halfling") if r in game.races]
    if not race_pool:
        race_pool = list(game.races.keys())
    class_pool = [c for c in ("fighter", "fighter", "fighter", "thief", "cleric", "magic_user") if c in game.classes]
    if not class_pool:
        class_pool = list(game.classes.keys())

    used_names: set[str] = {str(char.get("name") or "")}
    retainers: list[dict[str, Any]] = []

    for _ in range(target_count):
        rid = rng.choice(race_pool)
        race = game.races[rid]
        allowed = race.get("allowed_classes") or class_pool
        legal_classes = [c for c in class_pool if c in allowed]
        cid = rng.choice(legal_classes) if legal_classes else (allowed[0] if allowed else class_pool[0])
        cls_cap = int((game.classes.get(cid) or {}).get("max_level") or 20)
        ret_lvl = rng.randint(1, max(1, min(max_ret_lvl, cls_cap)))

        comp = create_random_character(
            game,
            rng=rng,
            method="3d6_assign",
            level=ret_lvl,
            allowed_class_ids=[cid],
            forced_race_id=rid,
            include_magic_items=False,
            include_retainers=False,
        )
        name = comp["name"]
        if name in used_names:
            name = generate_random_name(rid, game, rng, current_name=name, include_surname=True)
        used_names.add(name)

        cs = compute_sheet(comp, game)
        primary_w = cs["weapons"][0] if cs["weapons"] else None
        weapon_str = f"{primary_w['name']} ({primary_w['damage']})" if primary_w else "Club (1d4)"
        armor_str = cs["armor"]["name"]
        if cs["shield"]["id"] != "none":
            armor_str = f"{armor_str} + {cs['shield']['name']}"
        ret_align = employer_align if rng.random() < 0.7 else comp.get("alignment", "Neutral")

        retainers.append(
            {
                "id": comp["id"],
                "name": name,
                "race_id": cs["race"]["id"],
                "race_name": cs["race"]["name"],
                "class_id": cs["cls"]["id"],
                "class_name": cs["cls"]["name"],
                "level": cs["level"],
                "alignment": ret_align,
                "hp": cs["hp"],
                "hd_label": cs["hd_label"],
                "ac": cs["ac"],
                "melee_ab": cs["melee_ab"],
                "ranged_ab": cs["ranged_ab"],
                "move_ft": cs["move_ft"],
                "armor": armor_str,
                "primary_weapon": weapon_str,
                "loyalty": base_loyalty,
                "share": share_label,
                "demeanor": rng.choice(_RETAINER_DEMEANORS),
            }
        )

    msg = f"Recruited {len(retainers)} retainer(s) (CHA cap {cap}, loyalty {base_loyalty}, max level {max_ret_lvl})."
    return retainers, msg


def generate_character_followers(
    char: dict[str, Any],
    game: GameData,
    rng: random.Random | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Generate Level 9+ Stronghold Followers per BFRPG stronghold rules."""
    rng = rng or random.Random()
    cls_data = game.classes.get(char.get("class_id", "fighter")) or next(iter(game.classes.values()))
    cha_score = int((char.get("ability_scores") or {}).get("CHA", 10))
    level = int(char.get("level", 1))
    elig = retinue_eligibility(level, cha_score, cls_data, game)

    if not elig["follower_eligible"]:
        return None, f"Stronghold followers unlock at Level {elig['follower_min_level']}+ (currently Level {elig['effective_level']})."

    spec = elig["follower_spec"]
    formula = str(spec.get("dice", "2d6"))
    rolls, bonus = _parse_dice_formula(formula, rng)
    total_count = max(1, sum(rolls) + bonus)

    cid = str(cls_data.get("id", "fighter"))
    arch = _FOLLOWER_ARCHETYPE_STATS.get(cid, _FOLLOWER_ARCHETYPE_STATS["default"])
    morale = min(12, max(6, elig["loyalty"] + 1))

    # Appoint 1 named Lieutenant (Level 2 or 3) + distribute remaining ranks across unit roles
    lt_level = 2 if elig["effective_level"] < 13 else 3
    lt_race_id = str(char.get("race_id") or "human")
    if lt_race_id not in game.races:
        lt_race_id = "human"
    lt_char = create_random_character(
        game,
        rng=rng,
        method="3d6_assign",
        level=lt_level,
        allowed_class_ids=[cid] if cid in game.classes else None,
        forced_race_id=lt_race_id,
        include_magic_items=False,
        include_retainers=False,
    )
    lt_sheet = compute_sheet(lt_char, game)
    lieutenant = {
        "name": lt_char["name"],
        "title": str(spec.get("lieutenant", "Lieutenant")),
        "race_class": f"{lt_sheet['race']['name']} {lt_sheet['cls']['name']}",
        "level": lt_sheet["level"],
        "hp": lt_sheet["hp"],
        "ac": lt_sheet["ac"],
        "attack": f"{fmt_mod(lt_sheet['melee_ab'])} ({lt_sheet['weapons'][0]['name']})" if lt_sheet["weapons"] else fmt_mod(lt_sheet["melee_ab"]),
        "morale": morale,
    }

    roles = list(spec.get("roles") or ["Footman", "Scout", "Archer"])
    remaining = max(0, total_count - 1)
    counts_by_role: dict[str, int] = {}
    if remaining > 0:
        num_buckets = min(len(roles), remaining)
        chosen_roles = roles[:num_buckets]
        for idx in range(remaining):
            role_name = chosen_roles[idx % num_buckets]
            counts_by_role[role_name] = counts_by_role.get(role_name, 0) + 1

    units = [
        {
            "count": cnt,
            "role": role_name,
            "hd": arch["hd"],
            "hp_each": arch["hp_each"],
            "ac": arch["ac"],
            "attack": arch["attack"],
            "morale": morale,
            "equipment": arch["equip"],
        }
        for role_name, cnt in counts_by_role.items()
    ]

    bundle = {
        "stronghold": str(spec.get("stronghold", "Frontier Stronghold")),
        "title": str(spec.get("title", "Loyal Followers")),
        "formula": formula,
        "dice": rolls,
        "bonus": bonus,
        "total_count": total_count,
        "lieutenant": lieutenant,
        "units": units,
        "upkeep": "Maintained by stronghold revenue; garrison & defend stronghold rather than delve dungeons.",
    }
    dice_txt = " + ".join(str(d) for d in rolls)
    msg = f"Attracted {total_count} stronghold follower(s) ({formula}: [{dice_txt}]) for your {bundle['stronghold']}."
    return bundle, msg


def advance_character_level(
    char: dict[str, Any],
    game: GameData,
    rng: random.Random | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Advance an existing character by +1 level, preserving prior hp_rolls and logging for single-step undo."""
    rng = rng or random.Random()
    race = game.races.get(char.get("race_id", "human")) or next(iter(game.races.values()))
    cls_data = game.classes.get(char.get("class_id", "fighter")) or next(iter(game.classes.values()))
    lvl_table = cls_data.get("levels", {})
    numeric_lvls = sorted(int(k) for k in lvl_table.keys() if str(k).isdigit())
    class_max_lvl = int(cls_data.get("max_level") or (numeric_lvls[-1] if numeric_lvls else 20))
    raw_lvl = int(char.get("level", 1))
    if raw_lvl == 0:
        ok, msg, _ = graduate_funnel_character(char, char.get("class_id", "fighter"), game, rng=rng)
        entry = (char.get("progression_log") or [{}])[-1] if ok else {}
        return ok, msg, entry
    cur_lvl = max(1, min(class_max_lvl, raw_lvl))

    if cur_lvl >= class_max_lvl:
        return False, f"{cls_data['name']} is already at maximum level (Level {class_max_lvl}).", {}

    hr = resolve_house_rules(char, game)
    hd = effective_hit_die(race, cls_data)
    hp_after_9 = int(cls_data.get("hp_after_9", 2))
    con_mod = ability_mod((char.get("ability_scores") or {}).get("CON", 10), game)

    cur_hd_lvls = min(cur_lvl, 9)
    rolls = [int(r) for r in (char.get("hp_rolls") or [])[:cur_hd_lvls]]
    while len(rolls) < cur_hd_lvls:
        rolls.append(
            roll_single_hp_die(
                hd,
                is_first=(len(rolls) == 0),
                max_first=bool(hr["max_hp_first"]),
                reroll_1s=bool(hr["reroll_hp_1s"]),
                rng=rng,
            )
        )

    new_lvl = cur_lvl + 1
    if new_lvl <= 9:
        new_die: int | None = roll_single_hp_die(
            hd,
            is_first=False,
            max_first=bool(hr["max_hp_first"]),
            reroll_1s=bool(hr["reroll_hp_1s"]),
            rng=rng,
        )
        rolls.append(new_die)
        hp_gained = max(1, new_die + con_mod)
    else:
        new_die = None
        hp_gained = max(0, hp_after_9)

    char["level"] = new_lvl
    char["hp_rolls"] = rolls
    char["hp_override"] = None
    char["hp"] = calculate_hp(new_lvl, hd, con_mod, rolls, hp_after_9=hp_after_9)

    prev_xp = int(char.get("xp", 0) or 0)
    new_lvl_xp = int((lvl_table.get(str(new_lvl), {}) or {}).get("xp", prev_xp))
    if prev_xp < new_lvl_xp:
        char["xp"] = new_lvl_xp

    # Spell slots unlocked delta (cantrips stored separately under cantrips_known)
    old_slots = get_spell_slots(cls_data, cur_lvl, game=game)
    new_slots = get_spell_slots(cls_data, new_lvl, game=game)
    cantrips_added: list[str] = []
    spells_added: list[str] = []
    spell_type = cls_data.get("spellcaster")
    if spell_type:
        sp_book = game.spells.get(spell_type) or {}
        known_c = list(char.get("cantrips_known") or [])
        known_c_set = set(known_c)
        known = list(char.get("spells_known") or [])
        known_set = set(known)
        for sp_lvl, new_cnt in new_slots.items():
            old_cnt = int(old_slots.get(sp_lvl, 0))
            delta = new_cnt - old_cnt
            if delta > 0:
                if sp_lvl == "0":
                    c_cands = [sp["name"] for sp in sp_book.get("0", []) if sp["name"] not in known_c_set]
                    pick_n = min(delta, len(c_cands))
                    if pick_n > 0:
                        picked = rng.sample(c_cands, pick_n)
                        known_c.extend(picked)
                        known_c_set.update(picked)
                        cantrips_added.extend(picked)
                else:
                    candidates = [sp["name"] for sp in sp_book.get(sp_lvl, []) if sp["name"] not in known_set]
                    pick_n = min(delta, len(candidates))
                    if pick_n > 0:
                        picked = rng.sample(candidates, pick_n)
                        known.extend(picked)
                        known_set.update(picked)
                        spells_added.extend(picked)
        char["cantrips_known"] = known_c
        char["spells_known"] = known

    milestones: list[str] = []
    ret_cfg = game.rules.get("retinue_rules") or {}
    ret_min = int(ret_cfg.get("retainer_min_level", 2))
    fol_min = int(ret_cfg.get("follower_min_level", 9))
    if cur_lvl < ret_min <= new_lvl:
        milestones.append("Retainers unlocked (Section 5)")
    if cur_lvl < fol_min <= new_lvl:
        milestones.append("Stronghold Followers unlocked (Section 5)")
    newly_unlocked_c0 = new_slots.get("0", 0) > 0 and int(old_slots.get("0", 0)) == 0
    if newly_unlocked_c0:
        milestones.append("Cantrips/Orisons (L0) unlocked")
    newly_unlocked_spell_lvls = [
        k for k, v in new_slots.items() if k != "0" and v > 0 and int(old_slots.get(k, 0)) == 0
    ]
    if newly_unlocked_spell_lvls:
        milestones.append("Spell Level " + "/".join(newly_unlocked_spell_lvls) + " unlocked")

    entry = {
        "from_level": cur_lvl,
        "to_level": new_lvl,
        "prev_xp": prev_xp,
        "die_roll": new_die,
        "hp_gained": hp_gained,
        "new_slots": {k: v for k, v in new_slots.items() if v > int(old_slots.get(k, 0))},
        "cantrips_added": cantrips_added,
        "spells_added": spells_added,
        "milestones": milestones,
    }
    char.setdefault("progression_log", []).append(entry)

    roll_note = f"d{hd}={new_die}, +{hp_gained} HP" if new_die is not None else f"+{hp_gained} flat HP"
    parts = [f"Advanced to Level {new_lvl} ({roll_note}, total {char['hp']} HP)"]
    if spells_added:
        parts.append(f"added spell(s): {', '.join(spells_added)}")
    if milestones:
        parts.append("; ".join(milestones))
    return True, " · ".join(parts) + ".", entry


def revert_character_level(char: dict[str, Any], game: GameData) -> tuple[bool, str]:
    """Safely step down 1 level, using progression_log when available."""
    race = game.races.get(char.get("race_id", "human")) or next(iter(game.races.values()))
    cls_data = game.classes.get(char.get("class_id", "fighter")) or next(iter(game.classes.values()))
    raw_lvl = int(char.get("level", 1))
    if raw_lvl <= 0:
        return False, "Character is already at Level 0 (Peon)."
    cur_lvl = max(1, raw_lvl)
    if cur_lvl <= 1:
        return False, "Character is already at Level 1."

    prog = list(char.get("progression_log") or [])
    if prog and int(prog[-1].get("to_level", 0)) == cur_lvl:
        entry = prog.pop()
        char["progression_log"] = prog
        new_lvl = max(1, min(cur_lvl - 1, int(entry.get("from_level", cur_lvl - 1))))
        if "prev_xp" in entry:
            char["xp"] = int(entry["prev_xp"])
        added_c = set(entry.get("cantrips_added") or [])
        if added_c:
            char["cantrips_known"] = [sp for sp in (char.get("cantrips_known") or []) if sp not in added_c]
        added = set(entry.get("spells_added") or [])
        if added:
            char["spells_known"] = [sp for sp in (char.get("spells_known") or []) if sp not in added]
    else:
        new_lvl = cur_lvl - 1

    char["level"] = new_lvl
    hd = effective_hit_die(race, cls_data)
    hp_after_9 = int(cls_data.get("hp_after_9", 2))
    con_mod = ability_mod((char.get("ability_scores") or {}).get("CON", 10), game)

    rolls = list(char.get("hp_rolls") or [])
    target_hd_lvls = min(new_lvl, 9)
    if cur_lvl <= 9 and len(rolls) > target_hd_lvls:
        rolls = rolls[:target_hd_lvls]
    while len(rolls) < target_hd_lvls:
        rolls.append(max(1, hd // 2 + 1))
    char["hp_rolls"] = rolls[:target_hd_lvls]
    char["hp_override"] = None
    char["hp"] = calculate_hp(new_lvl, hd, con_mod, char["hp_rolls"], hp_after_9=hp_after_9)

    cha_score = int((char.get("ability_scores") or {}).get("CHA", 10))
    elig = retinue_eligibility(new_lvl, cha_score, cls_data, game)
    if not elig["retainer_eligible"]:
        char["retainers"] = []
    elif isinstance(char.get("retainers"), list):
        char["retainers"] = char["retainers"][: elig["max_retainers"]]
    if not elig["follower_eligible"]:
        char["followers"] = None

    return True, f"Reverted to Level {new_lvl} ({char['hp']} HP)."


def create_default_character(game: GameData, rng: random.Random | None = None) -> dict[str, Any]:
    return create_random_character(game, rng=rng, method="4d6_drop_lowest", level=1)


def validate_race_class(
    char: dict[str, Any],
    race: dict[str, Any],
    cls_data: dict[str, Any],
    strict_rules: bool | None = None,
) -> dict[str, Any]:
    """Return structured eligibility checks for selected race & class."""
    if strict_rules is None:
        raw_hr = char.get("house_rules") if isinstance(char.get("house_rules"), dict) else {}
        if "strict_rules" in raw_hr:
            strict = _to_bool(raw_hr.get("strict_rules"), True)
        elif "strict_rules" in char:
            strict = _to_bool(char.get("strict_rules"), True)
        else:
            strict = True
    else:
        strict = bool(strict_rules)

    scores = char["ability_scores"]
    raw_issues: list[str] = []

    allowed_classes = race.get("allowed_classes", [])
    if allowed_classes and cls_data["id"] not in allowed_classes:
        raw_issues.append(f"{race['name']} cannot select the {cls_data['name']} class under core rules.")

    for ab, minimum in race.get("ability_min", {}).items():
        if int(scores.get(ab, 0)) < int(minimum):
            raw_issues.append(f"{race['name']} requires {ab} {minimum}+ (currently {scores.get(ab, 0)}).")

    for ab, maximum in race.get("ability_max", {}).items():
        if int(scores.get(ab, 0)) > int(maximum):
            raw_issues.append(f"{race['name']} maximum {ab} is {maximum} (currently {scores.get(ab, 0)}).")

    for pr in cls_data.get("prime_requisites", []):
        min_req = int((cls_data.get("ability_min") or {}).get(pr, 9))
        if int(scores.get(pr, 0)) < min_req:
            raw_issues.append(f"{cls_data['name']} requires Prime Requisite {pr} {min_req}+ (currently {scores.get(pr, 0)}).")

    for ab, minimum in (cls_data.get("ability_min") or {}).items():
        if ab in cls_data.get("prime_requisites", []):
            continue
        if int(scores.get(ab, 0)) < int(minimum):
            raw_issues.append(f"{cls_data['name']} requires {ab} {minimum}+ (currently {scores.get(ab, 0)}).")

    if strict:
        return {
            "valid": len(raw_issues) == 0,
            "strict": True,
            "issues": raw_issues,
            "advisories": [],
        }
    return {
        "valid": True,
        "strict": False,
        "issues": [],
        "advisories": [f"[Relaxed] {msg}" for msg in raw_issues],
    }


def validate_quasi_class(
    char: dict[str, Any],
    cls_data: dict[str, Any],
    quasi_class: dict[str, Any],
    strict_rules: bool = True,
) -> dict[str, Any]:
    """Return structured eligibility checks for an optional quasi-class overlay."""
    scores = char.get("ability_scores") or {}
    raw_issues: list[str] = []
    qc_name = str(quasi_class.get("name") or quasi_class.get("id") or "Quasi-Class")

    if int(char.get("level", 1)) == 0:
        raw_issues.append(f"{qc_name} quasi-class cannot be applied to a Level-0 Peon (select post-graduation).")

    allowed_base = [str(c).strip().lower() for c in (quasi_class.get("allowed_base_classes") or []) if str(c).strip()]
    cls_id = str(cls_data.get("id") or "").strip().lower()
    if allowed_base and cls_id not in allowed_base:
        raw_issues.append(f"{qc_name} quasi-class cannot be applied to the {cls_data.get('name', cls_id)} class.")

    for ab, minimum in (quasi_class.get("ability_min") or {}).items():
        cur_val = int(scores.get(ab, 0))
        if cur_val < int(minimum):
            raw_issues.append(f"{qc_name} requires {ab} {minimum}+ (currently {cur_val}).")

    for ab, maximum in (quasi_class.get("ability_max") or {}).items():
        cur_val = int(scores.get(ab, 0))
        if cur_val > int(maximum):
            raw_issues.append(f"{qc_name} maximum {ab} is {maximum} (currently {cur_val}).")

    if strict_rules:
        return {
            "valid": len(raw_issues) == 0,
            "strict": True,
            "issues": raw_issues,
            "advisories": [],
        }
    return {
        "valid": True,
        "strict": False,
        "issues": [],
        "advisories": [f"[Relaxed] {msg}" for msg in raw_issues],
    }


def check_equipment_restrictions(
    char: dict[str, Any],
    race: dict[str, Any],
    cls_data: dict[str, Any],
    game: GameData,
    quasi_class: dict[str, Any] | None = None,
) -> list[str]:
    warnings: list[str] = []
    armor = game.armor_map().get(char.get("armor_id", "none"))
    shield = game.shield_map().get(char.get("shield_id", "none"))
    allowed_armor = list(cls_data.get("armor_allowed", ["none", "leather", "metal"]))
    shield_allowed = bool(cls_data.get("shield_allowed", True))
    bonus_weapons: set[str] = set()
    ignore_wr_for_bonus = True

    if isinstance(quasi_class, dict):
        for cat in quasi_class.get("allowed_armor_additions") or []:
            if cat not in allowed_armor:
                allowed_armor.append(cat)
        eq_ov = quasi_class.get("equipment_restrictions_override") or {}
        if eq_ov.get("allow_shield") is not None:
            shield_allowed = bool(eq_ov["allow_shield"])
        if "ignore_weapon_restriction_for_bonus" in eq_ov:
            ignore_wr_for_bonus = bool(eq_ov["ignore_weapon_restriction_for_bonus"])
        bonus_weapons = {str(w).strip().lower() for w in (quasi_class.get("bonus_weapons") or []) if str(w).strip()}

    cls_label = f"{cls_data['name']} ({quasi_class['name']})" if isinstance(quasi_class, dict) else cls_data["name"]
    if armor and armor.get("category", "none") not in allowed_armor:
        warnings.append(f"{cls_label} cannot wear {armor['name']}.")
    if shield and shield["id"] != "none" and not shield_allowed:
        warnings.append(f"{cls_label} cannot use a shield.")

    w_map = game.weapon_map()
    cls_wr = cls_data.get("weapon_restriction", "none")
    race_wr = race.get("weapon_restrictions", "none")

    for wid in char.get("weapons", []):
        w = w_map.get(wid)
        if not w:
            continue
        is_bonus = ignore_wr_for_bonus and (str(wid).strip().lower() in bonus_weapons)
        if not is_bonus and cls_wr == "blunt_only" and not w.get("blunt", False):
            warnings.append(f"{cls_data['name']} is restricted to blunt weapons ({w['name']}).")
        if not is_bonus and cls_wr == "mu_only" and not w.get("mu_allowed", False):
            warnings.append(f"{cls_data['name']} cannot wield {w['name']}.")
        if race_wr == "no_large_weapons" and w.get("large", False):
            warnings.append(f"{race['name']} cannot wield large/two-handed weapon ({w['name']}).")

    return warnings


def apply_starter_pack(char: dict[str, Any], game: GameData) -> tuple[bool, str]:
    cls_id = char.get("class_id", "fighter")
    packs = game.equipment.get("starter_packs", {})
    pack = packs.get(cls_id) or packs.get("fighter")
    if not pack:
        return False, "No starter pack configured."

    race = game.races.get(char.get("race_id", "human"), {})
    cls_data = game.classes.get(cls_id, {})
    armor_map = game.armor_map()
    shield_map = game.shield_map()
    w_map = game.weapon_map()
    g_map = game.gear_map()

    budget = int(char.get("starting_gold", 100))
    chosen_armor = pack.get("armor", "none")
    chosen_shield = pack.get("shield", "none")
    chosen_weapons = list(pack.get("weapons", []))
    chosen_gear = list(pack.get("gear", []))

    # Adapt large weapons automatically for Dwarves/Halflings/Gnomes
    if race.get("weapon_restrictions") == "no_large_weapons":
        adapted = []
        for wid in chosen_weapons:
            w = w_map.get(wid)
            if w and w.get("large"):
                if wid == "quarterstaff":
                    adapted.append("club")
                elif wid == "longbow":
                    adapted.append("shortbow")
                elif wid == "two_handed_sword":
                    adapted.append("shortsword")
                else:
                    adapted.append("hand_axe")
            else:
                adapted.append(wid)
        chosen_weapons = adapted

    # Respect budget by stepping down armor if needed
    def pack_cost(aid: str, sid: str, wids: list[str], gids: list[str]) -> float:
        return (
            float(armor_map.get(aid, {}).get("cost_gp", 0))
            + float(shield_map.get(sid, {}).get("cost_gp", 0))
            + sum(float(w_map.get(w, {}).get("cost_gp", 0)) for w in wids)
            + sum(float(g_map.get(g, {}).get("cost_gp", 0)) for g in gids)
        )

    cost = pack_cost(chosen_armor, chosen_shield, chosen_weapons, chosen_gear)
    if cost > budget and chosen_armor == "chain_mail" and "leather" in cls_data.get("armor_allowed", []):
        chosen_armor = "leather"
        cost = pack_cost(chosen_armor, chosen_shield, chosen_weapons, chosen_gear)
    if cost > budget and chosen_armor == "leather":
        chosen_armor = "none"
        cost = pack_cost(chosen_armor, chosen_shield, chosen_weapons, chosen_gear)
    while cost > budget and chosen_gear:
        chosen_gear.pop()
        cost = pack_cost(chosen_armor, chosen_shield, chosen_weapons, chosen_gear)

    char["armor_id"] = chosen_armor
    char["shield_id"] = chosen_shield
    char["weapons"] = chosen_weapons
    char["gear"] = chosen_gear

    # Keep spellbook aligned if class casts arcane/necromantic/illusionist/druid spells
    sp_type = cls_data.get("spellcaster")
    if sp_type in ("magic_user", "necromancer", "illusionist", "witch_bfrpg") and not char.get("spells_known"):
        sp_list = [sp["name"] for sp in (game.spells.get(sp_type) or {}).get("1", [])]
        if "Read Magic" in sp_list:
            second = next((n for n in sp_list if n != "Read Magic"), "Read Magic")
            char["spells_known"] = ["Read Magic", second]
        elif sp_list:
            char["spells_known"] = [sp_list[0]]
    elif sp_type == "druid" and not char.get("spells_known"):
        sp_list = [sp["name"] for sp in (game.spells.get("druid") or {}).get("1", [])]
        if sp_list:
            char["spells_known"] = [sp_list[0]]

    return True, f"Equipped {pack.get('label', 'Starter Pack')} ({int(cost)} gp spent)."


def _item_slots(item: dict[str, Any], kind: str) -> int:
    """Return item-slot cost using optional explicit 'slots' metadata or OSE/Knave defaults."""
    explicit = item.get("slots")
    if explicit is not None:
        try:
            return max(0, int(explicit))
        except (TypeError, ValueError):
            pass
    if kind == "armor":
        cat = str(item.get("category", "none"))
        if cat == "none":
            return 0
        return 1 if cat == "leather" else 2
    if kind == "shield":
        return 0 if item.get("id") == "none" else 1
    if kind == "weapon":
        return 2 if (item.get("large") or float(item.get("weight", 0)) >= 10) else 1
    # gear
    wt = float(item.get("weight", 0))
    if item.get("id") == "backpack" or wt <= 0:
        return 0
    return 2 if wt > 10 else 1


def _compute_slot_encumbrance(
    armor: dict[str, Any],
    shield: dict[str, Any],
    weapons_list: list[dict[str, Any]],
    gear_list: list[dict[str, Any]],
    remaining_gp: float,
    include_coin_weight: bool,
    mods: dict[str, int],
    enc: dict[str, Any],
) -> dict[str, Any]:
    """Compute slot-based encumbrance (Knave / OSE variant)."""
    item_slots = (
        _item_slots(armor, "armor")
        + _item_slots(shield, "shield")
        + sum(_item_slots(w, "weapon") for w in weapons_list)
        + sum(_item_slots(g, "gear") for g in gear_list)
    )
    coins_per_slot = max(1, int(enc.get("coins_per_slot", 100)))
    coin_slots = (
        ((int(max(0.0, remaining_gp)) + coins_per_slot - 1) // coins_per_slot)
        if (include_coin_weight and remaining_gp > 0)
        else 0
    )
    total_slots = item_slots + coin_slots
    str_mod = int(mods.get("STR", 0))
    per_mod = int(enc.get("slots_per_str_mod", 2))
    slots_light = max(6, int(enc.get("slots_light_base", 10)) + str_mod * per_mod)
    slots_heavy = max(slots_light + 4, int(enc.get("slots_heavy_base", 16)) + str_mod * per_mod)
    return {
        "item_slots": item_slots,
        "coin_slots": coin_slots,
        "total_slots": total_slots,
        "slots_light": slots_light,
        "slots_heavy": slots_heavy,
    }


def compute_sheet(char: dict[str, Any], game: GameData) -> dict[str, Any]:
    """Compute all derived Basic Fantasy RPG character statistics from raw character JSON."""
    race = game.races.get(char.get("race_id", "human")) or next(iter(game.races.values()))
    cls_data = game.classes.get(char.get("class_id", "fighter")) or next(iter(game.classes.values()))
    house_rules = resolve_house_rules(char, game)

    lvl_table = cls_data.get("levels", {})
    numeric_lvls = sorted(int(k) for k in lvl_table.keys() if str(k).isdigit())
    class_max_lvl = int(cls_data.get("max_level") or (numeric_lvls[-1] if numeric_lvls else 20))
    requested_level = int(char.get("level", 1))
    is_peon = (requested_level == 0)
    level = 0 if is_peon else min(max(1, requested_level), class_max_lvl)
    lvl_key = str(level)
    lvl_data = lvl_table.get(lvl_key)
    if lvl_data is None and numeric_lvls and not is_peon:
        below = [n for n in numeric_lvls if n <= level]
        lvl_data = lvl_table.get(str(max(below) if below else numeric_lvls[0])) or {}
    lvl_data = lvl_data or {}
    next_lvl_data = lvl_table.get(str(level + 1))

    scores = {k: max(3, min(18, int(char.get("ability_scores", {}).get(k, 10)))) for k in ABILITY_KEYS}
    mods = {k: ability_mod(scores[k], game) for k in ABILITY_KEYS}
    retainers, loyalty = ability_charisma_details(scores["CHA"], game)

    if is_peon:
        hd = 4
        hp_after_9 = 0
        hd_levels = 1
        flat_levels = 0
        flat_hp_bonus = 0
        hd_label = "1d4 (Level-0 Peon)"
        hp_rolls = list(char.get("hp_rolls") or [2])
        computed_hp = max(1, int(hp_rolls[0]) + mods["CON"])
        hp_override = char.get("hp_override")
        hp = max(1, int(hp_override)) if hp_override not in (None, "") else computed_hp
        peon_cls = dict(cls_data)
        peon_cls["name"] = "Level-0 Peon"
        peon_cls["id"] = "peon"
        peon_cls["spellcaster"] = None
        peon_cls["turn_undead"] = False
        peon_cls["prime_requisites"] = []
        peon_cls["features"] = ["Normal Man (no class abilities yet; graduate to Level 1 upon surviving the funnel)"]
        cls_data = peon_cls
    else:
        hd = effective_hit_die(race, cls_data)
        hp_after_9 = int(cls_data.get("hp_after_9", 2))
        hd_levels = min(level, 9)
        flat_levels = max(0, level - 9)
        flat_hp_bonus = flat_levels * max(0, hp_after_9)
        hd_label = f"{hd_levels}d{hd}+{flat_hp_bonus}" if flat_hp_bonus > 0 else f"{hd_levels}d{hd}"

        hp_rolls = list(char.get("hp_rolls") or [])
        while len(hp_rolls) < hd_levels:
            hp_rolls.append(max(1, hd // 2 + 1))
        computed_hp = calculate_hp(level, hd, mods["CON"], hp_rolls[:hd_levels], hp_after_9=hp_after_9)
        hp_override = char.get("hp_override")
        hp = max(1, int(hp_override)) if hp_override not in (None, "") else computed_hp

    # Armor, Shield, AC (and optional Classic B/X Descending AC)
    armor = game.armor_map().get(char.get("armor_id", "none"), {"id": "none", "name": "No Armor", "ac": 11, "cost_gp": 0, "weight": 0, "slots": 0, "category": "none"})
    shield = game.shield_map().get(char.get("shield_id", "none"), {"id": "none", "name": "No Shield", "ac_bonus": 0, "cost_gp": 0, "weight": 0, "slots": 0})
    ac = int(armor.get("ac", 11)) + int(shield.get("ac_bonus", 0)) + mods["DEX"]
    ac_vs_large = ac + int(race.get("ac_bonus_vs_large", 0))
    dac_base = int(house_rules.get("dac_base", 19))
    ac_desc = dac_base - ac
    ac_desc_vs_large = dac_base - ac_vs_large
    show_descending_ac = bool(house_rules.get("show_descending_ac", False))

    base_ab = 0 if is_peon else int(lvl_data.get("attack_bonus", 0))
    melee_ab = base_ab + mods["STR"] + int(race.get("attack_bonuses", {}).get("melee", 0))
    ranged_ab = base_ab + mods["DEX"] + int(race.get("attack_bonuses", {}).get("ranged", 0))
    initiative_mod = mods["DEX"] + int(race.get("initiative_bonus", 0))

    # Saving throws (base target + racial bonus + optional WIS mod on mental saves)
    base_saves = {} if is_peon else lvl_data.get("saves", {})
    race_save_bonuses = {} if (is_peon or cls_data.get("ignore_racial_save_bonuses")) else race.get("saving_throw_bonuses", {})
    wis_mental = bool(house_rules.get("wis_mental_saves", False))
    mental_save_keys = {"magic_wands", "spells"}
    saves = []
    for cat in game.rules.get("saving_throw_categories", []):
        k = cat["key"]
        base_target = 17 if is_peon else int(base_saves.get(k, 15))
        bonus = 0 if is_peon else int(race_save_bonuses.get(k, 0))
        wis_bonus = mods["WIS"] if (wis_mental and k in mental_save_keys and not is_peon) else 0
        effective_target = max(2, base_target - bonus - wis_bonus)
        saves.append({
            "key": k,
            "label": cat["label"],
            "short": cat["short"],
            "base": base_target,
            "bonus": bonus,
            "wis_bonus": wis_bonus,
            "target": effective_target,
        })

    # Resolve optional quasi-class overlay (never applied to Level-0 peons)
    raw_qc_id = str(char.get("quasi_class_id") or "").strip().lower() or None
    quasi_class: dict[str, Any] | None = None
    qc_missing_id: str | None = None
    if not is_peon and raw_qc_id:
        found_qc = getattr(game, "quasi_classes", {}).get(raw_qc_id)
        if found_qc is not None:
            quasi_class = found_qc
        else:
            qc_missing_id = raw_qc_id
    xp_surcharge_pct = 0 if (is_peon or quasi_class is None) else int(quasi_class.get("xp_surcharge_pct", 0))
    base_xp_next = next_lvl_data.get("xp") if (next_lvl_data and not is_peon) else None
    xp_next = (
        int(round(int(base_xp_next) * (1.0 + xp_surcharge_pct / 100.0)))
        if (base_xp_next is not None and xp_surcharge_pct > 0)
        else base_xp_next
    )
    qc_features = list(quasi_class.get("features") or []) if quasi_class else []
    class_display_name = f"{cls_data['name']} · {quasi_class['name']}" if quasi_class else cls_data["name"]

    # Prime requisite XP bonus/penalty + racial XP bonus (strictly separate from quasi-class xp_surcharge_pct)
    xp_pct = 0 if is_peon else int(race.get("xp_bonus_pct", 0))
    primes = [] if is_peon else cls_data.get("prime_requisites", [])
    if primes:
        pr_min = min(scores.get(p, 10) for p in primes)
        for rule in game.rules.get("prime_req_xp_rules", []):
            if rule["min"] <= pr_min <= rule["max"]:
                xp_pct += int(rule["pct"])
                break

    # Languages (deduplicated, preserving order; innate languages never consume bonus slots)
    base_langs: list[str] = []
    base_lang_keys: set[str] = set()
    for lang in race.get("base_languages", ["Common"]):
        clean = str(lang).strip()
        key = clean.casefold()
        if clean and key not in base_lang_keys:
            base_langs.append(clean)
            base_lang_keys.add(key)
    bonus_lang_slots = max(0, mods["INT"])
    raw_bonus_langs: list[str] = []
    seen_bonus_keys: set[str] = set()
    for lang in char.get("bonus_languages") or []:
        clean = str(lang).strip()
        key = clean.casefold()
        if not clean or key in base_lang_keys or key in seen_bonus_keys:
            continue
        raw_bonus_langs.append(clean)
        seen_bonus_keys.add(key)
    chosen_bonus_langs = raw_bonus_langs[:bonus_lang_slots]
    inactive_bonus_langs = raw_bonus_langs[bonus_lang_slots:]
    languages = base_langs + chosen_bonus_langs

    # Equipment totals, coin weight & encumbrance (lbs vs slots)
    w_map = game.weapon_map()
    g_map = game.gear_map()
    weapons_list = [w_map[wid] for wid in char.get("weapons", []) if wid in w_map]
    gear_list = [g_map[gid] for gid in char.get("gear", []) if gid in g_map]

    spent_gp = (
        float(armor.get("cost_gp", 0))
        + float(shield.get("cost_gp", 0))
        + sum(float(w.get("cost_gp", 0)) for w in weapons_list)
        + sum(float(g.get("cost_gp", 0)) for g in gear_list)
    )
    remaining_gp = round(float(char.get("starting_gold", 0)) - spent_gp, 1)

    enc = game.rules.get("encumbrance", {})
    include_coin_weight = bool(house_rules.get("include_coin_weight", False))
    coins_per_lb = max(1.0, float(enc.get("coins_per_lb", 10)))
    coin_weight = round(max(0.0, remaining_gp) / coins_per_lb, 1) if include_coin_weight else 0.0

    gear_weight = (
        float(armor.get("weight", 0))
        + float(shield.get("weight", 0))
        + sum(float(w.get("weight", 0)) for w in weapons_list)
        + sum(float(g.get("weight", 0)) for g in gear_list)
    )
    total_weight = round(gear_weight + coin_weight, 1)

    str_cap_bonus = max(0, mods["STR"] * int(enc.get("strength_bonus_per_mod_lbs", 15)))
    light_limit = int(enc.get("light_max_lbs", 50)) + str_cap_bonus
    heavy_limit = int(enc.get("heavy_max_lbs", 100)) + str_cap_bonus

    slot_info = _compute_slot_encumbrance(
        armor, shield, weapons_list, gear_list, remaining_gp, include_coin_weight, mods, enc
    )
    encumbrance_mode = str(house_rules.get("encumbrance_mode", "weight"))

    arm_cat = armor.get("category", "none")
    if arm_cat == "metal":
        base_move = int(enc.get("metal_base_move", 20))
    elif arm_cat == "leather":
        base_move = int(enc.get("leather_base_move", 30))
    else:
        base_move = int(enc.get("unarmored_base_move", 40))

    if encumbrance_mode == "slots":
        if slot_info["total_slots"] <= slot_info["slots_light"]:
            enc_tier = "Light Load"
            move_ft = base_move
        elif slot_info["total_slots"] <= slot_info["slots_heavy"]:
            enc_tier = "Heavy Load"
            move_ft = max(10, base_move - int(enc.get("heavy_load_penalty_ft", 10)))
        else:
            enc_tier = "Overloaded"
            move_ft = 10
    else:
        if total_weight <= light_limit:
            enc_tier = "Light Load"
            move_ft = base_move
        elif total_weight <= heavy_limit:
            enc_tier = "Heavy Load"
            move_ft = max(10, base_move - int(enc.get("heavy_load_penalty_ft", 10)))
        else:
            enc_tier = "Overloaded"
            move_ft = 10

    raw_thief = {} if is_peon else (cls_data.get("thief_skills") or {})
    thief_skills = raw_thief.get(lvl_key)
    if thief_skills is None and raw_thief:
        # Fall back to highest defined level <= current level
        valid_keys = [int(k) for k in raw_thief.keys() if str(k).isdigit() and int(k) <= level]
        if valid_keys:
            thief_skills = raw_thief.get(str(max(valid_keys)))
        else:
            thief_skills = raw_thief.get("1")

    turn_undead = None
    if not is_peon and cls_data.get("turn_undead"):
        tu_table = cls_data.get("turn_undead_table")
        if isinstance(tu_table, dict) and tu_table:
            cand = tu_table.get(lvl_key)
        else:
            cand = cls_data.get("turn_undead_l1")
        if isinstance(cand, dict) and any(str(v).strip().lower() not in ("no", "—", "-") for v in cand.values()):
            turn_undead = cand

    spell_type = None if is_peon else cls_data.get("spellcaster")
    spell_slots = get_spell_slots(cls_data, level, game=game) if spell_type else {}
    cantrip_slots = int(spell_slots.get("0", 0))
    spells_l1_slots = int(spell_slots.get("1", 0))
    cantrips_known = [] if is_peon else [str(x) for x in (char.get("cantrips_known") or []) if str(x).strip()]
    available_spells_by_level: dict[str, list[dict[str, Any]]] = {}
    available_spells: list[dict[str, Any]] = []
    if spell_type:
        sp_book = game.spells.get(spell_type) or {}
        if spell_slots:
            for sp_lvl in spell_slots.keys():
                lst = list(sp_book.get(sp_lvl, []))
                if lst:
                    available_spells_by_level[sp_lvl] = lst
        elif sp_book.get("1"):
            available_spells_by_level["1"] = list(sp_book.get("1", []))
        available_spells = available_spells_by_level.get("1", list(sp_book.get("1", [])))

    # Structured secondary skills / specialties (never applied to Level-0 peons)
    secondary_skills: list[dict[str, Any]] = []
    if not is_peon:
        pdata = char.get("plugin_data") or {}
        if isinstance(pdata, dict):
            for rtid, rt_def in game.random_tables.items():
                if str(rt_def.get("purpose") or "").strip().lower() == "secondary_skill":
                    rolled = pdata.get(rtid)
                    if isinstance(rolled, dict) and rolled:
                        secondary_skills.extend(RandomTableHandler.extract_secondary_skills(rt_def, rolled))

    # Plugin note hooks (plus preserved funnel occupation history for peons & graduated survivors)
    plugin_notes: list[str] = []
    funnel_data = (char.get("plugin_data") or {}).get("funnel_occupations")
    if isinstance(funnel_data, dict) and funnel_data and "funnel_occupations" in game.random_tables:
        plugin_notes.extend(RandomTableHandler.format_notes(game.random_tables["funnel_occupations"], funnel_data))
    dummy_rng = random.Random(0)
    for _, hook in game.registry.note_hooks:
        try:
            plugin_notes.extend(invoke_note_hook(hook, char, dummy_rng, game) or [])
        except Exception:
            pass

    strict_rules = bool(house_rules.get("strict_rules", True))
    if is_peon:
        eligibility = {"valid": True, "strict": strict_rules, "issues": [], "advisories": []}
    else:
        eligibility = validate_race_class(char, race, cls_data, strict_rules=strict_rules)
        if quasi_class is not None:
            qc_elig = validate_quasi_class(char, cls_data, quasi_class, strict_rules=strict_rules)
            eligibility["valid"] = bool(eligibility["valid"] and qc_elig["valid"])
            eligibility["issues"].extend(qc_elig["issues"])
            eligibility["advisories"].extend(qc_elig["advisories"])
        elif qc_missing_id is not None:
            eligibility["advisories"].append(
                f"Quasi-class '{qc_missing_id}' is not currently loaded; showing base class values."
            )
    equip_warnings = (
        [] if is_peon else check_equipment_restrictions(char, race, cls_data, game, quasi_class=quasi_class)
    )
    retinue_elig = retinue_eligibility(1 if is_peon else level, scores["CHA"], cls_data, game)
    if is_peon:
        retinue_elig = dict(retinue_elig)
        retinue_elig["retainer_eligible"] = False
        retinue_elig["follower_eligible"] = False
        retinue_elig["max_retainer_level"] = 0
    raw_retainers = [] if is_peon else [dict(r) for r in (char.get("retainers") or []) if isinstance(r, dict)]
    raw_followers = None if is_peon else (dict(char["followers"]) if isinstance(char.get("followers"), dict) else None)

    return {
        "name": char.get("name") or "Unnamed",
        "is_peon": is_peon,
        "race": race,
        "cls": cls_data,
        "quasi_class": quasi_class,
        "quasi_class_id": quasi_class["id"] if quasi_class else None,
        "quasi_class_name": quasi_class["name"] if quasi_class else None,
        "quasi_class_missing_id": qc_missing_id,
        "quasi_class_features": qc_features,
        "class_display_name": class_display_name,
        "house_rules": house_rules,
        "strict_rules": strict_rules,
        "level": level,
        "requested_level": requested_level,
        "max_level": class_max_lvl,
        "hd": hd,
        "hd_levels": hd_levels,
        "flat_levels": flat_levels,
        "hp_after_9": hp_after_9,
        "flat_hp_bonus": flat_hp_bonus,
        "hd_label": hd_label,
        "hit_die_override_source": cls_data.get("hit_die_override_source"),
        "scores": scores,
        "mods": mods,
        "retainers": retainers,
        "loyalty": loyalty,
        "retainer_eligible": retinue_elig["retainer_eligible"],
        "retainer_min_level": retinue_elig["retainer_min_level"],
        "max_retainer_level": retinue_elig["max_retainer_level"],
        "follower_eligible": retinue_elig["follower_eligible"],
        "follower_min_level": retinue_elig["follower_min_level"],
        "follower_spec": retinue_elig["follower_spec"],
        "retinue_retainers": raw_retainers,
        "retinue_followers": raw_followers,
        "hp": hp,
        "computed_hp": computed_hp,
        "hp_rolls": hp_rolls[:hd_levels],
        "progression_log": list(char.get("progression_log") or []),
        "ac": ac,
        "ac_vs_large": ac_vs_large,
        "ac_desc": ac_desc,
        "ac_desc_vs_large": ac_desc_vs_large,
        "dac_base": dac_base,
        "show_descending_ac": show_descending_ac,
        "armor": armor,
        "shield": shield,
        "weapons": weapons_list,
        "gear": gear_list,
        "base_ab": base_ab,
        "melee_ab": melee_ab,
        "ranged_ab": ranged_ab,
        "initiative_mod": initiative_mod,
        "saves": saves,
        "wis_mental_saves": wis_mental,
        "xp_next": xp_next,
        "base_xp_next": base_xp_next,
        "xp_surcharge_pct": xp_surcharge_pct,
        "xp_pct": xp_pct,
        "languages": languages,
        "base_languages": base_langs,
        "bonus_languages_active": chosen_bonus_langs,
        "bonus_languages_inactive": inactive_bonus_langs,
        "bonus_lang_slots": bonus_lang_slots,
        "spent_gp": round(spent_gp, 1),
        "remaining_gp": remaining_gp,
        "include_coin_weight": include_coin_weight,
        "coin_weight": coin_weight,
        "gear_weight": round(gear_weight, 1),
        "total_weight": total_weight,
        "light_limit": light_limit,
        "heavy_limit": heavy_limit,
        "encumbrance_mode": encumbrance_mode,
        "item_slots": slot_info["item_slots"],
        "coin_slots": slot_info["coin_slots"],
        "total_slots": slot_info["total_slots"],
        "slots_light": slot_info["slots_light"],
        "slots_heavy": slot_info["slots_heavy"],
        "enc_tier": enc_tier,
        "move_ft": move_ft,
        "thief_skills": thief_skills,
        "turn_undead": turn_undead,
        "spell_type": spell_type,
        "spell_slots": spell_slots,
        "cantrip_slots": cantrip_slots,
        "cantrips_known": cantrips_known,
        "spells_l1_slots": spells_l1_slots,
        "secondary_skills": secondary_skills,
        "available_spells": available_spells,
        "available_spells_by_level": available_spells_by_level,
        "magic_items": list(char.get("magic_items") or []),
        "magic_item_chance_pct": magic_item_chance_pct(level, getattr(game, "magic_items", {})),
        "eligibility": eligibility,
        "equip_warnings": equip_warnings,
        "plugin_notes": plugin_notes,
    }


def graduate_funnel_character(
    char: dict[str, Any],
    target_class_id: str,
    game: GameData,
    rng: random.Random | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Promote a Level-0 Peon to Level 1 in a chosen target class."""
    rng = rng or random.Random()
    if int(char.get("level", 1)) != 0:
        return False, "Character is not a Level-0 Peon.", char
    if target_class_id not in game.classes:
        return False, f"Unknown target class '{target_class_id}'.", char

    cls_data = game.classes[target_class_id]
    race = game.races.get(char.get("race_id", "human")) or next(iter(game.races.values()))
    hr = resolve_house_rules(char, game)

    val = validate_race_class(char, race, cls_data, strict_rules=bool(hr["strict_rules"]))
    if not val["valid"]:
        return False, f"Cannot graduate to {cls_data['name']}: " + "; ".join(val["issues"]), char

    hd = effective_hit_die(race, cls_data)
    con_mod = ability_mod((char.get("ability_scores") or {}).get("CON", 10), game)
    new_die = roll_single_hp_die(
        hd,
        is_first=True,
        max_first=bool(hr["max_hp_first"]),
        reroll_1s=bool(hr["reroll_hp_1s"]),
        rng=rng,
    )
    hp_gained = max(1, new_die + con_mod)
    prev_occ = ((char.get("plugin_data") or {}).get("funnel_occupations") or {}).get("occupation_and_weapon", "")

    char["level"] = 1
    char["class_id"] = target_class_id
    char["hp_rolls"] = [new_die]
    char["hp_override"] = None
    char["hp"] = hp_gained
    char["xp"] = int((cls_data.get("levels", {}).get("1", {}) or {}).get("xp", 0))

    cantrips_added: list[str] = []
    spells_added: list[str] = []
    spell_type = cls_data.get("spellcaster")
    spell_slots = get_spell_slots(cls_data, 1, game=game)
    if spell_type:
        sp_book = game.spells.get(spell_type) or {}
        cantrips_known: list[str] = []
        c0_slots = int(spell_slots.get("0", 0))
        if c0_slots > 0:
            c0_list = [sp["name"] for sp in sp_book.get("0", [])]
            if c0_list:
                cantrips_known.extend(rng.sample(c0_list, min(c0_slots, len(c0_list))))
        spells_known: list[str] = []
        if spell_type in ("magic_user", "necromancer", "illusionist", "witch_bfrpg"):
            l1_list = [sp["name"] for sp in sp_book.get("1", [])]
            if "Read Magic" in l1_list:
                spells_known.append("Read Magic")
                others = [sp for sp in l1_list if sp != "Read Magic"]
                if others:
                    spells_known.append(rng.choice(others))
            elif l1_list:
                spells_known.append(l1_list[0])
        else:
            for sp_lvl, count in spell_slots.items():
                if sp_lvl == "0":
                    continue
                sp_list = [sp["name"] for sp in sp_book.get(sp_lvl, [])]
                if sp_list:
                    spells_known.extend(rng.sample(sp_list, min(count, len(sp_list))))
        char["cantrips_known"] = cantrips_known
        char["spells_known"] = spells_known
        cantrips_added = list(cantrips_known)
        spells_added = list(spells_known)

    milestones = [f"Graduated from Level-0 Peon to {cls_data['name']}"]
    if prev_occ:
        milestones.append(f"Former trade: {prev_occ}")
    char.setdefault("progression_log", []).append(
        {
            "from_level": 0,
            "to_level": 1,
            "prev_xp": 0,
            "die_roll": new_die,
            "hp_gained": hp_gained,
            "new_slots": dict(spell_slots),
            "cantrips_added": cantrips_added,
            "spells_added": spells_added,
            "milestones": milestones,
        }
    )

    char["updated_at"] = datetime.now(timezone.utc).isoformat()
    return True, f"Successfully graduated {char['name']} to Level 1 {cls_data['name']} ({hp_gained} HP)!", char


def generate_funnel_squad(
    game: GameData,
    count: int = 4,
    method: str = "3d6_order",
    house_rules: dict[str, Any] | None = None,
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Generate a squad of Level-0 funnel peons."""
    rng = rng or random.Random()
    squad: list[dict[str, Any]] = []
    valid_methods = {m["id"] for m in game.rules.get("roll_methods", []) if m["id"] != "manual"}
    chosen_method = method if method in valid_methods else "3d6_order"
    for _ in range(max(1, min(10, int(count)))):
        peon = create_random_character(
            game,
            rng=rng,
            method=chosen_method,
            level=0,
            forced_race_id=None,
            include_magic_items=False,
            include_retainers=False,
            house_rules=house_rules,
        )
        squad.append(peon)
    return squad


def build_funnel_bundle(
    game: GameData,
    count: int = 4,
    method: str = "3d6_order",
    house_rules: dict[str, Any] | None = None,
    rng: random.Random | None = None,
    name: str = "Level-0 Funnel Squad",
) -> dict[str, Any]:
    """Generate a persisted/API-ready Level-0 funnel squad bundle."""
    resolved_hr = resolve_house_rules(None, game, overrides=house_rules)
    members = generate_funnel_squad(game, count=count, method=method, house_rules=resolved_hr, rng=rng)
    return {
        "name": name,
        "mode": "funnel",
        "count": len(members),
        "roll_method": method,
        "house_rules": resolved_hr,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "members": members,
    }
