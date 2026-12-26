import json
from pathlib import Path

classes_dir = Path("plugins/supplement_extra_classes/classes")
classes_dir.mkdir(parents=True, exist_ok=True)

class_specs = [
    ("beastmaster", "Beastmaster", "specialist", 8, ["STR", "WIS"], {"STR": 12, "WIS": 12, "CHA": 15}, ["none", "leather"], False, "none", False, None, ["Animal Languages", "Influence Animals", "Befriend", "Master"]),
    ("bounty_hunter", "Bounty Hunter", "specialist", 8, ["STR", "DEX"], {"STR": 14, "INT": 10, "DEX": 12, "CON": 12}, ["none", "leather", "metal"], True, "none", False, None, ["Waylay", "Assassinate", "Tracking"]),
    ("charlatan", "Charlatan", "specialist", 6, ["INT", "DEX"], {"INT": 14, "WIS": 10, "DEX": 12}, ["none", "leather"], False, "none", False, {"type": "magic_user", "max_level": 4}, ["Thieves Cant", "Legerdemain", "Minor Magical Mimicry"]),
    ("corsair", "Corsair", "combatant", 8, ["STR", "DEX"], {"STR": 10, "DEX": 12, "INT": 10}, ["none", "leather"], True, "none", False, None, ["Waylay", "Backstab", "Seamanship"]),
    ("enchantress", "Enchantress / Enchanter", "spellcaster", 6, ["INT", "CHA"], {"INT": 12, "WIS": 12, "CHA": 14, "DEX": 12}, ["none", "leather"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Orbs of Enchantment", "Musical Influence"]),
    ("gladiator", "Gladiator", "combatant", 10, ["STR", "DEX"], {"STR": 14, "DEX": 12}, ["none", "leather"], False, "none", False, None, ["Arena Training", "Wrestling", "Boxing"]),
    ("harlequin", "Harlequin", "specialist", 6, ["INT", "DEX"], {"INT": 12, "WIS": 12, "DEX": 14, "CHA": 14}, ["none", "leather"], False, "none", False, None, ["Impersonate", "Acrobatics", "Juggling"]),
    ("hunter", "Hunter", "combatant", 8, ["DEX", "STR"], {"DEX": 12, "INT": 10, "STR": 12, "CON": 12}, ["none", "leather"], False, "none", False, None, ["Scouting", "Tracking", "Woodcraft"]),
    ("mage", "Mage", "spellcaster", 4, ["INT"], {"INT": 12, "WIS": 12}, ["none"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Dual-classed magic (Astrology/Divine/High Magic)"]),
    ("magician", "Magician", "spellcaster", 4, ["INT"], {"INT": 12, "WIS": 12}, ["none"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Detect Illusion", "Detect Conjuration"]),
    ("martial_artist", "Martial Artist", "combatant", 8, ["STR", "DEX"], {"INT": 10, "WIS": 10, "STR": 10, "DEX": 14}, ["none"], False, "none", False, None, ["Unarmed Strike", "Paired Weapons", "Acrobatics"]),
    ("monk", "Monk", "combatant", 6, ["STR", "DEX"], {"INT": 14, "WIS": 15, "STR": 10, "DEX": 14}, ["none"], False, "none", False, None, ["Ki Strikes", "Zen Archery", "Martial Arts"]),
    ("mystic", "Mystic", "spellcaster", 6, ["WIS"], {"INT": 12, "WIS": 15}, ["none"], False, "none", False, {"type": "cleric", "max_level": 6}, ["Turn Undead", "Ki Powers", "Oath of Non-Violence"]),
    ("priest", "Priest", "spellcaster", 8, ["WIS"], {"INT": 12, "WIS": 12}, ["none", "leather", "metal"], True, "none", True, {"type": "cleric", "max_level": 6}, ["Convert", "Turn Undead", "Divine Spells"]),
    ("rogue", "Rogue", "specialist", 6, ["DEX"], {"INT": 10, "DEX": 12}, ["none", "leather"], False, "none", False, None, ["Waylay", "Backstab", "Lock-Picking"]),
    ("savant", "Savant", "spellcaster", 6, ["INT", "WIS"], {"INT": 14, "WIS": 14}, ["none", "leather"], False, "none", False, {"type": "cleric", "max_level": 6}, ["Divine or Mystic Study", "Turn Undead"]),
    ("scholar", "Scholar", "specialist", 6, ["INT"], {"INT": 14, "WIS": 12}, ["none"], False, "none", False, None, ["Extensive Arts & Sciences Skills"]),
    ("shaman", "Shaman", "spellcaster", 6, ["WIS"], {"INT": 12, "WIS": 15}, ["none"], False, "none", False, {"type": "druid", "max_level": 6}, ["See into Spirit Realm", "Spirit Binding", "Power Animal"]),
    ("sorcerer", "Sorcerer", "spellcaster", 4, ["INT"], {"INT": 14, "WIS": 12}, ["none"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Sorcery & Enchantment/Black Magic"]),
    ("spy", "Spy", "specialist", 6, ["DEX", "INT"], {"INT": 12, "DEX": 12, "CHA": 10}, ["none", "leather"], False, "none", False, None, ["Disguise", "Infiltrate", "Assassinate"]),
    ("thaumaturge", "Thaumaturge", "spellcaster", 6, ["INT"], {"INT": 12, "WIS": 12}, ["none"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Aqua Vitae", "Thaumaturgic Enchantment"]),
    ("warrior", "Warrior", "combatant", 10, ["STR"], {"STR": 12}, ["none", "leather", "metal"], True, "none", False, None, ["Rapid Weapon Specialization", "Extra Attacks"]),
    ("witch_warlock", "Witch / Warlock", "spellcaster", 6, ["INT", "WIS"], {"INT": 14, "WIS": 14}, ["none", "leather"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Pass Without Trace", "Elemental Magic & Black Magic"]),
    ("witchdoctor", "Witchdoctor", "spellcaster", 6, ["INT", "WIS"], {"INT": 12, "WIS": 12}, ["none", "leather"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Juju Creation", "Spirit Binding", "See Into Spirit Realm"]),
    ("witch_hunter", "Witch Hunter", "combatant", 8, ["STR", "DEX", "WIS"], {"INT": 12, "WIS": 14, "STR": 12, "DEX": 12}, ["none", "leather", "metal"], True, "none", False, {"type": "cleric", "max_level": 4}, ["Spellcaster Tracking", "Specialized Anti-Magic Combat"]),
    ("wizard", "Wizard", "spellcaster", 4, ["INT"], {"INT": 12, "WIS": 14}, ["none"], False, "none", False, {"type": "magic_user", "max_level": 6}, ["Traditional Ritual Magic", "Spirit Evocation"])
]

for cid, name, role, hd, pri, ab_min, armor, shield, wep, turn, spell, features in class_specs:
    data = {
        "id": cid,
        "name": name,
        "role": role,
        "description": f"{name} class from Atlantean System supplement.",
        "hit_die": hd,
        "hp_after_9": 2 if role != "spellcaster" else 1,
        "prime_requisites": pri,
        "ability_min": ab_min,
        "armor_allowed": armor,
        "shield_allowed": shield,
        "weapon_restriction": wep,
        "turn_undead": turn,
        "spellcaster": spell,
        "features": features,
        "levels": {
            str(lvl): {
                "xp": lvl * 1500 - 1500,
                "attack_bonus": max(1, lvl // 2 + (1 if role == "combatant" else 0)),
                "saves": {"death_ray_poison": max(4, 15 - lvl), "magic_wands": max(5, 16 - lvl), "paralysis_petrify": max(5, 16 - lvl), "dragon_breath": max(8, 18 - lvl), "spells": max(6, 19 - lvl)},
                "spells_l1": 1 if spell else 0
            } for lvl in range(1, 15)
        }
    }
    path = classes_dir / f"{cid}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

print("Generated all class JSON files successfully.")
