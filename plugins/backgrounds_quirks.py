"""Example active plugin: adds optional old-school background origins & trinkets."""

import random

PLUGIN_INFO = {
    "id": "backgrounds_quirks",
    "name": "Origins & Curiosities",
    "version": "1.0",
    "description": "Adds an optional rolled background origin, personality quirk, and starting keepsake to generated characters.",
    "author": "Basic Fantasy Folio",
}

ORIGINS = [
    "Miller's apprentice who fled a looming debt",
    "Former watchman discharged for sparing a poacher",
    "Acolyte expelled from an abbey for reading sealed ledgers",
    "Caravan guard who survived an ambush in the barrow hills",
    "Charcoal burner who found a silver ring beneath an oak root",
    "River ferryman displaced when the old bridge was rebuilt",
    "Scribe's clerk seeking a lost map mentioned in marginalia",
    "Blacksmith's sibling traveling to recover a stolen anvil",
    "Disgraced herald who pawned a tarnished signet for gear",
    "Orphan raised by traveling tinkers along the border road",
    "Rat-catcher who knows the cisterns beneath every walled town",
    "Grave-digger who swore an oath to lay a restless knight to rest",
]

KEEPSAKES = [
    "Chipped bone die that always feels cold",
    "Folded charcoal rubbing of an unfamiliar door rune",
    "Brass button stamped with an extinct barony's owl",
    "Dried sprig of wolfbane sewn inside the cloak hem",
    "Tiny iron key with no matching lock",
    "Cracked pocket compass whose needle drifts slightly west",
    "Stained letter addressed to a name you do not recognize",
    "Polished river stone split cleanly in half and tied with twine",
]

QUIRKS = [
    "Counts steps aloud when climbing stairs",
    "Refuses to sleep with boots unlaced near a hearth",
    "Sketches every archway and doorway encountered",
    "Never spends the oldest coin in the purse",
    "Speaks softly indoors and whistles on empty roads",
    "Checks tavern rafters before ordering a meal",
]


def roll_background(rng: random.Random) -> dict:
    return {
        "origin": rng.choice(ORIGINS),
        "keepsake": rng.choice(KEEPSAKES),
        "quirk": rng.choice(QUIRKS),
    }


def on_generate_notes(character: dict, rng: random.Random) -> list[str]:
    bg = character.get("plugin_data", {}).get("backgrounds_quirks")
    if not bg:
        return []
    return [
        f"Origin: {bg.get('origin', '')}",
        f"Keepsake: {bg.get('keepsake', '')}",
        f"Quirk: {bg.get('quirk', '')}",
    ]


def register(registry) -> None:
    registry.register_background_roller("backgrounds_quirks", "Roll Origin & Keepsake", roll_background)
    registry.register_note_hook("backgrounds_quirks", on_generate_notes)
