"""Unit tests for JsonPluginFactory, PluginRegistry, GameData CRUD, and AD&D Hit Dice overrides."""

from __future__ import annotations

import json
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
    write_enabled_plugins,
)
from bfrpg.rules import compute_sheet, create_random_character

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


if __name__ == "__main__":
    unittest.main()
