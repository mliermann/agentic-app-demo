"""Integration tests for PooledThreadingHTTPServer, persisted rosters, concurrency, and REST API."""

from __future__ import annotations

import concurrent.futures
import io
import json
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
        cls._orig_logger = server.LOGGER
        cls._orig_max_workers = server.METRICS.max_workers
        server.STORAGE = Storage(Path(cls._tmpdir.name), backend="sqlite")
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
        with urllib.request.urlopen(self.base_url + f"/export/pdf?sid={real_sid}", timeout=10) as resp:
            pdf_bytes = resp.read()
            self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4\n"))
            self.assertTrue(pdf_bytes.rstrip().endswith(b"%%EOF"))


if __name__ == "__main__":
    unittest.main()
