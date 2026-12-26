"""Unit tests for level-scaled classic magic items and balanced random party generation."""

from __future__ import annotations

import random
import unittest
from pathlib import Path

from bfrpg.data_loader import GameData
from bfrpg.magic_items import get_magic_profile_key, magic_item_chance_pct, roll_magic_items
from bfrpg.party import (
    build_party_from_members,
    generate_party,
    get_class_role,
    party_role_counts,
)
from bfrpg.rules import create_random_character

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestMagicItems(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_chance_scales_10_pct_per_level_above_1(self) -> None:
        self.assertEqual(magic_item_chance_pct(1, self.game.magic_items), 0)
        self.assertEqual(magic_item_chance_pct(2, self.game.magic_items), 10)
        self.assertEqual(magic_item_chance_pct(3, self.game.magic_items), 20)
        self.assertEqual(magic_item_chance_pct(4, self.game.magic_items), 30)
        self.assertEqual(magic_item_chance_pct(11, self.game.magic_items), 100)
        self.assertEqual(magic_item_chance_pct(20, self.game.magic_items), 100)

    def test_profile_key_mapping(self) -> None:
        self.assertEqual(get_magic_profile_key(self.game.classes["fighter"]), "fighter")
        self.assertEqual(get_magic_profile_key(self.game.classes["magic_user"]), "spellcaster_arcane")
        self.assertEqual(get_magic_profile_key(self.game.classes["elf_bx"]), "spellcaster_arcane")
        self.assertEqual(get_magic_profile_key(self.game.classes["cleric"]), "spellcaster_divine")
        self.assertEqual(get_magic_profile_key(self.game.classes["thief"]), "specialist")

    def test_level_1_rolls_zero_items(self) -> None:
        items, summary = roll_magic_items(
            self.game.races["human"], self.game.classes["fighter"], 1, self.game, rng=random.Random(1)
        )
        self.assertEqual(items, [])
        self.assertEqual(summary["chance_pct"], 0)
        self.assertEqual(summary["total_items"], 0)

    def test_guaranteed_rolls_respect_class_profiles_and_restrictions(self) -> None:
        # Fighter at 100% gets weapon, armor, 1-2 potions, misc
        f_items, f_summary = roll_magic_items(
            self.game.races["human"],
            self.game.classes["fighter"],
            5,
            self.game,
            rng=random.Random(9),
            chance_override_pct=100,
        )
        self.assertEqual(f_summary["profile"], "fighter")
        self.assertGreaterEqual(len(f_items), 4)
        f_cats = {it["category"] for it in f_items}
        self.assertTrue({"weapon", "armor", "potion", "misc"}.issubset(f_cats))

        # Magic-User at 100% gets wand (with charges), 2-4 scrolls, ring, misc
        m_items, m_summary = roll_magic_items(
            self.game.races["human"],
            self.game.classes["magic_user"],
            5,
            self.game,
            rng=random.Random(9),
            chance_override_pct=100,
        )
        self.assertEqual(m_summary["profile"], "spellcaster_arcane")
        m_cats = {it["category"] for it in m_items}
        self.assertTrue({"wand", "scroll", "ring", "misc"}.issubset(m_cats))
        wands = [it for it in m_items if it["category"] == "wand"]
        self.assertTrue(all(8 <= w["charges"] <= 24 for w in wands))
        scrolls = [it for it in m_items if it["category"] == "scroll"]
        self.assertTrue(2 <= len(scrolls) <= 4)

    def test_deterministic_with_seed(self) -> None:
        a = roll_magic_items(self.game.races["elf"], self.game.classes["elf_bx"], 6, self.game, rng=random.Random(77))
        b = roll_magic_items(self.game.races["elf"], self.game.classes["elf_bx"], 6, self.game, rng=random.Random(77))
        self.assertEqual(a, b)


class TestPartyGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_role_counts_clamp_and_sum_to_size(self) -> None:
        self.assertEqual(sum(party_role_counts(1).values()), 3)
        self.assertEqual(sum(party_role_counts(20).values()), 10)
        for size in range(3, 11):
            counts = party_role_counts(size)
            self.assertEqual(sum(counts.values()), size)
            self.assertGreaterEqual(counts["fighter"], 1)
            self.assertGreaterEqual(counts["spellcaster"], 1)
            self.assertGreaterEqual(counts["specialist"], 1)

    def test_class_role_inference(self) -> None:
        self.assertEqual(get_class_role(self.game.classes["fighter"]), "fighter")
        self.assertEqual(get_class_role(self.game.classes["magic_user"]), "spellcaster")
        self.assertEqual(get_class_role(self.game.classes["thief"]), "specialist")
        self.assertEqual(get_class_role({"hit_die": 10}), "fighter")
        self.assertEqual(get_class_role({"spellcaster": "cleric"}), "spellcaster")
        self.assertEqual(get_class_role({"thief_skills": {"1": {}}}), "specialist")

    def test_generate_party_size_level_span_and_unique_names(self) -> None:
        party = generate_party(self.game, size=7, min_level=5, max_level=2, rng=random.Random(42))
        self.assertEqual(party["size"], 7)
        self.assertEqual(party["min_level"], 2)
        self.assertEqual(party["max_level"], 5)
        self.assertEqual(len(party["members"]), 7)
        names = [m["name"] for m in party["members"]]
        self.assertEqual(len(names), len(set(names)))
        for m in party["members"]:
            self.assertTrue(2 <= m["level"] <= 5)

    def test_build_party_from_saved_members(self) -> None:
        c1 = create_random_character(self.game, rng=random.Random(1), level=1, allowed_class_ids=["fighter"])
        c2 = create_random_character(self.game, rng=random.Random(2), level=4, allowed_class_ids=["magic_user"])
        c3 = create_random_character(self.game, rng=random.Random(3), level=2, allowed_class_ids=["thief"])
        party = build_party_from_members([c1, c2, c3], self.game, name="Keep Delvers")
        self.assertEqual(party["name"], "Keep Delvers")
        self.assertEqual(party["size"], 3)
        self.assertEqual(party["min_level"], 1)
        self.assertEqual(party["max_level"], 4)
        self.assertEqual(party["roll_method"], "saved_roster")
        self.assertEqual(party["counts"], {"fighter": 1, "spellcaster": 1, "specialist": 1})

    def test_generate_party_propagates_house_rules(self) -> None:
        hr = {
            "max_hp_first": True,
            "reroll_hp_1s": True,
            "wis_mental_saves": True,
            "include_coin_weight": True,
            "show_descending_ac": True,
            "encumbrance_mode": "slots",
        }
        party = generate_party(self.game, size=3, min_level=1, max_level=2, house_rules=hr, rng=random.Random(15))
        self.assertTrue(party["house_rules"]["max_hp_first"])
        self.assertTrue(party["house_rules"]["wis_mental_saves"])
        self.assertEqual(party["house_rules"]["encumbrance_mode"], "slots")
        for member in party["members"]:
            self.assertTrue(member["max_hp_first"])
            self.assertEqual(member["house_rules"]["encumbrance_mode"], "slots")
            self.assertTrue(member["house_rules"]["show_descending_ac"])

    def test_custom_role_ratios_and_zero_exclusion(self) -> None:
        # 2:1:0 excludes specialists completely
        counts = party_role_counts(6, role_ratio={"fighter": 2, "spellcaster": 1, "specialist": 0})
        self.assertEqual(counts, {"fighter": 4, "spellcaster": 2, "specialist": 0})

        # 1:1:1 even split on 6 members
        counts_even = party_role_counts(6, role_ratio={"fighter": 1, "spellcaster": 1, "specialist": 1})
        self.assertEqual(counts_even, {"fighter": 2, "spellcaster": 2, "specialist": 2})

        # All-zero safely falls back to default balanced table
        counts_zero = party_role_counts(5, role_ratio={"fighter": 0, "spellcaster": 0, "specialist": 0})
        self.assertEqual(counts_zero, party_role_counts(5))

        # Generated party honors custom ratio and persists role_ratio
        party = generate_party(
            self.game,
            size=6,
            min_level=1,
            max_level=2,
            role_ratio={"fighter": 1, "spellcaster": 2, "specialist": 0},
            rng=random.Random(7),
        )
        self.assertEqual(party["counts"], {"fighter": 2, "spellcaster": 4, "specialist": 0})
        self.assertEqual(party["role_ratio"], {"fighter": 1, "spellcaster": 2, "specialist": 0})
        self.assertEqual(sum(1 for m in party["members"] if m["party_role"] == "spellcaster"), 4)

    def test_generate_party_up_to_level_20(self) -> None:
        party = generate_party(self.game, size=4, min_level=12, max_level=20, rng=random.Random(99))
        self.assertEqual(party["min_level"], 12)
        self.assertEqual(party["max_level"], 20)
        for m in party["members"]:
            self.assertGreaterEqual(m["level"], 12)
            self.assertLessEqual(m["level"], 20)


if __name__ == "__main__":
    unittest.main()
