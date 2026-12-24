"""Exporters for Basic Fantasy RPG characters: JSON, Plain Text, CSV, and printable HTML."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from .data_loader import GameData
from .rules import ABILITY_KEYS, compute_sheet, fmt_mod


def safe_filename(name: str, ext: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "character").strip()).strip("_").lower()
    if not slug:
        slug = "bfrpg_character"
    return f"{slug}.{ext}"


def export_json(char: dict[str, Any], game: GameData) -> str:
    sheet = compute_sheet(char, game)
    payload = {
        "system": "Basic Fantasy RPG",
        "character": char,
        "computed": {
            "race": sheet["race"]["name"],
            "class": sheet["cls"]["name"],
            "level": sheet["level"],
            "hp": sheet["hp"],
            "ac": sheet["ac"],
            "ac_vs_large": sheet["ac_vs_large"],
            "hit_die": sheet["hd_label"],
            "melee_attack_bonus": sheet["melee_ab"],
            "ranged_attack_bonus": sheet["ranged_ab"],
            "base_attack_bonus": sheet["base_ab"],
            "initiative_modifier": sheet["initiative_mod"],
            "movement_ft": sheet["move_ft"],
            "encumbrance": sheet["enc_tier"],
            "total_weight_lbs": sheet["total_weight"],
            "remaining_gp": sheet["remaining_gp"],
            "xp_adjustment_pct": sheet["xp_pct"],
            "xp_for_next_level": sheet["xp_next"],
            "ability_modifiers": sheet["mods"],
            "saving_throws": sheet["saves"],
            "languages": sheet["languages"],
            "thief_skills": sheet["thief_skills"],
            "turn_undead": sheet["turn_undead"],
            "spell_slots": sheet["spell_slots"],
            "magic_items": sheet["magic_items"],
            "magic_item_chance_pct": sheet["magic_item_chance_pct"],
            "retainer_eligible": sheet["retainer_eligible"],
            "max_retainers": sheet["retainers"],
            "max_retainer_level": sheet["max_retainer_level"],
            "loyalty": sheet["loyalty"],
            "retainers": sheet["retinue_retainers"],
            "follower_eligible": sheet["follower_eligible"],
            "followers": sheet["retinue_followers"],
            "plugin_notes": sheet["plugin_notes"],
        },
    }
    return json.dumps(payload, indent=2) + "\n"


def export_text(char: dict[str, Any], game: GameData) -> str:
    s = compute_sheet(char, game)
    lines: list[str] = []
    title = f"{char.get('name') or 'Unnamed Adventurer'}"
    lines.append("=" * 68)
    lines.append(f"  BASIC FANTASY RPG CHARACTER SHEET  —  {title}")
    lines.append("=" * 68)
    lines.append(
        f"Race: {s['race']['name']}    Class: {s['cls']['name']}    Level: {s['level']}    "
        f"Alignment: {char.get('alignment') or '—'}"
    )
    lines.append(
        f"XP: {char.get('xp', 0)}    Next Level: {s['xp_next'] if s['xp_next'] is not None else '—'}    "
        f"XP Bonus: {fmt_mod(s['xp_pct'])}%    Player: {char.get('player') or '—'}"
    )
    lines.append("-" * 68)
    lines.append("ABILITY SCORES")
    for k in ABILITY_KEYS:
        lines.append(f"  {k}: {s['scores'][k]:>2}  ({fmt_mod(s['mods'][k])})")
    lines.append(f"  Retainers: {s['retainers']} (Loyalty {s['loyalty']})")
    lines.append("-" * 68)
    lines.append("COMBAT")
    lines.append(
        f"  Hit Points: {s['hp']} ({s['hd_label']})    "
        f"Armor Class: {s['ac']} (vs Large: {s['ac_vs_large']})"
    )
    lines.append(
        f"  Base AB: {fmt_mod(s['base_ab'])}    Melee AB: {fmt_mod(s['melee_ab'])}    "
        f"Ranged AB: {fmt_mod(s['ranged_ab'])}    Init: {fmt_mod(s['initiative_mod'])}"
    )
    lines.append(f"  Movement: {s['move_ft']}' / round ({s['enc_tier']}, {s['total_weight']} lbs)")
    lines.append("-" * 68)
    lines.append("SAVING THROWS (roll d20 >= target)")
    for sv in s["saves"]:
        bonus_note = f" (base {sv['base']}, racial +{sv['bonus']})" if sv["bonus"] else ""
        lines.append(f"  {sv['label']:<22} {sv['target']:>2}{bonus_note}")
    lines.append("-" * 68)
    lines.append("ARMOR & WEAPONS")
    lines.append(f"  Armor: {s['armor']['name']} (AC {s['armor']['ac']})  |  Shield: {s['shield']['name']}")
    if s["weapons"]:
        for w in s["weapons"]:
            ab = s["ranged_ab"] if w.get("type") == "ranged" else s["melee_ab"]
            dmg_mod = fmt_mod(s["mods"]["STR"]) if w.get("type") == "melee" else ""
            lines.append(f"  - {w['name']}  |  AB {fmt_mod(ab)}  |  Damage {w['damage']}{dmg_mod}")
    else:
        lines.append("  - Unarmed (1d2 + STR)")
    lines.append("-" * 68)
    lines.append(f"EQUIPMENT  (Gold remaining: {s['remaining_gp']} gp)")
    if s["gear"]:
        for g in s["gear"]:
            lines.append(f"  - {g['name']} ({g['weight']} lbs)")
    else:
        lines.append("  - None")
    if s["magic_items"]:
        lines.append("-" * 68)
        lines.append(f"MAGIC ITEMS ({s['magic_item_chance_pct']}% chance/slot at Level {s['level']})")
        for mi in s["magic_items"]:
            desc = f" — {mi['desc']}" if mi.get("desc") else ""
            lines.append(f"  * {mi['name']}{desc}")
    if s["thief_skills"]:
        lines.append("-" * 68)
        lines.append("THIEF ABILITIES")
        for skill, pct in s["thief_skills"].items():
            lines.append(f"  {skill:<18} {pct}%")
    if s["turn_undead"]:
        lines.append("-" * 68)
        lines.append("TURN UNDEAD (d20 >= target; T=auto turn, D=destroy)")
        for foe, roll in s["turn_undead"].items():
            lines.append(f"  {foe:<18} {roll}")
    if s["spell_slots"] or char.get("spells_known"):
        lines.append("-" * 68)
        if s["spell_slots"]:
            slot_str = ", ".join(f"L{k}: {v}" for k, v in s["spell_slots"].items())
            lines.append(f"SPELL SLOTS: {slot_str}")
        if char.get("spells_known"):
            lines.append("SPELLBOOK / KNOWN SPELLS")
            lines.append("  " + ", ".join(char["spells_known"]))
    lines.append("-" * 68)
    lines.append("LANGUAGES: " + ", ".join(s["languages"]))
    lines.append("-" * 68)
    lines.append("RACIAL & CLASS TRAITS")
    for t in s["race"].get("traits", []):
        lines.append(f"  * {t}")
    for f in s["cls"].get("features", []):
        lines.append(f"  * {f}")
    if s["retinue_retainers"]:
        lines.append("-" * 68)
        lines.append(f"RETAINERS ({len(s['retinue_retainers'])}/{s['retainers']} max · Loyalty {s['loyalty']} · 1/2 XP & 15% share)")
        for r in s["retinue_retainers"]:
            lines.append(
                f"  * {r.get('name', 'Retainer')} ({r.get('race_name', '')} {r.get('class_name', '')} L{r.get('level', 1)}) "
                f"— HP {r.get('hp', 1)}, AC {r.get('ac', 11)}, AB {fmt_mod(int(r.get('melee_ab', 0)))}, "
                f"{r.get('armor', '')}, {r.get('primary_weapon', '')}"
            )
    if s["retinue_followers"]:
        fb = s["retinue_followers"]
        lines.append("-" * 68)
        lines.append(f"STRONGHOLD FOLLOWERS — {fb.get('stronghold', 'Stronghold')} ({fb.get('total_count', 0)} total)")
        lt = fb.get("lieutenant") or {}
        if lt:
            lines.append(
                f"  * {lt.get('title', 'Lieutenant')}: {lt.get('name', '')} "
                f"({lt.get('race_class', '')} L{lt.get('level', 2)}, HP {lt.get('hp', 10)}, AC {lt.get('ac', 14)}, ML {lt.get('morale', 8)})"
            )
        for u in fb.get("units") or []:
            lines.append(
                f"  - {u.get('count', 1)}x {u.get('role', '')} (HD {u.get('hd', '1d6')}, AC {u.get('ac', 14)}, {u.get('attack', '')}, ML {u.get('morale', 8)})"
            )
    if s["plugin_notes"]:
        lines.append("-" * 68)
        lines.append("BACKGROUND / ORIGIN")
        for n in s["plugin_notes"]:
            lines.append(f"  - {n}")
    if char.get("notes"):
        lines.append("-" * 68)
        lines.append("NOTES")
        lines.append("  " + char["notes"])
    lines.append("=" * 68)
    return "\n".join(lines) + "\n"


def export_csv(characters: list[dict[str, Any]], game: GameData) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Name",
            "Race",
            "Class",
            "Level",
            "Alignment",
            "HP",
            "AC",
            "Move_ft",
            "STR",
            "INT",
            "WIS",
            "DEX",
            "CON",
            "CHA",
            "Melee_AB",
            "Ranged_AB",
            "Gold_Remaining",
            "Weight_lbs",
            "Languages",
            "Magic_Items",
            "Retainers_Count",
            "Followers_Count",
        ]
    )
    for char in characters:
        s = compute_sheet(char, game)
        writer.writerow(
            [
                char.get("name", ""),
                s["race"]["name"],
                s["cls"]["name"],
                s["level"],
                char.get("alignment", ""),
                s["hp"],
                s["ac"],
                s["move_ft"],
                s["scores"]["STR"],
                s["scores"]["INT"],
                s["scores"]["WIS"],
                s["scores"]["DEX"],
                s["scores"]["CON"],
                s["scores"]["CHA"],
                fmt_mod(s["melee_ab"]),
                fmt_mod(s["ranged_ab"]),
                s["remaining_gp"],
                s["total_weight"],
                "; ".join(s["languages"]),
                "; ".join(mi["name"] for mi in s["magic_items"]),
                len(s["retinue_retainers"]),
                (s["retinue_followers"] or {}).get("total_count", 0),
            ]
        )
    return buf.getvalue()


def export_party_json(party: dict[str, Any], game: GameData) -> str:
    members_payload = []
    for member in party.get("members", []):
        sheet = compute_sheet(member, game)
        members_payload.append(
            {
                "character": member,
                "computed": {
                    "race": sheet["race"]["name"],
                    "class": sheet["cls"]["name"],
                    "role": member.get("party_role", ""),
                    "level": sheet["level"],
                    "hp": sheet["hp"],
                    "ac": sheet["ac"],
                    "ac_vs_large": sheet["ac_vs_large"],
                    "hit_die": sheet["hd_label"],
                    "melee_attack_bonus": sheet["melee_ab"],
                    "ranged_attack_bonus": sheet["ranged_ab"],
                    "movement_ft": sheet["move_ft"],
                    "saving_throws": sheet["saves"],
                    "languages": sheet["languages"],
                    "thief_skills": sheet["thief_skills"],
                    "turn_undead": sheet["turn_undead"],
                    "spell_slots": sheet["spell_slots"],
                    "magic_items": sheet["magic_items"],
                    "magic_item_chance_pct": sheet["magic_item_chance_pct"],
                    "retainers_count": len(sheet["retinue_retainers"]),
                    "followers_count": (sheet["retinue_followers"] or {}).get("total_count", 0),
                    "plugin_notes": sheet["plugin_notes"],
                },
            }
        )

    payload = {
        "system": "Basic Fantasy RPG",
        "party": {
            "id": party.get("id", ""),
            "name": party.get("name", "Adventuring Party"),
            "size": party.get("size", len(members_payload)),
            "min_level": party.get("min_level", 1),
            "max_level": party.get("max_level", 1),
            "roll_method": party.get("roll_method", "4d6_drop_lowest"),
            "counts": party.get("counts", {}),
            "percentages": party.get("percentages", {}),
            "generated_at": party.get("generated_at", ""),
        },
        "members": members_payload,
    }
    return json.dumps(payload, indent=2) + "\n"


def export_party_text(party: dict[str, Any], game: GameData) -> str:
    counts = party.get("counts", {})
    pcts = party.get("percentages", {})
    members = party.get("members", [])
    sheets = [compute_sheet(m, game) for m in members]
    total_hp = sum(s["hp"] for s in sheets)
    avg_hp = round(total_hp / len(sheets), 1) if sheets else 0
    avg_ac = round(sum(s["ac"] for s in sheets) / len(sheets), 1) if sheets else 0
    total_gp = round(sum(s["remaining_gp"] for s in sheets), 1)
    langs = sorted({l for s in sheets for l in s["languages"]})
    lines = [
        "#" * 68,
        f"  {party.get('name', 'BASIC FANTASY RPG ADVENTURING PARTY').upper()}",
        f"  Generated: {party.get('generated_at', '')}",
        f"  Party Mix: {counts.get('fighter', 0)} Fighters ({pcts.get('fighter', 0)}%)  |  "
        f"{counts.get('spellcaster', 0)} Spellcasters ({pcts.get('spellcaster', 0)}%)  |  "
        f"{counts.get('specialist', 0)} Thieves & Specialists ({pcts.get('specialist', 0)}%)",
        f"  Overview: Total HP {total_hp} (Avg {avg_hp})  |  Avg AC {avg_ac}  |  Gold Remaining {total_gp} gp",
        f"  Languages: {', '.join(langs) if langs else 'Common'}",
        "#" * 68,
        "",
    ]
    for i, member in enumerate(members, start=1):
        lines.append(f"--- MEMBER {i} OF {party.get('size', len(members))} ---")
        lines.append(export_text(member, game).rstrip("\n"))
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def export_encounter_json(encounter: dict[str, Any]) -> str:
    payload = {
        "system": "Basic Fantasy RPG",
        "encounter": encounter,
    }
    return json.dumps(payload, indent=2) + "\n"


def export_encounter_text(encounter: dict[str, Any]) -> str:
    rx = encounter.get("reaction") or {}
    sp = encounter.get("surprise") or {}
    lines = [
        "=" * 68,
        f"  BASIC FANTASY RPG ENCOUNTER OVERVIEW",
        f"  {encounter.get('title', encounter.get('type_name', 'Encounter'))}",
        "=" * 68,
        f"Type: {encounter.get('type_name', '')} ({encounter.get('category', '').title()})    "
        f"Scale: {encounter.get('scale_label', '')}    Terrain: {encounter.get('terrain_label', '')}",
        f"Alignment: {encounter.get('alignment', 'Neutral')}    "
        f"Individuals: {encounter.get('total_individuals', 0)}    "
        f"Total HP: {encounter.get('total_hp', 0)}    Total XP: {encounter.get('total_xp', 0)}",
        f"Distance: {encounter.get('distance_ft', 0)}' ({encounter.get('distance_note', '')})",
        f"Surprise: {sp.get('summary', 'No surprise')} (Party d6={sp.get('party_d6', '?')}, Encounter d6={sp.get('encounter_d6', '?')})",
        f"Reaction (2d6{rx.get('modifier', 0):+d}): {rx.get('total', '?')} — {rx.get('label', 'Neutral')} ({rx.get('guidance', '')})",
        "-" * 68,
        "COMPOSITION & STAT BLOCKS",
    ]
    for u in encounter.get("units", []):
        lines.append(
            f"  * {u['count']}x {u['role']} — AC {u['ac']} [{u['ac_desc']}], HD {u['hd']}, "
            f"Move {u['move']}, ML {u['morale']}, Save {u['save_as']}, XP {u['xp_each']} ea"
        )
        lines.append(f"    Attack: {u['attack']}")
        lines.append(f"    HP: {u['hp_display']}")
        if u.get("equipment"):
            lines.append(f"    Gear: {u['equipment']}")
    if encounter.get("leaders"):
        lines.append("-" * 68)
        lines.append("LEADERS & SPECIALISTS")
        for ld in encounter["leaders"]:
            lvl_info = f" ({ld['race_class']})" if ld.get("is_classed") else f" ({ld.get('title', 'Leader')})"
            lines.append(
                f"  * {ld['name']}{lvl_info} — AC {ld['ac']} [{ld['ac_desc']}], HD {ld['hd']}, HP {ld['hp']}, "
                f"Move {ld['move']}, ML {ld['morale']}, XP {ld['xp']}"
            )
            lines.append(f"    Attack: {ld['attack']}")
            if ld.get("equipment"):
                lines.append(f"    Gear: {ld['equipment']}")
            if ld.get("magic_items"):
                lines.append(f"    Magic Items: {', '.join(ld['magic_items'])}")
            if ld.get("spells_known"):
                lines.append(f"    Spells: {', '.join(ld['spells_known'])}")
            if ld.get("role_note"):
                lines.append(f"    Role: {ld['role_note']}")
    if encounter.get("mounts_and_vehicles"):
        lines.append("-" * 68)
        lines.append("MOUNTS & VEHICLES")
        for mv in encounter["mounts_and_vehicles"]:
            lines.append(f"  - {mv}")
    lines.extend(
        [
            "-" * 68,
            f"ACTIVITY: {encounter.get('activity', '')}",
            f"MOTIVE:   {encounter.get('motive', '')}",
            f"HOOK:     {encounter.get('hook', '')}",
            f"TREASURE: {encounter.get('treasure_note', '')}",
            f"SOURCE:   {encounter.get('source', '')}",
            "=" * 68,
        ]
    )
    return "\n".join(lines) + "\n"
