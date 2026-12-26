"""Prometheus text exposition metrics and structured JSON/logfmt request logging (stdlib only)."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

DEFAULT_DURATION_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
)

EXACT_ROUTES: frozenset[str] = frozenset(
    {
        "/",
        "/health",
        "/metrics",
        "/static/style.css",
        "/favicon.ico",
        "/sheet",
        "/party",
        "/encounters",
        "/roster",
        "/spells",
        "/extensions",
        "/api",
        "/api/options",
        "/api/character",
        "/api/party",
        "/api/funnel",
        "/api/encounter",
        "/api/random_tables",
        "/api/rosters",
        "/api/spells",
        "/export/json",
        "/export/text",
        "/export/csv",
        "/export/html",
        "/export/pdf",
        "/export/spells/json",
        "/export/spells/html",
        "/export/spells/pdf",
        "/export/party/json",
        "/export/party/text",
        "/export/party/csv",
        "/export/party/html",
        "/export/party/pdf",
        "/export/funnel/json",
        "/export/funnel/html",
        "/export/funnel/pdf",
        "/export/roster/party/json",
        "/export/roster/party/text",
        "/export/roster/party/csv",
        "/export/roster/party/html",
        "/export/roster/party/pdf",
        "/export/saved_roster/json",
        "/export/saved_roster/text",
        "/export/saved_roster/csv",
        "/export/saved_roster/html",
        "/export/saved_roster/pdf",
        "/export/encounter/json",
        "/export/encounter/text",
        "/export/encounter/html",
    }
)


def _escape_label_value(val: Any) -> str:
    s = str(val)
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _format_labels(labels: dict[str, Any]) -> str:
    if not labels:
        return ""
    pairs = [f'{k}="{_escape_label_value(v)}"' for k, v in labels.items()]
    return "{" + ",".join(pairs) + "}"


def _format_float(val: float) -> str:
    if val == int(val) and abs(val) < 1e12:
        return str(int(val))
    return f"{val:.6g}"


def normalize_route_path(raw_path: str) -> str:
    """Collapse variable paths into low-cardinality route labels for Prometheus."""
    path = (raw_path or "/").split("?", 1)[0]
    if path in EXACT_ROUTES:
        return path
    if path.startswith("/assets/"):
        return "/assets/:file"
    if path.startswith("/action/"):
        return path
    return "/other"


class MetricsRegistry:
    """Thread-safe in-process registry exporting Prometheus 0.0.4 text format."""

    def __init__(self, buckets: tuple[float, ...] = DEFAULT_DURATION_BUCKETS, max_workers: int = 0) -> None:
        self._lock = threading.Lock()
        self._start_time = time.time()
        self._start_monotonic = time.monotonic()
        self._buckets = tuple(sorted(buckets))
        self.max_workers = int(max_workers)

        self._http_requests: dict[tuple[str, str, str], int] = {}
        self._http_dur_buckets: dict[tuple[str, str], list[int]] = {}
        self._http_dur_sum: dict[tuple[str, str], float] = {}
        self._http_dur_count: dict[tuple[str, str], int] = {}
        self._in_flight = 0

        self._characters_generated: dict[str, int] = {}
        self._parties_generated: dict[str, int] = {}
        self._encounters_generated: dict[str, int] = {}
        self._exports: dict[tuple[str, str], int] = {}
        self._plugin_reloads = 0

    def inc_in_flight(self) -> None:
        with self._lock:
            self._in_flight += 1

    def dec_in_flight(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)

    def observe_http_request(self, method: str, route: str, status: int, duration_seconds: float) -> None:
        meth = (method or "GET").upper()
        st = str(int(status))
        dur = max(0.0, float(duration_seconds))
        with self._lock:
            req_key = (meth, route, st)
            self._http_requests[req_key] = self._http_requests.get(req_key, 0) + 1

            dur_key = (meth, route)
            if dur_key not in self._http_dur_buckets:
                self._http_dur_buckets[dur_key] = [0] * len(self._buckets)
                self._http_dur_sum[dur_key] = 0.0
                self._http_dur_count[dur_key] = 0
            counts = self._http_dur_buckets[dur_key]
            for idx, upper in enumerate(self._buckets):
                if dur <= upper:
                    counts[idx] += 1
            self._http_dur_sum[dur_key] += dur
            self._http_dur_count[dur_key] += 1

    def inc_character_generated(self, source: str = "web") -> None:
        with self._lock:
            self._characters_generated[source] = self._characters_generated.get(source, 0) + 1

    def inc_party_generated(self, source: str = "web") -> None:
        with self._lock:
            self._parties_generated[source] = self._parties_generated.get(source, 0) + 1

    def inc_encounter_generated(self, source: str = "web") -> None:
        with self._lock:
            self._encounters_generated[source] = self._encounters_generated.get(source, 0) + 1

    def inc_export(self, kind: str, fmt: str) -> None:
        key = (str(kind), str(fmt))
        with self._lock:
            self._exports[key] = self._exports.get(key, 0) + 1

    def inc_plugin_reload(self) -> None:
        with self._lock:
            self._plugin_reloads += 1

    def render_prometheus(self, game: Any = None, storage: Any = None) -> str:
        """Render all registered counters, histograms, and live gauges in Prometheus text format."""
        lines: list[str] = []

        def header(name: str, mtype: str, help_text: str) -> None:
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {mtype}")

        with self._lock:
            http_reqs = sorted(self._http_requests.items())
            dur_keys = sorted(self._http_dur_buckets.keys())
            dur_buckets = {k: list(self._http_dur_buckets[k]) for k in dur_keys}
            dur_sum = dict(self._http_dur_sum)
            dur_count = dict(self._http_dur_count)
            in_flight = self._in_flight
            chars_gen = sorted(self._characters_generated.items())
            parties_gen = sorted(self._parties_generated.items())
            encs_gen = sorted(self._encounters_generated.items())
            exports = sorted(self._exports.items())
            reloads = self._plugin_reloads

        uptime = max(0.0, time.monotonic() - self._start_monotonic)

        header("bfrpg_http_requests_total", "counter", "Total number of HTTP requests handled.")
        for (meth, route, st), count in http_reqs:
            lines.append(f"bfrpg_http_requests_total{_format_labels({'method': meth, 'path': route, 'status': st})} {count}")

        header(
            "bfrpg_http_request_duration_seconds",
            "histogram",
            "HTTP request latency in seconds.",
        )
        for meth, route in dur_keys:
            counts = dur_buckets[(meth, route)]
            for idx, upper in enumerate(self._buckets):
                lbl = _format_labels({"method": meth, "path": route, "le": _format_float(upper)})
                lines.append(f"bfrpg_http_request_duration_seconds_bucket{lbl} {counts[idx]}")
            inf_lbl = _format_labels({"method": meth, "path": route, "le": "+Inf"})
            lines.append(f"bfrpg_http_request_duration_seconds_bucket{inf_lbl} {dur_count[(meth, route)]}")
            base_lbl = _format_labels({"method": meth, "path": route})
            lines.append(f"bfrpg_http_request_duration_seconds_sum{base_lbl} {dur_sum[(meth, route)]:.6f}")
            lines.append(f"bfrpg_http_request_duration_seconds_count{base_lbl} {dur_count[(meth, route)]}")

        header("bfrpg_http_requests_in_flight", "gauge", "Current number of in-flight HTTP requests.")
        lines.append(f"bfrpg_http_requests_in_flight {in_flight}")

        header("bfrpg_characters_generated_total", "counter", "Total characters generated by source.")
        for source, count in chars_gen:
            lines.append(f"bfrpg_characters_generated_total{_format_labels({'source': source})} {count}")

        header("bfrpg_parties_generated_total", "counter", "Total adventuring parties generated by source.")
        for source, count in parties_gen:
            lines.append(f"bfrpg_parties_generated_total{_format_labels({'source': source})} {count}")

        header("bfrpg_encounters_generated_total", "counter", "Total humanoid encounters generated by source.")
        for source, count in encs_gen:
            lines.append(f"bfrpg_encounters_generated_total{_format_labels({'source': source})} {count}")

        header("bfrpg_exports_total", "counter", "Total document exports generated by kind and format.")
        for (kind, fmt), count in exports:
            lines.append(f"bfrpg_exports_total{_format_labels({'kind': kind, 'format': fmt})} {count}")

        header("bfrpg_plugin_reloads_total", "counter", "Total number of data and plugin reloads.")
        lines.append(f"bfrpg_plugin_reloads_total {reloads}")

        if game is not None:
            plugins_meta = list(getattr(game, "plugins_meta", []) or [])
            enabled_plugins = sum(1 for p in plugins_meta if p.get("enabled"))
            load_errors = len(getattr(game, "load_errors", []) or []) + sum(
                1 for p in plugins_meta if p.get("error")
            )
            adnd_active = 1 if getattr(game, "active_hit_dice_source", None) else 0

            header("bfrpg_loaded_races", "gauge", "Number of currently loaded character races.")
            lines.append(f"bfrpg_loaded_races {len(getattr(game, 'races', {}) or {})}")

            header("bfrpg_loaded_classes", "gauge", "Number of currently loaded character classes.")
            lines.append(f"bfrpg_loaded_classes {len(getattr(game, 'classes', {}) or {})}")

            header("bfrpg_loaded_quasi_classes", "gauge", "Number of currently loaded quasi-class overlays.")
            lines.append(f"bfrpg_loaded_quasi_classes {len(getattr(game, 'quasi_classes', {}) or {})}")

            header("bfrpg_loaded_encounters", "gauge", "Number of currently loaded encounter archetypes.")
            lines.append(f"bfrpg_loaded_encounters {len(getattr(game, 'encounters', {}) or {})}")

            header("bfrpg_loaded_plugins_total", "gauge", "Total discovered plugins.")
            lines.append(f"bfrpg_loaded_plugins_total {len(plugins_meta)}")

            header("bfrpg_loaded_plugins_enabled", "gauge", "Number of currently enabled plugins.")
            lines.append(f"bfrpg_loaded_plugins_enabled {enabled_plugins}")

            header("bfrpg_data_load_errors", "gauge", "Number of active data or plugin load errors.")
            lines.append(f"bfrpg_data_load_errors {load_errors}")

            header(
                "bfrpg_adnd_hit_dice_enabled",
                "gauge",
                "Whether a hit-dice override plugin (e.g. AD&D Hit Dice Rules) is active (1=yes, 0=no).",
            )
            lines.append(f"bfrpg_adnd_hit_dice_enabled {adnd_active}")

        if self.max_workers > 0:
            header("bfrpg_http_workers_max", "gauge", "Configured maximum worker threads for HTTP request handling.")
            lines.append(f"bfrpg_http_workers_max {self.max_workers}")

        if storage is not None:
            try:
                saved_count = len(storage.list_saved_characters())
            except Exception:
                saved_count = 0
            try:
                roster_count = len(storage.list_rosters()) if hasattr(storage, "list_rosters") else 0
            except Exception:
                roster_count = 0
            header("bfrpg_saved_characters", "gauge", "Number of characters stored in persistent storage.")
            lines.append(f"bfrpg_saved_characters {saved_count}")
            header("bfrpg_saved_rosters", "gauge", "Number of named rosters stored in persistent storage.")
            lines.append(f"bfrpg_saved_rosters {roster_count}")

        header("bfrpg_process_start_time_seconds", "gauge", "Unix epoch timestamp when the server started.")
        lines.append(f"bfrpg_process_start_time_seconds {self._start_time:.3f}")

        header("bfrpg_process_uptime_seconds", "gauge", "Process uptime in seconds.")
        lines.append(f"bfrpg_process_uptime_seconds {uptime:.3f}")

        return "\n".join(lines) + "\n"


class _StructuredFormatter(logging.Formatter):
    """Formats log records as single-line JSON (default) or logfmt suitable for log scrapers."""

    def __init__(self, fmt_mode: str = "json") -> None:
        super().__init__()
        self.fmt_mode = (fmt_mode or "json").strip().lower()

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", "log"),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update(fields)
        msg = record.getMessage()
        if msg and "msg" not in payload:
            payload["msg"] = msg

        if self.fmt_mode == "logfmt":
            parts: list[str] = []
            for k, v in payload.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    parts.append(f"{k}={v}")
                else:
                    s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
                    if " " in s or "=" in s or '"' in s or s == "":
                        parts.append(f'{k}="{s}"')
                    else:
                        parts.append(f"{k}={s}")
            return " ".join(parts)

        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def configure_logger(
    name: str = "bfrpg.server",
    fmt_mode: str | None = None,
    level: str | None = None,
    stream: Any = None,
) -> logging.Logger:
    """Configure a single-line structured logger (JSON or logfmt) writing to stdout."""
    chosen_fmt = (fmt_mode or os.environ.get("LOG_FORMAT", "json")).strip().lower()
    if chosen_fmt not in ("json", "logfmt"):
        chosen_fmt = "json"
    chosen_level = (level or os.environ.get("LOG_LEVEL", "INFO")).strip().upper()

    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, chosen_level, logging.INFO))
    logger.propagate = False
    logger.handlers.clear()

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(_StructuredFormatter(chosen_fmt))
    logger.addHandler(handler)
    return logger


def log_event(
    logger: logging.Logger,
    event: str,
    level: int = logging.INFO,
    msg: str = "",
    **fields: Any,
) -> None:
    """Emit a structured event log record."""
    logger.log(level, msg, extra={"event": event, "fields": fields})
