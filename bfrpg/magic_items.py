"""Classic B/X & Basic Fantasy RPG random magic-item generator (10% per level above 1)."""

from __future__ import annotations

import random
from typing import Any

from .data_loader import GameData


def magic_item_chance_pct(level: int, magic_data: dict[str, Any] | None = None) -> int:
    """Return per-item probability: 10% per level above 1 (L1=0%, L2=10%, L3=20%, L4=30%, ...)."""
    step = int((magic_data or {}).get("chance_per_level_above_1_pct", 10))
    cap = int((magic_data or {}).get("max_chance_pct", 100))
    lvl = max(1, int(level))
    return max(0, min(cap, (lvl - 1) * step))


def get_magic_profile_key(cls_data: dict[str, Any]) -> str:
    """Map any BFRPG core or plugin class to a class-appropriate magic item table profile."""
    explicit = str(cls_data.get("magic_item_profile", "")).strip().lower()
    if explicit in ("fighter", "spellcaster_arcane", "spellcaster_divine", "specialist"):
        return explicit

    role = str(cls_data.get("role", "")).strip().lower()
    spell_type = str(cls_data.get("spellcaster") or "").strip().lower()
    if role == "fighter" or cls_data.get("id") in ("fighter", "barbarian", "ranger", "paladin", "fighter_magic_user"):
        return "fighter"
    if spell_type in ("magic_user", "necromancer", "illusionist", "witch_bfrpg", "warlock_bfrpg"):
        return "spellcaster_arcane"
    if spell_type in ("cleric", "druid"):
        return "spellcaster_divine"
    if role == "specialist" or cls_data.get("thief_skills"):
        return "specialist"
    if spell_type:
        return "spellcaster_arcane"
    return "fighter"


def _weighted_choice(entries: list[dict[str, Any]], rng: random.Random) -> dict[str, Any]:
    total = sum(max(1, int(it.get("weight", 1))) for it in entries)
    pick = rng.randint(1, total)
    upto = 0
    for it in entries:
        upto += max(1, int(it.get("weight", 1)))
        if pick <= upto:
            return it
    return entries[-1]


def _pick_bonus(level: int, magic_data: dict[str, Any], rng: random.Random) -> int:
    weights_map = magic_data.get("bonus_weights_by_tier") or {}
    if level <= 4:
        tier = weights_map.get("low") or [{"bonus": 1, "weight": 85}, {"bonus": 2, "weight": 15}]
    elif level <= 9:
        tier = weights_map.get("mid") or [{"bonus": 1, "weight": 60}, {"bonus": 2, "weight": 30}, {"bonus": 3, "weight": 10}]
    else:
        tier = weights_map.get("high") or [{"bonus": 1, "weight": 35}, {"bonus": 2, "weight": 40}, {"bonus": 3, "weight": 25}]
    return int(_weighted_choice(tier, rng).get("bonus", 1))


def _roll_weapon(
    race: dict[str, Any], cls_data: dict[str, Any], level: int, magic_data: dict[str, Any], rng: random.Random
) -> dict[str, Any]:
    pool = list(magic_data.get("weapons") or [])
    cls_wr = cls_data.get("weapon_restriction", "none")
    race_wr = race.get("weapon_restrictions", "none")

    eligible = []
    for w in pool:
        if cls_wr == "blunt_only" and not w.get("blunt", False):
            continue
        if cls_wr == "mu_only" and not w.get("mu_allowed", False):
            continue
        if race_wr == "no_large_weapons" and w.get("large", False):
            continue
        eligible.append(w)

    base = rng.choice(eligible or pool or [{"name": "Longsword", "damage": "1d8"}])
    bonus = _pick_bonus(level, magic_data, rng)
    special_txt = ""
    props = magic_data.get("weapon_special_properties") or []
    # 25% chance on magic weapon to carry a classic B/X special ability or bane
    if props and rng.randint(1, 100) <= 25:
        prop = _weighted_choice(props, rng)
        special_txt = str(prop.get("label", ""))

    name = f"{base['name']} +{bonus}"
    desc = f"+{bonus} to attack and damage ({base.get('damage', '1d6')} base)."
    if special_txt:
        name = f"{name} ({special_txt})"
        desc = f"{desc} Special: {special_txt}."

    return {"name": name, "category": "weapon", "bonus": bonus, "desc": desc}


def _roll_armor(
    cls_data: dict[str, Any], level: int, magic_data: dict[str, Any], rng: random.Random
) -> dict[str, Any]:
    pool = list(magic_data.get("armor") or [])
    allowed_armor = set(cls_data.get("armor_allowed") or ["none", "leather", "metal"])
    shield_ok = bool(cls_data.get("shield_allowed", True))

    eligible = []
    for a in pool:
        if a.get("is_shield"):
            if shield_ok:
                eligible.append(a)
        elif a.get("category") in allowed_armor:
            eligible.append(a)

    if not eligible:
        # Unarmored classes fall back to Cloak of Protection +1 if ever rolled
        return {
            "name": "Cloak of Protection +1",
            "category": "armor",
            "bonus": 1,
            "desc": "+1 bonus to Armor Class and saving throws.",
        }

    base = rng.choice(eligible)
    bonus = _pick_bonus(level, magic_data, rng)
    return {
        "name": f"{base['name']} +{bonus}",
        "category": "armor",
        "bonus": bonus,
        "desc": f"+{bonus} magic bonus to Armor Class.",
    }


def _roll_potion(magic_data: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    pool = magic_data.get("potions") or [{"name": "Potion of Healing", "desc": "Restores 1d6+1 HP."}]
    item = rng.choice(pool)
    return {"name": item["name"], "category": "potion", "desc": item.get("desc", "")}


def _roll_scroll(
    cls_data: dict[str, Any], level: int, game: GameData, magic_data: dict[str, Any], rng: random.Random
) -> dict[str, Any]:
    # 20% chance for a classic B/X Protection Scroll; 80% chance for a class-matched Spell Scroll
    prot_pool = magic_data.get("protection_scrolls") or []
    if prot_pool and rng.randint(1, 100) <= 20:
        item = rng.choice(prot_pool)
        return {"name": item["name"], "category": "scroll", "desc": item.get("desc", "")}

    spell_type = cls_data.get("spellcaster") or "magic_user"
    sp_book = game.spells.get(spell_type) or game.spells.get("magic_user") or {}
    # Pick spell level scaled gently up to the caster's approximate reach (capped by available lists)
    max_sp_lvl = max(1, min(6, (level + 1) // 2 + 1))
    valid_lvls = [str(lv) for lv in range(1, max_sp_lvl + 1) if sp_book.get(str(lv))]
    if not valid_lvls:
        valid_lvls = sorted(sp_book.keys(), key=lambda x: int(x)) if sp_book else []

    if valid_lvls:
        chosen_lvl = rng.choice(valid_lvls)
        sp = rng.choice(sp_book[chosen_lvl])
        label = spell_type.replace("_", " ").title()
        return {
            "name": f"Scroll: {sp['name']} ({label} L{chosen_lvl})",
            "category": "scroll",
            "desc": sp.get("desc", ""),
        }

    item = rng.choice(prot_pool or [{"name": "Scroll of Protection from Undead", "desc": "Wards off undead."}])
    return {"name": item["name"], "category": "scroll", "desc": item.get("desc", "")}


def _roll_wand(magic_data: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    pool = magic_data.get("wands") or [{"name": "Wand of Magic Missiles", "desc": "Fires darts of force."}]
    item = rng.choice(pool)
    charges = rng.randint(8, 24)
    return {
        "name": f"{item['name']} ({charges} charges)",
        "category": "wand",
        "charges": charges,
        "desc": item.get("desc", ""),
    }


def _roll_ring(magic_data: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    pool = magic_data.get("rings") or [{"name": "Ring of Protection +1", "desc": "+1 AC and saves."}]
    item = rng.choice(pool)
    return {"name": item["name"], "category": "ring", "desc": item.get("desc", "")}


def _roll_misc(magic_data: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    pool = magic_data.get("misc") or [{"name": "Bag of Holding", "desc": "Holds 1,000 lbs."}]
    item = rng.choice(pool)
    return {"name": item["name"], "category": "misc", "desc": item.get("desc", "")}


def roll_magic_items(
    race: dict[str, Any],
    cls_data: dict[str, Any],
    level: int,
    game: GameData,
    rng: random.Random | None = None,
    chance_override_pct: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Roll class-appropriate magic items using 10% per level above 1 chance per item slot."""
    rng = rng or random.Random()
    magic_data = getattr(game, "magic_items", {}) or {}
    profile_key = get_magic_profile_key(cls_data)
    profiles = magic_data.get("class_profiles") or {}
    slots = profiles.get(profile_key) or profiles.get("fighter") or []

    chance_pct = (
        max(0, min(100, int(chance_override_pct)))
        if chance_override_pct is not None
        else magic_item_chance_pct(level, magic_data)
    )

    items: list[dict[str, Any]] = []
    roll_log: list[dict[str, Any]] = []

    for slot in slots:
        category = str(slot.get("category", "misc"))
        qty_min = max(1, int(slot.get("qty_min", 1)))
        qty_max = max(qty_min, int(slot.get("qty_max", qty_min)))
        label = str(slot.get("label", category.title()))

        if chance_pct <= 0:
            roll_log.append({"category": category, "label": label, "chance_pct": 0, "roll": None, "owned": False, "count": 0})
            continue

        d100 = rng.randint(1, 100)
        owned = d100 <= chance_pct
        count = 0
        if owned:
            count = rng.randint(qty_min, qty_max)
            for _ in range(count):
                if category == "weapon":
                    items.append(_roll_weapon(race, cls_data, level, magic_data, rng))
                elif category == "armor":
                    items.append(_roll_armor(cls_data, level, magic_data, rng))
                elif category == "potion":
                    items.append(_roll_potion(magic_data, rng))
                elif category == "scroll":
                    items.append(_roll_scroll(cls_data, level, game, magic_data, rng))
                elif category == "wand":
                    items.append(_roll_wand(magic_data, rng))
                elif category == "ring":
                    items.append(_roll_ring(magic_data, rng))
                else:
                    items.append(_roll_misc(magic_data, rng))

        roll_log.append(
            {
                "category": category,
                "label": label,
                "chance_pct": chance_pct,
                "roll": d100,
                "owned": owned,
                "count": count,
            }
        )

    summary = {
        "profile": profile_key,
        "chance_pct": chance_pct,
        "slots": roll_log,
        "total_items": len(items),
    }
    return items, summary
