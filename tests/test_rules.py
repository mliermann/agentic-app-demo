"""Unit tests for Basic Fantasy RPG core rules, B/X race-as-class, and derived sheet math."""

from __future__ import annotations

import random
import shutil
import tempfile
import unittest
from pathlib import Path

from bfrpg.data_loader import GameData
from bfrpg.plugins import read_enabled_plugins, write_enabled_plugins
from bfrpg.rules import (
    ABILITY_KEYS,
    ability_charisma_details,
    ability_mod,
    advance_character_level,
    apply_house_rules,
    apply_starter_pack,
    auto_assign_for_class,
    build_funnel_bundle,
    calculate_hp,
    check_equipment_restrictions,
    compute_sheet,
    create_random_character,
    effective_hit_die,
    fmt_mod,
    generate_funnel_squad,
    generate_random_name,
    get_spell_slots,
    graduate_funnel_character,
    resolve_house_rules,
    revert_character_level,
    roll_ability_set,
    roll_hit_points,
    roll_single_ability,
    roll_starting_gold,
    validate_quasi_class,
    validate_race_class,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestAbilityAndDiceRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_ability_mod_bounds_and_brackets(self) -> None:
        self.assertEqual(ability_mod(1, self.game), -3)
        self.assertEqual(ability_mod(3, self.game), -3)
        self.assertEqual(ability_mod(10, self.game), 0)
        self.assertEqual(ability_mod(13, self.game), 1)
        self.assertEqual(ability_mod(16, self.game), 2)
        self.assertEqual(ability_mod(18, self.game), 3)
        self.assertEqual(ability_mod(25, self.game), 3)

    def test_charisma_details(self) -> None:
        retainers_low, loyalty_low = ability_charisma_details(3, self.game)
        retainers_high, loyalty_high = ability_charisma_details(18, self.game)
        self.assertLess(retainers_low, retainers_high)
        self.assertLess(loyalty_low, loyalty_high)

    def test_fmt_mod(self) -> None:
        self.assertEqual(fmt_mod(2), "+2")
        self.assertEqual(fmt_mod(0), "0")
        self.assertEqual(fmt_mod(-1), "-1")

    def test_roll_single_ability_methods(self) -> None:
        rng = random.Random(42)

        r4 = roll_single_ability("4d6_drop_lowest", rng)
        self.assertEqual(len(r4["dice"]), 4)
        self.assertEqual(r4["dropped_index"], r4["dice"].index(min(r4["dice"])))
        self.assertEqual(r4["total"], sum(r4["dice"]) - min(r4["dice"]))

        rr = roll_single_ability("3d6_reroll_1s", rng)
        self.assertEqual(len(rr["dice"]), 3)
        self.assertTrue(all(2 <= d <= 6 for d in rr["dice"]))
        self.assertEqual(rr["total"], sum(rr["dice"]))

        r2 = roll_single_ability("2d6_plus_6", rng)
        self.assertEqual(len(r2["dice"]), 2)
        self.assertEqual(r2["bonus"], 6)
        self.assertEqual(r2["total"], sum(r2["dice"]) + 6)
        self.assertTrue(8 <= r2["total"] <= 18)

        r3 = roll_single_ability("3d6_in_order", rng)
        self.assertEqual(len(r3["dice"]), 3)
        self.assertTrue(3 <= r3["total"] <= 18)

    def test_roll_ability_set_standard_array(self) -> None:
        scores, breakdowns = roll_ability_set("standard_array", random.Random(1))
        self.assertEqual(sorted(scores.values(), reverse=True), [15, 14, 13, 12, 10, 8])
        self.assertEqual(set(breakdowns.keys()), set(ABILITY_KEYS))

    def test_auto_assign_prioritizes_prime_requisites(self) -> None:
        raw = {"STR": 8, "INT": 10, "WIS": 12, "DEX": 11, "CON": 14, "CHA": 17}
        mu_scores = auto_assign_for_class(raw, self.game.classes["magic_user"])
        self.assertEqual(mu_scores["INT"], 17)
        fighter_scores = auto_assign_for_class(raw, self.game.classes["fighter"])
        self.assertEqual(fighter_scores["STR"], 17)


class TestHitPointsSpellsAndSheets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_effective_hit_die_respects_race_cap_and_override_flag(self) -> None:
        human = self.game.races["human"]
        elf = self.game.races["elf"]
        capped_cls = {"hit_die": 10}
        uncapped_cls = {"hit_die": 12, "ignore_race_hd_cap": True}

        self.assertEqual(effective_hit_die(human, capped_cls), 8)
        self.assertEqual(effective_hit_die(elf, capped_cls), 6)
        self.assertEqual(effective_hit_die(human, uncapped_cls), 12)
        self.assertEqual(effective_hit_die(elf, uncapped_cls), 12)

    def test_roll_hit_points_post_level_9_flat_no_con(self) -> None:
        total, rolls = roll_hit_points(
            level=12, hd=8, con_mod=3, max_first=True, hp_after_9=2, rng=random.Random(7)
        )
        self.assertEqual(len(rolls), 9)
        self.assertEqual(rolls[0], 8)
        expected = sum(max(1, r + 3) for r in rolls) + 3 * 2
        self.assertEqual(total, expected)
        self.assertEqual(calculate_hp(12, 8, 3, rolls, hp_after_9=2), expected)

    def test_roll_hit_points_negative_con_floor_one_per_die(self) -> None:
        self.assertEqual(calculate_hp(3, 4, -3, [1, 2, 1], hp_after_9=1), 3)

    def test_get_spell_slots_caps_at_highest_defined_level(self) -> None:
        elf_bx = self.game.classes["elf_bx"]
        slots_l10 = get_spell_slots(elf_bx, 10)
        slots_l15 = get_spell_slots(elf_bx, 15)
        self.assertEqual(slots_l10, {"1": 3, "2": 3, "3": 3, "4": 3, "5": 2})
        self.assertEqual(slots_l15, slots_l10)

    def test_bx_race_as_class_caps_and_non_double_counted_saves(self) -> None:
        dwarf_char = create_random_character(
            self.game, rng=random.Random(5), level=15, forced_race_id="dwarf", allowed_class_ids=["dwarf_bx"]
        )
        self.assertEqual(dwarf_char["level"], 12)
        ds = compute_sheet(dwarf_char, self.game)
        self.assertEqual(ds["hd_label"], "9d8+9")
        death_save = next(sv for sv in ds["saves"] if sv["key"] == "death_ray_poison")
        self.assertEqual(death_save["bonus"], 0)

        dwarf_l1 = dict(dwarf_char, level=1)
        ds1 = compute_sheet(dwarf_l1, self.game)
        death_l1 = next(sv for sv in ds1["saves"] if sv["key"] == "death_ray_poison")
        self.assertEqual(death_l1["base"], 8)
        self.assertEqual(death_l1["target"], 8)
        self.assertEqual(death_l1["bonus"], 0)

        elf_char = create_random_character(
            self.game, rng=random.Random(5), level=14, forced_race_id="elf", allowed_class_ids=["elf_bx"]
        )
        self.assertEqual(elf_char["level"], 10)
        es = compute_sheet(elf_char, self.game)
        self.assertEqual(es["hd_label"], "9d6+2")
        self.assertIn("5", es["spell_slots"])

        half_char = create_random_character(
            self.game, rng=random.Random(5), level=15, forced_race_id="halfling", allowed_class_ids=["halfling_bx"]
        )
        self.assertEqual(half_char["level"], 8)
        hs = compute_sheet(half_char, self.game)
        self.assertEqual(hs["hd_label"], "8d6")
        self.assertEqual(hs["flat_hp_bonus"], 0)
        h_death = next(sv for sv in hs["saves"] if sv["key"] == "death_ray_poison")
        self.assertEqual(h_death["bonus"], 0)

    def test_validate_race_class_and_equipment_restrictions(self) -> None:
        dwarf = self.game.races["dwarf"]
        elf_bx = self.game.classes["elf_bx"]
        cleric = self.game.classes["cleric"]
        bad = validate_race_class({"ability_scores": {k: 12 for k in ABILITY_KEYS}}, dwarf, elf_bx)
        self.assertFalse(bad["valid"])
        self.assertTrue(any("cannot select" in msg for msg in bad["issues"]))

        low_wis = validate_race_class(
            {"ability_scores": {"STR": 10, "INT": 10, "WIS": 6, "DEX": 10, "CON": 10, "CHA": 10}},
            self.game.races["human"],
            cleric,
        )
        self.assertFalse(low_wis["valid"])

        warnings = check_equipment_restrictions(
            {"armor_id": "plate_mail", "shield_id": "shield", "weapons": ["longsword"]},
            dwarf,
            self.game.classes["magic_user"],
            self.game,
        )
        self.assertGreaterEqual(len(warnings), 2)

    def test_apply_starter_pack_adapts_small_race_and_budget(self) -> None:
        char = {
            "race_id": "halfling",
            "class_id": "fighter",
            "starting_gold": 35,
            "armor_id": "none",
            "shield_id": "none",
            "weapons": [],
            "gear": [],
        }
        ok, msg = apply_starter_pack(char, self.game)
        self.assertTrue(ok)
        self.assertIn("gp spent", msg)
        w_map = self.game.weapon_map()
        for wid in char["weapons"]:
            self.assertFalse(w_map[wid].get("large", False), f"Small race received large weapon {wid}")

    def test_roll_starting_gold_and_random_name(self) -> None:
        gold, dice = roll_starting_gold(self.game, random.Random(11))
        self.assertEqual(len(dice), 3)
        self.assertEqual(gold, sum(dice) * int(self.game.rules.get("starting_gold", {}).get("multiplier", 10)))

        name1 = generate_random_name("elf", self.game, random.Random(1))
        name2 = generate_random_name("elf", self.game, random.Random(1), current_name=name1)
        self.assertTrue(name1)
        self.assertNotEqual(name1, name2)

    def test_create_random_character_is_deterministic_with_seed(self) -> None:
        c1 = create_random_character(self.game, rng=random.Random(123), method="4d6_drop_lowest", level=3)
        c2 = create_random_character(self.game, rng=random.Random(123), method="4d6_drop_lowest", level=3)
        self.assertEqual(c1["name"], c2["name"])
        self.assertEqual(c1["race_id"], c2["race_id"])
        self.assertEqual(c1["class_id"], c2["class_id"])
        self.assertEqual(c1["ability_scores"], c2["ability_scores"])
        self.assertEqual(c1["hp"], c2["hp"])
        self.assertEqual(c1["magic_items"], c2["magic_items"])

    def test_retainers_and_stronghold_followers_eligibility_and_generation(self) -> None:
        # Level 1 cannot hire retainers or attract followers even if include_retainers=True
        c_lvl1 = create_random_character(
            self.game, rng=random.Random(9), level=1, allowed_class_ids=["fighter"], forced_race_id="human", include_retainers=True
        )
        s1 = compute_sheet(c_lvl1, self.game)
        self.assertFalse(s1["retainer_eligible"])
        self.assertFalse(s1["follower_eligible"])
        self.assertEqual(c_lvl1["retainers"], [])
        self.assertIsNone(c_lvl1["followers"])

        # Level 4 can hire retainers (capped by CHA max and max level <= 2), but not followers (< 9)
        c_lvl4 = create_random_character(
            self.game, rng=random.Random(14), level=4, allowed_class_ids=["fighter"], forced_race_id="human", include_retainers=True
        )
        s4 = compute_sheet(c_lvl4, self.game)
        self.assertTrue(s4["retainer_eligible"])
        self.assertFalse(s4["follower_eligible"])
        self.assertGreaterEqual(len(c_lvl4["retainers"]), 1)
        self.assertLessEqual(len(c_lvl4["retainers"]), s4["retainers"])
        self.assertTrue(all(1 <= r["level"] <= 2 for r in c_lvl4["retainers"]))
        self.assertIsNone(c_lvl4["followers"])

        # Halfling B/X caps at Level 8, so not eligible for Level 9+ stronghold followers
        h_lvl10 = create_random_character(
            self.game, rng=random.Random(14), level=10, allowed_class_ids=["halfling_bx"], forced_race_id="halfling", include_retainers=True
        )
        sh = compute_sheet(h_lvl10, self.game)
        self.assertEqual(sh["level"], 8)
        self.assertTrue(sh["retainer_eligible"])
        self.assertFalse(sh["follower_eligible"])
        self.assertIsNone(h_lvl10["followers"])

        # Level 10 Fighter gets both retainers (<= L5) and 3d6 Stronghold Followers
        f_lvl10 = create_random_character(
            self.game, rng=random.Random(21), level=10, allowed_class_ids=["fighter"], forced_race_id="human", include_retainers=True, retainer_count=3
        )
        s10 = compute_sheet(f_lvl10, self.game)
        self.assertTrue(s10["retainer_eligible"])
        self.assertTrue(s10["follower_eligible"])
        self.assertEqual(len(f_lvl10["retainers"]), min(3, s10["retainers"]))
        self.assertTrue(all(1 <= r["level"] <= 5 for r in f_lvl10["retainers"]))
        fol = f_lvl10["followers"]
        self.assertIsNotNone(fol)
        self.assertEqual(fol["formula"], "3d6")
        self.assertEqual(fol["total_count"], sum(fol["dice"]))
        self.assertEqual(1 + sum(u["count"] for u in fol["units"]), fol["total_count"])


class TestMilestone13HouseRulesAndAdvancement(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_house_rules_resolution_legacy_fallback_and_reroll_1s(self) -> None:
        defaults = resolve_house_rules(None, self.game)
        self.assertTrue(defaults["strict_rules"])
        self.assertEqual(defaults["dac_base"], 19)
        self.assertEqual(defaults["encumbrance_mode"], "weight")

        legacy_char = {"max_hp_first": True, "strict_rules": False}
        hr = resolve_house_rules(legacy_char, self.game)
        self.assertTrue(hr["max_hp_first"])
        self.assertFalse(hr["strict_rules"])

        applied = apply_house_rules(legacy_char, {"dac_base": 20, "encumbrance_mode": "slots"}, self.game)
        self.assertEqual(applied["dac_base"], 20)
        self.assertEqual(applied["encumbrance_mode"], "slots")
        self.assertTrue(legacy_char["max_hp_first"])

        # reroll_1s avoids 1s on all d4 HD rolls
        _, rolls = roll_hit_points(level=9, hd=4, con_mod=0, max_first=False, rng=random.Random(17), reroll_1s=True)
        self.assertEqual(len(rolls), 9)
        self.assertTrue(all(r >= 2 for r in rolls), f"Expected no 1s in {rolls}")

    def test_wis_mental_saves_dac_coin_weight_and_slot_encumbrance(self) -> None:
        base_char = create_random_character(
            self.game,
            rng=random.Random(3),
            level=3,
            allowed_class_ids=["fighter"],
            forced_race_id="human",
            house_rules={
                "wis_mental_saves": False,
                "include_coin_weight": False,
                "show_descending_ac": False,
                "encumbrance_mode": "weight",
            },
        )
        base_char["ability_scores"]["WIS"] = 18  # +3 mod
        base_char["ability_scores"]["STR"] = 10  # 0 mod
        base_char["armor_id"] = "leather"  # AC 13 base, 1 slot
        base_char["shield_id"] = "none"
        base_char["weapons"] = ["shortsword"]  # 1 slot
        base_char["gear"] = ["backpack", "rations_iron"]  # 0 + 2 slots
        base_char["starting_gold"] = 350  # remaining_gp > 200 after leather + shortsword + pack + rations

        s_off = compute_sheet(base_char, self.game)
        apply_house_rules(
            base_char,
            {
                "wis_mental_saves": True,
                "include_coin_weight": True,
                "show_descending_ac": True,
                "dac_base": 20,
                "encumbrance_mode": "slots",
            },
            self.game,
        )
        s_on = compute_sheet(base_char, self.game)

        # WIS mental saves apply +3 only to magic_wands & spells
        wands_off = next(sv for sv in s_off["saves"] if sv["key"] == "magic_wands")
        wands_on = next(sv for sv in s_on["saves"] if sv["key"] == "magic_wands")
        death_off = next(sv for sv in s_off["saves"] if sv["key"] == "death_ray_poison")
        death_on = next(sv for sv in s_on["saves"] if sv["key"] == "death_ray_poison")
        self.assertEqual(wands_on["wis_bonus"], 3)
        self.assertEqual(wands_on["target"], max(2, wands_off["target"] - 3))
        self.assertEqual(death_on["target"], death_off["target"])

        # Descending AC base 20
        self.assertEqual(s_on["ac_desc"], 20 - s_on["ac"])

        # Coin weight & slot math
        self.assertGreater(s_on["coin_weight"], 0.0)
        self.assertAlmostEqual(s_on["total_weight"], round(s_on["gear_weight"] + s_on["coin_weight"], 1))
        self.assertEqual(s_on["encumbrance_mode"], "slots")
        self.assertGreaterEqual(s_on["coin_slots"], 2)
        self.assertEqual(s_on["total_slots"], s_on["item_slots"] + s_on["coin_slots"])

    def test_strict_vs_relaxed_race_class_advisories(self) -> None:
        dwarf = self.game.races["dwarf"]
        mu = self.game.classes["magic_user"]
        dummy = {"ability_scores": {k: 10 for k in ABILITY_KEYS}}
        strict = validate_race_class(dummy, dwarf, mu, strict_rules=True)
        self.assertFalse(strict["valid"])
        self.assertTrue(len(strict["issues"]) >= 1)

        relaxed = validate_race_class(dummy, dwarf, mu, strict_rules=False)
        self.assertTrue(relaxed["valid"])
        self.assertEqual(relaxed["issues"], [])
        self.assertTrue(any("[Relaxed]" in msg for msg in relaxed["advisories"]))

    def test_guided_level_up_and_revert_preserves_hp_and_spells(self) -> None:
        mu = create_random_character(
            self.game,
            rng=random.Random(8),
            level=1,
            forced_race_id="human",
            allowed_class_ids=["magic_user"],
            house_rules={"max_hp_first": True, "reroll_hp_1s": True},
        )
        mu["ability_scores"]["CON"] = 10
        initial_roll_0 = mu["hp_rolls"][0]
        self.assertEqual(initial_roll_0, 4)

        # Advance 1 -> 2 (retainer milestone + L1 spell slots increase)
        ok2, msg2, sum2 = advance_character_level(mu, self.game, rng=random.Random(101))
        self.assertTrue(ok2)
        self.assertEqual(mu["level"], 2)
        self.assertEqual(len(mu["hp_rolls"]), 2)
        self.assertEqual(mu["hp_rolls"][0], initial_roll_0)
        self.assertGreaterEqual(mu["hp_rolls"][1], 2)  # reroll_hp_1s enforced
        self.assertGreaterEqual(mu["xp"], 2500)
        self.assertTrue(any("Retainers" in m for m in sum2["milestones"]))
        self.assertIn("2", [str(e["to_level"]) for e in mu["progression_log"]])

        # Advance 2 -> 3 (unlocks 2nd-level spells)
        ok3, _, sum3 = advance_character_level(mu, self.game, rng=random.Random(102))
        self.assertTrue(ok3)
        self.assertEqual(mu["level"], 3)
        self.assertTrue(len(sum3["spells_added"]) >= 1)
        spells_before_revert = list(mu["spells_known"])

        # Revert 3 -> 2 restores XP and removes only level 3 auto-picked spells
        ok_rev, _ = revert_character_level(mu, self.game)
        self.assertTrue(ok_rev)
        self.assertEqual(mu["level"], 2)
        self.assertEqual(len(mu["hp_rolls"]), 2)
        self.assertEqual(mu["hp_rolls"][0], initial_roll_0)
        self.assertLess(len(mu["spells_known"]), len(spells_before_revert))


class TestLevelZeroFunnel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)

    def test_level_zero_peon_stats_and_table_isolation(self) -> None:
        peon = create_random_character(
            self.game,
            rng=random.Random(42),
            method="3d6_order",
            level=0,
            forced_race_id="human",
            include_magic_items=True,
            include_retainers=True,
        )
        self.assertEqual(peon["level"], 0)
        self.assertEqual(peon["starting_gold"], 0)
        self.assertEqual(peon["spells_known"], [])
        self.assertEqual(peon.get("magic_items", []), [])
        self.assertEqual(peon.get("retainers", []), [])
        occ = (peon.get("plugin_data") or {}).get("funnel_occupations") or {}
        self.assertTrue(occ.get("occupation_and_weapon"))
        self.assertTrue(occ.get("trade_gear"))
        self.assertTrue(occ.get("pocket_change"))

        s = compute_sheet(peon, self.game)
        self.assertTrue(s["is_peon"])
        self.assertEqual(s["level"], 0)
        self.assertEqual(s["base_ab"], 0)
        self.assertEqual(s["hd"], 4)
        self.assertEqual(s["hd_label"], "1d4 (Level-0 Peon)")
        self.assertEqual(s["cls"]["name"], "Level-0 Peon")
        self.assertIsNone(s["thief_skills"])
        self.assertIsNone(s["turn_undead"])
        self.assertEqual(s["spell_slots"], {})
        self.assertFalse(s["retainer_eligible"])
        self.assertFalse(s["follower_eligible"])
        self.assertGreaterEqual(s["hp"], 1)
        self.assertTrue(all(sv["target"] == 17 for sv in s["saves"]))
        self.assertTrue(any("Occupation" in str(n) for n in s["plugin_notes"]))

        # Ensure funnel_occupations does NOT leak onto normal Level-1+ characters
        l1 = create_random_character(
            self.game,
            rng=random.Random(42),
            method="3d6_order",
            level=1,
            forced_race_id="human",
            allowed_class_ids=["fighter"],
        )
        self.assertNotIn("funnel_occupations", l1.get("plugin_data") or {})

    def test_graduate_funnel_character_preserves_history_and_validates(self) -> None:
        peon = create_random_character(
            self.game,
            rng=random.Random(7),
            method="3d6_order",
            level=0,
            forced_race_id="dwarf",
            house_rules={"max_hp_first": False, "reroll_hp_1s": True, "strict_rules": True},
        )
        orig_scores = dict(peon["ability_scores"])
        orig_occ = (peon.get("plugin_data") or {}).get("funnel_occupations", {}).get("occupation_and_weapon", "")
        self.assertTrue(orig_occ)

        # Invalid class under strict rules (Dwarf cannot be Magic-User)
        bad_ok, bad_msg, _ = graduate_funnel_character(peon, "magic_user", self.game, rng=random.Random(1))
        self.assertFalse(bad_ok)
        self.assertIn("Cannot graduate", bad_msg)
        self.assertEqual(peon["level"], 0)

        # Valid graduation (ensure STR/CON meet Dwarf Fighter reqs under strict rules)
        peon["ability_scores"]["STR"] = max(9, peon["ability_scores"]["STR"])
        peon["ability_scores"]["CON"] = max(9, peon["ability_scores"]["CON"])
        orig_scores = dict(peon["ability_scores"])
        ok, msg, grad = graduate_funnel_character(peon, "fighter", self.game, rng=random.Random(99))
        self.assertTrue(ok, msg)
        self.assertEqual(grad["level"], 1)
        self.assertEqual(grad["class_id"], "fighter")
        self.assertEqual(grad["ability_scores"], orig_scores)
        self.assertGreaterEqual(grad["hp_rolls"][0], 2)  # reroll_hp_1s honored
        self.assertEqual(grad["progression_log"][-1]["from_level"], 0)
        self.assertEqual(grad["progression_log"][-1]["to_level"], 1)

        s_grad = compute_sheet(grad, self.game)
        self.assertFalse(s_grad["is_peon"])
        self.assertEqual(s_grad["level"], 1)
        self.assertEqual(s_grad["cls"]["name"], "Fighter")
        self.assertTrue(any(orig_occ in str(n) for n in s_grad["plugin_notes"]))

        # Spellcaster graduation assigns Level-1 spells
        peon_mu = create_random_character(
            self.game,
            rng=random.Random(12),
            method="3d6_order",
            level=0,
            forced_race_id="human",
        )
        peon_mu["ability_scores"]["INT"] = 12
        ok_mu, msg_mu, grad_mu = graduate_funnel_character(peon_mu, "magic_user", self.game, rng=random.Random(13))
        self.assertTrue(ok_mu, msg_mu)
        self.assertIn("Read Magic", grad_mu["spells_known"])

    def test_generate_funnel_squad_and_bundle(self) -> None:
        squad = generate_funnel_squad(self.game, count=4, method="3d6_order", rng=random.Random(55))
        self.assertEqual(len(squad), 4)
        self.assertTrue(all(p["level"] == 0 for p in squad))

        bundle = build_funnel_bundle(self.game, count=4, method="3d6_order", rng=random.Random(55))
        self.assertEqual(bundle["mode"], "funnel")
        self.assertEqual(bundle["count"], 4)
        self.assertEqual(len(bundle["members"]), 4)

    def test_bonus_languages_dedup_and_slot_limits(self) -> None:
        char = create_random_character(
            self.game,
            rng=random.Random(7),
            method="3d6_order",
            level=1,
            forced_race_id="elf",
        )
        char["ability_scores"]["INT"] = 16  # +2 slots
        # Includes innate ("Common", "elvish"), duplicate ("Dwarvish"), and extra beyond 2 slots
        char["bonus_languages"] = ["Common", "elvish", "Dwarvish", "Dwarvish", "Goblin", "Dragon"]
        s = compute_sheet(char, self.game)
        self.assertEqual(s["base_languages"], ["Common", "Elvish"])
        self.assertEqual(s["bonus_lang_slots"], 2)
        self.assertEqual(s["bonus_languages_active"], ["Dwarvish", "Goblin"])
        self.assertEqual(s["bonus_languages_inactive"], ["Dragon"])
        self.assertEqual(s["languages"], ["Common", "Elvish", "Dwarvish", "Goblin"])

        # Lowering INT to 12 leaves saved languages inactive rather than silently deleting them
        char["ability_scores"]["INT"] = 12
        s_low = compute_sheet(char, self.game)
        self.assertEqual(s_low["bonus_lang_slots"], 0)
        self.assertEqual(s_low["bonus_languages_active"], [])
        self.assertEqual(s_low["bonus_languages_inactive"], ["Dwarvish", "Goblin", "Dragon"])
        self.assertEqual(s_low["languages"], ["Common", "Elvish"])

        # Legacy None bonus_languages does not crash
        char["bonus_languages"] = None
        s_none = compute_sheet(char, self.game)
        self.assertEqual(s_none["languages"], ["Common", "Elvish"])

    def _make_qc_game(self, tmp: str, extra_plugins: tuple[str, ...] = ()) -> GameData:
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
        enabled.update(extra_plugins)
        write_enabled_plugins(cfg, enabled)
        return GameData(work)

    def test_quasi_class_xp_surcharge_no_double_penalty_and_stacking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game = self._make_qc_game(tmp, extra_plugins=("supplement_half_humans",))
            char = create_random_character(
                game,
                rng=random.Random(9),
                forced_race_id="half_elf",
                allowed_class_ids=["fighter"],
                level=1,
            )
            char["ability_scores"] = {"STR": 16, "INT": 12, "WIS": 12, "DEX": 14, "CON": 12, "CHA": 12}
            self.assertIsNone(char.get("quasi_class_id"))

            s_base = compute_sheet(char, game)
            # Half-Elf +5% race XP bonus + STR 16 (+10% Prime Requisite) = +15% earned XP rate
            self.assertEqual(s_base["xp_pct"], 15)
            self.assertEqual(s_base["xp_surcharge_pct"], 0)
            base_xp_next = s_base["xp_next"]
            self.assertIsNotNone(base_xp_next)

            char["quasi_class_id"] = "archer"  # +10% flat XP surcharge on xp_next only
            s_qc = compute_sheet(char, game)
            self.assertEqual(s_qc["xp_pct"], 15)  # NO double penalty on earned XP rate
            self.assertEqual(s_qc["xp_surcharge_pct"], 10)
            self.assertEqual(s_qc["base_xp_next"], base_xp_next)
            self.assertEqual(s_qc["xp_next"], int(round(base_xp_next * 1.10)))
            self.assertEqual(s_qc["class_display_name"], "Fighter · Archer")
            self.assertTrue(s_qc["quasi_class_features"])

    def test_quasi_class_eligibility_equipment_overrides_and_missing_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game = self._make_qc_game(tmp)
            archer = game.quasi_classes["archer"]
            holy = game.quasi_classes["holy"]

            # 1. Level-0 peon disallowed
            peon = create_random_character(game, rng=random.Random(3), level=0, forced_race_id="human")
            peon["ability_scores"]["DEX"] = 15
            peon_elig = validate_quasi_class(peon, game.classes["fighter"], archer, strict_rules=True)
            self.assertFalse(peon_elig["valid"])
            peon["quasi_class_id"] = "archer"
            s_peon = compute_sheet(peon, game)
            self.assertIsNone(s_peon["quasi_class"])
            self.assertEqual(s_peon["xp_surcharge_pct"], 0)

            # 2. Allowed base class & ability_min under strict vs relaxed mode
            mu = create_random_character(game, rng=random.Random(4), forced_race_id="human", allowed_class_ids=["magic_user"], level=1)
            mu["ability_scores"]["DEX"] = 10
            strict_res = validate_quasi_class(mu, game.classes["magic_user"], archer, strict_rules=True)
            self.assertFalse(strict_res["valid"])
            self.assertGreaterEqual(len(strict_res["issues"]), 2)
            relaxed_res = validate_quasi_class(mu, game.classes["magic_user"], archer, strict_rules=False)
            self.assertTrue(relaxed_res["valid"])
            self.assertTrue(all(a.startswith("[Relaxed]") for a in relaxed_res["advisories"]))

            # 3. Equipment restrictions: Holy Cleric can use longsword (bonus_weapon), metal armor, and shield
            cleric = create_random_character(game, rng=random.Random(5), forced_race_id="human", allowed_class_ids=["cleric"], level=1)
            cleric["ability_scores"]["WIS"] = 14
            cleric["armor_id"] = "chain_mail"
            cleric["shield"] = True
            cleric["weapons"] = ["longsword"]
            base_warns = check_equipment_restrictions(cleric, game.races["human"], game.classes["cleric"], game)
            self.assertTrue(any("longsword" in w.lower() for w in base_warns))
            qc_warns = check_equipment_restrictions(cleric, game.races["human"], game.classes["cleric"], game, quasi_class=holy)
            self.assertFalse(any("longsword" in w.lower() for w in qc_warns))

            # Racial no_large_weapons MUST remain enforced even with bonus_weapons
            half_archer = create_random_character(game, rng=random.Random(6), forced_race_id="halfling", allowed_class_ids=["thief"], level=1)
            half_archer["ability_scores"]["DEX"] = 14
            half_archer["weapons"] = ["longbow"]
            racial_warns = check_equipment_restrictions(half_archer, game.races["halfling"], game.classes["thief"], game, quasi_class=archer)
            self.assertTrue(any("longbow" in w.lower() or "large" in w.lower() for w in racial_warns))

            # 4. Missing/disabled quasi-class plugin emits non-blocking advisory & preserves base stats
            cleric["quasi_class_id"] = "nonexistent_overlay"
            s_missing = compute_sheet(cleric, game)
            self.assertIsNone(s_missing["quasi_class"])
            self.assertEqual(s_missing["quasi_class_missing_id"], "nonexistent_overlay")
            self.assertEqual(s_missing["xp_surcharge_pct"], 0)
            self.assertTrue(any("nonexistent_overlay" in a for a in s_missing["eligibility"]["advisories"]))

    def _make_pr23_game(self, tmp: str) -> GameData:
        work = Path(tmp)
        shutil.copytree(
            ROOT_DIR / "data",
            work / "data",
            ignore=shutil.ignore_patterns("sessions", "saved_characters", "saved_rosters", "parties", "encounter_sessions"),
        )
        shutil.copytree(ROOT_DIR / "plugins", work / "plugins")
        cfg = work / "data" / "plugins_config.json"
        enabled = read_enabled_plugins(cfg)
        enabled.update({"supplement_secondary_skills", "supplement_cantrips", "supplement_druid", "supplement_necromancer"})
        write_enabled_plugins(cfg, enabled)
        return GameData(work)

    def test_cantrips_option_b_cleric_l1_orison_advancement_and_peon_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            game = self._make_pr23_game(tmp)

            # 1. Level-0 peon receives NEITHER cantrips NOR secondary skills even if opted in
            peon = create_random_character(
                game,
                rng=random.Random(10),
                level=0,
                forced_race_id="human",
                include_optional_plugins={"secondary_skills"},
            )
            self.assertEqual(peon["cantrips_known"], [])
            self.assertNotIn("secondary_skills", peon.get("plugin_data") or {})
            s_peon = compute_sheet(peon, game)
            self.assertEqual(s_peon["cantrip_slots"], 0)
            self.assertEqual(s_peon["cantrips_known"], [])
            self.assertEqual(s_peon["secondary_skills"], [])

            # 2. Cleric Level 1 receives 1 Orison (separate from empty L1 spells_known)
            cleric = create_random_character(
                game, rng=random.Random(11), level=1, forced_race_id="human", allowed_class_ids=["cleric"]
            )
            self.assertEqual(len(cleric["cantrips_known"]), 1)
            self.assertEqual(cleric["spells_known"], [])
            s_cleric = compute_sheet(cleric, game)
            self.assertEqual(s_cleric["cantrip_slots"], 1)
            self.assertEqual(list(s_cleric["spell_slots"].keys())[0], "0")
            self.assertNotIn("secondary_skills", cleric.get("plugin_data") or {})

            # 3. Magic-User L1 has Read Magic + L1 spell in spells_known AND 2 cantrips in cantrips_known
            mu = create_random_character(
                game, rng=random.Random(12), level=1, forced_race_id="human", allowed_class_ids=["magic_user"]
            )
            self.assertIn("Read Magic", mu["spells_known"])
            self.assertEqual(len(mu["cantrips_known"]), 2)
            self.assertFalse(set(mu["cantrips_known"]) & set(mu["spells_known"]))

            # 4. Advancing Cleric L1 -> L2 adds 1 Orison + 1 L1 spell; Undo cleanly removes both
            orig_c = list(cleric["cantrips_known"])
            ok, _, entry = advance_character_level(cleric, game, rng=random.Random(13))
            self.assertTrue(ok)
            self.assertEqual(len(entry["cantrips_added"]), 1)
            self.assertEqual(len(cleric["cantrips_known"]), 2)
            self.assertEqual(len(cleric["spells_known"]), 1)
            ok_rev, _ = revert_character_level(cleric, game)
            self.assertTrue(ok_rev)
            self.assertEqual(cleric["cantrips_known"], orig_c)
            self.assertEqual(cleric["spells_known"], [])

            # 5. Secondary skills opt-in populates structured metadata without changing AB/AC/saves
            plain = create_random_character(
                game, rng=random.Random(21), level=1, forced_race_id="human", allowed_class_ids=["fighter"]
            )
            s_plain = compute_sheet(plain, game)
            with_sk = create_random_character(
                game,
                rng=random.Random(21),
                level=1,
                forced_race_id="human",
                allowed_class_ids=["fighter"],
                include_optional_plugins={"secondary_skills"},
            )
            s_sk = compute_sheet(with_sk, game)
            self.assertEqual(len(s_sk["secondary_skills"]), 1)
            self.assertTrue(s_sk["secondary_skills"][0]["skill_bonus"])
            self.assertEqual(s_sk["melee_ab"], s_plain["melee_ab"])
            self.assertEqual(s_sk["ac"], s_plain["ac"])
            self.assertEqual(s_sk["saves"], s_plain["saves"])


if __name__ == "__main__":
    unittest.main()
