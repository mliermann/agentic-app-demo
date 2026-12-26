"""Unit tests for JsonPluginFactory, PluginRegistry, GameData CRUD, and AD&D Hit Dice overrides."""

from __future__ import annotations

import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from bfrpg.data_loader import GameData
from bfrpg.plugins import (
    JsonPluginFactory,
    PluginRegistry,
    discover_and_load_plugins,
    read_enabled_plugins,
    validate_cantrip_slots_def,
    validate_quasi_class_def,
    write_enabled_plugins,
)
from bfrpg.random_tables import RandomTableHandler
from bfrpg.rules import compute_sheet, create_random_character, effective_hit_die, validate_race_class

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestPluginFactoryAndRegistry(unittest.TestCase):
    def test_live_data_and_plugins_load_cleanly(self) -> None:
        game = GameData(ROOT_DIR)
        self.assertEqual(game.load_errors, [])
        plugin_errors = [p for p in game.plugins_meta if p.get("error")]
        self.assertEqual(plugin_errors, [])
        self.assertIn("dwarf_bx", game.classes)
        self.assertIn("elf_bx", game.classes)
        self.assertIn("halfling_bx", game.classes)
        self.assertIn("dwarf_bx", game.races["dwarf"]["allowed_classes"])
        self.assertNotIn("dwarf_bx", game.races["human"]["allowed_classes"])
        self.assertIn("elf_bx", game.races["elf"]["allowed_classes"])
        self.assertIn("halfling_bx", game.races["halfling"]["allowed_classes"])

        # Origins & Curiosities must now be a JSON Bundle powered by RandomTableHandler
        self.assertFalse((ROOT_DIR / "plugins" / "backgrounds_quirks.py").exists())
        bq_meta = next((p for p in game.plugins_meta if p["id"] == "backgrounds_quirks"), None)
        self.assertIsNotNone(bq_meta)
        assert bq_meta is not None
        self.assertEqual(bq_meta["kind"], "JSON Bundle")
        self.assertTrue(bq_meta["enabled"])
        self.assertIn("backgrounds_quirks", game.random_tables)
        self.assertIn("pocket_curiosities", game.random_tables)
        self.assertEqual(len(game.random_tables["backgrounds_quirks"]["tables"]), 4)
        self.assertEqual(game.random_tables["pocket_curiosities"]["purpose"], "treasure_trinket")
        self.assertFalse(game.random_tables["pocket_curiosities"]["include_in_notes"])

        # Character creation invokes the JSON random-table hooks and computes plugin_notes
        hero = create_random_character(game, forced_race_id="human", allowed_class_ids=["fighter"], level=2)
        bq_rolled = hero["plugin_data"]["backgrounds_quirks"]
        for key in ("origin", "keepsake", "quirk", "motive"):
            self.assertTrue(bq_rolled.get(key), f"Missing rolled key {key}")
        sheet = compute_sheet(hero, game)
        joined_notes = "\n".join(sheet["plugin_notes"])
        self.assertIn("Origin:", joined_notes)
        self.assertIn("Motive:", joined_notes)

        # Legacy 3-key characters without 'motive' still format cleanly
        legacy = dict(hero)
        legacy["plugin_data"] = {
            "backgrounds_quirks": {
                "origin": "Caravan orphan",
                "keepsake": "Bent silver penny",
                "quirk": "Counts exits",
            }
        }
        legacy_notes = compute_sheet(legacy, game)["plugin_notes"]
        self.assertEqual(len(legacy_notes), 3)

    def test_registry_hit_dice_override_validation(self) -> None:
        reg = PluginRegistry()
        reg.register_hit_dice_override("Fighter", 10, source="AD&D")
        reg.register_hit_dice_override("too_small", 2, source="Bad")
        reg.register_hit_dice_override("too_big", 30, source="Bad")
        reg.register_hit_dice_override("nan", "d8", source="Bad")  # type: ignore[arg-type]
        self.assertEqual(reg.hit_dice_overrides, {"fighter": (10, "AD&D")})

    def test_factory_loads_valid_json_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "test_bundle"
            (bundle / "classes").mkdir(parents=True)
            (bundle / "encounters").mkdir(parents=True)
            (bundle / "plugin.json").write_text(
                json.dumps({"id": "test_bundle", "name": "Test Bundle", "version": "1.0"}),
                encoding="utf-8",
            )
            (bundle / "classes" / "scout.json").write_text(
                json.dumps({"id": "scout", "name": "Scout", "hit_die": 6, "levels": {"1": {"xp": 0}}}),
                encoding="utf-8",
            )
            (bundle / "encounters" / "tinkers.json").write_text(
                json.dumps({"id": "tinkers", "name": "Tinkers"}),
                encoding="utf-8",
            )
            (bundle / "hit_dice_overrides.json").write_text(
                json.dumps({"fighter": 10, "magic_user": 4}),
                encoding="utf-8",
            )

            plugin = JsonPluginFactory.from_directory(bundle)
            self.assertIn("1 class", plugin.provides_summary())
            self.assertIn("1 encounter", plugin.provides_summary())
            self.assertIn("2 HD overrides", plugin.provides_summary())

            reg = PluginRegistry()
            plugin.register(reg)
            self.assertIn("scout", reg.classes)
            self.assertIn("tinkers", reg.encounters)
            self.assertEqual(reg.hit_dice_overrides["fighter"][0], 10)
            self.assertEqual(reg.hit_dice_overrides["magic_user"][0], 4)

    def test_factory_rejects_invalid_manifests_and_hit_dice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Missing plugin.json
            empty = root / "empty"
            empty.mkdir()
            with self.assertRaises(FileNotFoundError):
                JsonPluginFactory.from_directory(empty)

            # Bad plugin ID
            bad_id = root / "bad_id"
            bad_id.mkdir()
            (bad_id / "plugin.json").write_text(json.dumps({"id": "../evil"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                JsonPluginFactory.from_directory(bad_id)

            # Class missing levels
            bad_cls = root / "bad_cls"
            (bad_cls / "classes").mkdir(parents=True)
            (bad_cls / "plugin.json").write_text(json.dumps({"id": "bad_cls"}), encoding="utf-8")
            (bad_cls / "classes" / "oops.json").write_text(
                json.dumps({"id": "oops", "name": "Oops"}), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                JsonPluginFactory.from_directory(bad_cls)

            # Boolean / out-of-range hit_dice_overrides.json
            bad_hd = root / "bad_hd"
            bad_hd.mkdir()
            (bad_hd / "plugin.json").write_text(json.dumps({"id": "bad_hd"}), encoding="utf-8")
            (bad_hd / "hit_dice_overrides.json").write_text(
                json.dumps({"fighter": True}), encoding="utf-8"
            )
            with self.assertRaises(ValueError):
                JsonPluginFactory.from_directory(bad_hd)

    def test_discover_isolates_malformed_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "plugins"
            bad = pdir / "broken_pack"
            bad.mkdir(parents=True)
            (bad / "plugin.json").write_text("{not valid json", encoding="utf-8")
            cfg = Path(tmp) / "plugins_config.json"
            write_enabled_plugins(cfg, {"broken_pack"})
            self.assertEqual(read_enabled_plugins(cfg), {"broken_pack"})

            meta, _ = discover_and_load_plugins(pdir, cfg)
            self.assertEqual(len(meta), 1)
            self.assertIsNotNone(meta[0]["error"])


class TestAdndHitDiceAndGameDataCrud(unittest.TestCase):
    def _copy_project_to_temp(self, dest: Path) -> None:
        shutil.copytree(ROOT_DIR / "data", dest / "data", ignore=shutil.ignore_patterns("sessions", "saved_characters", "parties", "encounter_sessions"))
        shutil.copytree(ROOT_DIR / "plugins", dest / "plugins")

    def test_adnd_hit_dice_plugin_overrides_and_bypasses_race_cap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self._copy_project_to_temp(work)
            cfg = work / "data" / "plugins_config.json"
            enabled = read_enabled_plugins(cfg)
            enabled.add("adnd_hit_dice")
            write_enabled_plugins(cfg, enabled)

            game = GameData(work)
            self.assertEqual(game.load_errors, [])
            expected = {
                "barbarian": 12,
                "fighter": 10,
                "ranger": 10,
                "cleric": 8,
                "druid": 8,
                "thief": 6,
                "assassin": 6,
                "magic_user": 4,
                "necromancer": 4,
            }
            for cid, die in expected.items():
                self.assertEqual(game.classes[cid]["hit_die"], die, f"Mismatch for {cid}")

            barb = create_random_character(game, forced_race_id="human", allowed_class_ids=["barbarian"], level=3)
            self.assertEqual(compute_sheet(barb, game)["hd_label"], "3d12")
            self.assertEqual(compute_sheet(barb, game)["hit_die_override_source"], "Plugin: AD&D Hit Dice Rules")

            fgt = create_random_character(game, forced_race_id="human", allowed_class_ids=["fighter"], level=3)
            self.assertEqual(compute_sheet(fgt, game)["hd_label"], "3d10")

    def test_custom_race_class_encounter_crud_and_core_protection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            self._copy_project_to_temp(work)
            game = GameData(work)

            ok, _ = game.delete_custom_race("human")
            self.assertFalse(ok)
            ok, _ = game.delete_custom_class("fighter")
            self.assertFalse(ok)

            ok, _ = game.save_custom_race(json.dumps({"id": "kobold_pc", "name": "Kobold"}))
            self.assertTrue(ok)
            self.assertIn("kobold_pc", game.races)
            ok, _ = game.delete_custom_race("kobold_pc")
            self.assertTrue(ok)
            self.assertNotIn("kobold_pc", game.races)

            ok, _ = game.save_custom_class(json.dumps({"id": "monk_test", "name": "Monk"}))
            self.assertTrue(ok)
            self.assertIn("monk_test", game.classes)
            ok, _ = game.delete_custom_class("monk_test")
            self.assertTrue(ok)
            self.assertNotIn("monk_test", game.classes)

            ok, _ = game.save_custom_encounter(json.dumps({"id": "smugglers", "name": "Smugglers"}))
            self.assertTrue(ok)
            self.assertIn("smugglers", game.encounters)
            ok, _ = game.delete_custom_encounter("smugglers")
            self.assertTrue(ok)
            self.assertNotIn("smugglers", game.encounters)

            ok, _ = game.save_custom_race("{invalid json")
            self.assertFalse(ok)
            ok, _ = game.save_custom_class(json.dumps({"id": "../bad", "name": "Bad"}))
            self.assertFalse(ok)

    def test_split_readonly_data_dir_and_writable_storage_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "configmap_data"
            storage_dir = root / "pvc_storage"
            shutil.copytree(
                ROOT_DIR / "data",
                data_dir,
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            plugins_dir = root / "plugins"
            shutil.copytree(ROOT_DIR / "plugins", plugins_dir)

            game = GameData(
                root,
                data_dir=data_dir,
                plugins_dir=plugins_dir,
                storage_dir=storage_dir,
            )
            # plugins_config.json should be seeded into writable storage_dir
            self.assertTrue((storage_dir / "plugins_config.json").exists())
            self.assertEqual(game.plugins_config, storage_dir / "plugins_config.json")

            # Custom race & encounter writes should go to storage_dir/custom_data, never base data_dir
            ok, _ = game.save_custom_race(json.dumps({"id": "satyr_pc", "name": "Satyr"}))
            self.assertTrue(ok)
            self.assertTrue((storage_dir / "custom_data" / "races" / "satyr_pc.json").exists())
            self.assertFalse((data_dir / "races" / "satyr_pc.json").exists())
            self.assertIn("satyr_pc", game.races)

            ok, _ = game.save_custom_encounter(json.dumps({"id": "river_barge", "name": "River Barge"}))
            self.assertTrue(ok)
            self.assertTrue((storage_dir / "custom_data" / "encounters" / "river_barge.json").exists())
            self.assertIn("river_barge", game.encounters)

            ok, _ = game.save_custom_random_table(
                json.dumps(
                    {
                        "id": "road_omens",
                        "name": "Road Omens",
                        "purpose": "general",
                        "tables": [{"key": "omen", "entries": ["Black crow circling [[1d4]] times."]}],
                    }
                )
            )
            self.assertTrue(ok)
            self.assertTrue((storage_dir / "custom_data" / "random_tables" / "road_omens.json").exists())
            self.assertFalse((data_dir / "random_tables" / "road_omens.json").exists())
            self.assertIn("road_omens", game.random_tables)


class TestRandomTableHandlerAndJsonPlugin(unittest.TestCase):
    def test_validate_weighted_ranged_dice_and_crossref(self) -> None:
        raw = {
            "id": "shrine_omens",
            "name": "Shrine Omens",
            "purpose": "character_notes",
            "button_label": "Roll Shrine Omen",
            "tables": [
                {
                    "key": "sign",
                    "label": "Sign",
                    "entries": [
                        {"range": "1-4", "text": "Cold flame burns for [[2d4+1]] minutes."},
                        {"min": 5, "max": 6, "text": "Chime rings softly."},
                    ],
                },
                {
                    "key": "echo",
                    "label": "Echo",
                    "chance_pct": 100,
                    "entries": [
                        {"text": "Linked to -> {{sign}}", "weight": 3},
                    ],
                },
                {
                    "key": "rare_blessing",
                    "label": "Rare Blessing",
                    "chance_pct": 50,
                    "entries": ["Minor ward"],
                },
            ],
        }
        validated = RandomTableHandler.validate_table_set(raw)
        self.assertTrue(validated["include_in_notes"])
        self.assertEqual(validated["tables"][0]["entries"][0]["weight"], 4)
        self.assertEqual(validated["tables"][0]["entries"][1]["weight"], 2)

        seen_chance_present = False
        seen_chance_absent = False
        for seed in range(25):
            rolled = RandomTableHandler.roll_table_set(validated, random.Random(seed))
            self.assertIn("sign", rolled)
            self.assertNotIn("[[", rolled["sign"])
            self.assertIn("-> ", rolled["echo"])
            self.assertNotIn("{{sign}}", rolled["echo"])
            if "rare_blessing" in rolled:
                seen_chance_present = True
            else:
                seen_chance_absent = True
        self.assertTrue(seen_chance_present and seen_chance_absent)

        lines = RandomTableHandler.format_notes(validated, {"sign": "Chime", "legacy_tag": "Old mark"})
        self.assertEqual(lines, ["Sign: Chime", "Legacy Tag: Old mark"])

    def test_validate_rejects_malformed_tables(self) -> None:
        bad_cases = [
            {"id": "../evil", "name": "Bad", "tables": [{"key": "k", "entries": ["a"]}]},
            {"id": "no_name", "name": "", "tables": [{"key": "k", "entries": ["a"]}]},
            {"id": "no_tables", "name": "No Tables", "tables": []},
            {
                "id": "dup_keys",
                "name": "Dup",
                "tables": [
                    {"key": "a", "entries": ["1"]},
                    {"key": "a", "entries": ["2"]},
                ],
            },
            {"id": "empty_ent", "name": "Empty", "tables": [{"key": "k", "entries": []}]},
            {
                "id": "bool_wt",
                "name": "Bool Weight",
                "tables": [{"key": "k", "entries": [{"text": "x", "weight": True}]}],
            },
            {
                "id": "bad_range",
                "name": "Bad Range",
                "tables": [{"key": "k", "entries": [{"text": "x", "range": "9-2"}]}],
            },
            {
                "id": "bad_chance",
                "name": "Bad Chance",
                "tables": [{"key": "k", "chance_pct": 0, "entries": ["x"]}],
            },
        ]
        for case in bad_cases:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {case!r}"):
                RandomTableHandler.validate_table_set(case)

    def test_factory_loads_random_tables_dir_and_array_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "curio_pack"
            (bundle / "random_tables").mkdir(parents=True)
            (bundle / "plugin.json").write_text(
                json.dumps({"id": "curio_pack", "name": "Curio Pack", "version": "1.0"}),
                encoding="utf-8",
            )
            (bundle / "random_tables" / "notes_pack.json").write_text(
                json.dumps(
                    {
                        "id": "notes_pack",
                        "name": "Background Hooks",
                        "purpose": "character_notes",
                        "button_label": "Roll Hook",
                        "tables": [{"key": "hook", "label": "Hook", "entries": ["Owe a debt of [[1d6*10]] gp."]}],
                    }
                ),
                encoding="utf-8",
            )
            (bundle / "random_tables.json").write_text(
                json.dumps(
                    [
                        {
                            "id": "loot_scraps",
                            "name": "Loot Scraps",
                            "purpose": "treasure_trinket",
                            "include_in_notes": False,
                            "tables": [{"key": "scrap", "label": "Scrap", "entries": ["Brass key"]}],
                        }
                    ]
                ),
                encoding="utf-8",
            )

            plugin = JsonPluginFactory.from_directory(bundle)
            self.assertIn("2 random table sets", plugin.provides_summary())

            reg = PluginRegistry()
            plugin.register(reg)
            self.assertIn("notes_pack", reg.random_tables)
            self.assertIn("loot_scraps", reg.random_tables)
            roller_ids = {br["plugin_id"] for br in reg.background_rollers}
            hook_ids = {pid for pid, _ in reg.note_hooks}
            self.assertEqual(roller_ids, {"notes_pack"})
            self.assertEqual(hook_ids, {"notes_pack"})

    def test_discover_isolates_malformed_random_table_and_disable_stops_notes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            shutil.copytree(
                ROOT_DIR / "data",
                work / "data",
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            shutil.copytree(ROOT_DIR / "plugins", work / "plugins")

            # Add malformed random table bundle alongside valid ones
            bad = work / "plugins" / "bad_tables"
            (bad / "random_tables").mkdir(parents=True)
            (bad / "plugin.json").write_text(json.dumps({"id": "bad_tables"}), encoding="utf-8")
            (bad / "random_tables" / "broken.json").write_text(json.dumps({"id": "broken"}), encoding="utf-8")

            # Disable backgrounds_quirks
            cfg = work / "data" / "plugins_config.json"
            enabled = read_enabled_plugins(cfg)
            enabled.discard("backgrounds_quirks")
            enabled.add("bad_tables")
            write_enabled_plugins(cfg, enabled)

            game = GameData(work)
            bad_meta = next((p for p in game.plugins_meta if p["id"] == "bad_tables"), None)
            self.assertIsNotNone(bad_meta)
            assert bad_meta is not None
            self.assertIsNotNone(bad_meta["error"])

            self.assertNotIn("backgrounds_quirks", game.random_tables)
            self.assertNotIn("pocket_curiosities", game.random_tables)
            hero = create_random_character(game, forced_race_id="human", allowed_class_ids=["fighter"], level=1)
            self.assertEqual(hero["plugin_data"], {})
            self.assertEqual(compute_sheet(hero, game)["plugin_notes"], [])

            # Custom CRUD works cleanly in standard directory layout too
            ok, _ = game.save_custom_random_table(
                json.dumps(
                    {
                        "id": "custom_omens",
                        "name": "Custom Omens",
                        "purpose": "general",
                        "tables": [{"key": "omen", "entries": ["Owl cries thrice"]}],
                    }
                )
            )
            self.assertTrue(ok)
            self.assertIn("custom_omens", game.random_tables)
            ok, _ = game.delete_custom_random_table("custom_omens")
            self.assertTrue(ok)
            self.assertNotIn("custom_omens", game.random_tables)


class TestClassFamiliarsPythonHook(unittest.TestCase):
    def test_live_registry_loads_class_familiars_as_python_hook(self) -> None:
        game = GameData(ROOT_DIR)
        fam_meta = next((p for p in game.plugins_meta if p["id"] == "class_familiars"), None)
        self.assertIsNotNone(fam_meta)
        assert fam_meta is not None
        self.assertEqual(fam_meta["kind"], "Python Hook")
        self.assertTrue(fam_meta["enabled"])
        self.assertIsNone(fam_meta["error"])

        roller = next((r for r in game.registry.background_rollers if r["plugin_id"] == "class_familiars"), None)
        self.assertIsNotNone(roller)
        assert roller is not None
        self.assertTrue(roller["optional"])

    def test_class_appropriateness_eligibility_level_scaling_and_opt_in(self) -> None:
        game = GameData(ROOT_DIR)

        # Optional: without opt-in, even a Magic-User does not auto-receive a familiar
        mu_plain = create_random_character(
            game, rng=random.Random(12), forced_race_id="human", allowed_class_ids=["magic_user"], level=3
        )
        self.assertNotIn("class_familiars", mu_plain["plugin_data"])
        self.assertFalse(any(n.startswith("Familiar:") for n in compute_sheet(mu_plain, game)["plugin_notes"]))

        # Eligible classes receive class-appropriate traditions & level-scaled link range
        cases = [
            ("magic_user", "human", 1, "arcane"),
            ("elf_bx", "elf", 4, "arcane"),
            ("fighter_magic_user", "elf", 3, "arcane"),
            ("magic_user_thief", "elf", 3, "arcane"),
            ("necromancer", "human", 5, "necromantic"),
            ("druid", "human", 6, "sylvan"),
        ]
        for cid, rid, lvl, expected_trad in cases:
            hero = create_random_character(
                game,
                rng=random.Random(7),
                forced_race_id=rid,
                allowed_class_ids=[cid],
                level=lvl,
                include_optional_plugins={"class_familiars"},
            )
            fam = hero["plugin_data"].get("class_familiars")
            self.assertIsInstance(fam, dict, f"Expected familiar for {cid}")
            assert isinstance(fam, dict)
            self.assertEqual(fam["tradition"], expected_trad, f"Wrong tradition for {cid}")
            self.assertEqual(fam["link_range_ft"], 120 + (lvl * 60))
            notes = compute_sheet(hero, game)["plugin_notes"]
            self.assertTrue(any(n.startswith("Familiar: ") for n in notes))
            self.assertTrue(any(n.startswith("Familiar Bond: ") for n in notes))

        # Ineligible classes (Fighter, Cleric, Thief, Barbarian, Dwarf) never receive a familiar
        for bad_cid, bad_rid in (("fighter", "human"), ("cleric", "human"), ("thief", "human"), ("dwarf_bx", "dwarf")):
            non_caster = create_random_character(
                game,
                rng=random.Random(7),
                forced_race_id=bad_rid,
                allowed_class_ids=[bad_cid],
                level=4,
                include_optional_plugins=True,
            )
            self.assertNotIn("class_familiars", non_caster["plugin_data"], f"{bad_cid} must not get a familiar")

        # Switching class to Fighter hides familiar note cleanly
        mu_with_fam = create_random_character(
            game,
            rng=random.Random(15),
            forced_race_id="human",
            allowed_class_ids=["magic_user"],
            level=4,
            include_optional_plugins={"class_familiars"},
        )
        self.assertIn("class_familiars", mu_with_fam["plugin_data"])
        mu_with_fam["class_id"] = "fighter"
        self.assertFalse(any(n.startswith("Familiar:") for n in compute_sheet(mu_with_fam, game)["plugin_notes"]))

    def test_custom_arcane_class_eligibility_and_disable_toggle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            shutil.copytree(
                ROOT_DIR / "data",
                work / "data",
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            shutil.copytree(ROOT_DIR / "plugins", work / "plugins")

            game = GameData(work)
            ok, _ = game.save_custom_class(
                json.dumps(
                    {
                        "id": "illusionist_ex",
                        "name": "Illusionist",
                        "spellcaster": "illusionist",
                        "hit_die": 4,
                        "levels": {"1": {"xp": 0, "attack_bonus": 0, "saves": {"death_ray_poison": 13, "magic_wands": 14, "paralysis_petrify": 13, "dragon_breath": 16, "spells": 15}, "spells_l1": 1}},
                    }
                )
            )
            self.assertTrue(ok)
            illu = create_random_character(
                game,
                rng=random.Random(5),
                forced_race_id="human",
                allowed_class_ids=["illusionist_ex"],
                level=2,
                include_optional_plugins={"class_familiars"},
            )
            self.assertEqual(illu["plugin_data"]["class_familiars"]["tradition"], "arcane")

            # Disabling class_familiars unregisters it cleanly
            cfg = work / "data" / "plugins_config.json"
            enabled = read_enabled_plugins(cfg)
            enabled.discard("class_familiars")
            write_enabled_plugins(cfg, enabled)
            game.reload()
            self.assertFalse(any(r["plugin_id"] == "class_familiars" for r in game.registry.background_rollers))
            mu_off = create_random_character(
                game,
                rng=random.Random(5),
                forced_race_id="human",
                allowed_class_ids=["magic_user"],
                level=2,
                include_optional_plugins=True,
            )
            self.assertNotIn("class_familiars", mu_off["plugin_data"])


class TestNewRaceSupplementPlugins(unittest.TestCase):
    EXPECTED_BUNDLES = {
        "supplement_dokkalfar": ["dokkalfar"],
        "supplement_half_humans": ["half_elf", "half_ogre", "half_orc"],
        "supplement_new_races": ["bisren", "canein", "chelonian", "faun", "phaerim"],
    }

    def test_bundles_discovered_without_errors_and_disabled_by_default(self) -> None:
        canonical_cfg = ROOT_DIR / "charts" / "bfrpg-folio" / "files" / "data" / "plugins_config.json"
        game = GameData(ROOT_DIR, plugins_config=canonical_cfg)
        by_id = {p["id"]: p for p in game.plugins_meta}
        for pid in self.EXPECTED_BUNDLES:
            self.assertIn(pid, by_id)
            self.assertIsNone(by_id[pid].get("error"))
            self.assertEqual(by_id[pid].get("kind"), "JSON Bundle")
            self.assertFalse(by_id[pid].get("enabled"))

    def test_enable_all_new_race_supplements_rules_and_hit_die_step(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            shutil.copytree(
                ROOT_DIR / "data",
                work / "data",
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            shutil.copytree(ROOT_DIR / "plugins", work / "plugins")

            cfg = work / "data" / "plugins_config.json"
            enabled = read_enabled_plugins(cfg)
            enabled.update(self.EXPECTED_BUNDLES.keys())
            write_enabled_plugins(cfg, enabled)

            game = GameData(work)
            self.assertEqual(game.load_errors, [])
            for race_ids in self.EXPECTED_BUNDLES.values():
                for rid in race_ids:
                    self.assertIn(rid, game.races)
                    self.assertTrue(game.races[rid].get("traits"))

            fighter = game.classes["fighter"]
            cleric = game.classes["cleric"]
            magic_user = game.classes["magic_user"]
            druid = game.classes["druid"]

            # Effective Hit Dice including hit_die_step (+1 / -1) and caps
            self.assertEqual(effective_hit_die(game.races["dokkalfar"], fighter), 6)
            self.assertEqual(effective_hit_die(game.races["half_elf"], fighter), 8)
            self.assertEqual(effective_hit_die(game.races["half_orc"], fighter), 8)
            self.assertEqual(effective_hit_die(game.races["half_ogre"], fighter), 10)
            self.assertEqual(effective_hit_die(game.races["half_ogre"], cleric), 8)
            self.assertEqual(effective_hit_die(game.races["bisren"], fighter), 10)
            self.assertEqual(effective_hit_die(game.races["bisren"], druid), 8)
            self.assertEqual(effective_hit_die(game.races["phaerim"], fighter), 6)
            self.assertEqual(effective_hit_die(game.races["phaerim"], cleric), 4)
            self.assertEqual(effective_hit_die(game.races["phaerim"], magic_user), 3)

            # Saving throw bonuses
            self.assertEqual(game.races["dokkalfar"]["saving_throw_bonuses"]["magic_wands"], 2)
            self.assertEqual(game.races["dokkalfar"]["saving_throw_bonuses"]["spells"], 2)
            self.assertEqual(game.races["dokkalfar"]["saving_throw_bonuses"]["paralysis_petrify"], 1)
            self.assertEqual(game.races["half_elf"]["saving_throw_bonuses"]["magic_wands"], 1)
            self.assertEqual(game.races["half_elf"]["saving_throw_bonuses"]["spells"], 1)
            self.assertEqual(game.races["chelonian"]["saving_throw_bonuses"]["death_ray_poison"], 2)
            self.assertEqual(game.races["faun"]["saving_throw_bonuses"]["death_ray_poison"], 4)
            self.assertEqual(game.races["faun"]["saving_throw_bonuses"]["dragon_breath"], 3)
            self.assertEqual(game.races["phaerim"]["saving_throw_bonuses"]["spells"], 2)

            # XP bonus & class restrictions
            for rid in ("half_elf", "half_ogre", "half_orc"):
                self.assertEqual(game.races[rid]["xp_bonus_pct"], 5)

            dummy = {"ability_scores": {"STR": 14, "INT": 12, "WIS": 12, "DEX": 12, "CON": 14, "CHA": 12}}
            self.assertTrue(validate_race_class(dummy, game.races["half_ogre"], fighter, strict_rules=True)["valid"])
            self.assertFalse(validate_race_class(dummy, game.races["half_ogre"], magic_user, strict_rules=True)["valid"])

            # End-to-end random generation & sheet computation for each new race
            for rid in [r for group in self.EXPECTED_BUNDLES.values() for r in group]:
                char = create_random_character(game, rng=random.Random(21), forced_race_id=rid, level=1)
                sheet = compute_sheet(char, game)
                self.assertEqual(sheet["race"]["id"], rid)
                self.assertGreaterEqual(sheet["hp"], 1)


class TestQuasiClassPlugins(unittest.TestCase):
    EXPECTED_IDS = {"archer", "bard", "holy", "militia", "mystic", "scout", "swashbuckler"}

    def test_supplement_quasi_classes_disabled_by_default_and_curated_roster(self) -> None:
        game = GameData(ROOT_DIR)
        self.assertEqual(game.quasi_classes, {})
        by_id = {p["id"]: p for p in game.plugins_meta}
        self.assertIn("supplement_quasi_classes", by_id)
        meta = by_id["supplement_quasi_classes"]
        self.assertIsNone(meta.get("error"))
        self.assertEqual(meta.get("kind"), "JSON Bundle")
        self.assertFalse(meta.get("enabled"))
        self.assertIn("7 quasi-classes", str(meta.get("provides", "")))

    def test_enable_supplement_and_readonly_custom_quasi_classes_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            shutil.copytree(
                ROOT_DIR / "data",
                work / "data",
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            shutil.copytree(ROOT_DIR / "plugins", work / "plugins")

            cfg = work / "data" / "plugins_config.json"
            enabled = read_enabled_plugins(cfg)
            enabled.add("supplement_quasi_classes")
            write_enabled_plugins(cfg, enabled)

            storage_dir = work / "storage"
            custom_qc_dir = storage_dir / "custom_data" / "quasi_classes"
            custom_qc_dir.mkdir(parents=True)
            (custom_qc_dir / "hedge_knight.json").write_text(
                json.dumps(
                    {
                        "id": "hedge_knight",
                        "name": "Hedge Knight",
                        "allowed_base_classes": ["fighter"],
                        "ability_min": {"STR": 11},
                        "xp_surcharge_pct": 5,
                        "bonus_weapons": ["longsword", "longsword"],
                        "features": ["Tournament renown"],
                    }
                ),
                encoding="utf-8",
            )
            shutil.copy(cfg, storage_dir / "plugins_config.json")

            game = GameData(
                work,
                data_dir=work / "data",
                plugins_dir=work / "plugins",
                storage_dir=storage_dir,
            )
            self.assertEqual(game.load_errors, [])
            self.assertTrue(self.EXPECTED_IDS.issubset(game.quasi_classes.keys()))
            self.assertNotIn("barbarian", game.quasi_classes)
            self.assertIn("hedge_knight", game.quasi_classes)
            self.assertEqual(game.quasi_classes["hedge_knight"]["bonus_weapons"], ["longsword"])
            # Read-only discovery only: no CRUD save/delete methods on GameData
            self.assertFalse(hasattr(game, "save_custom_quasi_class"))
            self.assertFalse(hasattr(game, "delete_custom_quasi_class"))

    def test_validate_quasi_class_def_rejects_malformed_schemas(self) -> None:
        bad_cases = [
            {"id": "../bad", "name": "Bad"},
            {"id": "ok_id", "name": ""},
            {"id": "ok_id", "name": "Bool XP", "xp_surcharge_pct": True},
            {"id": "ok_id", "name": "Neg XP", "xp_surcharge_pct": -5},
            {"id": "ok_id", "name": "Huge XP", "xp_surcharge_pct": 101},
            {"id": "ok_id", "name": "Bad Armor", "allowed_armor_additions": ["mithril"]},
            {"id": "ok_id", "name": "Bad Ability", "ability_min": {"LCK": 12}},
            {"id": "ok_id", "name": "Low Ability", "ability_min": {"DEX": 2}},
            {"id": "ok_id", "name": "High Ability", "ability_max": {"WIS": 19}},
            {"id": "ok_id", "name": "Bad Shield", "equipment_restrictions_override": {"allow_shield": "yes"}},
        ]
        for case in bad_cases:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {case!r}"):
                validate_quasi_class_def(case)


class TestSecondarySkillsAndCantripsPlugins(unittest.TestCase):
    def test_bundles_disabled_by_default_and_manifest_clean(self) -> None:
        canonical_cfg = ROOT_DIR / "charts" / "bfrpg-folio" / "files" / "data" / "plugins_config.json"
        game = GameData(ROOT_DIR, plugins_config=canonical_cfg)
        self.assertEqual(game.cantrip_slot_rules, {})
        self.assertNotIn("secondary_skills", game.random_tables)
        by_id = {p["id"]: p for p in game.plugins_meta}
        for pid in ("supplement_secondary_skills", "supplement_cantrips"):
            self.assertIn(pid, by_id)
            self.assertIsNone(by_id[pid].get("error"))
            self.assertEqual(by_id[pid].get("kind"), "JSON Bundle")
            self.assertFalse(by_id[pid].get("enabled"))
        self.assertIn("4 spell lists", str(by_id["supplement_cantrips"].get("provides", "")))
        self.assertIn("0-level cantrip slots", str(by_id["supplement_cantrips"].get("provides", "")))

    def test_enable_both_bundles_loads_all_four_traditions_and_opt_in_secondary_skills(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            shutil.copytree(
                ROOT_DIR / "data",
                work / "data",
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            shutil.copytree(ROOT_DIR / "plugins", work / "plugins")
            cfg = work / "data" / "plugins_config.json"
            enabled = read_enabled_plugins(cfg)
            enabled.update({"supplement_secondary_skills", "supplement_cantrips"})
            write_enabled_plugins(cfg, enabled)

            game = GameData(work)
            self.assertEqual(game.load_errors, [])
            for tradition in ("magic_user", "cleric", "druid", "necromancer"):
                self.assertTrue(game.spells.get(tradition, {}).get("0"), f"Missing L0 spells for {tradition}")
            # Cleric gets 1 Orison at Level 1
            self.assertEqual(game.cantrip_slot_rules["cleric"]["1"], 1)
            self.assertEqual(game.cantrip_slot_rules["magic_user"]["1"], 2)
            # Core L1-L6 spells remain untouched
            self.assertIn("Read Magic", [sp["name"] for sp in game.spells["magic_user"]["1"]])
            # Secondary skills registered as optional manual roller (not in note_hooks)
            rt = game.random_tables["secondary_skills"]
            self.assertEqual(rt["purpose"], "secondary_skill")
            self.assertTrue(rt["optional"])
            roller = next((r for r in game.registry.background_rollers if r["plugin_id"] == "secondary_skills"), None)
            self.assertIsNotNone(roller)
            assert roller is not None
            self.assertTrue(roller["optional"])
            self.assertFalse(any(pid == "secondary_skills" for pid, _ in game.registry.note_hooks))

    def test_validation_rejects_malformed_secondary_skill_and_cantrip_slots(self) -> None:
        bad_tables = [
            {
                "id": "bad_sb",
                "name": "Bad SB",
                "purpose": "secondary_skill",
                "tables": [{"key": "k", "entries": [{"text": "X", "skill_bonus": 123}]}],
            },
            {
                "id": "bad_ct",
                "name": "Bad CT",
                "purpose": "secondary_skill",
                "tables": [{"key": "k", "entries": [{"text": "X", "mechanical_effect": {"check_type": "magic"}}]}],
            },
            {
                "id": "bad_ab",
                "name": "Bad AB",
                "purpose": "secondary_skill",
                "tables": [{"key": "k", "entries": [{"text": "X", "mechanical_effect": {"check_type": "ability_check", "abilities": ["LCK"]}}]}],
            },
            {
                "id": "bad_bonus",
                "name": "Bad Bonus",
                "purpose": "secondary_skill",
                "tables": [{"key": "k", "entries": [{"text": "X", "mechanical_effect": {"check_type": "ability_check", "bonus": True}}]}],
            },
            {
                "id": "bad_x6",
                "name": "Bad X6",
                "purpose": "secondary_skill",
                "tables": [{"key": "k", "entries": [{"text": "X", "mechanical_effect": {"check_type": "x_in_6", "chance_in_6": 6}}]}],
            },
        ]
        for bad in bad_tables:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad!r}"):
                RandomTableHandler.validate_table_set(bad)

        bad_slots = [
            {"default_by_level": {"0": 1}},
            {"default_by_level": {"5-2": 1}},
            {"default_by_level": {"1-3": True}},
            {"by_spell_type": {"../bad": {"1": 1}}},
            {"by_spell_type": {"cleric": {"1": 11}}},
        ]
        for bad in bad_slots:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad!r}"):
                validate_cantrip_slots_def(bad)


class TestIllusionistAndExpandedSpells(unittest.TestCase):
    def test_illusionist_plugin_loads_with_spells_and_starter_pack(self) -> None:
        gd = GameData(ROOT_DIR)
        plugin_ids = {p["id"] for p in gd.plugins_meta if not p.get("error")}
        self.assertIn("supplement_illusionist", plugin_ids)
        self.assertIn("illusionist", gd.classes)
        cls = gd.classes["illusionist"]
        self.assertEqual(cls["hit_die"], 4)
        self.assertEqual(cls["hp_after_9"], 1)
        self.assertEqual(cls["spellcaster"], "illusionist")
        self.assertEqual(cls["armor_allowed"], ["none"])
        self.assertFalse(cls["shield_allowed"])
        self.assertEqual(cls["weapon_restriction"], "mu_only")
        self.assertEqual(len(cls["levels"]), 20)
        self.assertIn("followers", cls)
        self.assertIn("illusionist", gd.equipment.get("starter_packs", {}))

        spells = gd.spells.get("illusionist") or {}
        seen: set[str] = set()
        for lv in ("1", "2", "3", "4", "5", "6"):
            self.assertIn(lv, spells)
            self.assertGreaterEqual(len(spells[lv]), 7)
            for sp in spells[lv]:
                self.assertNotIn(sp["name"], seen, f"Duplicate illusionist spell: {sp['name']}")
                seen.add(sp["name"])
        self.assertIn("Read Magic", [sp["name"] for sp in spells["1"]])
        self.assertIn("Phantasmal Force", [sp["name"] for sp in spells["2"]])
        self.assertIn("Phantasmal Killer", [sp["name"] for sp in spells["4"]])
        self.assertIn("Mirage Arcana", [sp["name"] for sp in spells["6"]])

    def test_illusionist_rules_and_integrations(self) -> None:
        from bfrpg.magic_items import get_magic_profile_key
        from bfrpg.rules import apply_starter_pack
        from plugins.class_familiars import ARCANE_SPELLCASTERS

        gd = GameData(ROOT_DIR)
        self.assertIn("illusionist", ARCANE_SPELLCASTERS)
        self.assertEqual(get_magic_profile_key(gd.classes["illusionist"]), "spellcaster_arcane")

        rng = random.Random(42)
        char = create_random_character(
            gd,
            rng=rng,
            method="4d6_drop_low",
            level=1,
            allowed_class_ids=["illusionist"],
            forced_race_id="human",
        )
        self.assertEqual(char["class_id"], "illusionist")
        self.assertIn("Read Magic", char["spells_known"])
        self.assertGreaterEqual(len(char["spells_known"]), 2)

        char["spells_known"] = []
        ok, _ = apply_starter_pack(char, gd)
        self.assertTrue(ok)
        self.assertIn("Read Magic", char["spells_known"])
        self.assertIn("dagger", char["weapons"])

        sheet = compute_sheet(char, gd)
        self.assertEqual(sheet["cls"]["name"], "Illusionist")
        self.assertTrue(any("Illusion Resistance" in f for f in sheet["cls"]["features"]))

    def test_illusionist_adnd_hit_die_override(self) -> None:
        gd = GameData(ROOT_DIR)
        self.assertEqual(effective_hit_die(gd.races["human"], gd.classes["illusionist"]), 4)

    def test_druid_and_necromancer_expanded_shared_spells(self) -> None:
        gd = GameData(ROOT_DIR)

        # Verify Druid retains core nature spells and includes Cleric & Magic-User overlaps
        druid_spells = gd.spells.get("druid") or {}
        druid_names: set[str] = set()
        for lv in ("1", "2", "3", "4", "5", "6"):
            self.assertIn(lv, druid_spells)
            self.assertGreaterEqual(len(druid_spells[lv]), 6)
            for sp in druid_spells[lv]:
                self.assertNotIn(sp["name"], druid_names, f"Duplicate druid spell: {sp['name']}")
                druid_names.add(sp["name"])
        for expected in (
            "Entangle",
            "Shillelagh",
            "Detect Magic",
            "Light",
            "Resist Cold",
            "Cure Light Wounds",
            "Hold Person",
            "Silence 15' Radius",
            "Cure Disease",
            "Locate Object",
            "Remove Curse",
            "Dispel Magic",
            "Ice Storm",
            "Neutralize Poison",
            "Polymorph Self",
            "Commune",
            "Reincarnate",
            "Heal",
            "Speak with Monsters",
        ):
            self.assertIn(expected, druid_names, f"Missing druid spell: {expected}")

        # Verify Necromancer retains core necromancy spells and includes Magic-User & Cleric overlaps
        necro_spells = gd.spells.get("necromancer") or {}
        necro_names: set[str] = set()
        for lv in ("1", "2", "3", "4", "5", "6"):
            self.assertIn(lv, necro_spells)
            self.assertGreaterEqual(len(necro_spells[lv]), 6)
            for sp in necro_spells[lv]:
                self.assertNotIn(sp["name"], necro_names, f"Duplicate necromancer spell: {sp['name']}")
                necro_names.add(sp["name"])
        for expected in (
            "Read Magic",
            "Chilling Touch",
            "Charm Person",
            "Detect Evil",
            "Light",
            "Read Languages",
            "Shield",
            "Ghoul Touch",
            "Detect Invisible",
            "Hold Person",
            "Invisibility",
            "Silence 15' Radius",
            "Speak with Dead",
            "Cure Disease",
            "Fly",
            "Haste",
            "Remove Curse",
            "Confusion",
            "Dimension Door",
            "Neutralize Poison",
            "Polymorph Self",
            "Animate Dead",
            "Commune",
            "Raise Dead",
            "Teleport",
            "True Seeing",
            "Death Spell",
            "Anti-Magic Shell",
            "Disintegrate",
            "Flesh to Stone",
        ):
            self.assertIn(expected, necro_names, f"Missing necromancer spell: {expected}")


class TestSpellListManagement(unittest.TestCase):
    def _make_temp_game(self, tmp: Path) -> GameData:
        storage_dir = tmp / "storage"
        storage_dir.mkdir(parents=True, exist_ok=True)
        return GameData(
            ROOT_DIR,
            data_dir=ROOT_DIR / "data",
            plugins_dir=ROOT_DIR / "plugins",
            storage_dir=storage_dir,
        )

    def test_create_edit_move_delete_and_reset_spell_list_overlays(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            gd = self._make_temp_game(Path(td))
            core_cleric_l1_count = len(gd.spells["cleric"]["1"])

            # Create blank custom list & add spell
            ok, msg = gd.save_spell_list("warlock", "Warlock", {}, "Pact caster spells")
            self.assertTrue(ok, msg)
            self.assertIn("warlock", gd.spells)
            self.assertEqual(gd.spell_list_meta["warlock"]["origin"], "custom")
            self.assertFalse(gd.spell_list_meta["warlock"]["has_override"])

            ok, msg = gd.add_or_update_spell(
                "warlock",
                "1",
                {"name": "Hex", "range": "60'", "duration": "1 turn", "desc": "Minor curse."},
            )
            self.assertTrue(ok, msg)
            self.assertEqual(len(gd.spells["warlock"]["1"]), 1)

            # Duplicate name at same level rejected
            ok_dup, _ = gd.add_or_update_spell("warlock", "1", {"name": "hex", "desc": "Dup"})
            self.assertFalse(ok_dup)

            # Edit & move spell across levels
            ok, msg = gd.add_or_update_spell(
                "warlock",
                "2",
                {"name": "Greater Hex", "range": "90'", "duration": "2 turns", "desc": "Stronger curse."},
                original_name="Hex",
                original_level="1",
            )
            self.assertTrue(ok, msg)
            self.assertNotIn("1", gd.spells["warlock"])
            self.assertEqual(gd.spells["warlock"]["2"][0]["name"], "Greater Hex")

            # Editing core cleric creates overlay without mutating data/spells.json
            ok, msg = gd.add_or_update_spell(
                "cleric",
                "1",
                {"name": "Sunbeam", "range": "30'", "duration": "Instant", "desc": "Bright flash."},
            )
            self.assertTrue(ok, msg)
            self.assertTrue(gd.spell_list_meta["cleric"]["has_override"])
            self.assertEqual(len(gd.spells["cleric"]["1"]), core_cleric_l1_count + 1)

            # Delete single spell
            ok, msg = gd.delete_spell("warlock", "2", "Greater Hex")
            self.assertTrue(ok, msg)
            self.assertEqual(gd.spells["warlock"], {})

            # Reset core cleric back to default
            ok, msg = gd.delete_spell_list("cleric")
            self.assertTrue(ok, msg)
            self.assertFalse(gd.spell_list_meta["cleric"]["has_override"])
            self.assertEqual(len(gd.spells["cleric"]["1"]), core_cleric_l1_count)

            # Delete custom list removes it completely
            ok, msg = gd.delete_spell_list("warlock")
            self.assertTrue(ok, msg)
            self.assertNotIn("warlock", gd.spells)

            # Ordering helper ranks core/core+plugin before plugin before custom
            gd.save_spell_list("zeta_custom", "Zeta Custom", {})
            ordered = gd.ordered_spell_list_ids()
            self.assertIn("cleric", ordered[:2])
            self.assertIn("magic_user", ordered[:2])
            self.assertEqual(ordered[-1], "zeta_custom")
            gd.delete_spell_list("zeta_custom")

    def test_colocated_custom_spells_dir_and_legacy_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            data_dir = work / "data"
            shutil.copytree(
                ROOT_DIR / "data",
                data_dir,
                ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
            )
            legacy_dir = data_dir / "custom_spells"
            legacy_dir.mkdir(parents=True, exist_ok=True)
            (legacy_dir / "legacy_list.json").write_text(
                json.dumps({"id": "legacy_list", "name": "Legacy List", "spells": {"1": [{"name": "Old Spark", "desc": "Legacy"}]}}),
                encoding="utf-8",
            )
            gd = GameData(work, data_dir=data_dir, plugins_dir=ROOT_DIR / "plugins", storage_dir=data_dir)
            self.assertEqual(gd.custom_spells_dir, data_dir / "spells")
            self.assertIn("legacy_list", gd.spells)

    def test_clone_and_import_multiple_json_formats(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            gd = self._make_temp_game(Path(td))

            # Clone existing list
            ok, msg = gd.clone_spell_list("illusionist", "mirage_mage", "Mirage Mage")
            self.assertTrue(ok, msg)
            self.assertEqual(
                len(gd.spells["mirage_mage"]["1"]),
                len(gd.spells["illusionist"]["1"]),
            )

            # Import wrapped format
            wrapped = json.dumps({
                "id": "psion",
                "name": "Psion",
                "description": "Mind powers.",
                "spells": {"1": [{"name": "Mind Thrust", "range": "60'", "duration": "Instant", "desc": "1d6 dmg."}]},
            })
            ok, msg, ids = gd.save_spell_list_json(wrapped)
            self.assertTrue(ok, msg)
            self.assertEqual(ids, ["psion"])

            # Import raw level-keyed format with override_id
            raw_levels = json.dumps({
                "1": [{"name": "Spark", "range": "10'", "duration": "Instant", "desc": "Ignite tinder."}]
            })
            ok, msg, ids = gd.save_spell_list_json(raw_levels, override_id="hedge_mage", override_name="Hedge Mage")
            self.assertTrue(ok, msg)
            self.assertEqual(ids, ["hedge_mage"])

            # Import multi-list plugin/data bundle format
            bundle = json.dumps({
                "shaman": {"1": [{"name": "Spirit Ward", "range": "Self", "duration": "6 turns", "desc": "+1 AC vs spirits."}]},
                "chronomancer": {"1": [{"name": "Halt Clock", "range": "30'", "duration": "1 round", "desc": "Pause target."}]},
            })
            ok, msg, ids = gd.save_spell_list_json(bundle)
            self.assertTrue(ok, msg)
            self.assertEqual(ids, ["shaman", "chronomancer"])

            # Reject bad IDs & malformed JSON
            ok_bad, _, _ = gd.save_spell_list_json("{not valid json")
            self.assertFalse(ok_bad)
            ok_path, _, _ = gd.save_spell_list_json(raw_levels, override_id="../evil")
            self.assertFalse(ok_path)

            # Export round-trip
            exported = gd.export_spell_list_json("psion")
            self.assertIsNotNone(exported)
            assert exported is not None
            self.assertEqual(json.loads(exported)["spells"]["1"][0]["name"], "Mind Thrust")


class TestBfrpgCoreSpellsAndNewSupplements(unittest.TestCase):
    def test_core_cleric_and_magic_user_spell_lists_complete(self) -> None:
        gd = GameData(ROOT_DIR, data_dir=ROOT_DIR / "data", plugins_dir=ROOT_DIR / "plugins")
        cleric = gd.spells["cleric"]
        mu = gd.spells["magic_user"]

        # Cleric: 8 spells at every level L1-L6 (48 total)
        for lv in ("1", "2", "3", "4", "5", "6"):
            self.assertEqual(len(cleric[lv]), 8, f"Expected 8 Cleric L{lv} spells")
        cleric_names = [sp["name"] for lv in ("1", "2", "3", "4", "5", "6") for sp in cleric[lv]]
        self.assertEqual(len(cleric_names), len(set(cleric_names)), "Duplicate Cleric spell")
        for expected in (
            "Cure Light Wounds", "Charm Animal", "Spiritual Hammer", "Growth of Animals",
            "Animate Dead", "Create Water", "Sticks to Snakes", "Create Food",
            "Dispel Evil", "Quest", "Animate Objects", "Regenerate", "Restoration", "Word of Recall",
        ):
            self.assertIn(expected, cleric_names)

        # Magic-User: 13 (12 + Read Magic) / 12 / 12 / 12 / 10 / 10 = 69 total
        expected_mu_counts = {"1": 13, "2": 12, "3": 12, "4": 12, "5": 10, "6": 10}
        for lv, cnt in expected_mu_counts.items():
            self.assertEqual(len(mu[lv]), cnt, f"Expected {cnt} Magic-User L{lv} spells")
        mu_names = [sp["name"] for lv in ("1", "2", "3", "4", "5", "6") for sp in mu[lv]]
        self.assertEqual(len(mu_names), len(set(mu_names)), "Duplicate Magic-User spell")
        self.assertEqual(mu["1"][0]["name"], "Read Magic")
        for expected in (
            "Magic Mouth", "Mind Reading", "Clairvoyance", "Darkvision", "Charm Monster",
            "Growth of Plants", "Massmorph", "Polymorph Other", "Conjure Elemental",
            "Feeblemind", "Hold Monster", "Magic Jar", "Passwall", "Flesh to Stone",
            "Geas", "Invisible Stalker", "Lower Water", "Projected Image", "Reincarnate",
        ):
            self.assertIn(expected, mu_names)

    def test_derived_lists_match_core_spell_stats(self) -> None:
        gd = GameData(ROOT_DIR, data_dir=ROOT_DIR / "data", plugins_dir=ROOT_DIR / "plugins")
        core_by_name: dict[str, dict[str, str]] = {}
        for tradition in ("cleric", "magic_user"):
            for lv, sp_list in gd.spells[tradition].items():
                for sp in sp_list:
                    core_by_name.setdefault(sp["name"], sp)

        for derived in ("druid", "illusionist", "necromancer", "witch_bfrpg"):
            for lv, sp_list in gd.spells[derived].items():
                for sp in sp_list:
                    if sp["name"] in core_by_name and "shared " in sp.get("desc", "").lower():
                        core_sp = core_by_name[sp["name"]]
                        self.assertEqual(
                            sp["range"],
                            core_sp["range"],
                            f"Range mismatch for {derived} {sp['name']}",
                        )

    def test_thug_warlock_bfrpg_and_witch_bfrpg_plugins(self) -> None:
        from plugins.class_familiars import ARCANE_CLASS_IDS, ARCANE_SPELLCASTERS
        from bfrpg.magic_items import get_magic_profile_key

        gd = GameData(ROOT_DIR, data_dir=ROOT_DIR / "data", plugins_dir=ROOT_DIR / "plugins")
        plugin_ids = {p["id"] for p in gd.plugins_meta if not p.get("error")}
        self.assertIn("supplement_thug", plugin_ids)
        self.assertIn("supplement_warlock_bfrpg", plugin_ids)
        self.assertIn("supplement_witch_bfrpg", plugin_ids)

        # Thug
        thug = gd.classes["thug"]
        self.assertEqual(thug["name"], "Thug")
        self.assertEqual(thug["hit_die"], 6)
        self.assertEqual(thug["hp_after_9"], 1)
        self.assertTrue(thug["shield_allowed"])
        self.assertIn("metal", thug["armor_allowed"])
        self.assertEqual(set(thug["thief_skills"]["1"].keys()), {"Climb Walls", "Hide", "Listen"})
        self.assertIn("thug", gd.equipment.get("starter_packs", {}))

        # Warlock (BFRPG) — tagged BFRPG, coexists with Extra Classes witch_warlock, NO Read Magic
        self.assertIn("witch_warlock", gd.classes)
        warlock = gd.classes["warlock_bfrpg"]
        self.assertEqual(warlock["name"], "Warlock (BFRPG)")
        self.assertEqual(warlock["hit_die"], 4)
        self.assertEqual(warlock["ability_min"], {"INT": 9, "WIS": 9})
        self.assertIn("warlock_bfrpg", gd.spells)
        warlock_l1 = [sp["name"] for sp in gd.spells["warlock_bfrpg"]["1"]]
        self.assertNotIn("Read Magic", warlock_l1)
        self.assertIn("warlock_bfrpg", ARCANE_CLASS_IDS)
        self.assertEqual(get_magic_profile_key(warlock), "spellcaster_arcane")
        self.assertIn("warlock_bfrpg", gd.equipment.get("starter_packs", {}))

        w_char = create_random_character(
            gd,
            rng=random.Random(42),
            method="4d6_drop_low",
            level=1,
            forced_race_id="human",
            allowed_class_ids=["warlock_bfrpg"],
        )
        self.assertEqual(w_char["class_id"], "warlock_bfrpg")
        self.assertNotIn("Read Magic", w_char["spells_known"])

        # Witch (BFRPG) — tagged BFRPG, 66 spells L1-L6, Forage skill, starts with Read Magic
        witch = gd.classes["witch_bfrpg"]
        self.assertEqual(witch["name"], "Witch (BFRPG)")
        self.assertEqual(witch["hit_die"], 4)
        self.assertEqual(witch["ability_min"], {"INT": 11, "WIS": 11})
        self.assertEqual(witch["thief_skills"]["1"]["Forage"], 20)
        self.assertIn("witch_bfrpg", ARCANE_CLASS_IDS)
        self.assertIn("witch_bfrpg", ARCANE_SPELLCASTERS)
        self.assertEqual(get_magic_profile_key(witch), "spellcaster_arcane")
        self.assertIn("witch_bfrpg", gd.equipment.get("starter_packs", {}))

        witch_spells = gd.spells["witch_bfrpg"]
        total_witch = sum(len(witch_spells[lv]) for lv in ("1", "2", "3", "4", "5", "6"))
        self.assertEqual(total_witch, 66)
        self.assertIn("Read Magic", [sp["name"] for sp in witch_spells["1"]])

        wt_char = create_random_character(
            gd,
            rng=random.Random(7),
            method="4d6_drop_low",
            level=1,
            forced_race_id="human",
            allowed_class_ids=["witch_bfrpg"],
        )
        self.assertEqual(wt_char["class_id"], "witch_bfrpg")
        self.assertIn("Read Magic", wt_char["spells_known"])


if __name__ == "__main__":
    unittest.main()
