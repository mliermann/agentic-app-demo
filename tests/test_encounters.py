"""Unit tests for the human and humanoid encounter generator."""

from __future__ import annotations

import random
import unittest
from pathlib import Path

from bfrpg.data_loader import GameData
from bfrpg.encounters import (
    filter_encounters,
    generate_encounter,
    roll_dice_expr,
    roll_hp_from_hd,
    roll_reaction,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestEncounterHelpers(unittest.TestCase):
    def test_roll_dice_expr_variants(self) -> None:
        rng = random.Random(10)
        self.assertEqual(roll_dice_expr(5, rng), 5)
        self.assertEqual(roll_dice_expr("7", rng), 7)
        self.assertTrue(4 <= roll_dice_expr("2d4+2", rng) <= 10)
        self.assertTrue(1 <= roll_dice_expr("1d4-3", rng) <= 1)
        val_mult = roll_dice_expr("1d6*10", rng)
        self.assertIn(val_mult, [10, 20, 30, 40, 50, 60])
        self.assertEqual(roll_dice_expr("invalid", rng, fallback=9), 9)

    def test_roll_hp_from_hd_variants(self) -> None:
        rng = random.Random(15)
        self.assertTrue(1 <= roll_hp_from_hd("1/2", rng) <= 4)
        self.assertTrue(1 <= roll_hp_from_hd("1-1", rng) <= 7)
        self.assertTrue(4 <= roll_hp_from_hd("3+1", rng) <= 25)
        self.assertEqual(roll_hp_from_hd("weird", rng, fallback_avg=6), 6)

    def test_roll_reaction_clamped_and_labeled(self) -> None:
        rng = random.Random(20)
        hostile = roll_reaction(-10, rng)
        self.assertEqual(hostile["total"], 2)
        self.assertEqual(hostile["label"], "Hostile")

        friendly = roll_reaction(10, rng)
        self.assertEqual(friendly["total"], 12)
        self.assertEqual(friendly["label"], "Friendly")


class TestEncounterGeneration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_filter_encounters_by_category_and_terrain(self) -> None:
        humanoids = filter_encounters(self.game, category="humanoid")
        self.assertTrue(humanoids)
        self.assertTrue(all(e["category"] == "humanoid" for e in humanoids))

        roads = filter_encounters(self.game, terrain="road")
        self.assertTrue(roads)

    def test_generate_encounter_structure_totals_and_determinism(self) -> None:
        e1 = generate_encounter(
            self.game, encounter_id="orc_warband", scale="standard", terrain="hills", rng=random.Random(99)
        )
        e2 = generate_encounter(
            self.game, encounter_id="orc_warband", scale="standard", terrain="hills", rng=random.Random(99)
        )
        self.assertEqual(e1["title"], e2["title"])
        self.assertEqual(e1["total_individuals"], e2["total_individuals"])
        self.assertEqual(e1["total_hp"], e2["total_hp"])
        self.assertEqual(e1["total_xp"], e2["total_xp"])

        expected_base = sum(u["count"] for u in e1["units"])
        expected_leaders = len(e1["leaders"])
        self.assertEqual(e1["base_count"], expected_base)
        self.assertEqual(e1["leader_count"], expected_leaders)
        self.assertEqual(e1["total_individuals"], expected_base + expected_leaders)
        self.assertEqual(
            e1["total_hp"],
            sum(u["hp_total"] for u in e1["units"]) + sum(ld["hp"] for ld in e1["leaders"]),
        )
        self.assertEqual(
            e1["total_xp"],
            sum(u["xp_total"] for u in e1["units"]) + sum(ld["xp"] for ld in e1["leaders"]),
        )
        self.assertIn("4d6", e1["distance_note"])

    def test_dungeon_encounter_uses_2d6_distance(self) -> None:
        enc = generate_encounter(self.game, terrain="dungeon", scale="small", rng=random.Random(3))
        self.assertIn("2d6", enc["distance_note"])
        self.assertTrue(20 <= enc["distance_ft"] <= 120)

    def test_empty_encounters_raises_value_error(self) -> None:
        class EmptyGame:
            encounters: dict = {}

        with self.assertRaises(ValueError):
            generate_encounter(EmptyGame(), rng=random.Random(1))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
