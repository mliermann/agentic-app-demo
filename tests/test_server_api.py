"""Integration tests for PooledThreadingHTTPServer, persisted rosters, concurrency, and REST API."""

from __future__ import annotations

import concurrent.futures
import io
import json
import re
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

import server
from bfrpg.metrics import configure_logger
from bfrpg.storage import Storage


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


class TestServerHttpAndApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._orig_storage = server.STORAGE
        cls._orig_game = server.GAME
        cls._orig_logger = server.LOGGER
        cls._orig_max_workers = server.METRICS.max_workers
        server.STORAGE = Storage(Path(cls._tmpdir.name), backend="sqlite")
        server.GAME = server.GameData(server.ROOT_DIR, data_dir=server.DATA_DIR, storage_dir=Path(cls._tmpdir.name))
        from bfrpg.plugins import write_enabled_plugins, read_enabled_plugins
        enabled = read_enabled_plugins(server.GAME.plugins_config)
        enabled.discard("adnd_hit_dice")
        write_enabled_plugins(server.GAME.plugins_config, enabled)
        server.GAME.reload()
        server.LOGGER = configure_logger("bfrpg.test.api", fmt_mode="json", stream=io.StringIO())
        cls.httpd = server.PooledThreadingHTTPServer(("127.0.0.1", 0), server.FolioHandler, max_workers=24)
        server.METRICS.max_workers = 24
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.STORAGE = cls._orig_storage
        server.GAME = cls._orig_game
        server.GAME.reload()
        server.LOGGER = cls._orig_logger
        server.METRICS.max_workers = cls._orig_max_workers
        cls._tmpdir.cleanup()

    def _get(self, path: str) -> tuple[int, str, str]:
        with urllib.request.urlopen(self.base_url + path, timeout=10) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8")

    def _post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _post_form_noredirect(self, path: str, fields: dict[str, str] | list[tuple[str, str]]) -> tuple[int, str]:
        data = urllib.parse.urlencode(fields).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        opener = urllib.request.build_opener(_NoRedirectHandler())
        try:
            with opener.open(req, timeout=10) as resp:
                return resp.status, resp.headers.get("Location", "")
        except urllib.error.HTTPError as err:
            return err.code, err.headers.get("Location", "")

    def test_health_and_api_index(self) -> None:
        status, _, body = self._get("/health")
        self.assertEqual(status, 200)
        health = json.loads(body)
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["storage_backend"], "sqlite")
        self.assertIn("saved_rosters", health)

        status, ctype, body = self._get("/api")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        data = json.loads(body)
        self.assertIn("endpoints", data)
        self.assertIn("GET|POST /api/rosters", data["endpoints"])

    def test_api_options_includes_bx_classes_and_encounters(self) -> None:
        status, _, body = self._get("/api/options")
        self.assertEqual(status, 200)
        opts = json.loads(body)
        class_ids = {c["id"] for c in opts["classes"]}
        self.assertTrue({"fighter", "magic_user", "dwarf_bx", "elf_bx", "halfling_bx"}.issubset(class_ids))
        self.assertTrue(len(opts.get("encounters", [])) >= 13)

    def test_api_character_get_and_post(self) -> None:
        status, _, body = self._get("/api/character?race_id=elf&class_id=elf_bx&level=10&seed=5")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["character"]["class_id"], "elf_bx")
        self.assertEqual(data["character"]["level"], 10)
        self.assertEqual(data["computed"]["hit_die"], "9d6+2")
        self.assertIn("5", data["computed"]["spell_slots"])

        status, post_data = self._post_json(
            "/api/character", {"race_id": "halfling", "class_id": "halfling_bx", "level": 15, "seed": 5}
        )
        self.assertEqual(status, 200)
        self.assertEqual(post_data["character"]["level"], 8)
        self.assertEqual(post_data["computed"]["hit_die"], "8d6")

    def test_api_party_and_encounter(self) -> None:
        status, _, body = self._get("/api/party?size=5&min_level=2&max_level=4&seed=12")
        self.assertEqual(status, 200)
        party = json.loads(body)
        self.assertEqual(party["party"]["size"], 5)
        self.assertEqual(len(party["members"]), 5)

        status, post_party = self._post_json("/api/party", {"size": 3, "min_level": 1, "max_level": 1, "seed": 4})
        self.assertEqual(status, 200)
        self.assertEqual(post_party["party"]["size"], 3)

        status, _, body = self._get("/api/encounter?encounter_id=goblin_warband&scale=small&seed=9")
        self.assertEqual(status, 200)
        enc = json.loads(body)["encounter"]
        self.assertEqual(enc["encounter_id"], "goblin_warband")
        self.assertEqual(enc["scale"], "small")

    def test_persistent_rosters_api_exports_and_web_actions(self) -> None:
        _, _, party_raw = self._get("/api/party?size=3&min_level=1&max_level=2&seed=21")
        members = json.loads(party_raw)["members"]

        status, created = self._post_json(
            "/api/rosters",
            {"name": "Iron Vanguard", "members": members},
        )
        self.assertEqual(status, 201)
        rid = created["roster"]["id"]
        self.assertEqual(created["roster"]["name"], "Iron Vanguard")

        status, _, listed_raw = self._get("/api/rosters")
        self.assertEqual(status, 200)
        listed = json.loads(listed_raw)
        self.assertTrue(any(r["id"] == rid for r in listed["rosters"]))

        # Exports for saved roster
        for fmt in ("html", "json", "text", "csv"):
            st, _, content = self._get(f"/export/saved_roster/{fmt}?rid={rid}")
            self.assertEqual(st, 200, f"/export/saved_roster/{fmt} failed")
            if fmt == "html":
                self.assertNotIn("<script", content.lower())
            if fmt == "json":
                self.assertEqual(json.loads(content)["party"]["name"], "Iron Vanguard")

        # Load into party view and delete via POST action
        code, loc = self._post_form_noredirect("/action/load_roster", {"roster_id": rid, "sid": "testsess"})
        self.assertEqual(code, 303)
        self.assertIn("/party", loc)

        code, loc = self._post_form_noredirect("/action/delete_roster", {"roster_id": rid, "sid": "testsess"})
        self.assertEqual(code, 303)
        self.assertIn("/roster", loc)

        _, _, listed_after = self._get("/api/rosters")
        self.assertFalse(any(r["id"] == rid for r in json.loads(listed_after)["rosters"]))

        # Save roster from web form action using saved characters
        code, loc = self._post_form_noredirect("/action/save_roster", {"name": "Web Form Roster", "sid": "testsess"})
        self.assertEqual(code, 303)
        self.assertIn("/roster", loc)
        _, _, listed_form = self._get("/api/rosters")
        self.assertTrue(any(r["name"] == "Web Form Roster" for r in json.loads(listed_form)["rosters"]))

    def test_pooled_server_handles_concurrent_burst(self) -> None:
        endpoints = [
            "/health",
            "/api/options",
            "/api/character?level=3&seed=1",
            "/api/party?size=4&seed=2",
            "/api/encounter?scale=standard&seed=3",
            "/metrics",
            "/roster",
        ]

        def worker(i: int) -> tuple[int, int]:
            path = endpoints[i % len(endpoints)]
            st, _, body = self._get(path)
            return st, len(body)

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(worker, range(60)))

        self.assertEqual(len(results), 60)
        self.assertTrue(all(st == 200 and length > 0 for st, length in results))

        _, _, metrics = self._get("/metrics")
        self.assertIn("bfrpg_http_workers_max 24", metrics)
        self.assertIn("bfrpg_saved_rosters", metrics)

    def test_html_pages_and_stylesheet_have_no_scripts(self) -> None:
        status, ctype, css = self._get("/static/style.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", ctype)
        self.assertIn("@media print", css)

        for route in ("/", "/party", "/encounters", "/roster", "/extensions"):
            status, _, html = self._get(route)
            self.assertEqual(status, 200, f"{route} returned {status}")
            self.assertNotIn("<script", html.lower(), f"{route} contained a <script> tag")

    def test_pdf_exports_and_select_all_controls(self) -> None:
        # Prepare a persisted roster + saved characters
        _, _, party_raw = self._get("/api/party?size=3&min_level=1&max_level=3&seed=31")
        members = json.loads(party_raw)["members"]
        st, created = self._post_json("/api/rosters", {"name": "Crimson Shield", "members": members})
        self.assertEqual(st, 201)
        rid = created["roster"]["id"]

        # Select All UI check on /roster and /party
        _, _, roster_all = self._get("/roster?sid=pdfsess1&select=all")
        self.assertIn("Select All", roster_all)
        self.assertIn("PDF Packet", roster_all)
        self.assertIn('name="id" value="', roster_all)
        self.assertIn(" checked ", roster_all)

        _, _, party_all = self._get("/party?sid=pdfsess1&select=all")
        self.assertIn("Download PDF Packet", party_all)
        self.assertIn('name="member_idx" value="0" checked', party_all)

        _, _, party_none = self._get("/party?sid=pdfsess1&select=none")
        self.assertNotIn('name="member_idx" value="0" checked', party_none)

        # Filtered save_party from checked members (indices 0 and 2 -> 2 characters)
        code, loc = self._post_form_noredirect(
            "/action/save_party",
            [("sid", "pdfsess1"), ("filter_selected", "1"), ("member_idx", "0"), ("member_idx", "2")],
        )
        self.assertEqual(code, 303)
        self.assertIn("Saved+2+party+member", loc)

        # Verify all PDF endpoints return valid binary PDF 1.4
        pdf_routes = [
            "/export/pdf?sid=pdfsess1",
            "/export/pdf?party_idx=1&sid=pdfsess1",
            "/export/party/pdf?sid=pdfsess1",
            "/export/party/pdf?sid=pdfsess1&filter_selected=1&member_idx=0&member_idx=2",
            "/export/roster/party/pdf?all=1&sid=pdfsess1",
            f"/export/saved_roster/pdf?rid={rid}",
        ]
        for route in pdf_routes:
            with urllib.request.urlopen(self.base_url + route, timeout=10) as resp:
                self.assertEqual(resp.status, 200, route)
                self.assertIn("application/pdf", resp.headers.get("Content-Type", ""), route)
                self.assertIn(".pdf", resp.headers.get("Content-Disposition", ""), route)
                pdf_bytes = resp.read()
                self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"), route)
                self.assertTrue(pdf_bytes.rstrip().endswith(b"%%EOF"), route)

    def test_retainers_and_followers_web_actions_and_api(self) -> None:
        # API L10 Fighter with include_retainers=true returns both retainers & 3d6 followers
        _, _, raw10 = self._get("/api/character?level=10&class_id=fighter&race_id=human&include_retainers=true&seed=77")
        data10 = json.loads(raw10)
        self.assertTrue(data10["computed"]["retainer_eligible"])
        self.assertTrue(data10["computed"]["follower_eligible"])
        self.assertGreaterEqual(len(data10["character"]["retainers"]), 1)
        self.assertIsNotNone(data10["character"]["followers"])

        # API L1 excludes retainers & followers even when include_retainers=true
        _, _, raw1 = self._get("/api/character?level=1&class_id=fighter&race_id=human&include_retainers=true&seed=77")
        data1 = json.loads(raw1)
        self.assertFalse(data1["computed"]["retainer_eligible"])
        self.assertFalse(data1["computed"]["follower_eligible"])
        self.assertEqual(data1["character"]["retainers"], [])
        self.assertIsNone(data1["character"]["followers"])

        # Web randomize at Level 10 with include_retainers=1 renders Section 5 + PDF + Text export cleanly
        code, loc = self._post_form_noredirect(
            "/action/randomize_character",
            {"sid": "ret_sess_1", "level": "10", "roll_method": "4d6_drop_lowest", "include_retainers": "1"},
        )
        self.assertEqual(code, 303)
        real_sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]
        _, _, page_html = self._get(f"/?sid={real_sid}")
        self.assertIn("5. Retainers &amp; Stronghold Followers", page_html)
        self.assertIn("Hired Retainers", page_html)
        self.assertIn("Stronghold Followers", page_html)
        self.assertNotIn("<script", page_html.lower())

        # Roll specific retainer count, dismiss 1 retainer, and check exports
        code, _ = self._post_form_noredirect("/action/roll_retainers", {"sid": real_sid, "count": "2"})
        self.assertEqual(code, 303)
        code, _ = self._post_form_noredirect("/action/remove_retainer", {"sid": real_sid, "index": "0"})
        self.assertEqual(code, 303)
        _, _, txt = self._get(f"/export/text?sid={real_sid}")
        self.assertIn("RETAINERS (", txt)
        self.assertIn("STRONGHOLD FOLLOWERS", txt)
        self.assertIn("RETAINERS & STRONGHOLD FOLLOWERS SHEET", txt)

        _, _, txt_off = self._get(f"/export/text?sid={real_sid}&retinue_option=1")
        self.assertNotIn("RETAINERS & STRONGHOLD FOLLOWERS SHEET", txt_off)

        # JSON, Printable HTML, /sheet, CSV, and PDF all obey retinue_sheet toggle
        _, _, js_on = self._get(f"/export/json?sid={real_sid}&retinue_option=1&retinue_sheet=1")
        self.assertIn("retinue_and_followers_sheet", json.loads(js_on))
        _, _, js_off = self._get(f"/export/json?sid={real_sid}&retinue_option=1")
        self.assertNotIn("retinue_and_followers_sheet", json.loads(js_off))

        _, _, csv_on = self._get(f"/export/csv?sid={real_sid}&scope=character&retinue_option=1&retinue_sheet=1")
        self.assertIn("Retainers_Sheet", csv_on)
        _, _, csv_off = self._get(f"/export/csv?sid={real_sid}&scope=character&retinue_option=1")
        self.assertNotIn("Retainers_Sheet", csv_off)

        _, _, sheet_on = self._get(f"/sheet?sid={real_sid}&retinue_option=1&retinue_sheet=1")
        self.assertIn('<div class="retinue-sheet-page">', sheet_on)
        self.assertNotIn("<script", sheet_on.lower())
        _, _, sheet_off = self._get(f"/sheet?sid={real_sid}&retinue_option=1")
        self.assertNotIn('<div class="retinue-sheet-page">', sheet_off)

        _, _, html_on = self._get(f"/export/html?sid={real_sid}&retinue_sheet=1")
        self.assertIn('<div class="retinue-sheet-page">', html_on)
        _, _, html_off = self._get(f"/export/html?sid={real_sid}&retinue_sheet=0")
        self.assertNotIn('<div class="retinue-sheet-page">', html_off)

        with urllib.request.urlopen(self.base_url + f"/export/pdf?sid={real_sid}&retinue_sheet=1", timeout=10) as resp:
            pdf_on = resp.read()
            self.assertTrue(pdf_on.startswith(b"%PDF-1.4\n"))
            self.assertTrue(pdf_on.rstrip().endswith(b"%%EOF"))
        with urllib.request.urlopen(self.base_url + f"/export/pdf?sid={real_sid}&retinue_option=1", timeout=10) as resp:
            pdf_off = resp.read()
            self.assertTrue(pdf_off.startswith(b"%PDF-1.4\n"))
            self.assertLess(len(pdf_off), len(pdf_on))

        # Saved roster packet exports also support optional retinue_sheet toggle
        st_r, created_r = self._post_json(
            "/api/rosters",
            {"name": "Highlord Retinue", "members": [data10["character"]]},
        )
        self.assertEqual(st_r, 201)
        rid_r = created_r["roster"]["id"]
        _, _, r_html_on = self._get(f"/export/saved_roster/html?rid={rid_r}&retinue_sheet=1")
        self.assertIn('<article class="char-sheet retinue-sheet">', r_html_on)
        _, _, r_html_off = self._get(f"/export/saved_roster/html?rid={rid_r}&retinue_option=1")
        self.assertNotIn('<article class="char-sheet retinue-sheet">', r_html_off)
        _, _, r_csv_on = self._get(f"/export/saved_roster/csv?rid={rid_r}&retinue_sheet=1")
        self.assertIn("Retainers_Sheet", r_csv_on)
        _, _, r_csv_off = self._get(f"/export/saved_roster/csv?rid={rid_r}&retinue_sheet=0")
        self.assertNotIn("Retainers_Sheet", r_csv_off)

    def test_random_tables_api_and_extensions_page(self) -> None:
        # Catalog GET /api/random_tables and /api/options
        st, _, raw = self._get("/api/random_tables")
        self.assertEqual(st, 200)
        catalog = json.loads(raw)["random_tables"]
        ids = {t["id"] for t in catalog}
        self.assertTrue({"backgrounds_quirks", "pocket_curiosities"}.issubset(ids))

        _, _, opts_raw = self._get("/api/options")
        opts = json.loads(opts_raw)
        opt_rt_ids = {t["id"] for t in opts["random_tables"]}
        self.assertTrue({"backgrounds_quirks", "pocket_curiosities"}.issubset(opt_rt_ids))

        # Deterministic roll via GET & POST
        st, _, roll1_raw = self._get("/api/random_tables?table_id=backgrounds_quirks&seed=19")
        self.assertEqual(st, 200)
        roll1 = json.loads(roll1_raw)
        st, _, roll2_raw = self._get("/api/random_tables?table_id=backgrounds_quirks&seed=19")
        roll2 = json.loads(roll2_raw)
        self.assertEqual(roll1["result"], roll2["result"])
        for k in ("origin", "keepsake", "quirk", "motive"):
            self.assertIn(k, roll1["result"])
        self.assertTrue(any(line.startswith("Motive: ") for line in roll1["lines"]))

        st, post_roll = self._post_json(
            "/api/random_tables", {"table_id": "pocket_curiosities", "seed": 23}
        )
        self.assertEqual(st, 200)
        self.assertEqual(post_roll["purpose"], "treasure_trinket")
        self.assertIn("find", post_roll["result"])
        self.assertIn("condition", post_roll["result"])

        # Unknown table_id returns 400
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self.base_url + "/api/random_tables?table_id=no_such_table", timeout=10)
        self.assertEqual(ctx.exception.code, 400)

        # /extensions renders JSON Bundle status, Loaded Random Tables, and Roll Sample works cleanly
        _, _, ext_html = self._get("/extensions")
        self.assertIn("Origins &amp; Curiosities", ext_html)
        self.assertIn("JSON Bundle", ext_html)
        self.assertIn("Loaded Random Tables", ext_html)
        self.assertIn("Pocket Curiosities &amp; Road Finds", ext_html)
        self.assertNotIn("<script", ext_html.lower())

        code, loc = self._post_form_noredirect(
            "/action/roll_random_table", {"sid": "rt_sess_1", "table_id": "pocket_curiosities"}
        )
        self.assertEqual(code, 303)
        self.assertIn("/extensions", loc)
        self.assertIn("kind=ok", loc)
        self.assertIn("Pocket+Curiosities", loc)

    def test_class_familiars_python_hook_web_and_api(self) -> None:
        # Extensions page lists the Python Hook plugin cleanly
        _, _, ext_html = self._get("/extensions")
        self.assertIn("Class-Appropriate Familiars", ext_html)
        self.assertIn("Python Hook", ext_html)

        # API: magic_user without include_familiar omits familiar; with include_familiar adds arcane familiar
        _, _, raw_no = self._get("/api/character?class_id=magic_user&race_id=human&level=5&seed=7")
        data_no = json.loads(raw_no)
        self.assertNotIn("class_familiars", data_no["character"]["plugin_data"])

        _, _, raw_yes = self._get("/api/character?class_id=magic_user&race_id=human&level=5&include_familiar=true&seed=7")
        data_yes = json.loads(raw_yes)
        fam = data_yes["character"]["plugin_data"]["class_familiars"]
        self.assertEqual(fam["tradition"], "arcane")
        self.assertEqual(fam["link_range_ft"], 420)
        self.assertTrue(any(n.startswith("Familiar: ") for n in data_yes["computed"]["plugin_notes"]))

        # Necromancer & Druid receive tradition-specific familiars; Fighter remains ineligible
        _, _, raw_necro = self._get("/api/character?class_id=necromancer&race_id=human&level=3&include_familiar=true&seed=11")
        self.assertEqual(json.loads(raw_necro)["character"]["plugin_data"]["class_familiars"]["tradition"], "necromantic")

        _, _, raw_druid = self._get("/api/character?class_id=druid&race_id=human&level=3&include_familiar=true&seed=11")
        self.assertEqual(json.loads(raw_druid)["character"]["plugin_data"]["class_familiars"]["tradition"], "sylvan")

        _, _, raw_fgt = self._get("/api/character?class_id=fighter&race_id=human&level=5&include_familiar=true&seed=7")
        self.assertNotIn("class_familiars", json.loads(raw_fgt)["character"]["plugin_data"])

        # Web actions: set valid abilities deterministically, switch to magic_user, summon/dismiss familiar
        code, loc = self._post_form_noredirect(
            "/action/update_abilities",
            {"sid": "fam_sess_1", "STR": "12", "INT": "14", "WIS": "11", "DEX": "12", "CON": "11", "CHA": "10"},
        )
        self.assertEqual(code, 303)
        real_sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]

        code, loc = self._post_form_noredirect(
            "/action/update_race_class", {"sid": real_sid, "race_id": "human", "class_id": "magic_user"}
        )
        self.assertEqual(code, 303)
        real_sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]

        _, _, page_before = self._get(f"/?sid={real_sid}")
        self.assertIn("Summon Familiar", page_before)
        self.assertIn("Familiar (Casters)", page_before)
        self.assertNotIn("Dismiss Familiar", page_before)
        self.assertNotIn("<script", page_before.lower())

        code, loc = self._post_form_noredirect(
            "/action/roll_background", {"sid": real_sid, "plugin_id": "class_familiars"}
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)

        _, _, page_after = self._get(f"/?sid={real_sid}")
        self.assertIn("Dismiss Familiar", page_after)
        self.assertIn("Familiar:", page_after)

        code, loc = self._post_form_noredirect(
            "/action/roll_background", {"sid": real_sid, "plugin_id": "class_familiars", "clear": "1"}
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=info", loc)

        # Ineligible fighter direct roll request returns warning notice cleanly
        self._post_form_noredirect(
            "/action/update_race_class", {"sid": real_sid, "race_id": "human", "class_id": "fighter"}
        )
        code, loc = self._post_form_noredirect(
            "/action/roll_background", {"sid": real_sid, "plugin_id": "class_familiars"}
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=warn", loc)

    def test_milestone_13_house_rules_level_up_strictness_ink_saver_and_api(self) -> None:
        # 1. API options & house rule params on character/party
        _, _, opts_raw = self._get("/api/options")
        opts = json.loads(opts_raw)
        self.assertIn("house_rule_defaults", opts)
        self.assertTrue(opts["house_rule_defaults"]["strict_rules"])

        _, _, c_raw = self._get(
            "/api/character?class_id=fighter&race_id=human&level=3&max_hp_first=true"
            "&reroll_hp_1s=true&wis_mental_saves=true&show_descending_ac=true"
            "&dac_base=20&encumbrance_mode=slots&include_coin_weight=true&seed=17"
        )
        c_data = json.loads(c_raw)
        comp = c_data["computed"]
        self.assertTrue(comp["show_descending_ac"])
        self.assertEqual(comp["ac_desc"], 20 - comp["ac"])
        self.assertEqual(comp["encumbrance_mode"], "slots")
        self.assertIn("total_slots", comp)
        self.assertEqual(c_data["character"]["hp_rolls"][0], 8)
        self.assertTrue(all(r >= 2 for r in c_data["character"]["hp_rolls"]))

        # Invalid API house rule value returns 400
        with self.assertRaises(urllib.error.HTTPError) as bad_enc:
            urllib.request.urlopen(self.base_url + "/api/character?encumbrance_mode=metric", timeout=10)
        self.assertEqual(bad_enc.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as bad_dac:
            urllib.request.urlopen(self.base_url + "/api/party?dac_base=18", timeout=10)
        self.assertEqual(bad_dac.exception.code, 400)

        # Party API propagates house rules cleanly
        _, p_data = self._post_json(
            "/api/party",
            {"size": 3, "min_level": 1, "max_level": 2, "wis_mental_saves": True, "encumbrance_mode": "slots", "seed": 9},
        )
        self.assertTrue(p_data["party"]["house_rules"]["wis_mental_saves"])
        self.assertEqual(p_data["party"]["house_rules"]["encumbrance_mode"], "slots")

        # 2. Web House Rules toggle + strict enforcement vs relaxed advisory mode
        code, loc = self._post_form_noredirect(
            "/action/randomize_character", {"sid": "m13_sess_1", "level": "1", "roll_method": "4d6_drop_lowest"}
        )
        self.assertEqual(code, 303)
        sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]

        # Enable max_hp_first, show_descending_ac, encumbrance_mode=slots, keep strict_rules=1
        code, loc = self._post_form_noredirect(
            "/action/update_house_rules",
            {
                "sid": sid,
                "max_hp_first": "1",
                "reroll_hp_1s": "1",
                "wis_mental_saves": "1",
                "strict_rules": "1",
                "include_coin_weight": "1",
                "show_descending_ac": "1",
                "encumbrance_mode": "slots",
                "dac_base": "19",
            },
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)

        _, _, home_html = self._get(f"/?sid={sid}")
        self.assertIn("AC [DAC]", home_html)
        self.assertIn("Slots:", home_html)
        self.assertNotIn("<script", home_html.lower())

        # Strict rules block Dwarf selecting Magic-User
        code, loc = self._post_form_noredirect(
            "/action/update_race_class", {"sid": sid, "race_id": "dwarf", "class_id": "magic_user"}
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=warn", loc)
        self.assertIn("Blocked+under+strict+rules", loc)

        # Relax strict_rules -> allows Dwarf Magic-User with advisory + blocks/allows plate armor cleanly
        self._post_form_noredirect(
            "/action/update_house_rules",
            {
                "sid": sid,
                "max_hp_first": "1",
                "reroll_hp_1s": "1",
                "wis_mental_saves": "1",
                "include_coin_weight": "1",
                "show_descending_ac": "1",
                "encumbrance_mode": "slots",
                "dac_base": "19",
            },
        )
        code, loc = self._post_form_noredirect(
            "/action/update_race_class", {"sid": sid, "race_id": "dwarf", "class_id": "magic_user"}
        )
        self.assertEqual(code, 303)
        self.assertIn("Advisory", loc)

        # Switch back to Human Magic-User and test Guided Level Up + Undo
        self._post_form_noredirect(
            "/action/update_race_class", {"sid": sid, "race_id": "human", "class_id": "magic_user"}
        )
        code, loc = self._post_form_noredirect("/action/level_up", {"sid": sid})
        self.assertEqual(code, 303)
        self.assertIn("Advanced+to+Level+2", loc)
        _, _, sheet_lvl2 = self._get(f"/sheet?sid={sid}&print_mode=ink_saver")
        self.assertIn('class="ink-saver"', sheet_lvl2)
        self.assertIn("Level 2", sheet_lvl2)
        self.assertNotIn("<script", sheet_lvl2.lower())

        code, loc = self._post_form_noredirect("/action/level_down", {"sid": sid})
        self.assertEqual(code, 303)
        self.assertIn("Reverted+to+Level+1", loc)

        # 3. Ink-saver PDF and encounter HTML over HTTP
        with urllib.request.urlopen(self.base_url + f"/export/pdf?sid={sid}&print_mode=ink_saver", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/pdf", resp.headers.get("Content-Type", ""))
            self.assertTrue(resp.read().startswith(b"%PDF-1.4\n"))

        st_enc, _, enc_ink = self._get(f"/export/encounter/html?sid={sid}&print_mode=ink_saver")
        self.assertEqual(st_enc, 200)
        self.assertIn('class="ink-saver"', enc_ink)
        self.assertNotIn("<script", enc_ink.lower())

    def test_funnel_api_exports_and_graduation_flow(self) -> None:
        # 1. GET /api/character?level=0 returns a Level-0 Peon
        status_c, _, raw_c = self._get("/api/character?level=0&roll_method=3d6_order&seed=42")
        self.assertEqual(status_c, 200)
        c_data = json.loads(raw_c)
        self.assertEqual(c_data["character"]["level"], 0)
        self.assertTrue(c_data["computed"]["is_peon"])
        self.assertEqual(c_data["computed"]["base_attack_bonus"], 0)
        self.assertTrue(all(sv["target"] == 17 for sv in c_data["computed"]["saving_throws"]))

        # 2. GET & POST /api/funnel deterministic with seed
        st_f1, _, raw_f1 = self._get("/api/funnel?count=4&roll_method=3d6_order&seed=77")
        self.assertEqual(st_f1, 200)
        f1 = json.loads(raw_f1)
        self.assertEqual(f1["mode"], "funnel")
        self.assertEqual(f1["count"], 4)
        self.assertEqual(len(f1["members"]), 4)
        self.assertTrue(all(m["computed"]["is_peon"] for m in f1["members"]))
        self.assertTrue(all(m["computed"]["occupation"] for m in f1["members"]))

        st_f2, f2 = self._post_json("/api/funnel", {"count": 4, "roll_method": "3d6_order", "seed": 77})
        self.assertEqual(st_f2, 200)
        self.assertEqual(
            [m["character"]["name"] for m in f1["members"]],
            [m["character"]["name"] for m in f2["members"]],
        )

        # 3. Web flow: generate funnel squad, inspect /party, export 4-Up PDF/HTML/JSON, graduate survivor
        code, loc = self._post_form_noredirect(
            "/action/generate_funnel",
            {"sid": "funnel_sess_1", "count": "4", "roll_method": "3d6_order"},
        )
        self.assertEqual(code, 303)
        self.assertIn("#funnel", loc)
        sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]

        st_p, _, party_html = self._get(f"/party?sid={sid}")
        self.assertEqual(st_p, 200)
        self.assertIn("funnel-grid", party_html)
        self.assertIn("Graduate to Level 1", party_html)
        self.assertNotIn("<script", party_html.lower())

        # 4-Up PDF (standard and ink-saver)
        for q_extra in ("", "&print_mode=ink_saver"):
            with urllib.request.urlopen(self.base_url + f"/export/funnel/pdf?sid={sid}{q_extra}", timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("application/pdf", resp.headers.get("Content-Type", ""))
                pdf_bytes = resp.read()
                self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"))
                self.assertIn(b"/MediaBox [0 0 612 792]", pdf_bytes)

        # 4-Up HTML (ink-saver, zero script tags)
        st_h, _, funnel_html = self._get(f"/export/funnel/html?sid={sid}&print_mode=ink_saver")
        self.assertEqual(st_h, 200)
        self.assertIn('class="ink-saver"', funnel_html)
        self.assertIn("peon-sheet-4up", funnel_html)
        self.assertNotIn("<script", funnel_html.lower())

        # Funnel JSON
        st_j, _, funnel_json_raw = self._get(f"/export/funnel/json?sid={sid}")
        self.assertEqual(st_j, 200)
        funnel_json = json.loads(funnel_json_raw)
        self.assertEqual(funnel_json["mode"], "funnel")
        self.assertEqual(len(funnel_json["members"]), 4)

        # Pick an eligible class for member 0 from the rendered graduation dropdown
        first_member = funnel_json["members"][0]
        target_cls = "fighter"
        m = re.search(
            r'name="index" value="0".*?<select name="target_class_id"[^>]*>(.*?)</select>',
            party_html,
            re.DOTALL,
        )
        if m:
            opt_m = re.search(r'<option value="([^"]+)"', m.group(1))
            if opt_m:
                target_cls = opt_m.group(1)

        code, loc = self._post_form_noredirect(
            "/action/graduate_peon",
            {"sid": sid, "index": "0", "target_class_id": target_cls},
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc, f"Expected ok graduation redirect for {first_member.get('race_id')}->{target_cls}, got {loc}")

        # Verify graduated survivor sheet via /sheet?funnel_idx=0
        st_sh, _, sheet_html = self._get(f"/sheet?funnel_idx=0&sid={sid}")
        self.assertEqual(st_sh, 200)
        self.assertIn("Level 1", sheet_html)
        self.assertNotIn("<script", sheet_html.lower())

        # Verify progression_log recorded 0 -> 1 in persisted funnel JSON
        _, _, after_json_raw = self._get(f"/export/funnel/json?sid={sid}")
        after_json = json.loads(after_json_raw)
        grad_m = after_json["members"][0]
        self.assertEqual(grad_m["level"], 1)
        self.assertEqual(grad_m["progression_log"][-1]["from_level"], 0)
        self.assertEqual(grad_m["progression_log"][-1]["to_level"], 1)

    def test_level_zero_generator_web_actions_regression(self) -> None:
        # 1. Start at Level 1, then switch to Level 0 via /action/update_identity
        code, loc = self._post_form_noredirect(
            "/action/randomize_character",
            {"sid": "lvl0_gen", "level": "1", "roll_method": "3d6_order"},
        )
        self.assertEqual(code, 303)
        sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]

        code, loc = self._post_form_noredirect(
            "/action/update_identity",
            {"sid": sid, "level": "0", "name": "Turnip", "alignment": "Neutral", "xp": "0", "starting_gold": "0"},
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)

        st_home, _, home_html = self._get(f"/?sid={sid}")
        self.assertEqual(st_home, 200)
        self.assertIn("Level 0", home_html)
        self.assertIn("Peon", home_html)
        self.assertNotIn("<script", home_html.lower())

        # 2. Randomize directly at Level 0
        code, loc = self._post_form_noredirect(
            "/action/randomize_character",
            {"sid": sid, "level": "0", "roll_method": "3d6_order"},
        )
        self.assertEqual(code, 303)
        self.assertIn("Level+0", loc)
        self.assertIn("Peon", loc)

        # 3. roll_hp, random_name, update_race_class, update_house_rules stay on Level 0 / 1d4
        code, loc = self._post_form_noredirect("/action/roll_hp", {"sid": sid})
        self.assertEqual(code, 303)
        self.assertIn("1d4", loc)

        code, loc = self._post_form_noredirect("/action/random_name", {"sid": sid, "level": "0"})
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)

        self._post_form_noredirect(
            "/action/update_abilities",
            {"sid": sid, "ab_STR": "12", "ab_INT": "12", "ab_WIS": "12", "ab_DEX": "12", "ab_CON": "12", "ab_CHA": "12"},
        )
        code, loc = self._post_form_noredirect(
            "/action/update_race_class", {"sid": sid, "race_id": "human", "class_id": "fighter"}
        )
        self.assertEqual(code, 303)
        self.assertIn("d4", loc)

        code, loc = self._post_form_noredirect(
            "/action/update_house_rules", {"sid": sid, "reroll_hp_1s": "1", "max_hp_first": "1"}
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)

        # 4. level_down at Level 0 warns cleanly
        code, loc = self._post_form_noredirect("/action/level_down", {"sid": sid})
        self.assertEqual(code, 303)
        self.assertIn("Level+0", loc)

        # 5. Sheet & PDF render cleanly at Level 0
        st_sh, _, sheet_html = self._get(f"/sheet?sid={sid}")
        self.assertEqual(st_sh, 200)
        self.assertIn("Level-0 Peon", sheet_html)
        self.assertNotIn("<script", sheet_html.lower())

        with urllib.request.urlopen(self.base_url + f"/export/pdf?sid={sid}", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertTrue(resp.read().startswith(b"%PDF-1.4\n"))

        # 6. level_up from Level 0 graduates to Level 1 (not Level 2)
        code, loc = self._post_form_noredirect("/action/level_up", {"sid": sid})
        self.assertEqual(code, 303)
        self.assertIn("Level+1", loc)
        self.assertNotIn("Level+2", loc)

    def test_bonus_languages_retention_and_summary(self) -> None:
        st, _, html = self._get("/")
        self.assertEqual(st, 200)
        m = re.search(r"sid=([a-zA-Z0-9_-]{6,48})", html)
        self.assertIsNotNone(m)
        sid = m.group(1)  # type: ignore[union-attr]

        # Set Human with INT 16 (+2 slots)
        self._post_form_noredirect(
            "/action/update_abilities",
            {"sid": sid, "ab_STR": "12", "ab_INT": "16", "ab_WIS": "12", "ab_DEX": "12", "ab_CON": "12", "ab_CHA": "12"},
        )
        self._post_form_noredirect(
            "/action/update_race_class",
            {"sid": sid, "race_id": "human", "class_id": "fighter"},
        )
        # Clear any randomly rolled bonus languages first
        code, loc = self._post_form_noredirect("/action/update_languages", [("sid", sid)])
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)

        _, _, html_open = self._get(f"/?sid={sid}")
        self.assertIn("2 bonus slots open", html_open)
        self.assertIn("<strong>0/2</strong>", html_open)

        # Save 2 valid bonus languages (including apostrophe escaping)
        code, loc = self._post_form_noredirect(
            "/action/update_languages",
            [
                ("sid", sid),
                ("bonus_languages", "Elvish"),
                ("bonus_languages", "Sailor's Cant"),
            ],
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)
        self.assertIn("#bonus-languages", loc)

        _, _, html_saved = self._get(f"/?sid={sid}")
        self.assertIn("Common, Elvish, Sailor&#x27;s Cant", html_saved)
        self.assertIn("bonus: Elvish, Sailor&#x27;s Cant, 2/2", html_saved)
        self.assertIn('value="Elvish" checked', html_saved)
        self.assertIn('value="Sailor&#x27;s Cant" checked', html_saved)

        # Over-limit submission warns and preserves previous selection (no silent drop)
        code, loc = self._post_form_noredirect(
            "/action/update_languages",
            [
                ("sid", sid),
                ("bonus_languages", "Alignment Tongue"),
                ("bonus_languages", "Dwarvish"),
                ("bonus_languages", "Elvish"),
            ],
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=warn", loc)
        _, _, html_kept = self._get(f"/?sid={sid}")
        self.assertIn("bonus: Elvish, Sailor&#x27;s Cant, 2/2", html_kept)

        # Submitting innate/unknown language alongside 1 valid saves valid and warns
        code, loc = self._post_form_noredirect(
            "/action/update_languages",
            [
                ("sid", sid),
                ("bonus_languages", "Common"),
                ("bonus_languages", "BogusTongue"),
                ("bonus_languages", "Dwarvish"),
            ],
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=warn", loc)
        _, _, html_one = self._get(f"/?sid={sid}")
        self.assertIn("bonus: Dwarvish, 1/2", html_one)
        self.assertIn("1 open", html_one)

        # Lowering INT to 12 shows inactive note, disables checkboxes, warns on POST, and Clear Inactive cleans up
        self._post_form_noredirect(
            "/action/update_abilities",
            {"sid": sid, "ab_STR": "12", "ab_INT": "12", "ab_WIS": "12", "ab_DEX": "12", "ab_CON": "12", "ab_CHA": "12"},
        )
        _, _, html_low = self._get(f"/?sid={sid}")
        self.assertIn("1 saved inactive (INT 12)", html_low)
        self.assertIn("Clear Inactive Languages", html_low)
        self.assertIn('value="Dwarvish" checked disabled', html_low)

        code, loc = self._post_form_noredirect(
            "/action/update_languages",
            [("sid", sid), ("bonus_languages", "Elvish")],
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=warn", loc)

        code, loc = self._post_form_noredirect(
            "/action/update_languages",
            [("sid", sid), ("clear_inactive", "1")],
        )
        self.assertEqual(code, 303)
        self.assertIn("kind=ok", loc)
        _, _, html_cleared = self._get(f"/?sid={sid}")
        self.assertNotIn("saved inactive", html_cleared)
        self.assertNotIn("Clear Inactive Languages", html_cleared)

    def test_encounters_manage_plugins_link_resolves(self) -> None:
        st0, _, root_html = self._get("/")
        self.assertEqual(st0, 200)
        ms = re.search(r"sid=([a-zA-Z0-9_-]{6,48})", root_html)
        self.assertIsNotNone(ms)
        sid = ms.group(1)  # type: ignore[union-attr]
        st, _, html = self._get(f"/encounters?sid={sid}")
        self.assertEqual(st, 200)
        m = re.search(r'href="([^"]+)"[^>]*>Manage Encounter Plugins</a>', html)
        self.assertIsNotNone(m)
        target = m.group(1)  # type: ignore[union-attr]
        self.assertEqual(target, f"/extensions?sid={sid}")
        st2, _, ext_html = self._get(target)
        self.assertEqual(st2, 200)
        self.assertIn("Plugins", ext_html)

    def test_quasi_classes_disabled_by_default_and_enabled_api_web_flow(self) -> None:
        from bfrpg.plugins import read_enabled_plugins, write_enabled_plugins

        # When disabled (default), generator hides quasi-class selector and /extensions hides table
        _, _, home_off = self._get("/")
        self.assertNotIn('id="quasi_class_id"', home_off)
        _, _, ext_off = self._get("/extensions")
        self.assertNotIn("Loaded Quasi-Classes", ext_off)

        orig_enabled = read_enabled_plugins(server.GAME.plugins_config)
        try:
            enabled = set(orig_enabled)
            enabled.add("supplement_quasi_classes")
            write_enabled_plugins(server.GAME.plugins_config, enabled)
            server.GAME.reload()

            # 1. /api/options lists sorted quasi-classes
            st_opts, _, raw_opts = self._get("/api/options")
            self.assertEqual(st_opts, 200)
            opts = json.loads(raw_opts)
            qc_ids = [item["id"] for item in opts["quasi_classes"]]
            self.assertIn("archer", qc_ids)
            self.assertIn("holy", qc_ids)
            self.assertNotIn("barbarian", qc_ids)

            # 2. /metrics exposes bfrpg_loaded_quasi_classes
            _, _, metrics_txt = self._get("/metrics")
            self.assertIn("bfrpg_loaded_quasi_classes 7", metrics_txt)

            # 3. /api/character valid, unknown, Level-0 peon, and ineligible strict errors
            st_ok, _, raw_ok = self._get("/api/character?race_id=human&class_id=fighter&quasi_class_id=militia&level=1&seed=11")
            self.assertEqual(st_ok, 200)
            d_ok = json.loads(raw_ok)
            self.assertEqual(d_ok["computed"]["quasi_class_id"], "militia")
            self.assertEqual(d_ok["computed"]["xp_surcharge_pct"], 5)
            self.assertEqual(
                d_ok["computed"]["xp_for_next_level"],
                int(round(d_ok["computed"]["base_xp_for_next_level"] * 1.05)),
            )

            with self.assertRaises(urllib.error.HTTPError) as bad_unknown:
                urllib.request.urlopen(self.base_url + "/api/character?quasi_class_id=nope", timeout=10)
            self.assertEqual(bad_unknown.exception.code, 400)

            with self.assertRaises(urllib.error.HTTPError) as bad_lvl0:
                urllib.request.urlopen(self.base_url + "/api/character?level=0&quasi_class_id=militia", timeout=10)
            self.assertEqual(bad_lvl0.exception.code, 400)

            with self.assertRaises(urllib.error.HTTPError) as bad_cls:
                urllib.request.urlopen(
                    self.base_url + "/api/character?race_id=human&class_id=magic_user&quasi_class_id=militia&strict_rules=true",
                    timeout=10,
                )
            self.assertEqual(bad_cls.exception.code, 400)

            # 4. /extensions renders read-only table (no CRUD form for quasi-classes)
            st_ext, _, ext_on = self._get("/extensions")
            self.assertEqual(st_ext, 200)
            self.assertIn("Loaded Quasi-Classes (7)", ext_on)
            self.assertIn("Read-only discovery", ext_on)
            self.assertNotIn("/action/save_custom_quasi_class", ext_on)
            self.assertNotIn("/action/delete_custom_quasi_class", ext_on)
            self.assertNotIn("<script", ext_on.lower())

            # 5. Web PRG flow: selector visible, strict block, valid selection, sheet display
            _, _, root_html = self._get("/")
            ms = re.search(r"sid=([a-zA-Z0-9_-]{6,48})", root_html)
            self.assertIsNotNone(ms)
            sid = ms.group(1)  # type: ignore[union-attr]
            self.assertIn('id="quasi_class_id"', root_html)

            self._post_form_noredirect(
                "/action/update_abilities",
                {"sid": sid, "ab_STR": "13", "ab_INT": "12", "ab_WIS": "14", "ab_DEX": "14", "ab_CON": "12", "ab_CHA": "12"},
            )

            # Strict block for Magic-User + Militia
            code, loc = self._post_form_noredirect(
                "/action/update_race_class",
                {"sid": sid, "race_id": "human", "class_id": "magic_user", "quasi_class_id": "militia"},
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=warn", loc)
            self.assertIn("Blocked+under+strict+rules", loc)

            # Valid Holy Cleric
            code, loc = self._post_form_noredirect(
                "/action/update_race_class",
                {"sid": sid, "race_id": "human", "class_id": "cleric", "quasi_class_id": "holy"},
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)

            _, _, sheet_html = self._get(f"/sheet?sid={sid}")
            self.assertIn("Cleric · Holy", sheet_html)
            self.assertIn("+10% QC", sheet_html)
            self.assertNotIn("<script", sheet_html.lower())

            # Armor & weapon update honors Holy overlay (longsword allowed for Holy Cleric)
            code, loc = self._post_form_noredirect("/action/update_armor", {"sid": sid, "armor_id": "chain_mail", "shield": "1"})
            self.assertEqual(code, 303)
            code, loc = self._post_form_noredirect("/action/add_weapon", {"sid": sid, "weapon_id": "longsword"})
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)

            # Level-0 graduation form on /party does NOT include quasi_class_id selector
            self._post_form_noredirect("/action/generate_funnel", {"sid": sid, "count": "4", "roll_method": "3d6_order"})
            _, _, party_html = self._get(f"/party?sid={sid}")
            self.assertNotIn('name="quasi_class_id"', party_html)

            # Level-0 generator disables quasi_class_id selector
            self._post_form_noredirect("/action/randomize_character", {"sid": sid, "level": "0", "roll_method": "3d6_order"})
            _, _, home_lvl0 = self._get(f"/?sid={sid}")
            self.assertIn('id="quasi_class_id" name="quasi_class_id" disabled', home_lvl0)
        finally:
            write_enabled_plugins(server.GAME.plugins_config, orig_enabled)
            server.GAME.reload()

    def test_secondary_skills_and_cantrips_web_and_api(self) -> None:
        from bfrpg.plugins import read_enabled_plugins, write_enabled_plugins

        orig_enabled = read_enabled_plugins(server.GAME.plugins_config)
        try:
            # Ensure disabled baseline regardless of workspace data/plugins_config.json state
            base_off = set(orig_enabled)
            base_off.difference_update({"supplement_secondary_skills", "supplement_cantrips"})
            write_enabled_plugins(server.GAME.plugins_config, base_off)
            server.GAME.reload()

            _, _, opts_off_raw = self._get("/api/options")
            opts_off = json.loads(opts_off_raw)
            self.assertFalse(opts_off["cantrip_slots_enabled"])
            self.assertEqual(opts_off["secondary_skills_tables"], [])

            enabled = set(base_off)
            enabled.update({"supplement_secondary_skills", "supplement_cantrips"})
            write_enabled_plugins(server.GAME.plugins_config, enabled)
            server.GAME.reload()

            # 1. /api/options reflects enabled bundles
            _, _, opts_on_raw = self._get("/api/options")
            opts_on = json.loads(opts_on_raw)
            self.assertTrue(opts_on["cantrip_slots_enabled"])
            self.assertEqual([t["id"] for t in opts_on["secondary_skills_tables"]], ["secondary_skills"])

            # 2. /api/character: Cleric L1 gets 1 Orison in cantrips_known, separate from spells_known
            st_c, _, raw_c = self._get("/api/character?race_id=human&class_id=cleric&level=1&seed=19")
            self.assertEqual(st_c, 200)
            dc = json.loads(raw_c)
            self.assertEqual(dc["computed"]["cantrip_slots"], 1)
            self.assertEqual(len(dc["character"]["cantrips_known"]), 1)
            self.assertEqual(dc["character"]["spells_known"], [])
            # Not auto-rolled without opt-in
            self.assertEqual(dc["computed"]["secondary_skills"], [])

            # Opt-in secondary skill via API
            st_sk, _, raw_sk = self._get(
                "/api/character?race_id=human&class_id=fighter&level=1&include_optional_plugins=secondary_skills&seed=19"
            )
            self.assertEqual(st_sk, 200)
            dsk = json.loads(raw_sk)
            self.assertEqual(len(dsk["computed"]["secondary_skills"]), 1)

            # Level-0 peon via API gets neither cantrips nor secondary skills
            st_p0, _, raw_p0 = self._get("/api/character?level=0&include_optional_plugins=secondary_skills&seed=19")
            self.assertEqual(st_p0, 200)
            dp0 = json.loads(raw_p0)
            self.assertEqual(dp0["computed"]["cantrip_slots"], 0)
            self.assertEqual(dp0["computed"]["cantrips_known"], [])
            self.assertEqual(dp0["computed"]["secondary_skills"], [])

            # 3. Web PRG flow: Magic-User shows Cantrips / Orisons (L0) with separate name="cantrips_known"
            _, _, root_html = self._get("/")
            ms = re.search(r"sid=([a-zA-Z0-9_-]{6,48})", root_html)
            self.assertIsNotNone(ms)
            sid = ms.group(1)  # type: ignore[union-attr]

            self._post_form_noredirect(
                "/action/update_abilities",
                {"sid": sid, "ab_STR": "12", "ab_INT": "14", "ab_WIS": "14", "ab_DEX": "12", "ab_CON": "12", "ab_CHA": "12"},
            )
            self._post_form_noredirect(
                "/action/update_race_class", {"sid": sid, "race_id": "human", "class_id": "magic_user"}
            )
            _, _, mu_home = self._get(f"/?sid={sid}")
            self.assertIn("Cantrips / Orisons (L0)", mu_home)
            self.assertIn('name="cantrips_known"', mu_home)
            self.assertIn("Roll Secondary Skill", mu_home)
            self.assertNotIn("<script", mu_home.lower())

            # Save separate cantrips_known & spells_known (Option B)
            code, loc = self._post_form_noredirect(
                "/action/update_spells",
                [
                    ("sid", sid),
                    ("cantrips_known", "Prestidigitation"),
                    ("cantrips_known", "Spark"),
                    ("spells_known", "Read Magic"),
                ],
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)

            # Manual roll secondary skill
            code, loc = self._post_form_noredirect(
                "/action/roll_background", {"sid": sid, "plugin_id": "secondary_skills"}
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)

            _, _, sheet_html = self._get(f"/sheet?sid={sid}")
            self.assertIn("Cantrips / Orisons (L0):", sheet_html)
            self.assertIn("Prestidigitation, Spark", sheet_html)
            self.assertIn("Read Magic", sheet_html)
            self.assertIn("SECONDARY SKILLS &amp; SPECIALTIES (REF.)", sheet_html)
            self.assertNotIn("<script", sheet_html.lower())

            # Level-0 peon blocks manual secondary skill roll cleanly
            self._post_form_noredirect("/action/randomize_character", {"sid": sid, "level": "0", "roll_method": "3d6_order"})
            code, loc = self._post_form_noredirect(
                "/action/roll_background", {"sid": sid, "plugin_id": "secondary_skills"}
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=warn", loc)
            self.assertIn("Level-0", loc)
        finally:
            write_enabled_plugins(server.GAME.plugins_config, orig_enabled)
            server.GAME.reload()


    def test_spell_lists_ui_crud_import_export_and_api(self) -> None:
        # 1. GET /spells renders cleanly with zero <script> tags
        status, _, html_body = self._get("/spells?sid=sp_sess_1")
        self.assertEqual(status, 200)
        self.assertIn("Spell Lists", html_body)
        self.assertIn("Create New Spell List", html_body)
        self.assertIn("Import Spell List (JSON)", html_body)
        self.assertNotIn("<script", html_body.lower())

        # Extensions page links to Spell Lists manager
        _, _, ext_html = self._get("/extensions?sid=sp_sess_1")
        self.assertIn("Loaded Spell Lists", ext_html)
        self.assertIn('href="/spells?sid=', ext_html)
        self.assertIn("Manage Spell Lists", ext_html)

        # 2. GET /api/spells lists core + plugin spell lists
        status, _, api_raw = self._get("/api/spells")
        self.assertEqual(status, 200)
        api_data = json.loads(api_raw)
        list_ids = {item["id"] for item in api_data["spell_lists"]}
        self.assertIn("magic_user", list_ids)
        self.assertIn("cleric", list_ids)
        self.assertIn("illusionist", list_ids)

        try:
            # 3. Create new spell list via POST /action/create_spell_list
            code, loc = self._post_form_noredirect(
                "/action/create_spell_list",
                {
                    "sid": "sp_sess_1",
                    "list_id": "test_witch",
                    "name": "Test Witch",
                    "description": "Custom cauldron craft.",
                    "clone_from": "",
                },
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)
            self.assertIn("list=test_witch", loc)

            # 4. Add a spell, view edit form, update spell, and verify in UI + API
            code, loc = self._post_form_noredirect(
                "/action/save_spell",
                {
                    "sid": "sp_sess_1",
                    "list_id": "test_witch",
                    "spell_level": "1",
                    "spell_name": "Cauldron Mist",
                    "spell_range": "30'",
                    "spell_duration": "3 turns",
                    "spell_desc": "Thick herbal fog obscures sight.",
                },
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)

            _, _, edit_page = self._get("/spells?sid=sp_sess_1&list=test_witch&edit_level=1&edit_spell=Cauldron+Mist")
            self.assertIn("Edit Spell: Cauldron Mist", edit_page)
            self.assertIn("Thick herbal fog obscures sight.", edit_page)
            self.assertNotIn("<script", edit_page.lower())

            code, loc = self._post_form_noredirect(
                "/action/save_spell",
                {
                    "sid": "sp_sess_1",
                    "list_id": "test_witch",
                    "original_name": "Cauldron Mist",
                    "original_level": "1",
                    "spell_level": "2",
                    "spell_name": "Cauldron Fog",
                    "spell_range": "60'",
                    "spell_duration": "6 turns",
                    "spell_desc": "Dense billowing fog.",
                },
            )
            self.assertEqual(code, 303)
            self.assertIn("kind=ok", loc)

            # 5. Export JSON endpoint
            st_exp, ctype_exp, raw_exp = self._get("/export/spells/json?list=test_witch")
            self.assertEqual(st_exp, 200)
            self.assertIn("application/json", ctype_exp)
            exp_obj = json.loads(raw_exp)
            self.assertEqual(exp_obj["spells"]["2"][0]["name"], "Cauldron Fog")

            # 6. Import via multipart/form-data .json file upload
            boundary = "----BfrpgTestBoundary7MA4YWxkTrZu0gW"
            upload_json = json.dumps({
                "id": "test_bard",
                "name": "Test Bard",
                "spells": {"1": [{"name": "Inspire", "range": "30'", "duration": "1 turn", "desc": "+1 morale."}]},
            })
            mp_body = (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="sid"\r\n\r\nsp_sess_1\r\n'
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="spell_file"; filename="test_bard.json"\r\n'
                f"Content-Type: application/json\r\n\r\n{upload_json}\r\n"
                f"--{boundary}--\r\n"
            ).encode("utf-8")
            req = urllib.request.Request(
                self.base_url + "/action/import_spell_list",
                data=mp_body,
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
                method="POST",
            )
            opener = urllib.request.build_opener(_NoRedirectHandler())
            try:
                with opener.open(req, timeout=10) as resp:
                    up_code, up_loc = resp.status, resp.headers.get("Location", "")
            except urllib.error.HTTPError as exc:
                up_code, up_loc = exc.code, exc.headers.get("Location", "")
            self.assertEqual(up_code, 303)
            self.assertIn("list=test_bard", up_loc)
            self.assertIn("test_bard", server.GAME.spells)

            # 7. Delete custom spell & list via POST actions
            code, _ = self._post_form_noredirect(
                "/action/delete_spell",
                {"sid": "sp_sess_1", "list_id": "test_witch", "spell_level": "2", "spell_name": "Cauldron Fog"},
            )
            self.assertEqual(code, 303)
            self.assertEqual(server.GAME.spells["test_witch"], {})

            # 8. POST /api/spells import & GET /api/spells?list=...
            api_status, api_res = self._post_json(
                "/api/spells",
                {
                    "id": "test_mystic",
                    "name": "Test Mystic",
                    "spells": {"1": [{"name": "Aura Sense", "range": "Self", "duration": "2 turns", "desc": "Read aura."}]},
                },
            )
            self.assertEqual(api_status, 201)
            self.assertIn("test_mystic", api_res["saved_ids"])

            st_one, _, raw_one = self._get("/api/spells?list=test_mystic")
            self.assertEqual(st_one, 200)
            self.assertEqual(json.loads(raw_one)["spell_list"]["spells"]["1"][0]["name"], "Aura Sense")
        finally:
            for tid in ("test_witch", "test_bard", "test_mystic"):
                server.GAME.delete_spell_list(tid)

    def test_spell_lists_print_and_pdf_exports(self) -> None:
        # 1. /spells page exposes print & PDF controls
        st, _, html = self._get("/spells?sid=sp_print_1&list=cleric")
        self.assertEqual(st, 200)
        self.assertIn("/export/spells/html", html)
        self.assertIn("/export/spells/html?print_mode=ink_saver", html)
        self.assertIn("/export/spells/pdf", html)
        self.assertIn("/export/spells/pdf?print_mode=ink_saver", html)
        self.assertIn("/export/spells/html?list=cleric", html)
        self.assertIn("/export/spells/pdf?list=cleric&amp;print_mode=ink_saver", html)
        self.assertNotIn("<script", html.lower())

        # 2. Printable HTML — single list (standard & ink_saver) and all lists
        st1, ct1, p_std = self._get("/export/spells/html?list=cleric")
        self.assertEqual(st1, 200)
        self.assertIn("text/html", ct1)
        self.assertIn("Cleric Spell List", p_std)
        self.assertIn("Cure Light Wounds", p_std)
        self.assertIn("Word of Recall", p_std)
        self.assertNotIn('class="ink-saver"', p_std)
        self.assertNotIn("<script", p_std.lower())

        st2, _, p_ink = self._get("/export/spells/html?list=cleric&print_mode=ink_saver")
        self.assertEqual(st2, 200)
        self.assertIn('class="ink-saver"', p_ink)
        self.assertIn("Ink-Saver B&W", p_ink)
        self.assertNotIn("<script", p_ink.lower())

        st_all, _, p_all = self._get("/export/spells/html")
        self.assertEqual(st_all, 200)
        self.assertIn("Complete Spell Lists Grimoire", p_all)
        self.assertIn("Witch (BFRPG) Spell List", p_all)
        self.assertIn("Warlock (BFRPG) Spell List", p_all)

        # 3. Unknown list returns 404
        with self.assertRaises(urllib.error.HTTPError) as ctx_html:
            self._get("/export/spells/html?list=does_not_exist")
        self.assertEqual(ctx_html.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as ctx_pdf:
            self._get("/export/spells/pdf?list=does_not_exist")
        self.assertEqual(ctx_pdf.exception.code, 404)

        # 4. PDF downloads — single & all, standard & ink_saver
        for path in (
            "/export/spells/pdf?list=cleric",
            "/export/spells/pdf?list=cleric&print_mode=ink_saver",
            "/export/spells/pdf?list=witch_bfrpg",
            "/export/spells/pdf",
            "/export/spells/pdf?print_mode=ink_saver",
        ):
            conn = urllib.request.urlopen(self.base_url + path, timeout=15)
            try:
                raw_pdf = conn.read()
                ctype = conn.headers.get("Content-Type", "")
                self.assertEqual(conn.status, 200)
                self.assertEqual(ctype, "application/pdf")
                self.assertTrue(raw_pdf.startswith(b"%PDF-"), f"Invalid PDF for {path}")
                self.assertGreater(len(raw_pdf), 1000)
            finally:
                conn.close()


    def test_party_level_20_and_custom_ratio_web_and_api(self) -> None:
        # API GET with level 20 and custom ratio string
        st, _, raw = self._get("/api/party?size=6&min_level=15&max_level=20&role_ratio=2:1:0&seed=55")
        self.assertEqual(st, 200)
        data = json.loads(raw)
        self.assertEqual(data["party"]["min_level"], 15)
        self.assertEqual(data["party"]["max_level"], 20)
        self.assertEqual(data["party"]["counts"], {"fighter": 4, "spellcaster": 2, "specialist": 0})
        self.assertEqual(data["party"]["role_ratio"], {"fighter": 2, "spellcaster": 1, "specialist": 0})
        self.assertTrue(
            all(
                15 <= m["character"].get("requested_level", m["character"]["level"]) <= 20
                and m["computed"]["level"] <= m["character"].get("requested_level", m["character"]["level"])
                for m in data["members"]
            )
        )

        # API POST with object role_ratio
        st_post, post_data = self._post_json(
            "/api/party",
            {"size": 4, "min_level": 20, "max_level": 20, "role_ratio": {"fighter": 0, "spellcaster": 1, "specialist": 1}, "seed": 8},
        )
        self.assertEqual(st_post, 200)
        self.assertEqual(post_data["party"]["counts"], {"fighter": 0, "spellcaster": 2, "specialist": 2})

        # Invalid API ratios return 400
        for bad_q in ("role_ratio=0:0:0", "role_ratio=abc", "role_ratio=1:2"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(self.base_url + f"/api/party?{bad_q}", timeout=10)
            self.assertEqual(ctx.exception.code, 400)

        # Web UI /party exposes Level 20 and ratio controls with zero <script>
        code, loc = self._post_form_noredirect(
            "/action/generate_party",
            {
                "sid": "party_lvl20_ratio",
                "party_size": "6",
                "min_level": "18",
                "max_level": "20",
                "ratio_fighter": "1",
                "ratio_spellcaster": "2",
                "ratio_specialist": "0",
            },
        )
        self.assertEqual(code, 303)
        self.assertIn("2+fighters", loc)
        self.assertIn("4+spellcasters", loc)
        self.assertIn("0+specialists", loc)
        real_sid = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["sid"][0]

        _, _, party_html = self._get(f"/party?sid={real_sid}")
        self.assertIn('<option value="20" selected>Level 20</option>', party_html)
        self.assertIn('name="ratio_fighter"', party_html)
        self.assertIn('name="ratio_spellcaster"', party_html)
        self.assertIn('name="ratio_specialist"', party_html)
        self.assertNotIn("<script", party_html.lower())


if __name__ == "__main__":
    unittest.main()
