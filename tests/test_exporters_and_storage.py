"""Unit tests for exporters, multi-backend persistent Storage, concurrency safety, and zero-script HTML."""

from __future__ import annotations

import concurrent.futures
import csv
import io
import json
import os
import random
import re
import shutil
import tempfile
import unittest
import zlib
from pathlib import Path

from bfrpg.data_loader import GameData
from bfrpg.encounters import generate_encounter
from bfrpg.exporters import (
    export_csv,
    export_encounter_json,
    export_encounter_text,
    export_json,
    export_party_json,
    export_party_text,
    export_text,
    safe_filename,
)
from bfrpg.party import build_party_from_members, generate_party
from bfrpg.pdf import export_character_pdf, export_party_pdf
from bfrpg.plugins import read_enabled_plugins, write_enabled_plugins
from bfrpg.rules import apply_house_rules, create_random_character
from bfrpg.storage import Storage
from bfrpg.templates import (
    render_encounter_print_html,
    render_encounters_page,
    render_extensions_page,
    render_generator_page,
    render_party_page,
    render_party_print_html,
    render_roster_page,
    render_sheet_page,
)

ROOT_DIR = Path(__file__).resolve().parent.parent


class TestExportersAndTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.game = GameData(ROOT_DIR)
        cls.char = create_random_character(cls.game, rng=random.Random(5), level=4)
        cls.party = generate_party(cls.game, size=4, min_level=1, max_level=4, rng=random.Random(6))
        cls.encounter = generate_encounter(cls.game, encounter_id="mercenary_band", rng=random.Random(7))

    def test_safe_filename(self) -> None:
        self.assertEqual(safe_filename("Aldric the Bold!", "json"), "aldric_the_bold.json")
        self.assertEqual(safe_filename("   ", "txt"), "bfrpg_character.txt")

    def test_character_exporters(self) -> None:
        payload = json.loads(export_json(self.char, self.game))
        self.assertEqual(payload["system"], "Basic Fantasy RPG")
        self.assertEqual(payload["character"]["name"], self.char["name"])
        self.assertEqual(payload["computed"]["level"], self.char["level"])

        txt = export_text(self.char, self.game)
        self.assertIn("BASIC FANTASY RPG CHARACTER SHEET", txt)
        self.assertIn(self.char["name"], txt)
        self.assertIn("SAVING THROWS", txt)

        rows = list(csv.reader(io.StringIO(export_csv([self.char], self.game))))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], "Name")
        self.assertEqual(rows[1][0], self.char["name"])

    def test_party_and_encounter_exporters(self) -> None:
        p_json = json.loads(export_party_json(self.party, self.game))
        self.assertEqual(p_json["party"]["size"], 4)
        self.assertEqual(len(p_json["members"]), 4)

        p_txt = export_party_text(self.party, self.game)
        self.assertIn("MEMBER 1 OF 4", p_txt)
        self.assertIn("Party Mix:", p_txt)

        e_json = json.loads(export_encounter_json(self.encounter))
        self.assertEqual(e_json["encounter"]["encounter_id"], "mercenary_band")

        e_txt = export_encounter_text(self.encounter)
        self.assertIn("ENCOUNTER OVERVIEW", e_txt)
        self.assertIn(self.encounter["title"], e_txt)

    def test_pdf_exporters_produce_valid_multipage_pdf14(self) -> None:
        char_pdf = export_character_pdf(self.char, self.game)
        self.assertTrue(char_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(char_pdf.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"/Type /Catalog", char_pdf)
        self.assertIn(b"/BaseFont /Times-Bold", char_pdf)
        self.assertIn(b"xref\n", char_pdf)
        self.assertIn(b"startxref\n", char_pdf)

        streams = re.findall(rb"stream\n(.*?)\nendstream", char_pdf, flags=re.DOTALL)
        self.assertGreaterEqual(len(streams), 1)
        decompressed = b"\n".join(zlib.decompress(s) for s in streams).decode("cp1252", errors="replace")
        self.assertIn(self.char["name"], decompressed)
        self.assertIn("ABILITY SCORES", decompressed)
        self.assertIn("SAVING THROWS", decompressed)

        # Multi-page party packet PDF: Overview page + 4 character sheets
        party_pdf = export_party_pdf(self.party, self.game)
        self.assertTrue(party_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(party_pdf.rstrip().endswith(b"%%EOF"))
        p_streams = re.findall(rb"stream\n(.*?)\nendstream", party_pdf, flags=re.DOTALL)
        self.assertGreaterEqual(len(p_streams), 5)
        p_text = b"\n".join(zlib.decompress(s) for s in p_streams).decode("cp1252", errors="replace")
        self.assertIn("Party Overview", p_text)
        for member in self.party["members"]:
            self.assertIn(member["name"], p_text)

        # Level 10 character with retainers & stronghold followers exports cleanly to PDF/JSON/Text/CSV
        high_char = create_random_character(
            self.game, rng=random.Random(21), level=10, allowed_class_ids=["fighter"], forced_race_id="human", include_retainers=True
        )
        high_pdf = export_character_pdf(high_char, self.game)
        self.assertTrue(high_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(high_pdf.rstrip().endswith(b"%%EOF"))
        h_streams = re.findall(rb"stream\n(.*?)\nendstream", high_pdf, flags=re.DOTALL)
        h_text = b"\n".join(zlib.decompress(s) for s in h_streams).decode("cp1252", errors="replace")
        self.assertIn("RETAINERS", h_text)
        self.assertIn("STRONGHOLD FOLLOWERS", h_text)

        high_json = json.loads(export_json(high_char, self.game))
        self.assertTrue(high_json["computed"]["retainer_eligible"])
        self.assertTrue(high_json["computed"]["follower_eligible"])
        self.assertGreaterEqual(len(high_json["computed"]["retainers"]), 1)
        self.assertIsNotNone(high_json["computed"]["followers"])

        high_txt = export_text(high_char, self.game)
        self.assertIn("RETAINERS (", high_txt)
        self.assertIn("STRONGHOLD FOLLOWERS", high_txt)

    def test_all_rendered_html_views_contain_zero_script_tags(self) -> None:
        saved_roster = build_party_from_members([self.char], self.game, name="Vault Guard")
        saved_roster["id"] = "roster_demo"
        saved_roster["saved_at"] = "2026-01-01 00:00 UTC"
        pages = {
            "generator": render_generator_page(self.char, self.game, sid="test1234"),
            "sheet": render_sheet_page(self.char, self.game, sid="test1234"),
            "sheet_standalone": render_sheet_page(self.char, self.game, sid="test1234", standalone=True),
            "party_all": render_party_page(self.party, self.game, sid="test1234", select_mode="all"),
            "party_none": render_party_page(self.party, self.game, sid="test1234", select_mode="none"),
            "party_print": render_party_print_html(self.party, self.game),
            "roster_selected": render_roster_page(
                [self.char],
                self.game,
                sid="test1234",
                rosters=[saved_roster],
                storage_backend="sqlite",
                select_all=True,
            ),
            "encounters": render_encounters_page(self.encounter, self.game, sid="test1234"),
            "encounter_print": render_encounter_print_html(self.encounter),
            "extensions": render_extensions_page(self.game, sid="test1234"),
        }
        for label, html in pages.items():
            self.assertIn("<html", html.lower(), f"{label} missing <html>")
            self.assertNotIn("<script", html.lower(), f"{label} contains forbidden <script> tag")
        self.assertIn("checked", pages["roster_selected"])
        self.assertIn("Select All", pages["roster_selected"])
        self.assertIn("Select All", pages["party_all"])
        self.assertIn("checked", pages["party_all"])
        self.assertNotIn('name="member_idx" value="0" checked', pages["party_none"])
        # Level 4 character without retainers/followers should not render the retinue toggle or companion sheet
        self.assertNotIn("Include Retinue &amp; Followers Sheet", pages["generator"])
        self.assertNotIn("Include Retinue &amp; Followers Sheet", pages["sheet"])
        self.assertNotIn('<div class="retinue-sheet-page">', pages["sheet"])

    def test_optional_retinue_companion_sheet_across_all_exporters(self) -> None:
        high_char = create_random_character(
            self.game,
            rng=random.Random(21),
            level=10,
            allowed_class_ids=["fighter"],
            forced_race_id="human",
            include_retainers=True,
        )
        # Included by default
        gen_html = render_generator_page(high_char, self.game, sid="ret12345")
        self.assertIn("Include Retinue &amp; Followers Sheet", gen_html)
        self.assertNotIn("<script", gen_html.lower())

        sheet_on = render_sheet_page(high_char, self.game, sid="ret12345", include_retinue_sheet=True)
        self.assertIn("Include Retinue &amp; Followers Sheet", sheet_on)
        self.assertIn('<div class="retinue-sheet-page">', sheet_on)
        self.assertIn('<article class="char-sheet retinue-sheet">', sheet_on)
        self.assertNotIn("<script", sheet_on.lower())

        sheet_off = render_sheet_page(high_char, self.game, sid="ret12345", include_retinue_sheet=False)
        self.assertIn("Include Retinue &amp; Followers Sheet", sheet_off)
        self.assertNotIn('<div class="retinue-sheet-page">', sheet_off)
        self.assertNotIn('<article class="char-sheet retinue-sheet">', sheet_off)
        self.assertNotIn("<script", sheet_off.lower())

        j_on = json.loads(export_json(high_char, self.game, include_retinue_sheet=True))
        self.assertIn("retinue_and_followers_sheet", j_on)
        self.assertEqual(j_on["retinue_and_followers_sheet"]["employer"]["name"], high_char["name"])
        j_off = json.loads(export_json(high_char, self.game, include_retinue_sheet=False))
        self.assertNotIn("retinue_and_followers_sheet", j_off)

        t_on = export_text(high_char, self.game, include_retinue_sheet=True)
        self.assertIn("RETAINERS & STRONGHOLD FOLLOWERS SHEET", t_on)
        t_off = export_text(high_char, self.game, include_retinue_sheet=False)
        self.assertNotIn("RETAINERS & STRONGHOLD FOLLOWERS SHEET", t_off)

        c_on = list(csv.reader(io.StringIO(export_csv([high_char], self.game, include_retinue_sheet=True))))
        self.assertIn("Retainers_Sheet", c_on[0])
        self.assertIn("Followers_Sheet", c_on[0])
        c_off = list(csv.reader(io.StringIO(export_csv([high_char], self.game, include_retinue_sheet=False))))
        self.assertNotIn("Retainers_Sheet", c_off[0])
        self.assertNotIn("Followers_Sheet", c_off[0])

        pdf_on = export_character_pdf(high_char, self.game, include_retinue_sheet=True)
        streams_on = re.findall(rb"stream\n(.*?)\nendstream", pdf_on, flags=re.DOTALL)
        self.assertGreaterEqual(len(streams_on), 2)
        text_on = b"\n".join(zlib.decompress(s) for s in streams_on).decode("cp1252", errors="replace")
        self.assertIn("Retinue & Followers Companion Sheet", text_on)

        pdf_off = export_character_pdf(high_char, self.game, include_retinue_sheet=False)
        streams_off = re.findall(rb"stream\n(.*?)\nendstream", pdf_off, flags=re.DOTALL)
        self.assertEqual(len(streams_off), 1)
        text_off = b"\n".join(zlib.decompress(s) for s in streams_off).decode("cp1252", errors="replace")
        self.assertNotIn("Retinue & Followers Companion Sheet", text_off)

        # Party packet also honors include_retinue_sheet toggle
        mixed_party = build_party_from_members([high_char, self.char], self.game, name="Lord's Vanguard")
        pp_on = render_party_print_html(mixed_party, self.game, include_retinue_sheet=True)
        self.assertIn('<article class="char-sheet retinue-sheet">', pp_on)
        self.assertNotIn("<script", pp_on.lower())
        pp_off = render_party_print_html(mixed_party, self.game, include_retinue_sheet=False)
        self.assertNotIn('<article class="char-sheet retinue-sheet">', pp_off)

        pj_on = json.loads(export_party_json(mixed_party, self.game, include_retinue_sheet=True))
        self.assertIn("retinue_and_followers_sheet", pj_on["members"][0])
        pj_off = json.loads(export_party_json(mixed_party, self.game, include_retinue_sheet=False))
        self.assertNotIn("retinue_and_followers_sheet", pj_off["members"][0])

        pt_on = export_party_text(mixed_party, self.game, include_retinue_sheet=True)
        self.assertIn("RETAINERS & STRONGHOLD FOLLOWERS SHEET", pt_on)
        pt_off = export_party_text(mixed_party, self.game, include_retinue_sheet=False)
        self.assertNotIn("RETAINERS & STRONGHOLD FOLLOWERS SHEET", pt_off)

        ppdf_on = export_party_pdf(mixed_party, self.game, include_retinue_sheet=True)
        ppdf_off = export_party_pdf(mixed_party, self.game, include_retinue_sheet=False)
        streams_pp_on = re.findall(rb"stream\n(.*?)\nendstream", ppdf_on, flags=re.DOTALL)
        streams_pp_off = re.findall(rb"stream\n(.*?)\nendstream", ppdf_off, flags=re.DOTALL)
        self.assertGreater(len(streams_pp_on), len(streams_pp_off))

    def test_offline_fonts_ink_saver_and_house_rule_exports(self) -> None:
        # Offline-safe fonts by default (no Google Fonts CDN) and opt-in via BFRPG_ENABLE_WEB_FONTS=1
        orig_env = os.environ.get("BFRPG_ENABLE_WEB_FONTS")
        try:
            os.environ["BFRPG_ENABLE_WEB_FONTS"] = "0"
            offline_html = render_generator_page(self.char, self.game, sid="font01")
            self.assertNotIn("fonts.googleapis.com", offline_html)
            self.assertNotIn("<script", offline_html.lower())

            os.environ["BFRPG_ENABLE_WEB_FONTS"] = "1"
            online_html = render_generator_page(self.char, self.game, sid="font01")
            self.assertIn("fonts.googleapis.com", online_html)
            self.assertNotIn("<script", online_html.lower())
        finally:
            if orig_env is None:
                os.environ.pop("BFRPG_ENABLE_WEB_FONTS", None)
            else:
                os.environ["BFRPG_ENABLE_WEB_FONTS"] = orig_env

        # Enable all display/rules variants on character copy and verify exports
        hr_char = dict(self.char)
        apply_house_rules(
            hr_char,
            {
                "show_descending_ac": True,
                "dac_base": 20,
                "encumbrance_mode": "slots",
                "include_coin_weight": True,
                "wis_mental_saves": True,
            },
            self.game,
        )
        j_hr = json.loads(export_json(hr_char, self.game))
        self.assertIn("ac_desc", j_hr["computed"])
        self.assertEqual(j_hr["computed"]["encumbrance_mode"], "slots")
        self.assertIn("total_slots", j_hr["computed"])
        self.assertIn("house_rules", j_hr["computed"])

        txt_hr = export_text(hr_char, self.game)
        self.assertIn("[DAC ", txt_hr)
        self.assertIn("Slots ", txt_hr)
        self.assertIn("HOUSE RULES:", txt_hr)
        self.assertIn("slots", txt_hr)

        csv_hr = list(csv.reader(io.StringIO(export_csv([hr_char], self.game))))
        self.assertIn("AC_Desc", csv_hr[0])
        self.assertIn("Encumbrance_Mode", csv_hr[0])
        self.assertIn("Total_Slots", csv_hr[0])
        self.assertIn("House_Rules", csv_hr[0])

        # Ink-saver HTML & PDF exports
        ink_sheet = render_sheet_page(hr_char, self.game, sid="ink01", print_mode="ink_saver")
        self.assertIn('class="ink-saver"', ink_sheet)
        self.assertNotIn("emblem_crest", ink_sheet)
        self.assertNotIn("<script", ink_sheet.lower())

        ink_party = render_party_print_html(self.party, self.game, print_mode="ink_saver")
        self.assertIn('class="ink-saver"', ink_party)

        ink_enc = render_encounter_print_html(self.encounter, print_mode="ink_saver")
        self.assertIn('class="ink-saver"', ink_enc)

        ink_pdf = export_character_pdf(hr_char, self.game, ink_saver=True)
        self.assertTrue(ink_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(ink_pdf.rstrip().endswith(b"%%EOF"))
        ink_streams = re.findall(rb"stream\n(.*?)\nendstream", ink_pdf, flags=re.DOTALL)
        ink_txt = b"\n".join(zlib.decompress(s) for s in ink_streams).decode("cp1252", errors="replace")
        self.assertIn(f"{j_hr['computed']['ac']} [{j_hr['computed']['ac_desc']}]", ink_txt)
        self.assertIn("Slots:", ink_txt)
        # No cream parchment fill RGB (0.988, 0.984, 0.969) in ink-saver PDF
        self.assertNotIn("0.988 0.984 0.969 rg", ink_txt)

        ink_party_pdf = export_party_pdf(self.party, self.game, ink_saver=True)
        self.assertTrue(ink_party_pdf.startswith(b"%PDF-1.4\n"))
        self.assertTrue(ink_party_pdf.rstrip().endswith(b"%%EOF"))

    def test_quasi_class_exports_and_legacy_compat(self) -> None:
        # Legacy character missing quasi_class_id key exports cleanly
        legacy = dict(self.char)
        legacy.pop("quasi_class_id", None)
        j_leg = json.loads(export_json(legacy, self.game))
        self.assertIsNone(j_leg["computed"]["quasi_class"])
        self.assertEqual(j_leg["computed"]["xp_surcharge_pct"], 0)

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
            qc_game = GameData(work)

            qc_char = create_random_character(
                qc_game, rng=random.Random(19), forced_race_id="human", allowed_class_ids=["fighter"], level=1
            )
            qc_char["ability_scores"]["DEX"] = 14
            qc_char["quasi_class_id"] = "archer"

            j_qc = json.loads(export_json(qc_char, qc_game))
            self.assertEqual(j_qc["computed"]["quasi_class"]["id"], "archer")
            self.assertEqual(j_qc["computed"]["xp_surcharge_pct"], 10)
            self.assertEqual(j_qc["computed"]["xp_for_next_level"], int(round(j_qc["computed"]["base_xp_for_next_level"] * 1.10)))

            txt_qc = export_text(qc_char, qc_game)
            self.assertIn("Quasi-Class: Archer (+10% XP required)", txt_qc)
            self.assertIn("[Archer]", txt_qc)

            csv_rows = list(csv.reader(io.StringIO(export_csv([qc_char], qc_game))))
            self.assertIn("Quasi_Class", csv_rows[0])
            self.assertIn("XP_Surcharge_Pct", csv_rows[0])
            qc_col = csv_rows[0].index("Quasi_Class")
            pct_col = csv_rows[0].index("XP_Surcharge_Pct")
            self.assertEqual(csv_rows[1][qc_col], "Archer")
            self.assertEqual(csv_rows[1][pct_col], "10")

            qc_party = {"id": "p_qc", "name": "Bowmen", "members": [qc_char], "house_rules": {}}
            pj = json.loads(export_party_json(qc_party, qc_game))
            self.assertEqual(pj["members"][0]["computed"]["quasi_class"], "Archer")

            pdf_bytes = export_character_pdf(qc_char, qc_game)
            self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"))
            streams = re.findall(rb"stream\n(.*?)\nendstream", pdf_bytes, flags=re.DOTALL)
            pdf_txt = b"\n".join(zlib.decompress(s) for s in streams).decode("cp1252", errors="replace")
            self.assertIn("Archer", pdf_txt)
            self.assertIn("+10% QC", pdf_txt)

            party_pdf = export_party_pdf(qc_party, qc_game)
            self.assertTrue(party_pdf.startswith(b"%PDF-1.4\n"))
            p_streams = re.findall(rb"stream\n(.*?)\nendstream", party_pdf, flags=re.DOTALL)
            p_txt = b"\n".join(zlib.decompress(s) for s in p_streams).decode("cp1252", errors="replace")
            self.assertIn("Archer", p_txt)

    def test_secondary_skills_and_cantrips_exports(self) -> None:
        # Legacy character missing cantrips_known exports cleanly
        legacy = dict(self.char)
        legacy.pop("cantrips_known", None)
        j_leg = json.loads(export_json(legacy, self.game))
        self.assertEqual(j_leg["computed"]["cantrip_slots"], 0)
        self.assertEqual(j_leg["computed"]["cantrips_known"], [])
        self.assertEqual(j_leg["computed"]["secondary_skills"], [])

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
            g23 = GameData(work)

            hero = create_random_character(
                g23,
                rng=random.Random(33),
                forced_race_id="human",
                allowed_class_ids=["cleric"],
                level=1,
                include_optional_plugins={"secondary_skills"},
            )
            j_out = json.loads(export_json(hero, g23))
            self.assertEqual(j_out["computed"]["cantrip_slots"], 1)
            self.assertEqual(len(j_out["computed"]["cantrips_known"]), 1)
            self.assertEqual(j_out["character"]["spells_known"], [])
            self.assertEqual(len(j_out["computed"]["secondary_skills"]), 1)

            txt_out = export_text(hero, g23)
            self.assertIn("CANTRIPS / ORISONS (L0)", txt_out)
            self.assertIn("SECONDARY SKILLS & SPECIALTIES", txt_out)

            csv_rows = list(csv.reader(io.StringIO(export_csv([hero], g23))))
            self.assertEqual(csv_rows[0][-1], "Secondary_Skills")
            self.assertTrue(csv_rows[1][-1])

            party23 = {"id": "p_23", "name": "Acolytes", "members": [hero], "house_rules": {}}
            pj = json.loads(export_party_json(party23, g23))
            self.assertEqual(pj["members"][0]["computed"]["cantrip_slots"], 1)
            self.assertEqual(len(pj["members"][0]["computed"]["secondary_skills"]), 1)

            pdf_bytes = export_character_pdf(hero, g23)
            self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"))
            streams = re.findall(rb"stream\n(.*?)\nendstream", pdf_bytes, flags=re.DOTALL)
            pdf_txt = b"\n".join(zlib.decompress(s) for s in streams).decode("cp1252", errors="replace")
            self.assertIn(r"Cantrips/Orisons \(L0\):", pdf_txt)
            self.assertIn("SECONDARY SKILLS & SPECIALTIES", pdf_txt)


class TestStorage(unittest.TestCase):
    def _assert_crud_and_safety(self, backend: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Storage(Path(tmp), backend=backend)
            self.assertEqual(store.backend, backend)

            sid = store.new_sid()
            self.assertIsNone(store.get_session(sid))
            store.save_session(sid, {"name": "Rowan"})
            self.assertEqual(store.get_session(sid)["name"], "Rowan")

            # Unsafe IDs must be rejected
            self.assertIsNone(store.get_session("../etc/passwd"))
            store.save_session("../escape", {"bad": True})
            self.assertFalse((Path(tmp) / "escape.json").exists())
            self.assertIsNone(store.get_roster("../escape"))
            self.assertFalse(store.delete_roster("../escape"))

            cid = store.save_character({"name": "Thorin", "level": 2})
            self.assertEqual(store.get_saved_character(cid)["name"], "Thorin")
            self.assertEqual(len(store.list_saved_characters()), 1)

            # Named saved rosters CRUD
            rid = store.save_roster(
                {
                    "name": "Silver Spears",
                    "members": [{"id": cid, "name": "Thorin", "level": 2}],
                }
            )
            roster = store.get_roster(rid)
            self.assertIsNotNone(roster)
            self.assertEqual(roster["name"], "Silver Spears")
            self.assertEqual(roster["character_ids"], [cid])
            self.assertEqual(len(store.list_rosters()), 1)

            info = store.info()
            self.assertEqual(info["backend"], backend)
            self.assertEqual(info["saved_characters"], 1)
            self.assertEqual(info["saved_rosters"], 1)

            # Re-open from disk to prove persistence across restarts
            reopened = Storage(Path(tmp), backend=backend)
            self.assertEqual(reopened.get_saved_character(cid)["name"], "Thorin")
            self.assertEqual(reopened.get_roster(rid)["name"], "Silver Spears")

            self.assertTrue(reopened.delete_roster(rid))
            self.assertFalse(reopened.delete_roster(rid))
            self.assertIsNone(reopened.get_roster(rid))

            self.assertTrue(reopened.delete_saved_character(cid))
            self.assertFalse(reopened.delete_saved_character(cid))

            reopened.save_party(sid, {"size": 4})
            self.assertEqual(reopened.get_party(sid)["size"], 4)

            reopened.save_encounter(sid, {"title": "Orc Warband"})
            self.assertEqual(reopened.get_encounter(sid)["title"], "Orc Warband")

    def _assert_concurrent_writes(self, backend: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Storage(Path(tmp), backend=backend)

            def write_worker(i: int) -> tuple[str, str]:
                cid = store.save_character({"id": f"char_{i:03d}", "name": f"Hero {i}", "level": (i % 6) + 1})
                rid = store.save_roster(
                    {
                        "id": f"roster_{i:03d}",
                        "name": f"Company {i}",
                        "members": [{"id": cid, "name": f"Hero {i}"}],
                    }
                )
                return cid, rid

            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
                ids = list(pool.map(write_worker, range(30)))

            self.assertEqual(len(ids), 30)
            self.assertEqual(len(store.list_saved_characters()), 30)
            self.assertEqual(len(store.list_rosters()), 30)

    def test_json_storage_crud_persistence_and_concurrency(self) -> None:
        self._assert_crud_and_safety("json")
        self._assert_concurrent_writes("json")

    def test_sqlite_storage_crud_persistence_and_concurrency(self) -> None:
        self._assert_crud_and_safety("sqlite")
        self._assert_concurrent_writes("sqlite")


if __name__ == "__main__":
    unittest.main()
