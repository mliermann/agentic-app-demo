"""Unit and integration tests for Prometheus /metrics exposition and structured logging."""

from __future__ import annotations

import io
import json
import logging
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import server
from bfrpg.metrics import (
    PROMETHEUS_CONTENT_TYPE,
    MetricsRegistry,
    configure_logger,
    log_event,
    normalize_route_path,
)
from bfrpg.storage import Storage


class TestMetricsRegistry(unittest.TestCase):
    def test_normalize_route_path_prevents_cardinality_explosion(self) -> None:
        self.assertEqual(normalize_route_path("/api/character?level=3"), "/api/character")
        self.assertEqual(normalize_route_path("/metrics"), "/metrics")
        self.assertEqual(normalize_route_path("/export/party/html"), "/export/party/html")
        self.assertEqual(normalize_route_path("/assets/portrait_123.png"), "/assets/:file")
        self.assertEqual(normalize_route_path("/action/new"), "/action/new")
        self.assertEqual(normalize_route_path("/some/unknown/id/999"), "/other")

    def test_prometheus_text_format_counters_histograms_and_gauges(self) -> None:
        reg = MetricsRegistry(buckets=(0.01, 0.1))
        reg.observe_http_request("GET", "/api/character", 200, 0.004)
        reg.observe_http_request("GET", "/api/character", 200, 0.05)
        reg.inc_character_generated("api")
        reg.inc_party_generated("web")
        reg.inc_encounter_generated("api")
        reg.inc_export("character", "json")
        reg.inc_plugin_reload()

        class MockGame:
            races = {1: {}, 2: {}, 3: {}, 4: {}}
            classes = {i: {} for i in range(15)}
            encounters = {i: {} for i in range(19)}
            registry = type("Reg", (), {"plugins_meta": [1] * 13})()
            enabled_plugin_ids = set()

        text = reg.render_prometheus(game=MockGame())
        self.assertIn("# TYPE bfrpg_http_requests_total counter", text)
        self.assertIn('bfrpg_http_requests_total{method="GET",path="/api/character",status="200"} 2', text)
        self.assertIn("# TYPE bfrpg_http_request_duration_seconds histogram", text)
        self.assertIn('bfrpg_http_request_duration_seconds_bucket{method="GET",path="/api/character",le="0.01"} 1', text)
        self.assertIn('bfrpg_http_request_duration_seconds_bucket{method="GET",path="/api/character",le="0.1"} 2', text)
        self.assertIn('bfrpg_http_request_duration_seconds_bucket{method="GET",path="/api/character",le="+Inf"} 2', text)
        self.assertIn('bfrpg_http_request_duration_seconds_count{method="GET",path="/api/character"} 2', text)
        self.assertIn('bfrpg_characters_generated_total{source="api"} 1', text)
        self.assertIn('bfrpg_parties_generated_total{source="web"} 1', text)
        self.assertIn('bfrpg_encounters_generated_total{source="api"} 1', text)
        self.assertIn('bfrpg_exports_total{kind="character",format="json"} 1', text)
        self.assertIn("bfrpg_plugin_reloads_total 1", text)
        self.assertIn("# TYPE bfrpg_loaded_classes gauge", text)
        self.assertIn("bfrpg_adnd_hit_dice_enabled 0", text)
        self.assertTrue(text.endswith("\n"))


class TestStructuredLogging(unittest.TestCase):
    def test_json_format_emits_valid_single_line_json(self) -> None:
        buf = io.StringIO()
        logger = configure_logger("bfrpg.test.json", fmt_mode="json", level="INFO", stream=buf)
        log_event(logger, "http_request", method="GET", path="/metrics", status=200, duration_ms=1.25)
        lines = buf.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["event"], "http_request")
        self.assertEqual(record["method"], "GET")
        self.assertEqual(record["status"], 200)
        self.assertEqual(record["duration_ms"], 1.25)
        self.assertTrue(record["ts"].endswith("Z"))

    def test_logfmt_format_escapes_spaces_and_quotes(self) -> None:
        buf = io.StringIO()
        logger = configure_logger("bfrpg.test.logfmt", fmt_mode="logfmt", level="INFO", stream=buf)
        log_event(logger, "http_request", level=logging.WARNING, path="/bad", status=404, user_agent="Test Agent/1.0")
        line = buf.getvalue().strip()
        self.assertIn("event=http_request", line)
        self.assertIn("level=WARNING", line)
        self.assertIn("status=404", line)
        self.assertIn('user_agent="Test Agent/1.0"', line)


class TestMetricsEndpointIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls._orig_storage = server.STORAGE
        cls._orig_metrics = server.METRICS
        cls._orig_logger = server.LOGGER
        cls._log_buf = io.StringIO()

        server.STORAGE = Storage(Path(cls._tmpdir.name))
        server.METRICS = MetricsRegistry()
        server.LOGGER = configure_logger("bfrpg.test.server", fmt_mode="json", level="INFO", stream=cls._log_buf)

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FolioHandler)
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls._thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.STORAGE = cls._orig_storage
        server.METRICS = cls._orig_metrics
        server.LOGGER = cls._orig_logger
        cls._tmpdir.cleanup()

    def test_metrics_endpoint_and_structured_request_logs(self) -> None:
        with urllib.request.urlopen(self.base_url + "/api/character?level=2&seed=1", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
        with urllib.request.urlopen(self.base_url + "/export/json", timeout=10) as resp:
            self.assertEqual(resp.status, 200)

        with urllib.request.urlopen(self.base_url + "/metrics", timeout=10) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Content-Type"), PROMETHEUS_CONTENT_TYPE)
            body = resp.read().decode("utf-8")

        self.assertIn('bfrpg_http_requests_total{method="GET",path="/api/character",status="200"} 1', body)
        self.assertIn('bfrpg_characters_generated_total{source="api"} 1', body)
        self.assertIn('bfrpg_exports_total{kind="character",format="json"} 1', body)
        self.assertIn("bfrpg_loaded_races ", body)
        self.assertIn("bfrpg_saved_characters 0", body)

        log_lines = [json.loads(line) for line in self._log_buf.getvalue().strip().splitlines()]
        paths = [entry["path"] for entry in log_lines if entry.get("event") == "http_request"]
        self.assertIn("/api/character", paths)
        self.assertIn("/export/json", paths)
        self.assertIn("/metrics", paths)


if __name__ == "__main__":
    unittest.main()
