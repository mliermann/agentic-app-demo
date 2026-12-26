"""Example Python hook plugin: optional class-appropriate familiars for eligible casters.

Demonstrates dynamic, character-aware Python plugin callbacks (`register_background_roller`
and `register_note_hook`) that inspect the character's class, spellcasting tradition, and level
at runtime rather than static JSON tables alone.
"""

from __future__ import annotations

import random
from typing import Any

PLUGIN_ID = "class_familiars"

PLUGIN_INFO = {
    "id": PLUGIN_ID,
    "name": "Class-Appropriate Familiars",
    "version": "1.0",
    "description": (
        "Optional Python hook plugin that summons a class-appropriate familiar "
        "(scaling link range and familiar HP by caster level) for Magic-Users, "
        "Necromancers, Druids, Elven casters, and custom arcane/sylvan classes."
    ),
    "provides": "Optional Familiar Hook (Casters)",
    "author": "Basic Fantasy Folio",
}

ARCANE_CLASS_IDS = frozenset(
    {
        "magic_user",
        "fighter_magic_user",
        "magic_user_thief",
        "elf_bx",
        "illusionist",
        "mage",
        "witch_bfrpg",
        "warlock_bfrpg",
    }
)
NECROMANTIC_CLASS_IDS = frozenset({"necromancer"})
SYLVAN_CLASS_IDS = frozenset({"druid"})

ARCANE_SPELLCASTERS = frozenset({"magic_user", "illusionist", "mage", "wizard", "arcane", "witch", "warlock", "witch_bfrpg", "warlock_bfrpg"})
NECROMANTIC_SPELLCASTERS = frozenset({"necromancer", "necromancy"})
SYLVAN_SPELLCASTERS = frozenset({"druid", "sylvan"})

FAMILIAR_NAMES: dict[str, tuple[str, ...]] = {
    "arcane": (
        "Vesper",
        "Pounce",
        "Pip",
        "Quill",
        "Cobweb",
        "Flicker",
        "Sable",
        "Inkspot",
        "Glimmer",
        "Pebble",
        "Tallow",
        "Cipher",
    ),
    "necromantic": (
        "Ashwing",
        "Marrow",
        "Cinder",
        "Gravebell",
        "Shroud",
        "Dusk",
        "Ossuary",
        "Rattle",
        "Umber",
        "Blight",
    ),
    "sylvan": (
        "Bramble",
        "Thistle",
        "Moss",
        "Sorrel",
        "Fern",
        "Russet",
        "Rowan",
        "Acorn",
        "Breeze",
        "Clover",
    ),
}

FAMILIAR_QUIRKS: tuple[str, ...] = (
    "perches on spellbook clasps while spells are prepared",
    "twitches nervously whenever hidden doors or wards are near",
    "hoards tarnished silver buttons and quartz pebbles",
    "sleeps curled inside the caster's cloak hood",
    "blinks sideways at active illusions and glamered objects",
    "chatters softly half a breath before weather shifts",
    "refuses to eat rations touched by iron blades",
    "watches camp watchfires with unblinking amber eyes",
)

FAMILIAR_ROSTERS: dict[str, list[dict[str, Any]]] = {
    "arcane": [
        {
            "species": "Barn Owl",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 60'",
            "gift": "Darkvision 60' & silent wingbeats (+2 HP bond to master)",
        },
        {
            "species": "Black Cat",
            "ac": 14,
            "base_hp": 3,
            "move": "40'",
            "gift": "Keen hearing & 60' darkvision (+2 HP bond to master)",
        },
        {
            "species": "Hooded Raven",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 60'",
            "gift": "Mimics short spoken phrases & scouts rooftops (+2 HP bond to master)",
        },
        {
            "species": "Dappled Toad",
            "ac": 13,
            "base_hp": 4,
            "move": "10'/Swim 20'",
            "gift": "Senses fouled water & venomous vapors (+3 HP bond to master)",
        },
        {
            "species": "Silver Ferret",
            "ac": 14,
            "base_hp": 3,
            "move": "30'",
            "gift": "Slips through 2-inch crevices & scents trap oil (+2 HP bond to master)",
        },
        {
            "species": "Kestrel Hawk",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 70'",
            "gift": "Spot-checks distant riders up to 1 mile (+2 HP bond to master)",
        },
        {
            "species": "Dusky Bat",
            "ac": 14,
            "base_hp": 2,
            "move": "10'/Fly 50'",
            "gift": "60' echolocation even in magical darkness (+2 HP bond to master)",
        },
        {
            "species": "Ribbon Serpent",
            "ac": 13,
            "base_hp": 3,
            "move": "30'",
            "gift": "Coils around staff/wrist & senses warm-blooded ambushers (+2 HP bond to master)",
        },
    ],
    "necromantic": [
        {
            "species": "Carrion Raven",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 60'",
            "gift": "Uneasy cawing warns of undead within 60' (+2 HP bond to master)",
        },
        {
            "species": "Bone-White Rat",
            "ac": 13,
            "base_hp": 3,
            "move": "30'",
            "gift": "Resists rot & squeezes through crypt mortar (+2 HP bond to master)",
        },
        {
            "species": "Graveyard Viper",
            "ac": 13,
            "base_hp": 3,
            "move": "30'",
            "gift": "Chill bite (1d3) & smells disturbed burial earth (+2 HP bond to master)",
        },
        {
            "species": "Ashen Owl",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 60'",
            "gift": "Silent nocturnal scout with 60' darkvision (+2 HP bond to master)",
        },
        {
            "species": "Pale Tomb Bat",
            "ac": 14,
            "base_hp": 2,
            "move": "10'/Fly 50'",
            "gift": "Echolocation 60' & senses cold spectral drafts (+2 HP bond to master)",
        },
        {
            "species": "Crypt Weaver Spider",
            "ac": 13,
            "base_hp": 2,
            "move": "20'/Climb 20'",
            "gift": "Spins trip-threads alerting of tunnel movement (+2 HP bond to master)",
        },
    ],
    "sylvan": [
        {
            "species": "Red Fox Kit",
            "ac": 14,
            "base_hp": 3,
            "move": "40'",
            "gift": "Keen forest scent & snare-spotting instinct (+2 HP bond to master)",
        },
        {
            "species": "Tawny Wood Owl",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 60'",
            "gift": "Silent canopy watch & dusk tracking (+2 HP bond to master)",
        },
        {
            "species": "Pine Marten",
            "ac": 14,
            "base_hp": 3,
            "move": "30'/Climb 30'",
            "gift": "Agile climber & tracker along tree limbs (+2 HP bond to master)",
        },
        {
            "species": "Stripe-Backed Badger",
            "ac": 14,
            "base_hp": 4,
            "move": "20'/Burrow 10'",
            "gift": "Fearless burrow scout (+3 HP bond to master)",
        },
        {
            "species": "Forest Crow",
            "ac": 14,
            "base_hp": 3,
            "move": "10'/Fly 60'",
            "gift": "Tracks circling predators & approaching storms (+2 HP bond to master)",
        },
        {
            "species": "Moss-Green Adder",
            "ac": 13,
            "base_hp": 3,
            "move": "30'/Swim 20'",
            "gift": "Camouflaged marsh & creek watch (+2 HP bond to master)",
        },
    ],
}


def resolve_tradition(character: dict[str, Any] | None, game: Any = None) -> str | None:
    """Determine familiar tradition ('arcane', 'necromantic', 'sylvan') or None if ineligible."""
    if not isinstance(character, dict):
        return None
    cid = str(character.get("class_id") or "").strip().lower()
    if not cid:
        return None

    cls_data = None
    if game is not None and hasattr(game, "classes") and isinstance(game.classes, dict):
        cls_data = game.classes.get(cid)
    spellcaster = str(cls_data.get("spellcaster") or "").strip().lower() if isinstance(cls_data, dict) else ""

    if cid in NECROMANTIC_CLASS_IDS or spellcaster in NECROMANTIC_SPELLCASTERS:
        return "necromantic"
    if cid in SYLVAN_CLASS_IDS or spellcaster in SYLVAN_SPELLCASTERS:
        return "sylvan"
    if cid in ARCANE_CLASS_IDS or spellcaster in ARCANE_SPELLCASTERS:
        return "arcane"
    return None


def is_familiar_eligible(character: dict[str, Any] | None, game: Any = None) -> bool:
    """Return True only when the character belongs to an eligible caster class."""
    return resolve_tradition(character, game) is not None


def roll_familiar(
    rng: random.Random,
    character: dict[str, Any] | None = None,
    game: Any = None,
) -> dict[str, Any]:
    """Roll a class-appropriate familiar scaled to the character's level, or {} if ineligible."""
    tradition = resolve_tradition(character, game)
    if tradition is None:
        return {}

    roster = FAMILIAR_ROSTERS[tradition]
    picked = rng.choice(roster)
    name = rng.choice(FAMILIAR_NAMES[tradition])
    quirk = rng.choice(FAMILIAR_QUIRKS)

    level = max(1, min(20, int((character or {}).get("level", 1) or 1)))
    hp_bonus = max(0, (level - 1) // 3)
    familiar_hp = int(picked["base_hp"]) + hp_bonus
    link_range_ft = 120 + (level * 60)

    return {
        "tradition": tradition,
        "name": name,
        "species": picked["species"],
        "ac": picked["ac"],
        "hp": familiar_hp,
        "move": picked["move"],
        "link_range_ft": link_range_ft,
        "gift": picked["gift"],
        "quirk": quirk,
    }


def on_familiar_notes(
    character: dict[str, Any],
    _rng: random.Random,
    game: Any = None,
) -> list[str]:
    """Emit familiar summary lines onto character sheets/exports when eligible & present."""
    if not is_familiar_eligible(character, game):
        return []
    fam = (character.get("plugin_data") or {}).get(PLUGIN_ID)
    if not isinstance(fam, dict) or not fam.get("species"):
        return []
    name = fam.get("name", "Unnamed")
    species = fam.get("species", "Familiar")
    ac = fam.get("ac", 14)
    hp = fam.get("hp", 3)
    move = fam.get("move", "30'")
    link_range = fam.get("link_range_ft", 180)
    gift = fam.get("gift", "Arcane sensory link")
    quirk = fam.get("quirk", "")
    quirk_suffix = f"; {quirk}" if quirk else ""
    return [
        f"Familiar: {name} ({species}) — AC {ac}, HP {hp}, Move {move}, Link {link_range}'",
        f"Familiar Bond: {gift}{quirk_suffix}",
    ]


def register(registry: Any) -> None:
    registry.register_background_roller(
        PLUGIN_ID,
        "Summon Familiar",
        roll_familiar,
        optional=True,
        opt_in_label="Familiar (Casters)",
        clear_label="Dismiss Familiar",
        eligible_fn=is_familiar_eligible,
    )
    registry.register_note_hook(PLUGIN_ID, on_familiar_notes)
