"""Random humanoid encounter generator driven by core & plugin JSON encounter tables."""

from __future__ import annotations

import random
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from .data_loader import GameData
from .rules import compute_sheet, create_random_character, generate_random_name

DICE_RE = re.compile(
    r"^\s*(\d+)d(\d+)(?:\s*([+\-*xX×])\s*(\d+))?\s*$"
)
HD_RE = re.compile(
    r"^\s*(\d+|1/2|½)(?:\s*([+\-])\s*(\d+))?\s*$"
)

TERRAIN_LABELS = {
    "any": "Any Terrain",
    "road": "Road / Highway",
    "clear": "Clear / Grasslands",
    "forest": "Woods / Forest",
    "hills": "Hills / Highlands",
    "mountains": "Mountains / Passes",
    "swamp": "Marsh / Swamp",
    "desert": "Desert / Barrens",
    "borderlands": "Borderlands / Ruins",
    "dungeon": "Dungeon / Underground",
    "settlement": "Settlement / Outskirts",
}

CATEGORY_LABELS = {
    "any": "All Human & Humanoid",
    "human": "Human NPCs",
    "humanoid": "Humanoid Warbands",
    "mixed": "Mixed / Frontier",
}

SCALE_LABELS = {
    "small": "Small (Scouts / Patrol)",
    "standard": "Standard (Typical Band)",
    "large": "Large (Warband / Company)",
}

REACTION_BANDS = [
    (3, "Hostile", "Attacks immediately, ambushes, or attempts aggressive extortion."),
    (5, "Unfriendly", "Suspicious and curt; demands tolls, territory respect, or withdrawal."),
    (8, "Neutral", "Cautious and watchful; willing to parley or answer briefly if treated fairly."),
    (10, "Indifferent / Curious", "Open to conversation, rumor-sharing, bartering, or escort deals."),
    (99, "Friendly", "Welcoming and helpful; shares supplies, directions, warnings, or aid."),
]

TRIBAL_PREFIXES = [
    "Blood", "Iron", "Ash", "Bone", "Broken", "Black", "Red", "Crooked",
    "Jagged", "Grim", "Stone", "Rusted", "Hollow", "Bitter", "Pale", "Wicked",
]
TRIBAL_NOUNS = [
    "Tusk", "Fang", "Skull", "Spear", "Tooth", "Claw", "Eye", "Hand",
    "Shield", "Axe", "Blade", "Banner", "Ridge", "Cave", "Moon", "Crow",
]
COMPANY_ADJECTIVES = [
    "Free", "Gilded", "Sable", "Iron", "Scarlet", "Silver", "Amber", "Grey",
    "Ashen", "Staunch", "Ragged", "Wayward", "Northern", "Oaken", "Copper", "Bold",
]
COMPANY_NOUNS = [
    "Lances", "Bills", "Wolves", "Shields", "Pikes", "Lanterns", "Ravens", "Boars",
    "Halberds", "Arrows", "Watch", "Hounds", "Banners", "Axes", "Crows", "Swords",
]


def roll_dice_expr(expr: Any, rng: random.Random, fallback: int = 1) -> int:
    """Evaluate classic dice expressions like '2d6+4', '1d6*10', '3', or '1d4-1'."""
    if isinstance(expr, int):
        return max(0, expr)
    if isinstance(expr, float):
        return max(0, int(round(expr)))
    text = str(expr or "").strip()
    if not text:
        return fallback
    if text.isdigit():
        return int(text)
    m = DICE_RE.match(text)
    if not m:
        return fallback
    num = max(1, min(30, int(m.group(1))))
    sides = max(2, min(100, int(m.group(2))))
    total = sum(rng.randint(1, sides) for _ in range(num))
    op = m.group(3)
    mod = int(m.group(4) or 0)
    if op == "+":
        total += mod
    elif op == "-":
        total = max(1, total - mod)
    elif op in ("*", "x", "X", "×"):
        total *= mod
    return max(0, total)


def roll_hp_from_hd(hd_str: str, rng: random.Random, fallback_avg: int = 4) -> int:
    """Roll monster hit points from a BFRPG/B/X hit die string like '1', '1-1', '1/2', '3+1'."""
    text = str(hd_str or "").strip()
    m = HD_RE.match(text)
    if not m:
        return max(1, fallback_avg)
    base_tok = m.group(1)
    if base_tok in ("1/2", "½"):
        return rng.randint(1, 4)
    count = max(1, min(20, int(base_tok)))
    total = sum(rng.randint(1, 8) for _ in range(count))
    op = m.group(2)
    mod = int(m.group(3) or 0)
    if op == "+":
        total += mod
    elif op == "-":
        total = max(1, total - mod)
    return max(1, total)


def roll_reaction(reaction_mod: int, rng: random.Random) -> dict[str, Any]:
    """Roll standard B/X 2d6 reaction modified by encounter disposition."""
    d1, d2 = rng.randint(1, 6), rng.randint(1, 6)
    raw = d1 + d2
    total = max(2, min(12, raw + int(reaction_mod)))
    label = "Neutral"
    desc = REACTION_BANDS[2][2]
    for upper, band_lbl, band_desc in REACTION_BANDS:
        if total <= upper:
            label = band_lbl
            desc = band_desc
            break
    return {
        "dice": [d1, d2],
        "raw": raw,
        "modifier": int(reaction_mod),
        "total": total,
        "label": label,
        "guidance": desc,
    }


def _pick_weighted(items: list[dict[str, Any]], rng: random.Random) -> dict[str, Any]:
    total = sum(max(1, int(it.get("weight", 1))) for it in items)
    pick = rng.randint(1, total)
    upto = 0
    for it in items:
        upto += max(1, int(it.get("weight", 1)))
        if pick <= upto:
            return it
    return items[-1]


def _pick_alignment(enc_def: dict[str, Any], rng: random.Random) -> str:
    weights = enc_def.get("alignment_weights") or {"Neutral": 100}
    choices = [{"name": k, "weight": max(1, int(v))} for k, v in weights.items() if int(v) > 0]
    if not choices:
        return "Neutral"
    return str(_pick_weighted(choices, rng)["name"])


def _generate_group_title(enc_def: dict[str, Any], rng: random.Random) -> str:
    cat = str(enc_def.get("category", "human"))
    name = str(enc_def.get("name", "Encounter"))
    eid = str(enc_def.get("id", ""))
    if eid in ("orc_warband", "goblin_warband", "hobgoblin_patrol", "gnoll_pack", "kobold_scouts", "bugbear_band", "lizardfolk_warband"):
        clan = f"{rng.choice(TRIBAL_PREFIXES)} {rng.choice(TRIBAL_NOUNS)}"
        return f"{name} — {clan} Clan"
    if eid in ("mercenary_band", "raiders", "soldiers"):
        company = f"The {rng.choice(COMPANY_ADJECTIVES)} {rng.choice(COMPANY_NOUNS)}"
        return f"{name} — {company}"
    if cat == "humanoid":
        return f"{name} — {rng.choice(TRIBAL_PREFIXES)} {rng.choice(TRIBAL_NOUNS)}"
    return name


def _build_units(enc_def: dict[str, Any], target_total: int, rng: random.Random) -> list[dict[str, Any]]:
    defs = enc_def.get("base_units") or []
    if not defs:
        return []
    counts: list[int] = [0] * len(defs)
    remaining = max(1, target_total)
    rem_indices: list[int] = []

    for idx, u in enumerate(defs):
        expr = u.get("count_expr", "remaining")
        if str(expr).strip().lower() == "remaining":
            rem_indices.append(idx)
            continue
        s_expr = str(expr).strip()
        if s_expr.endswith("%"):
            try:
                pct = max(0, min(100, int(s_expr[:-1])))
            except ValueError:
                pct = 25
            n = max(1 if target_total >= 4 else 0, int(round(target_total * pct / 100.0)))
        else:
            n = roll_dice_expr(expr, rng, fallback=1)
        n = min(n, max(0, remaining))
        counts[idx] = n
        remaining -= n

    if rem_indices:
        per = remaining // len(rem_indices)
        extra = remaining % len(rem_indices)
        for j, idx in enumerate(rem_indices):
            counts[idx] += per + (1 if j < extra else 0)
    elif remaining > 0 and counts:
        counts[0] += remaining

    built: list[dict[str, Any]] = []
    for u, n in zip(defs, counts):
        if n <= 0:
            continue
        ac = int(u.get("ac", 12))
        ac_desc = int(u.get("ac_desc", 19 - ac))
        hd = str(u.get("hd", "1"))
        hp_avg = int(u.get("hp_avg", 4))
        # Roll a compact HP list for groups up to 16; otherwise show average + range
        if n <= 16:
            hp_rolls = [roll_hp_from_hd(hd, rng, hp_avg) for _ in range(n)]
            hp_display = ", ".join(str(x) for x in hp_rolls)
        else:
            hp_rolls = [roll_hp_from_hd(hd, rng, hp_avg) for _ in range(n)]
            hp_display = f"{min(hp_rolls)}–{max(hp_rolls)} (avg {round(sum(hp_rolls)/n, 1)}; total {sum(hp_rolls)})"
        built.append(
            {
                "role": str(u.get("role", "Warrior")),
                "count": n,
                "ac": ac,
                "ac_desc": ac_desc,
                "hd": hd,
                "hp_rolls": hp_rolls,
                "hp_total": sum(hp_rolls),
                "hp_display": hp_display,
                "attack": str(u.get("attack", "+0 (Weapon 1d6)")),
                "move": str(u.get("move", "30' (10')")),
                "morale": int(u.get("morale", 7)),
                "save_as": str(u.get("save_as", "F1")),
                "xp_each": int(u.get("xp", 13)),
                "xp_total": int(u.get("xp", 13)) * n,
                "equipment": str(u.get("equipment", "")),
            }
        )
    return built


def _build_leaders(
    enc_def: dict[str, Any],
    base_count: int,
    game: GameData,
    include_magic_items: bool,
    rng: random.Random,
) -> list[dict[str, Any]]:
    leaders_out: list[dict[str, Any]] = []
    for ld in enc_def.get("leaders") or []:
        min_size = int(ld.get("min_group_size", 1))
        if base_count < min_size:
            continue
        count = max(0, roll_dice_expr(ld.get("count_dice", "1"), rng, fallback=1))
        if count <= 0:
            continue
        class_id = str(ld.get("class_id") or "").strip().lower()
        lvl_range = ld.get("level_range") or [1, 2]
        min_lv = max(1, int(lvl_range[0]))
        max_lv = max(min_lv, int(lvl_range[1] if len(lvl_range) > 1 else min_lv))

        for _ in range(count):
            title = str(ld.get("title", "Leader"))
            role_note = str(ld.get("role_note", ""))
            if class_id and class_id in game.classes:
                lvl = rng.randint(min_lv, max_lv)
                forced_race = str(ld.get("race_id") or "").strip().lower() or None
                if forced_race and forced_race not in game.races:
                    forced_race = None
                char = create_random_character(
                    game,
                    rng=rng,
                    method="4d6_drop_lowest",
                    level=lvl,
                    allowed_class_ids=[class_id],
                    forced_race_id=forced_race,
                    include_magic_items=include_magic_items,
                )
                s = compute_sheet(char, game)
                wpn_desc = (
                    f"{s['weapons'][0]['name']} ({s['weapons'][0]['damage']})"
                    if s["weapons"]
                    else "Unarmed (1d2)"
                )
                magic_names = [mi["name"] for mi in s["magic_items"]]
                leaders_out.append(
                    {
                        "name": char.get("name", title),
                        "title": title,
                        "is_classed": True,
                        "race_class": f"{s['race']['name']} {s['cls']['name']} {s['level']}",
                        "level": s["level"],
                        "alignment": char.get("alignment", ""),
                        "ac": s["ac"],
                        "ac_desc": 19 - s["ac"],
                        "hd": s["hd_label"],
                        "hp": s["hp"],
                        "attack": f"Melee {s['melee_ab']:+d} / Ranged {s['ranged_ab']:+d} ({wpn_desc})",
                        "move": f"{s['move_ft']}' ({max(10, s['move_ft'] // 3)}')",
                        "morale": int(ld.get("morale", 9)),
                        "xp": int(ld.get("xp", 50 * s["level"])),
                        "magic_items": magic_names,
                        "spells_known": list(char.get("spells_known", []))[:6],
                        "equipment": f"{s['armor']['name']}, {s['shield']['name']}",
                        "role_note": role_note,
                    }
                )
            else:
                ac = int(ld.get("ac", 15))
                ac_desc = int(ld.get("ac_desc", 19 - ac))
                hd = str(ld.get("hd", "2"))
                hp = roll_hp_from_hd(hd, rng, int(ld.get("hp_avg", 9)))
                race_key = "dwarf" if "goblin" in enc_def.get("id", "") or "orc" in enc_def.get("id", "") else "human"
                name = generate_random_name(race_key, game=game, rng=rng)
                leaders_out.append(
                    {
                        "name": name,
                        "title": title,
                        "is_classed": False,
                        "race_class": title,
                        "level": None,
                        "alignment": "",
                        "ac": ac,
                        "ac_desc": ac_desc,
                        "hd": hd,
                        "hp": hp,
                        "attack": str(ld.get("attack", "+2 (Weapon 1d8)")),
                        "move": str(ld.get("move", "30' (10')")),
                        "morale": int(ld.get("morale", 9)),
                        "xp": int(ld.get("xp", 75)),
                        "magic_items": [],
                        "spells_known": list(ld.get("spells", [])),
                        "equipment": str(ld.get("equipment", "")),
                        "role_note": role_note,
                    }
                )
    return leaders_out


def filter_encounters(
    game: GameData,
    category: str = "any",
    terrain: str = "any",
) -> list[dict[str, Any]]:
    cat = (category or "any").strip().lower()
    terr = (terrain or "any").strip().lower()
    pool = []
    for enc in game.encounters.values():
        if cat != "any" and str(enc.get("category", "")).lower() != cat:
            continue
        if terr != "any":
            enc_terr = [str(t).lower() for t in enc.get("terrains", [])]
            if enc_terr and terr not in enc_terr:
                continue
        pool.append(enc)
    return pool


def generate_encounter(
    game: GameData,
    encounter_id: str | None = None,
    category: str = "any",
    terrain: str = "any",
    scale: str = "standard",
    include_magic_items: bool = True,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a complete BFRPG/B/X humanoid encounter ready for table play or printing."""
    rng = rng or random.Random()
    if not game.encounters:
        raise ValueError("No encounter definitions are currently loaded.")

    scale_key = (scale or "standard").strip().lower()
    if scale_key not in SCALE_LABELS:
        scale_key = "standard"

    terr_key = (terrain or "any").strip().lower()
    if terr_key not in TERRAIN_LABELS:
        terr_key = "any"

    cat_key = (category or "any").strip().lower()
    if cat_key not in CATEGORY_LABELS:
        cat_key = "any"

    enc_def: dict[str, Any]
    if encounter_id and encounter_id in game.encounters:
        enc_def = game.encounters[encounter_id]
    else:
        pool = filter_encounters(game, category=cat_key, terrain=terr_key)
        if not pool:
            pool = filter_encounters(game, category=cat_key, terrain="any") or list(game.encounters.values())
        enc_def = _pick_weighted(pool, rng)

    tiers = enc_def.get("scale_tiers") or {}
    tier_info = tiers.get(scale_key) or tiers.get("standard") or {"group_dice": "2d4+2", "label": "Band"}
    target_size = max(1, roll_dice_expr(tier_info.get("group_dice", "2d4+2"), rng, fallback=6))

    units = _build_units(enc_def, target_size, rng)
    base_count = sum(u["count"] for u in units)
    leaders = _build_leaders(enc_def, base_count, game, include_magic_items, rng)

    total_individuals = base_count + len(leaders)
    total_hp = sum(u["hp_total"] for u in units) + sum(int(ld["hp"]) for ld in leaders)
    total_xp = sum(u["xp_total"] for u in units) + sum(int(ld["xp"]) for ld in leaders)

    alignment = _pick_alignment(enc_def, rng)
    reaction = roll_reaction(int(enc_def.get("reaction_mod", 0)), rng)

    if terr_key == "dungeon":
        dist_dice = "2d6*10"
        dist_ft = (rng.randint(1, 6) + rng.randint(1, 6)) * 10
        dist_note = "Dungeon / Underground (2d6 × 10 ft)"
    else:
        dist_dice = "4d6*10"
        dist_ft = sum(rng.randint(1, 6) for _ in range(4)) * 10
        dist_note = "Wilderness / Open (4d6 × 10 ft)"

    surprise_roll_party = rng.randint(1, 6)
    surprise_roll_foe = rng.randint(1, 6)
    surprise_status = (
        "Both sides surprised"
        if surprise_roll_party <= 2 and surprise_roll_foe <= 2
        else (
            "Party surprised (1 free round for encounter)"
            if surprise_roll_party <= 2
            else (
                "Encounter surprised (1 free round for party)"
                if surprise_roll_foe <= 2
                else "No surprise"
            )
        )
    )

    activities = enc_def.get("activities") or ["Traveling cautiously along the route."]
    motives = enc_def.get("motives") or ["Seeking safety, coin, or supplies."]
    hooks = enc_def.get("hooks") or ["Knows a local rumor about a nearby ruin or hazard."]
    treasures = enc_def.get("treasure_notes") or ["Modest pocket coin and mundane travel gear."]
    mounts = enc_def.get("mounts_and_vehicles") or []

    chosen_terrain = terr_key if terr_key != "any" else rng.choice(enc_def.get("terrains") or ["road"])

    return {
        "id": uuid.uuid4().hex[:10],
        "encounter_id": str(enc_def["id"]),
        "type_name": str(enc_def["name"]),
        "title": _generate_group_title(enc_def, rng),
        "category": str(enc_def.get("category", "human")),
        "scale": scale_key,
        "scale_label": str(tier_info.get("label", SCALE_LABELS[scale_key])),
        "terrain": chosen_terrain,
        "terrain_label": TERRAIN_LABELS.get(chosen_terrain, chosen_terrain.title()),
        "filter_category": cat_key,
        "filter_terrain": terr_key,
        "summary": str(enc_def.get("summary", "")),
        "source": str(enc_def.get("source", "B/X & BFRPG SRD")),
        "alignment": alignment,
        "reaction": reaction,
        "distance_ft": dist_ft,
        "distance_note": f"{dist_note} [{dist_dice}]",
        "surprise": {
            "party_d6": surprise_roll_party,
            "encounter_d6": surprise_roll_foe,
            "summary": surprise_status,
        },
        "total_individuals": total_individuals,
        "base_count": base_count,
        "leader_count": len(leaders),
        "total_hp": total_hp,
        "total_xp": total_xp,
        "units": units,
        "leaders": leaders,
        "mounts_and_vehicles": list(mounts[:3]) if len(mounts) <= 3 else rng.sample(list(mounts), k=2),
        "activity": rng.choice(activities),
        "motive": rng.choice(motives),
        "hook": rng.choice(hooks),
        "treasure_note": rng.choice(treasures),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
