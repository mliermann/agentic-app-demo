# Plugins Directory

Basic Fantasy Folio loads **two kinds of plugins** from this directory:

1. **JSON Supplement Bundles** (`plugins/<plugin_id>/plugin.json`) — *Recommended for races, classes, spells, starter packs, weapons, gear, and roll methods.* Loaded automatically by `JsonPluginFactory` (`bfrpg/plugins.py`) using the exact same JSON schemas as `data/races/` and `data/classes/`.
2. **Python Hook Plugins** (`plugins/<plugin_id>.py`) — *For procedural behavior* such as random background/keepsake rollers or character note hooks (see `backgrounds_quirks.py`).

Included JSON bundles:
- `supplement_assassin/` — Assassin class (Levels 1–20) + starter pack
- `supplement_barbarian/` — Barbarian class (Levels 1–20) + starter pack
- `supplement_druid/` — Druid class (Levels 1–20), Druid spells (Levels 1–6) + starter pack
- `supplement_gnome/` — Gnome race
- `supplement_necromancer/` — Necromancer class (Levels 1–20), Necromancer spells (Levels 1–6) + starter pack
- `supplement_rangers_paladins/` — Ranger & Paladin classes (Levels 1–20) + starter packs

Full architecture documentation, JSON schemas, and step-by-step authoring guides live in [`docs/PLUGIN_ARCHITECTURE.md`](../docs/PLUGIN_ARCHITECTURE.md).
