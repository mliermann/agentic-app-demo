#!/usr/bin/env python3
"""Basic Fantasy Folio — standalone pure-Python HTTP server (zero pip, zero Node, zero JS).

Usage:
    python3 server.py [--host 0.0.0.0] [--port 3000]
"""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import os
import random
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from email import policy as email_policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from bfrpg.data_loader import GameData
from bfrpg.encounters import CATEGORY_LABELS, SCALE_LABELS, TERRAIN_LABELS, generate_encounter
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
from bfrpg.magic_items import roll_magic_items
from bfrpg.metrics import (
    PROMETHEUS_CONTENT_TYPE,
    MetricsRegistry,
    configure_logger,
    log_event,
    normalize_route_path,
)
from bfrpg.party import DEFAULT_ROLE_RATIO, ROLE_ORDER, build_party_from_members, generate_party
from bfrpg.pdf import export_character_pdf, export_funnel_squad_pdf, export_party_pdf, export_spells_pdf
from bfrpg.plugins import (
    invoke_background_roller,
    is_roller_eligible,
    read_enabled_plugins,
    write_enabled_plugins,
)
from bfrpg.random_tables import RandomTableHandler
from bfrpg.rules import (
    ABILITY_KEYS,
    ability_mod,
    advance_character_level,
    apply_house_rules,
    apply_starter_pack,
    auto_assign_for_class,
    build_funnel_bundle,
    calculate_hp,
    check_equipment_restrictions,
    compute_sheet,
    create_default_character,
    create_random_character,
    effective_hit_die,
    generate_character_followers,
    generate_character_retainers,
    generate_random_name,
    graduate_funnel_character,
    resolve_house_rules,
    retinue_eligibility,
    revert_character_level,
    roll_ability_set,
    roll_hit_points,
    roll_single_hp_die,
    roll_starting_gold,
    validate_quasi_class,
    validate_race_class,
)
from bfrpg.storage import Storage
from bfrpg.styles import CSS
from bfrpg.templates import (
    render_encounter_print_html,
    render_encounters_page,
    render_extensions_page,
    render_funnel_print_html,
    render_generator_page,
    render_party_page,
    render_party_print_html,
    render_roster_page,
    render_sheet_page,
    render_spell_list_print_html,
    render_spells_page,
)

ROOT_DIR = Path(__file__).resolve().parent
ASSETS_DIR = ROOT_DIR / "src" / "assets" / "images"

DEFAULT_WORKERS = max(32, min(128, (os.cpu_count() or 2) * 16))
MAX_WORKERS = max(4, min(256, int(os.environ.get("BFRPG_MAX_WORKERS", str(DEFAULT_WORKERS)))))
LISTEN_BACKLOG = max(32, min(1024, int(os.environ.get("BFRPG_LISTEN_BACKLOG", "256"))))

DATA_DIR = Path(os.environ.get("BFRPG_DATA_DIR") or (ROOT_DIR / "data"))
STORAGE_DIR = Path(os.environ.get("BFRPG_STORAGE_DIR") or DATA_DIR)
STORAGE_BACKEND = os.environ.get("BFRPG_STORAGE_BACKEND", "json")

GAME = GameData(ROOT_DIR, data_dir=DATA_DIR, storage_dir=STORAGE_DIR)
STORAGE = Storage(STORAGE_DIR, backend=STORAGE_BACKEND)
METRICS = MetricsRegistry(max_workers=MAX_WORKERS)
LOGGER = configure_logger("bfrpg.server")
PLUGIN_CONFIG_LOCK = threading.RLock()


class PooledThreadingHTTPServer(HTTPServer):
    """HTTPServer backed by a bounded ThreadPoolExecutor and larger accept backlog."""

    allow_reuse_address = True
    request_queue_size = LISTEN_BACKLOG
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        max_workers: int = MAX_WORKERS,
    ) -> None:
        self.max_workers = max(4, int(max_workers))
        self._executor = ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix="bfrpg-http",
        )
        super().__init__(server_address, RequestHandlerClass)

    def process_request(self, request: Any, client_address: Any) -> None:
        self._executor.submit(self._worker_handle, request, client_address)

    def _worker_handle(self, request: Any, client_address: Any) -> None:
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)

    def server_close(self) -> None:
        try:
            super().server_close()
        finally:
            self._executor.shutdown(wait=False, cancel_futures=True)


def clamp_int(val: Any, low: int, high: int, fallback: int) -> int:
    try:
        return max(low, min(high, int(val)))
    except (TypeError, ValueError):
        return fallback


class FolioHandler(BaseHTTPRequestHandler):
    server_version = "BasicFantasyFolio/1.2"
    timeout = 30

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Handled by structured JSON/logfmt logger in _dispatch_with_observability
        pass

    def _send(
        self,
        body: bytes | str,
        content_type: str = "text/html; charset=utf-8",
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self._req_status = status
        self._req_bytes = len(data)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str) -> None:
        self._req_status = 303
        self._req_bytes = 0
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _dispatch_with_observability(self, method: str, handler_fn: Any) -> None:
        raw_path, _ = self._parse_qs()
        route = normalize_route_path(raw_path)
        self._req_status = 200
        self._req_bytes = 0
        METRICS.inc_in_flight()
        start = time.monotonic()
        exc_msg = ""
        try:
            handler_fn()
        except Exception as exc:
            exc_msg = f"{type(exc).__name__}: {exc}"
            self._req_status = 500
            self._req_bytes = 0
            try:
                self._send_json({"error": "Internal server error"}, status=500)
            except Exception:
                pass
        finally:
            duration = max(0.0, time.monotonic() - start)
            METRICS.dec_in_flight()
            METRICS.observe_http_request(method, route, self._req_status, duration)
            level = (
                logging.ERROR
                if self._req_status >= 500
                else (logging.WARNING if self._req_status >= 400 else logging.INFO)
            )
            fields: dict[str, Any] = {
                "method": method,
                "path": raw_path,
                "route": route,
                "status": self._req_status,
                "duration_ms": round(duration * 1000.0, 2),
                "response_bytes": self._req_bytes,
                "client_ip": self.client_address[0] if self.client_address else "",
                "user_agent": self.headers.get("User-Agent", ""),
            }
            if exc_msg:
                fields["error"] = exc_msg
            log_event(LOGGER, "http_request", level=level, **fields)

    def _parse_qs(self) -> tuple[str, dict[str, list[str]]]:
        parsed = urllib.parse.urlparse(self.path)
        return parsed.path, urllib.parse.parse_qs(parsed.query, keep_blank_values=True)

    def _read_form(self) -> dict[str, list[str]]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 1_000_000:
            return {}
        raw_bytes = self.rfile.read(length)
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" in content_type.lower():
            return self._parse_multipart_form(content_type, raw_bytes)
        raw = raw_bytes.decode("utf-8", errors="replace")
        return urllib.parse.parse_qs(raw, keep_blank_values=True)

    @staticmethod
    def _parse_multipart_form(content_type: str, body: bytes) -> dict[str, list[str]]:
        """Parse multipart/form-data using stdlib email parser (no deprecated cgi module)."""
        result: dict[str, list[str]] = {}
        mime_head = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        try:
            msg = BytesParser(policy=email_policy.default).parsebytes(mime_head + body)
        except Exception:
            return result
        if not msg.is_multipart():
            return result
        for part in msg.iter_parts():
            name = part.get_param("name", header="Content-Disposition")
            if not name:
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                text_val = ""
            else:
                text_val = payload.decode("utf-8", errors="replace")
            result.setdefault(str(name), []).append(text_val)
            filename = part.get_filename()
            if filename:
                result.setdefault(f"{name}__filename", []).append(str(filename))
        return result

    def _first(self, form: dict[str, list[str]], key: str, default: str = "") -> str:
        vals = form.get(key)
        return vals[0] if vals else default

    def _get_or_create_session(self, qs: dict[str, list[str]]) -> tuple[str, dict[str, Any], bool]:
        sid = self._first(qs, "sid", "")
        if sid:
            char = STORAGE.get_session(sid)
            if char is not None:
                return sid, char, False
        sid = STORAGE.new_sid()
        char = create_default_character(GAME)
        STORAGE.save_session(sid, char)
        METRICS.inc_character_generated("default_session")
        return sid, char, True

    def _get_or_create_party(self, sid: str) -> dict[str, Any]:
        party = STORAGE.get_party(sid)
        if party is not None and party.get("members"):
            return party
        party = generate_party(GAME, size=5, min_level=1, max_level=3, method="4d6_drop_lowest")
        STORAGE.save_party(sid, party)
        return party

    def _get_or_create_funnel(self, sid: str) -> dict[str, Any]:
        funnel = STORAGE.get_funnel(sid)
        if funnel is not None and funnel.get("members"):
            return funnel
        funnel = build_funnel_bundle(GAME, count=4, method="3d6_order")
        STORAGE.save_funnel(sid, funnel)
        return funnel

    def _get_or_create_encounter(self, sid: str) -> dict[str, Any]:
        enc = STORAGE.get_encounter(sid)
        if enc is not None and enc.get("units") is not None:
            return enc
        enc = generate_encounter(GAME, category="any", terrain="road", scale="standard")
        STORAGE.save_encounter(sid, enc)
        return enc

    def _extract_notice(self, qs: dict[str, list[str]]) -> tuple[str, str] | None:
        msg = self._first(qs, "msg", "")
        if not msg:
            return None
        kind = self._first(qs, "kind", "info")
        if kind not in ("info", "ok", "warn"):
            kind = "info"
        return (kind, msg)

    def _redir_with_notice(self, path: str, sid: str, msg: str, kind: str = "ok", anchor: str = "") -> None:
        q = urllib.parse.urlencode({"sid": sid, "msg": msg, "kind": kind})
        self._redirect(f"{path}?{q}{anchor}")

    def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        self._send(
            json.dumps(payload, indent=2) + "\n",
            "application/json; charset=utf-8",
            status=status,
        )

    def _read_json_body(self) -> tuple[dict[str, Any] | None, str | None]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}, None
        if length > 200_000:
            return None, "Request body too large."
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            return None, f"Invalid JSON body: {exc}"
        if not isinstance(data, dict):
            return None, "JSON body must be an object."
        return data, None

    def _parse_bool(self, val: Any, default: bool = True) -> bool:
        if val is None or val == "":
            return default
        if isinstance(val, bool):
            return val
        s = str(val).strip().lower()
        if s in ("1", "true", "yes", "on"):
            return True
        if s in ("0", "false", "no", "off"):
            return False
        return default

    def _resolve_retinue_sheet(self, qs: dict[str, list[str]], char: dict[str, Any] | None = None) -> bool:
        if "retinue_sheet" in qs:
            return self._parse_bool(self._first(qs, "retinue_sheet", ""), default=True)
        if "include_retinue_sheet" in qs:
            return self._parse_bool(self._first(qs, "include_retinue_sheet", ""), default=True)
        if self._first(qs, "retinue_option", "") == "1":
            return False
        if char is not None and "include_retinue_sheet" in char:
            return bool(char["include_retinue_sheet"])
        return True

    def _resolve_print_mode(self, qs: dict[str, list[str]]) -> str:
        pm = self._first(qs, "print_mode", "").strip().lower()
        if pm in ("ink_saver", "ink-saver", "inksaver"):
            return "ink_saver"
        if self._parse_bool(self._first(qs, "ink_saver", ""), default=False):
            return "ink_saver"
        return "standard"

    def _parse_api_house_rules(self, params: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        overrides: dict[str, Any] = {}
        for key in (
            "max_hp_first",
            "reroll_hp_1s",
            "wis_mental_saves",
            "strict_rules",
            "include_coin_weight",
            "show_descending_ac",
        ):
            val = params.get(key)
            if key == "show_descending_ac" and val is None:
                val = params.get("show_dac")
            if val not in (None, ""):
                overrides[key] = self._parse_bool(val, default=False)

        raw_enc = params.get("encumbrance_mode")
        if raw_enc not in (None, ""):
            enc_s = str(raw_enc).strip().lower()
            if enc_s not in ("weight", "slots"):
                return None, {
                    "error": f"Invalid encumbrance_mode '{raw_enc}'.",
                    "valid_encumbrance_modes": ["weight", "slots"],
                }
            overrides["encumbrance_mode"] = enc_s

        raw_dac = params.get("dac_base")
        if raw_dac not in (None, ""):
            try:
                dac_i = int(raw_dac)
            except (TypeError, ValueError):
                dac_i = -1
            if dac_i not in (19, 20):
                return None, {
                    "error": f"Invalid dac_base '{raw_dac}'.",
                    "valid_dac_bases": [19, 20],
                }
            overrides["dac_base"] = dac_i

        return resolve_house_rules(None, GAME, overrides=overrides), None

    def _build_api_character_response(self, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        valid_methods = {m["id"] for m in GAME.rules.get("roll_methods", []) if m["id"] != "manual"}
        raw_method = str(params.get("roll_method") or params.get("method") or "4d6_drop_lowest").strip()
        if raw_method not in valid_methods:
            return 400, {
                "error": f"Invalid roll_method '{raw_method}'.",
                "valid_roll_methods": sorted(valid_methods),
            }

        raw_race = str(params.get("race_id") or params.get("race") or "").strip().lower()
        forced_race = None
        if raw_race:
            if raw_race not in GAME.races:
                return 400, {
                    "error": f"Unknown race_id '{raw_race}'.",
                    "valid_races": sorted(GAME.races.keys()),
                }
            forced_race = raw_race

        raw_class = str(params.get("class_id") or params.get("class") or "").strip().lower()
        allowed_classes = None
        if raw_class:
            if raw_class not in GAME.classes:
                return 400, {
                    "error": f"Unknown class_id '{raw_class}'.",
                    "valid_classes": sorted(GAME.classes.keys()),
                }
            allowed_classes = [raw_class]

        hr, hr_err = self._parse_api_house_rules(params)
        if hr_err is not None or hr is None:
            return 400, hr_err or {"error": "Invalid house rules."}

        level = clamp_int(params.get("level", 1), 0, 20, 1)
        include_magic = self._parse_bool(
            params.get("include_magic_items", params.get("magic_items")), default=True
        )
        raw_chance = params.get("magic_chance_pct")
        chance_override = (
            clamp_int(raw_chance, 0, 100, 0)
            if raw_chance not in (None, "")
            else None
        )
        include_retainers = self._parse_bool(params.get("include_retainers"), default=False)
        raw_ret_cnt = params.get("retainer_count")
        ret_cnt_override = (
            clamp_int(raw_ret_cnt, 1, 7, 1)
            if raw_ret_cnt not in (None, "")
            else None
        )
        opt_plugins: set[str] = set()
        if self._parse_bool(params.get("include_familiar"), default=False):
            opt_plugins.add("class_familiars")
        raw_opt = params.get("include_optional_plugins")
        if isinstance(raw_opt, str) and raw_opt.strip():
            opt_plugins.update(p.strip() for p in raw_opt.split(",") if p.strip())
        elif isinstance(raw_opt, list):
            opt_plugins.update(str(p).strip() for p in raw_opt if str(p).strip())

        seed_val = params.get("seed")
        if seed_val not in (None, ""):
            try:
                rng = random.Random(int(seed_val))
            except (TypeError, ValueError):
                rng = random.Random(str(seed_val))
        else:
            rng = random.Random()

        raw_qc = str(params.get("quasi_class_id") or params.get("quasi_class") or "").strip().lower()
        selected_qc: dict[str, Any] | None = None
        if raw_qc:
            if raw_qc not in GAME.quasi_classes:
                return 400, {
                    "error": f"Unknown quasi_class_id '{raw_qc}'.",
                    "valid_quasi_classes": sorted(GAME.quasi_classes.keys()),
                }
            if level == 0:
                return 400, {
                    "error": "Quasi-classes cannot be applied to Level-0 Peons (select post-graduation).",
                }
            selected_qc = GAME.quasi_classes[raw_qc]

        char = create_random_character(
            GAME,
            rng=rng,
            method=raw_method,
            level=level,
            allowed_class_ids=allowed_classes,
            forced_race_id=forced_race,
            include_magic_items=include_magic,
            magic_chance_override_pct=chance_override,
            include_retainers=include_retainers,
            retainer_count=ret_cnt_override,
            include_optional_plugins=opt_plugins or None,
            house_rules=hr,
        )
        if selected_qc is not None:
            qc_elig = validate_quasi_class(
                char,
                GAME.classes[char["class_id"]],
                selected_qc,
                strict_rules=bool(hr["strict_rules"]),
            )
            if not qc_elig["valid"]:
                return 400, {
                    "error": "Quasi-class ineligible under strict rules: " + "; ".join(qc_elig["issues"]),
                    "issues": qc_elig["issues"],
                }
            char["quasi_class_id"] = selected_qc["id"]

        s = compute_sheet(char, GAME)
        return 200, {
            "system": "Basic Fantasy RPG",
            "character": char,
            "computed": {
                "is_peon": bool(s.get("is_peon")),
                "race": s["race"]["name"],
                "class": s["cls"]["name"],
                "class_display_name": s["class_display_name"],
                "quasi_class_id": s["quasi_class_id"],
                "quasi_class_name": s["quasi_class_name"],
                "quasi_class_features": s["quasi_class_features"],
                "level": s["level"],
                "hp": s["hp"],
                "hit_die": s["hd_label"],
                "ac": s["ac"],
                "ac_vs_large": s["ac_vs_large"],
                "ac_desc": s["ac_desc"],
                "ac_desc_vs_large": s["ac_desc_vs_large"],
                "show_descending_ac": s["show_descending_ac"],
                "base_attack_bonus": s["base_ab"],
                "melee_attack_bonus": s["melee_ab"],
                "ranged_attack_bonus": s["ranged_ab"],
                "initiative_modifier": s["initiative_mod"],
                "movement_ft": s["move_ft"],
                "encumbrance": s["enc_tier"],
                "encumbrance_mode": s["encumbrance_mode"],
                "total_weight_lbs": s["total_weight"],
                "coin_weight_lbs": s["coin_weight"],
                "total_slots": s["total_slots"],
                "slots_light": s["slots_light"],
                "slots_heavy": s["slots_heavy"],
                "remaining_gp": s["remaining_gp"],
                "xp_adjustment_pct": s["xp_pct"],
                "xp_for_next_level": s["xp_next"],
                "base_xp_for_next_level": s["base_xp_next"],
                "xp_surcharge_pct": s["xp_surcharge_pct"],
                "ability_scores": s["scores"],
                "ability_modifiers": s["mods"],
                "saving_throws": s["saves"],
                "languages": s["languages"],
                "thief_skills": s["thief_skills"],
                "turn_undead": s["turn_undead"],
                "spell_slots": s["spell_slots"],
                "cantrip_slots": s["cantrip_slots"],
                "cantrips_known": s["cantrips_known"],
                "secondary_skills": s["secondary_skills"],
                "magic_items": s["magic_items"],
                "magic_item_chance_pct": s["magic_item_chance_pct"],
                "magic_item_roll": char.get("magic_item_roll", {}),
                "retainer_eligible": s["retainer_eligible"],
                "max_retainers": s["retainers"],
                "max_retainer_level": s["max_retainer_level"],
                "loyalty": s["loyalty"],
                "retainers": s["retinue_retainers"],
                "follower_eligible": s["follower_eligible"],
                "followers": s["retinue_followers"],
                "house_rules": s["house_rules"],
                "progression_log": char.get("progression_log", []),
                "plugin_notes": s["plugin_notes"],
            },
        }

    def _build_api_funnel_response(self, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        valid_methods = {m["id"] for m in GAME.rules.get("roll_methods", []) if m["id"] != "manual"}
        raw_method = str(params.get("roll_method") or params.get("method") or "3d6_order").strip()
        if raw_method not in valid_methods:
            return 400, {
                "error": f"Invalid roll_method '{raw_method}'.",
                "valid_roll_methods": sorted(valid_methods),
            }

        count = clamp_int(params.get("count", params.get("size", 4)), 1, 10, 4)
        seed_val = params.get("seed")
        if seed_val not in (None, ""):
            try:
                rng = random.Random(int(seed_val))
            except (TypeError, ValueError):
                rng = random.Random(str(seed_val))
        else:
            rng = random.Random()

        hr, hr_err = self._parse_api_house_rules(params)
        if hr_err is not None or hr is None:
            return 400, hr_err or {"error": "Invalid house rules."}

        funnel = build_funnel_bundle(
            GAME,
            count=count,
            method=raw_method,
            house_rules=hr,
            rng=rng,
        )
        members_out = []
        for m in funnel["members"]:
            s = compute_sheet(m, GAME)
            occ_data = (m.get("plugin_data") or {}).get("funnel_occupations") or {}
            members_out.append(
                {
                    "character": m,
                    "computed": {
                        "name": s["name"],
                        "is_peon": bool(s.get("is_peon")),
                        "race": s["race"]["name"],
                        "class": s["cls"]["name"],
                        "level": s["level"],
                        "hp": s["hp"],
                        "hit_die": s["hd_label"],
                        "ac": s["ac"],
                        "ac_desc": s["ac_desc"],
                        "show_descending_ac": s["show_descending_ac"],
                        "base_attack_bonus": s["base_ab"],
                        "melee_attack_bonus": s["melee_ab"],
                        "ranged_attack_bonus": s["ranged_ab"],
                        "movement_ft": s["move_ft"],
                        "ability_scores": s["scores"],
                        "ability_modifiers": s["mods"],
                        "saving_throws": s["saves"],
                        "languages": s["languages"],
                        "occupation": occ_data.get("occupation_and_weapon", ""),
                        "trade_gear": occ_data.get("trade_gear", ""),
                        "pocket_change": occ_data.get("pocket_change", ""),
                        "plugin_notes": s["plugin_notes"],
                    },
                }
            )
        return 200, {
            "system": "Basic Fantasy RPG",
            "mode": "funnel",
            "count": funnel["count"],
            "roll_method": funnel["roll_method"],
            "house_rules": funnel["house_rules"],
            "generated_at": funnel["generated_at"],
            "members": members_out,
        }

    def _build_api_party_response(self, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        valid_methods = {m["id"] for m in GAME.rules.get("roll_methods", []) if m["id"] != "manual"}
        raw_method = str(params.get("roll_method") or params.get("method") or "4d6_drop_lowest").strip()
        if raw_method not in valid_methods:
            return 400, {
                "error": f"Invalid roll_method '{raw_method}'.",
                "valid_roll_methods": sorted(valid_methods),
            }

        size = clamp_int(params.get("size", params.get("party_size", 5)), 3, 10, 5)
        min_level = clamp_int(params.get("min_level", 1), 1, 20, 1)
        max_level = clamp_int(params.get("max_level", 3), 1, 20, 3)

        role_ratio: dict[str, int] | None = None
        raw_ratio = params.get("role_ratio", params.get("ratio"))
        if raw_ratio not in (None, ""):
            if isinstance(raw_ratio, dict):
                try:
                    role_ratio = {
                        r: max(0, min(20, int(raw_ratio.get(r, 0))))
                        for r in ROLE_ORDER
                    }
                except (TypeError, ValueError):
                    return 400, {"error": "Invalid role_ratio object; values must be integers 0-20."}
            elif isinstance(raw_ratio, str):
                parts = [p.strip() for p in raw_ratio.replace("/", ":").replace(",", ":").split(":")]
                if len(parts) != 3:
                    return 400, {"error": "Invalid role_ratio format; expected 'fighter:spellcaster:specialist' (e.g. '4:2:1')."}
                try:
                    role_ratio = {
                        role: max(0, min(20, int(parts[idx])))
                        for idx, role in enumerate(ROLE_ORDER)
                    }
                except ValueError:
                    return 400, {"error": "Invalid role_ratio format; weights must be integers 0-20."}
            else:
                return 400, {"error": "Invalid role_ratio; expected string 'f:c:s' or object."}
        elif any(
            k in params
            for k in ("ratio_fighter", "fighter_ratio", "ratio_spellcaster", "spellcaster_ratio", "ratio_specialist", "specialist_ratio")
        ):
            try:
                role_ratio = {
                    "fighter": max(0, min(20, int(params.get("ratio_fighter", params.get("fighter_ratio", DEFAULT_ROLE_RATIO["fighter"]))))),
                    "spellcaster": max(0, min(20, int(params.get("ratio_spellcaster", params.get("spellcaster_ratio", DEFAULT_ROLE_RATIO["spellcaster"]))))),
                    "specialist": max(0, min(20, int(params.get("ratio_specialist", params.get("specialist_ratio", DEFAULT_ROLE_RATIO["specialist"]))))),
                }
            except (TypeError, ValueError):
                return 400, {"error": "Invalid role ratio weights; must be integers 0-20."}
        if role_ratio is not None and sum(role_ratio.values()) <= 0:
            return 400, {"error": "Invalid role_ratio; at least one role weight must be greater than 0."}

        include_magic = self._parse_bool(
            params.get("include_magic_items", params.get("magic_items")), default=True
        )
        seed_val = params.get("seed")
        if seed_val not in (None, ""):
            try:
                rng = random.Random(int(seed_val))
            except (TypeError, ValueError):
                rng = random.Random(str(seed_val))
        else:
            rng = random.Random()

        hr, hr_err = self._parse_api_house_rules(params)
        if hr_err is not None or hr is None:
            return 400, hr_err or {"error": "Invalid house rules."}

        party = generate_party(
            GAME,
            size=size,
            min_level=min_level,
            max_level=max_level,
            method=raw_method,
            include_magic_items=include_magic,
            house_rules=hr,
            role_ratio=role_ratio,
            rng=rng,
        )
        members_out = []
        sheets = []
        for m in party["members"]:
            s = compute_sheet(m, GAME)
            sheets.append(s)
            members_out.append(
                {
                    "character": m,
                    "computed": {
                        "race": s["race"]["name"],
                        "class": s["cls"]["name"],
                        "role": m.get("party_role", ""),
                        "level": s["level"],
                        "hp": s["hp"],
                        "hit_die": s["hd_label"],
                        "ac": s["ac"],
                        "ac_vs_large": s["ac_vs_large"],
                        "ac_desc": s["ac_desc"],
                        "show_descending_ac": s["show_descending_ac"],
                        "melee_attack_bonus": s["melee_ab"],
                        "ranged_attack_bonus": s["ranged_ab"],
                        "movement_ft": s["move_ft"],
                        "encumbrance": s["enc_tier"],
                        "encumbrance_mode": s["encumbrance_mode"],
                        "total_weight_lbs": s["total_weight"],
                        "coin_weight_lbs": s["coin_weight"],
                        "total_slots": s["total_slots"],
                        "ability_scores": s["scores"],
                        "ability_modifiers": s["mods"],
                        "saving_throws": s["saves"],
                        "languages": s["languages"],
                        "thief_skills": s["thief_skills"],
                        "turn_undead": s["turn_undead"],
                        "spell_slots": s["spell_slots"],
                        "magic_items": s["magic_items"],
                        "magic_item_chance_pct": s["magic_item_chance_pct"],
                        "house_rules": s["house_rules"],
                        "plugin_notes": s["plugin_notes"],
                    },
                }
            )
        total_hp = sum(s["hp"] for s in sheets)
        n = len(sheets)
        return 200, {
            "system": "Basic Fantasy RPG",
            "party": {
                "id": party["id"],
                "name": party["name"],
                "size": party["size"],
                "min_level": party["min_level"],
                "max_level": party["max_level"],
                "roll_method": party["roll_method"],
                "role_ratio": party.get("role_ratio", DEFAULT_ROLE_RATIO),
                "counts": party["counts"],
                "percentages": party["percentages"],
                "house_rules": party.get("house_rules", hr),
                "generated_at": party["generated_at"],
            },
            "summary": {
                "total_hp": total_hp,
                "average_hp": round(total_hp / n, 1) if n else 0,
                "average_ac": round(sum(s["ac"] for s in sheets) / n, 1) if n else 0,
                "total_remaining_gp": round(sum(s["remaining_gp"] for s in sheets), 1),
                "total_weight_lbs": round(sum(s["total_weight"] for s in sheets), 1),
                "total_magic_items": sum(len(s["magic_items"]) for s in sheets),
                "languages": sorted({l for s in sheets for l in s["languages"]}),
            },
            "members": members_out,
        }

    def _build_api_encounter_response(self, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        raw_cat = str(params.get("category") or "any").strip().lower()
        if raw_cat not in CATEGORY_LABELS:
            return 400, {
                "error": f"Invalid category '{raw_cat}'.",
                "valid_categories": list(CATEGORY_LABELS.keys()),
            }
        raw_terr = str(params.get("terrain") or "any").strip().lower()
        if raw_terr not in TERRAIN_LABELS:
            return 400, {
                "error": f"Invalid terrain '{raw_terr}'.",
                "valid_terrains": list(TERRAIN_LABELS.keys()),
            }
        raw_scale = str(params.get("scale") or "standard").strip().lower()
        if raw_scale not in SCALE_LABELS:
            return 400, {
                "error": f"Invalid scale '{raw_scale}'.",
                "valid_scales": list(SCALE_LABELS.keys()),
            }
        raw_id = str(params.get("encounter_id") or params.get("type") or "").strip().lower()
        if raw_id in ("", "random"):
            forced_id = None
        elif raw_id not in GAME.encounters:
            return 400, {
                "error": f"Unknown encounter_id '{raw_id}'.",
                "valid_encounters": sorted(GAME.encounters.keys()),
            }
        else:
            forced_id = raw_id

        include_magic = self._parse_bool(
            params.get("include_magic_items", params.get("magic_items")), default=True
        )
        seed_val = params.get("seed")
        if seed_val not in (None, ""):
            try:
                rng = random.Random(int(seed_val))
            except (TypeError, ValueError):
                rng = random.Random(str(seed_val))
        else:
            rng = random.Random()

        enc = generate_encounter(
            GAME,
            encounter_id=forced_id,
            category=raw_cat,
            terrain=raw_terr,
            scale=raw_scale,
            include_magic_items=include_magic,
            rng=rng,
        )
        return 200, {"system": "Basic Fantasy RPG", "encounter": enc}

    def _build_api_random_tables_response(
        self, params: dict[str, Any], force_roll: bool = False
    ) -> tuple[int, dict[str, Any]]:
        tables_catalog = [
            {
                "id": rtid,
                "name": rt["name"],
                "purpose": rt.get("purpose", "general"),
                "description": rt.get("description", ""),
                "include_in_notes": bool(rt.get("include_in_notes")),
                "source": rt.get("source", ""),
                "subtables": [
                    {"key": t["key"], "label": t.get("label", t["key"]), "chance_pct": t.get("chance_pct", 100)}
                    for t in rt.get("tables", [])
                ],
            }
            for rtid, rt in sorted(GAME.random_tables.items())
        ]

        raw_id = str(params.get("table_id") or params.get("id") or "").strip().lower()
        raw_purpose = str(params.get("purpose") or "").strip().lower()
        roll_requested = force_roll or self._parse_bool(params.get("roll"), default=False)

        if not raw_id and not raw_purpose and not roll_requested:
            return 200, {
                "system": "Basic Fantasy RPG",
                "random_tables": tables_catalog,
            }

        seed_val = params.get("seed")
        if seed_val not in (None, ""):
            try:
                rng = random.Random(int(seed_val))
            except (TypeError, ValueError):
                rng = random.Random(str(seed_val))
        else:
            rng = random.Random()

        selected: dict[str, Any] | None = None
        if raw_id:
            if raw_id not in GAME.random_tables:
                return 400, {
                    "error": f"Unknown table_id '{raw_id}'.",
                    "valid_tables": sorted(GAME.random_tables.keys()),
                }
            selected = GAME.random_tables[raw_id]
        elif raw_purpose:
            matching = [
                rt
                for _, rt in sorted(GAME.random_tables.items())
                if str(rt.get("purpose", "general")).lower() == raw_purpose
            ]
            if not matching:
                valid_purposes = sorted(
                    {str(rt.get("purpose", "general")).lower() for rt in GAME.random_tables.values()}
                )
                return 400, {
                    "error": f"No random tables found for purpose '{raw_purpose}'.",
                    "valid_purposes": valid_purposes,
                }
            selected = rng.choice(matching)
        else:
            if not GAME.random_tables:
                return 404, {"error": "No random tables loaded."}
            selected = rng.choice([rt for _, rt in sorted(GAME.random_tables.items())])

        result = RandomTableHandler.roll_table_set(selected, rng)
        lines = RandomTableHandler.format_notes(selected, result)
        return 200, {
            "system": "Basic Fantasy RPG",
            "table_id": selected["id"],
            "name": selected["name"],
            "purpose": selected.get("purpose", "general"),
            "source": selected.get("source", ""),
            "result": result,
            "lines": lines,
        }

    # ── GET Routes ──
    def do_GET(self) -> None:
        self._dispatch_with_observability("GET", self._do_GET_inner)

    def _do_GET_inner(self) -> None:
        path, qs = self._parse_qs()

        if path == "/static/style.css":
            self._send(CSS, "text/css; charset=utf-8", headers={"Cache-Control": "public, max-age=300"})
            return

        if path == "/favicon.ico":
            self._send(b"", "image/x-icon", status=204)
            return

        if path == "/health":
            info = STORAGE.info()
            self._send_json(
                {
                    "status": "ok",
                    "storage_backend": info["backend"],
                    "saved_characters": info["saved_characters"],
                    "saved_rosters": info["saved_rosters"],
                }
            )
            return

        if path == "/metrics":
            payload = METRICS.render_prometheus(game=GAME, storage=STORAGE)
            self._send(payload, PROMETHEUS_CONTENT_TYPE)
            return

        # ── JSON REST API ──
        if path == "/api":
            self._send_json(
                {
                    "name": "Basic Fantasy Folio JSON API",
                    "version": "1.3",
                    "endpoints": {
                        "GET /api/options": "List valid races, classes, roll methods, alignments, house-rule defaults, magic item profiles, and encounter types.",
                        "GET|POST /api/character": "Generate a random character (params: level 0-20, roll_method, race_id, class_id, include_magic_items, magic_chance_pct, include_retainers, retainer_count, include_familiar, max_hp_first, reroll_hp_1s, wis_mental_saves, strict_rules, include_coin_weight, show_descending_ac, dac_base, encumbrance_mode, seed).",
                        "GET|POST /api/party": "Generate a balanced or custom-ratio random party (params: size 3-10, min_level 1-20, max_level 1-20, role_ratio 'f:c:s' or ratio_fighter/ratio_spellcaster/ratio_specialist 0-20, roll_method, include_magic_items, max_hp_first, reroll_hp_1s, wis_mental_saves, include_coin_weight, show_descending_ac, dac_base, encumbrance_mode, seed).",
                        "GET|POST /api/funnel": "Generate a Level-0 funnel squad of peons (params: count 1-10, roll_method, max_hp_first, reroll_hp_1s, wis_mental_saves, show_descending_ac, dac_base, encumbrance_mode, seed).",
                        "GET|POST /api/encounter": "Generate a random humanoid encounter (params: encounter_id, category, terrain, scale, include_magic_items, seed).",
                        "GET|POST /api/random_tables": "List loaded JSON random tables or roll on a table set (params: table_id, purpose, roll, seed).",
                        "GET|POST /api/rosters": "List persisted saved rosters or persist a new named roster from saved character IDs or member objects.",
                        "GET|POST /api/spells": "List all loaded spell lists (or single list via ?list=<id>), or import/create spell list(s) via JSON POST.",
                        "GET /metrics": "Prometheus-compatible metrics exposition endpoint (text/plain; version=0.0.4).",
                    },
                    "magic_item_rule": "10% per level above 1 chance per class-appropriate item slot (L1=0%, L2=10%, L3=20%, L4=30%, ... capped at 100%).",
                    "examples": [
                        "/api/options",
                        "/api/character?level=0&roll_method=3d6_order&seed=42",
                        "/api/character?level=3&class_id=fighter&roll_method=4d6_drop_lowest&max_hp_first=true&show_descending_ac=true",
                        "/api/character?level=3&class_id=magic_user&include_familiar=true&encumbrance_mode=slots&include_coin_weight=true&seed=7",
                        "/api/character?level=10&class_id=fighter&include_retainers=true&seed=42",
                        "/api/party?size=5&min_level=1&max_level=4&wis_mental_saves=true",
                        "/api/funnel?count=4&roll_method=3d6_order&seed=42",
                        "/api/encounter?category=humanoid&terrain=hills&scale=standard",
                        "/api/encounter?encounter_id=merchant_caravan&scale=large&seed=7",
                        "/api/random_tables",
                        "/api/random_tables?table_id=backgrounds_quirks&seed=11",
                    ],
                }
            )
            return

        if path == "/api/options":
            self._send_json(
                {
                    "system": "Basic Fantasy RPG",
                    "roll_methods": [m for m in GAME.rules.get("roll_methods", []) if m["id"] != "manual"],
                    "alignments": GAME.rules.get("alignments", ["Lawful", "Neutral", "Chaotic"]),
                    "races": [
                        {
                            "id": rid,
                            "name": r["name"],
                            "max_hit_die": r.get("max_hit_die", 8),
                            "ability_min": r.get("ability_min", {}),
                            "ability_max": r.get("ability_max", {}),
                            "allowed_classes": r.get("allowed_classes", []),
                            "source": r.get("source", ""),
                        }
                        for rid, r in GAME.races.items()
                    ],
                    "classes": [
                        {
                            "id": cid,
                            "name": c["name"],
                            "role": c.get("role", ""),
                            "hit_die": c.get("hit_die", 6),
                            "hp_after_9": c.get("hp_after_9", 2),
                            "prime_requisites": c.get("prime_requisites", []),
                            "ability_min": c.get("ability_min", {}),
                            "spellcaster": c.get("spellcaster"),
                            "turn_undead": bool(c.get("turn_undead")),
                            "source": c.get("source", ""),
                        }
                        for cid, c in GAME.classes.items()
                    ],
                    "quasi_classes": [
                        {
                            "id": qcid,
                            "name": qc["name"],
                            "description": qc.get("description", ""),
                            "allowed_base_classes": qc.get("allowed_base_classes", []),
                            "ability_min": qc.get("ability_min", {}),
                            "ability_max": qc.get("ability_max", {}),
                            "xp_surcharge_pct": qc.get("xp_surcharge_pct", 0),
                            "bonus_weapons": qc.get("bonus_weapons", []),
                            "allowed_armor_additions": qc.get("allowed_armor_additions", []),
                            "source": qc.get("source", ""),
                        }
                        for qcid, qc in sorted(GAME.quasi_classes.items(), key=lambda kv: kv[1]["name"].casefold())
                    ],
                    "encounters": [
                        {
                            "id": eid,
                            "name": enc["name"],
                            "category": enc.get("category", "human"),
                            "terrains": enc.get("terrains", []),
                            "weight": enc.get("weight", 1),
                            "source": enc.get("source", ""),
                        }
                        for eid, enc in sorted(GAME.encounters.items())
                    ],
                    "encounter_categories": list(CATEGORY_LABELS.keys()),
                    "encounter_terrains": list(TERRAIN_LABELS.keys()),
                    "encounter_scales": list(SCALE_LABELS.keys()),
                    "magic_item_profiles": GAME.magic_items.get("class_profiles", {}),
                    "magic_item_chance_per_level_above_1_pct": GAME.magic_items.get("chance_per_level_above_1_pct", 10),
                    "retinue_rules": GAME.rules.get("retinue_rules", {}),
                    "house_rule_defaults": resolve_house_rules(None, GAME),
                    "cantrip_slots_enabled": bool(GAME.cantrip_slot_rules),
                    "secondary_skills_tables": [
                        {"id": rtid, "name": rt["name"], "source": rt.get("source", "")}
                        for rtid, rt in sorted(GAME.random_tables.items())
                        if rt.get("purpose") == "secondary_skill"
                    ],
                    "random_tables": [
                        {
                            "id": rtid,
                            "name": rt["name"],
                            "purpose": rt.get("purpose", "general"),
                            "include_in_notes": bool(rt.get("include_in_notes")),
                            "subtable_keys": [t["key"] for t in rt.get("tables", [])],
                            "source": rt.get("source", ""),
                        }
                        for rtid, rt in sorted(GAME.random_tables.items())
                    ],
                }
            )
            return

        if path == "/api/character":
            params = {k: vals[0] for k, vals in qs.items() if vals}
            status, payload = self._build_api_character_response(params)
            if status == 200:
                METRICS.inc_character_generated("api")
            self._send_json(payload, status=status)
            return

        if path == "/api/party":
            params = {k: vals[0] for k, vals in qs.items() if vals}
            status, payload = self._build_api_party_response(params)
            if status == 200:
                METRICS.inc_party_generated("api")
            self._send_json(payload, status=status)
            return

        if path == "/api/funnel":
            params = {k: vals[0] for k, vals in qs.items() if vals}
            status, payload = self._build_api_funnel_response(params)
            if status == 200:
                METRICS.inc_party_generated("api")
            self._send_json(payload, status=status)
            return

        if path == "/api/encounter":
            params = {k: vals[0] for k, vals in qs.items() if vals}
            status, payload = self._build_api_encounter_response(params)
            if status == 200:
                METRICS.inc_encounter_generated("api")
            self._send_json(payload, status=status)
            return

        if path == "/api/random_tables":
            params = {k: vals[0] for k, vals in qs.items() if vals}
            status, payload = self._build_api_random_tables_response(params, force_roll=False)
            self._send_json(payload, status=status)
            return

        if path == "/api/rosters":
            self._send_json(
                {
                    "system": "Basic Fantasy RPG",
                    "storage": STORAGE.info(),
                    "rosters": STORAGE.list_rosters(),
                }
            )
            return

        if path == "/api/spells":
            req_list = self._first(qs, "list", "").strip().lower()
            if req_list:
                if req_list not in GAME.spells:
                    self._send_json(
                        {
                            "error": f"Unknown spell list '{req_list}'.",
                            "valid_lists": sorted(GAME.spells.keys()),
                        },
                        status=404,
                    )
                    return
                meta = GAME.spell_list_meta.get(req_list) or {"id": req_list, "name": req_list}
                self._send_json(
                    {
                        "system": "Basic Fantasy RPG",
                        "spell_list": {
                            **meta,
                            "spells": GAME.spells[req_list],
                        },
                    }
                )
                return
            self._send_json(
                {
                    "system": "Basic Fantasy RPG",
                    "spell_lists": [
                        {
                            **(GAME.spell_list_meta.get(lid) or {"id": lid, "name": lid}),
                            "spells": GAME.spells[lid],
                        }
                        for lid in sorted(GAME.spells.keys())
                    ],
                }
            )
            return

        if path.startswith("/assets/"):
            filename = Path(path.removeprefix("/assets/")).name
            target = (ASSETS_DIR / filename).resolve()
            if target.exists() and target.is_file() and target.parent == ASSETS_DIR.resolve():
                mime, _ = mimetypes.guess_type(target.name)
                self._send(
                    target.read_bytes(),
                    mime or "application/octet-stream",
                    headers={"Cache-Control": "public, max-age=3600"},
                )
                return
            self._send("Not found", "text/plain; charset=utf-8", status=404)
            return

        if path == "/export/csv":
            cid = self._first(qs, "id", "")
            party_idx_raw = self._first(qs, "party_idx", "")
            sid = self._first(qs, "sid", "")
            scope = self._first(qs, "scope", "")
            if cid or party_idx_raw != "" or scope == "character":
                char = STORAGE.get_saved_character(cid) if cid else None
                if char is None and party_idx_raw != "" and sid:
                    party = self._get_or_create_party(sid)
                    p_idx = clamp_int(party_idx_raw, -1, 99, -1)
                    members = party.get("members", [])
                    if 0 <= p_idx < len(members):
                        char = members[p_idx]
                if char is None:
                    char = STORAGE.get_session(sid) if sid else None
                if char is None:
                    char = create_default_character(GAME)
                include_retinue = self._resolve_retinue_sheet(qs, char)
                name = char.get("name") or "character"
                content = export_csv([char], GAME, include_retinue_sheet=include_retinue)
                METRICS.inc_export("character", "csv")
                self._send(
                    content,
                    "text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe_filename(name, "csv")}"'},
                )
                return
            include_retinue = self._resolve_retinue_sheet(qs)
            saved = STORAGE.list_saved_characters()
            content = export_csv(saved, GAME, include_retinue_sheet=include_retinue)
            METRICS.inc_export("roster", "csv")
            self._send(
                content,
                "text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="bfrpg_roster.csv"'},
            )
            return

        if path in ("/export/json", "/export/text", "/export/html", "/export/pdf"):
            cid = self._first(qs, "id", "")
            party_idx_raw = self._first(qs, "party_idx", "")
            funnel_idx_raw = self._first(qs, "funnel_idx", "")
            sid = self._first(qs, "sid", "")
            char = STORAGE.get_saved_character(cid) if cid else None
            if char is None and party_idx_raw != "" and sid:
                party = self._get_or_create_party(sid)
                p_idx = clamp_int(party_idx_raw, -1, 99, -1)
                members = party.get("members", [])
                if 0 <= p_idx < len(members):
                    char = members[p_idx]
            if char is None and funnel_idx_raw != "" and sid:
                funnel = self._get_or_create_funnel(sid)
                f_idx = clamp_int(funnel_idx_raw, -1, 99, -1)
                f_members = funnel.get("members", [])
                if 0 <= f_idx < len(f_members):
                    char = f_members[f_idx]
            if char is None:
                char = STORAGE.get_session(sid) if sid else None
            if char is None:
                char = create_default_character(GAME)
            include_retinue = self._resolve_retinue_sheet(qs, char)
            print_mode = self._resolve_print_mode(qs)
            ink_saver = print_mode == "ink_saver"
            name = char.get("name") or "character"
            if path == "/export/pdf":
                METRICS.inc_export("character", "pdf")
                self._send(
                    export_character_pdf(char, GAME, include_retinue_sheet=include_retinue, ink_saver=ink_saver),
                    "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{safe_filename(name, "pdf")}"'},
                )
            elif path == "/export/json":
                METRICS.inc_export("character", "json")
                self._send(
                    export_json(char, GAME, include_retinue_sheet=include_retinue),
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe_filename(name, "json")}"'},
                )
            elif path == "/export/text":
                METRICS.inc_export("character", "text")
                self._send(
                    export_text(char, GAME, include_retinue_sheet=include_retinue),
                    "text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe_filename(name, "txt")}"'},
                )
            else:
                METRICS.inc_export("character", "html")
                self._send(
                    render_sheet_page(
                        char,
                        GAME,
                        "",
                        standalone=True,
                        include_retinue_sheet=include_retinue,
                        print_mode=print_mode,
                    ),
                    "text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{safe_filename(name, "html")}"'},
                )
            return

        if path in (
            "/export/roster/party/html",
            "/export/roster/party/pdf",
            "/export/roster/party/json",
            "/export/roster/party/text",
            "/export/roster/party/csv",
        ):
            sid = self._first(qs, "sid", "")
            saved_all = STORAGE.list_saved_characters()
            if self._first(qs, "all", "") == "1":
                selected = saved_all
            else:
                wanted_ids = [cid.strip() for cid in qs.get("id", []) if cid.strip()]
                saved_map = {str(c.get("id", "")): c for c in saved_all}
                selected = [saved_map[cid] for cid in wanted_ids if cid in saved_map]
            if not selected:
                self._redir_with_notice(
                    "/roster",
                    sid,
                    "Select at least one character from the roster to export a party packet.",
                    "warn",
                )
                return
            include_retinue = self._resolve_retinue_sheet(qs)
            print_mode = self._resolve_print_mode(qs)
            ink_saver = print_mode == "ink_saver"
            custom_name = self._first(qs, "name", "")[:80].strip()
            party = build_party_from_members(selected, GAME, name=custom_name)
            base_name = safe_filename(party.get("name") or f"bfrpg_roster_party_{len(selected)}", "x")[:-2]
            if path == "/export/roster/party/pdf":
                METRICS.inc_export("roster_party", "pdf")
                self._send(
                    export_party_pdf(party, GAME, include_retinue_sheet=include_retinue, ink_saver=ink_saver),
                    "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'},
                )
            elif path == "/export/roster/party/json":
                METRICS.inc_export("roster_party", "json")
                self._send(
                    export_party_json(party, GAME, include_retinue_sheet=include_retinue),
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'},
                )
            elif path == "/export/roster/party/text":
                METRICS.inc_export("roster_party", "text")
                self._send(
                    export_party_text(party, GAME, include_retinue_sheet=include_retinue),
                    "text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.txt"'},
                )
            elif path == "/export/roster/party/csv":
                METRICS.inc_export("roster_party", "csv")
                self._send(
                    export_csv(party.get("members", []), GAME, include_retinue_sheet=include_retinue),
                    "text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'},
                )
            else:
                METRICS.inc_export("roster_party", "html")
                self._send(
                    render_party_print_html(party, GAME, include_retinue_sheet=include_retinue, print_mode=print_mode),
                    "text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.html"'},
                )
            return

        if path in (
            "/export/saved_roster/html",
            "/export/saved_roster/pdf",
            "/export/saved_roster/json",
            "/export/saved_roster/text",
            "/export/saved_roster/csv",
        ):
            sid = self._first(qs, "sid", "")
            rid = self._first(qs, "rid", "")
            roster = STORAGE.get_roster(rid) if rid else None
            if not roster:
                self._redir_with_notice("/roster", sid, "Saved roster not found.", "warn")
                return
            include_retinue = self._resolve_retinue_sheet(qs)
            print_mode = self._resolve_print_mode(qs)
            ink_saver = print_mode == "ink_saver"
            base_name = safe_filename(roster.get("name") or f"bfrpg_saved_roster_{rid}", "x")[:-2]
            if path == "/export/saved_roster/pdf":
                METRICS.inc_export("saved_roster", "pdf")
                self._send(
                    export_party_pdf(roster, GAME, include_retinue_sheet=include_retinue, ink_saver=ink_saver),
                    "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'},
                )
            elif path == "/export/saved_roster/json":
                METRICS.inc_export("saved_roster", "json")
                self._send(
                    export_party_json(roster, GAME, include_retinue_sheet=include_retinue),
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'},
                )
            elif path == "/export/saved_roster/text":
                METRICS.inc_export("saved_roster", "text")
                self._send(
                    export_party_text(roster, GAME, include_retinue_sheet=include_retinue),
                    "text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.txt"'},
                )
            elif path == "/export/saved_roster/csv":
                METRICS.inc_export("saved_roster", "csv")
                self._send(
                    export_csv(roster.get("members", []), GAME, include_retinue_sheet=include_retinue),
                    "text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'},
                )
            else:
                METRICS.inc_export("saved_roster", "html")
                self._send(
                    render_party_print_html(roster, GAME, include_retinue_sheet=include_retinue, print_mode=print_mode),
                    "text/html; charset=utf-8",
                )
            return

        if path in ("/export/party/json", "/export/party/text", "/export/party/csv", "/export/party/html", "/export/party/pdf"):
            sid, _, _ = self._get_or_create_session(qs)
            party = self._get_or_create_party(sid)
            include_retinue = self._resolve_retinue_sheet(qs)
            print_mode = self._resolve_print_mode(qs)
            ink_saver = print_mode == "ink_saver"
            if self._first(qs, "filter_selected", "") == "1":
                members = party.get("members", [])
                picked_indices = []
                for raw_i in qs.get("member_idx", []):
                    i_val = clamp_int(raw_i, -1, len(members) - 1, -1)
                    if 0 <= i_val < len(members) and i_val not in picked_indices:
                        picked_indices.append(i_val)
                if not picked_indices:
                    self._redir_with_notice("/party", sid, "Select at least one party member to export (or click Select All).", "warn", "#manifest")
                    return
                selected_members = [members[i_val] for i_val in picked_indices]
                if len(selected_members) < len(members):
                    party = build_party_from_members(selected_members, GAME, name=f"{party.get('name', 'Party')} (Selected)")
            base_name = safe_filename(f"bfrpg_party_{party.get('size', 5)}", "x")[:-2]
            if path == "/export/party/pdf":
                METRICS.inc_export("party", "pdf")
                self._send(
                    export_party_pdf(party, GAME, include_retinue_sheet=include_retinue, ink_saver=ink_saver),
                    "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'},
                )
            elif path == "/export/party/json":
                METRICS.inc_export("party", "json")
                self._send(
                    export_party_json(party, GAME, include_retinue_sheet=include_retinue),
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'},
                )
            elif path == "/export/party/text":
                METRICS.inc_export("party", "text")
                self._send(
                    export_party_text(party, GAME, include_retinue_sheet=include_retinue),
                    "text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.txt"'},
                )
            elif path == "/export/party/csv":
                METRICS.inc_export("party", "csv")
                self._send(
                    export_csv(party.get("members", []), GAME, include_retinue_sheet=include_retinue),
                    "text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.csv"'},
                )
            else:
                METRICS.inc_export("party", "html")
                self._send(
                    render_party_print_html(party, GAME, include_retinue_sheet=include_retinue, print_mode=print_mode),
                    "text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.html"'},
                )
            return

        if path in ("/export/funnel/json", "/export/funnel/html", "/export/funnel/pdf"):
            sid, _, _ = self._get_or_create_session(qs)
            funnel = self._get_or_create_funnel(sid)
            print_mode = self._resolve_print_mode(qs)
            ink_saver = print_mode == "ink_saver"
            members = list(funnel.get("members") or [])
            base_name = safe_filename(f"bfrpg_funnel_{len(members)}", "x")[:-2]
            if path == "/export/funnel/pdf":
                METRICS.inc_export("party", "pdf")
                self._send(
                    export_funnel_squad_pdf(
                        members,
                        GAME,
                        title=funnel.get("name") or "Basic Fantasy Funnel Squad (4-Up Peon Grid)",
                        ink_saver=ink_saver,
                    ),
                    "application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.pdf"'},
                )
            elif path == "/export/funnel/json":
                METRICS.inc_export("party", "json")
                self._send(
                    json.dumps(funnel, indent=2) + "\n",
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'},
                )
            else:
                METRICS.inc_export("party", "html")
                self._send(
                    render_funnel_print_html(funnel, GAME, print_mode=print_mode),
                    "text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.html"'},
                )
            return

        if path == "/":
            sid, char, _ = self._get_or_create_session(qs)
            notice = self._extract_notice(qs)
            self._send(render_generator_page(char, GAME, sid, notice))
            return

        if path == "/party":
            sid, _, _ = self._get_or_create_session(qs)
            party = self._get_or_create_party(sid)
            funnel = self._get_or_create_funnel(sid)
            notice = self._extract_notice(qs)
            select_mode = self._first(qs, "select", "all")
            self._send(render_party_page(party, GAME, sid, notice, select_mode=select_mode, funnel=funnel))
            return

        if path in ("/export/encounter/html", "/export/encounter/json", "/export/encounter/text"):
            sid, _, _ = self._get_or_create_session(qs)
            enc = self._get_or_create_encounter(sid)
            base_name = safe_filename(enc.get("title") or enc.get("type_name") or "encounter", "x")[:-2]
            if path == "/export/encounter/json":
                METRICS.inc_export("encounter", "json")
                self._send(
                    export_encounter_json(enc),
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.json"'},
                )
            elif path == "/export/encounter/text":
                METRICS.inc_export("encounter", "text")
                self._send(
                    export_encounter_text(enc),
                    "text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{base_name}.txt"'},
                )
            else:
                METRICS.inc_export("encounter", "html")
                print_mode = self._resolve_print_mode(qs)
                self._send(
                    render_encounter_print_html(enc, print_mode=print_mode),
                    "text/html; charset=utf-8",
                )
            return

        if path == "/encounters":
            sid, _, _ = self._get_or_create_session(qs)
            enc = self._get_or_create_encounter(sid)
            notice = self._extract_notice(qs)
            self._send(render_encounters_page(enc, GAME, sid, notice))
            return

        if path == "/sheet":
            cid = self._first(qs, "id", "")
            party_idx_raw = self._first(qs, "party_idx", "")
            funnel_idx_raw = self._first(qs, "funnel_idx", "")
            sid, draft_char, _ = self._get_or_create_session(qs)
            char = None
            export_query = f"sid={urllib.parse.quote(sid)}"
            if cid:
                char = STORAGE.get_saved_character(cid)
                if char is not None:
                    export_query = f"id={urllib.parse.quote(cid)}"
            elif party_idx_raw != "":
                party = self._get_or_create_party(sid)
                p_idx = clamp_int(party_idx_raw, -1, 99, -1)
                members = party.get("members", [])
                if 0 <= p_idx < len(members):
                    char = members[p_idx]
                    export_query = f"party_idx={p_idx}&sid={urllib.parse.quote(sid)}"
            elif funnel_idx_raw != "":
                funnel = self._get_or_create_funnel(sid)
                f_idx = clamp_int(funnel_idx_raw, -1, 99, -1)
                f_members = funnel.get("members", [])
                if 0 <= f_idx < len(f_members):
                    char = f_members[f_idx]
                    export_query = f"funnel_idx={f_idx}&sid={urllib.parse.quote(sid)}"
            if char is None:
                char = draft_char
            notice = self._extract_notice(qs)
            include_retinue = self._resolve_retinue_sheet(qs, char)
            print_mode = self._resolve_print_mode(qs)
            self._send(
                render_sheet_page(
                    char,
                    GAME,
                    sid,
                    standalone=False,
                    notice=notice,
                    export_query=export_query,
                    include_retinue_sheet=include_retinue,
                    print_mode=print_mode,
                )
            )
            return

        if path == "/roster":
            sid, _, _ = self._get_or_create_session(qs)
            notice = self._extract_notice(qs)
            select_all = self._first(qs, "select", "") == "all"
            self._send(
                render_roster_page(
                    STORAGE.list_saved_characters(),
                    GAME,
                    sid,
                    notice,
                    rosters=STORAGE.list_rosters(),
                    storage_backend=STORAGE.backend,
                    select_all=select_all,
                )
            )
            return

        if path == "/export/spells/json":
            req_list = self._first(qs, "list", "").strip().lower()
            if req_list:
                exported = GAME.export_spell_list_json(req_list)
                if exported is None:
                    self._send_json(
                        {"error": f"Unknown spell list '{req_list}'."},
                        status=404,
                    )
                    return
                fname = safe_filename(f"spells_{req_list}", "json")
                self._send(
                    exported,
                    "application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'},
                )
                return
            self._send(
                GAME.export_all_spells_json(),
                "application/json; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="bfrpg_spell_lists.json"'},
            )
            return

        if path == "/export/spells/html":
            req_list = self._first(qs, "list", "").strip().lower()
            print_mode = self._resolve_print_mode(qs)
            if req_list and req_list not in GAME.spells:
                self._send_json(
                    {"error": f"Unknown spell list '{req_list}'."},
                    status=404,
                )
                return
            self._send(render_spell_list_print_html(GAME, list_id=req_list, print_mode=print_mode))
            return

        if path == "/export/spells/pdf":
            req_list = self._first(qs, "list", "").strip().lower()
            print_mode = self._resolve_print_mode(qs)
            is_ink_saver = print_mode == "ink_saver"
            if req_list and req_list not in GAME.spells:
                self._send_json(
                    {"error": f"Unknown spell list '{req_list}'."},
                    status=404,
                )
                return
            pdf_bytes = export_spells_pdf(GAME, list_id=req_list, ink_saver=is_ink_saver)
            suffix = "_ink_saver" if is_ink_saver else ""
            base = f"spells_{req_list}{suffix}" if req_list else f"bfrpg_spell_lists{suffix}"
            fname = safe_filename(base, "pdf")
            self._send(
                pdf_bytes,
                "application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{fname}"'},
            )
            return

        if path == "/spells":
            sid, _, _ = self._get_or_create_session(qs)
            notice = self._extract_notice(qs)
            self._send(
                render_spells_page(
                    GAME,
                    sid,
                    notice=notice,
                    selected_list_id=self._first(qs, "list", ""),
                    selected_level=self._first(qs, "level", ""),
                    query=self._first(qs, "q", ""),
                    edit_spell=self._first(qs, "edit_spell", ""),
                    edit_level=self._first(qs, "edit_level", ""),
                )
            )
            return

        if path == "/extensions":
            sid, _, _ = self._get_or_create_session(qs)
            notice = self._extract_notice(qs)
            self._send(render_extensions_page(GAME, sid, notice))
            return

        self._send("Page not found", "text/plain; charset=utf-8", status=404)

    # ── POST Action Routes (PRG pattern) & JSON API POST ──
    def do_POST(self) -> None:
        self._dispatch_with_observability("POST", self._do_POST_inner)

    def _do_POST_inner(self) -> None:
        path, _ = self._parse_qs()

        if path in ("/api/character", "/api/party", "/api/funnel", "/api/encounter", "/api/random_tables", "/api/rosters", "/api/spells"):
            body, err = self._read_json_body()
            if err is not None:
                self._send_json({"error": err}, status=400)
                return
            if path == "/api/spells":
                payload_in = body or {}
                override_id = str(payload_in.pop("override_id", "") or "")
                override_name = str(payload_in.pop("override_name", "") or "")
                ok, msg, saved_ids = GAME.save_spell_list_json(
                    json.dumps(payload_in),
                    override_id=override_id,
                    override_name=override_name,
                )
                if not ok:
                    self._send_json({"error": msg}, status=400)
                    return
                self._send_json(
                    {
                        "system": "Basic Fantasy RPG",
                        "message": msg,
                        "saved_ids": saved_ids,
                        "spell_lists": [
                            {
                                **(GAME.spell_list_meta.get(lid) or {"id": lid}),
                                "spells": GAME.spells.get(lid, {}),
                            }
                            for lid in saved_ids
                        ],
                    },
                    status=201,
                )
                return
            if path == "/api/rosters":
                payload_in = body or {}
                roster_name = str(payload_in.get("name") or "").strip()[:80]
                members_in = payload_in.get("members")
                if isinstance(members_in, list) and members_in:
                    members: list[dict[str, Any]] = []
                    for item in members_in:
                        if not isinstance(item, dict):
                            continue
                        char_obj = (
                            dict(item["character"])
                            if isinstance(item.get("character"), dict) and "ability_scores" not in item
                            else dict(item)
                        )
                        if not isinstance(char_obj.get("ability_scores"), dict) or not char_obj.get("race_id") or not char_obj.get("class_id"):
                            self._send_json(
                                {"error": "Each member must contain ability_scores, race_id, and class_id (or wrap a character object)."},
                                status=400,
                            )
                            return
                        members.append(char_obj)
                else:
                    char_ids = [str(cid).strip() for cid in (payload_in.get("character_ids") or []) if str(cid).strip()]
                    if char_ids:
                        members = [c for cid in char_ids if (c := STORAGE.get_saved_character(cid)) is not None]
                    else:
                        members = STORAGE.list_saved_characters()
                if not members:
                    self._send_json({"error": "Provide at least one character or character_id to persist a roster."}, status=400)
                    return
                for m in members:
                    STORAGE.save_character(m)
                roster_bundle = build_party_from_members(members, GAME, name=roster_name)
                rid = STORAGE.save_roster(roster_bundle)
                saved_roster = STORAGE.get_roster(rid) or roster_bundle
                self._send_json({"system": "Basic Fantasy RPG", "roster": saved_roster}, status=201)
                return
            if path == "/api/character":
                status, payload = self._build_api_character_response(body or {})
                if status == 200:
                    METRICS.inc_character_generated("api")
            elif path == "/api/party":
                status, payload = self._build_api_party_response(body or {})
                if status == 200:
                    METRICS.inc_party_generated("api")
            elif path == "/api/funnel":
                status, payload = self._build_api_funnel_response(body or {})
                if status == 200:
                    METRICS.inc_party_generated("api")
            elif path == "/api/random_tables":
                status, payload = self._build_api_random_tables_response(body or {}, force_roll=True)
            else:
                status, payload = self._build_api_encounter_response(body or {})
                if status == 200:
                    METRICS.inc_encounter_generated("api")
            self._send_json(payload, status=status)
            return

        form = self._read_form()
        sid = self._first(form, "sid", "")
        if not sid or STORAGE.get_session(sid) is None:
            sid = STORAGE.new_sid()
            char = create_default_character(GAME)
            STORAGE.save_session(sid, char)
            METRICS.inc_character_generated("default_session")
        else:
            char = STORAGE.get_session(sid) or create_default_character(GAME)

        rng = random.Random()

        if path in ("/action/new", "/action/randomize_character"):
            active_hr = resolve_house_rules(char, GAME)
            if "max_hp_first" in form:
                active_hr["max_hp_first"] = self._first(form, "max_hp_first") == "1"
            cur_method = self._first(form, "roll_method", char.get("roll_method", "4d6_drop_lowest"))
            cur_level = clamp_int(self._first(form, "level", str(char.get("level", 1))), 0, 20, 1)
            include_ret = self._first(form, "include_retainers", "") == "1"
            opt_plugins = [
                br["plugin_id"]
                for br in GAME.registry.background_rollers
                if br.get("optional") and self._first(form, f"opt_plugin_{br['plugin_id']}", "") == "1"
            ]
            char = create_random_character(
                GAME,
                rng,
                method=cur_method,
                level=cur_level,
                include_retainers=include_ret,
                include_optional_plugins=opt_plugins or None,
                house_rules=active_hr,
            )
            STORAGE.save_session(sid, char)
            METRICS.inc_character_generated("web")
            race_name = GAME.races[char["race_id"]]["name"]
            cls_name = "Peon" if char["level"] == 0 else GAME.classes[char["class_id"]]["name"]
            extra_notes = []
            if include_ret:
                if char.get("retainers"):
                    extra_notes.append(f"{len(char['retainers'])} retainer(s)")
                if char.get("followers"):
                    extra_notes.append(f"{char['followers'].get('total_count', 0)} stronghold followers")
                if not extra_notes and char.get("level", 1) < 2:
                    extra_notes.append("retainers unlock at Lvl 2+")
            if "class_familiars" in opt_plugins:
                fam = (char.get("plugin_data") or {}).get("class_familiars")
                if isinstance(fam, dict) and fam.get("species"):
                    extra_notes.append(f"familiar {fam.get('name')} ({fam.get('species')})")
                else:
                    extra_notes.append("familiar requires eligible caster class")
            retinue_suffix = f" · {', '.join(extra_notes)}" if extra_notes else ""
            target = "/sheet" if self._first(form, "from") == "sheet" else "/"
            self._redir_with_notice(
                target,
                sid,
                f"Randomised: {char['name']} · Level {char['level']} {race_name} {cls_name} ({char['hp']} HP, {char['starting_gold']} gp{retinue_suffix}).",
                "ok",
            )
            return

        if path == "/action/roll_abilities":
            method = self._first(form, "roll_method", "4d6_drop_lowest")
            valid_ids = {m["id"] for m in GAME.rules.get("roll_methods", [])}
            if method not in valid_ids:
                method = "3d6_order"
            scores, breakdowns = roll_ability_set(method, rng)
            char["roll_method"] = method
            if self._first(form, "auto_assign") == "1":
                cls_data = GAME.classes.get(char.get("class_id", "fighter"), {})
                scores = auto_assign_for_class(scores, cls_data)
                breakdowns = {
                    k: {"dice": [], "dropped_index": None, "bonus": 0, "total": scores[k], "formula": "Auto-assigned"}
                    for k in ABILITY_KEYS
                }
            char["ability_scores"] = scores
            char["roll_history"] = breakdowns
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, "Rolled new ability scores.", "ok", "#abilities")
            return

        if path == "/action/update_abilities":
            scores = dict(char.get("ability_scores", {}))
            for k in ABILITY_KEYS:
                scores[k] = clamp_int(self._first(form, f"ab_{k}", str(scores.get(k, 10))), 3, 18, 10)
            char["ability_scores"] = scores
            char["roll_history"] = {
                k: {"dice": [], "dropped_index": None, "bonus": 0, "total": scores[k], "formula": "Assigned"}
                for k in ABILITY_KEYS
            }
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, "Saved ability score assignments.", "ok", "#abilities")
            return

        if path == "/action/auto_assign_class":
            cls_data = GAME.classes.get(char.get("class_id", "fighter"), {})
            scores = auto_assign_for_class(char.get("ability_scores", {}), cls_data)
            char["ability_scores"] = scores
            char["roll_history"] = {
                k: {"dice": [], "dropped_index": None, "bonus": 0, "total": scores[k], "formula": f"Auto for {cls_data.get('name', 'class')}"}
                for k in ABILITY_KEYS
            }
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, f"Assigned highest scores for {cls_data.get('name', 'class')}.", "ok", "#abilities")
            return

        if path == "/action/swap_abilities":
            a = self._first(form, "swap_a", "STR")
            b = self._first(form, "swap_b", "DEX")
            if a in ABILITY_KEYS and b in ABILITY_KEYS and a != b:
                scores = char["ability_scores"]
                scores[a], scores[b] = scores[b], scores[a]
                rh = char.get("roll_history") or {}
                if a in rh or b in rh:
                    rh[a], rh[b] = rh.get(b, {}), rh.get(a, {})
                    char["roll_history"] = rh
                STORAGE.save_session(sid, char)
                self._redir_with_notice("/", sid, f"Swapped {a} and {b}.", "ok", "#abilities")
                return
            self._redir_with_notice("/", sid, "Select two different abilities to swap.", "info", "#abilities")
            return

        if path == "/action/update_race_class":
            rid = self._first(form, "race_id", char.get("race_id", "human"))
            cid = self._first(form, "class_id", char.get("class_id", "fighter"))
            qc_submitted = "quasi_class_id" in form
            raw_qcid = (
                self._first(form, "quasi_class_id", "").strip().lower()
                if qc_submitted
                else str(char.get("quasi_class_id") or "").strip().lower()
            )
            hr = resolve_house_rules(char, GAME)
            new_rid = rid if rid in GAME.races else char.get("race_id", "human")
            new_cid = cid if cid in GAME.classes else char.get("class_id", "fighter")
            race = GAME.races[new_rid]
            cls_data = GAME.classes[new_cid]
            cur_lvl = int(char.get("level", 1))
            elig = validate_race_class(char, race, cls_data, strict_rules=hr["strict_rules"])
            if hr["strict_rules"] and not elig["valid"]:
                reason = "; ".join(elig["issues"][:2])
                self._redir_with_notice(
                    "/",
                    sid,
                    f"Blocked under strict rules ({race['name']} {cls_data['name']}): {reason} Disable Strict rules in Campaign House Rules to allow advisory mode.",
                    "warn",
                    "#race-class",
                )
                return

            new_qcid: str | None = None
            qc_advisories: list[str] = []
            qc_label = ""
            if raw_qcid:
                qc_data = GAME.quasi_classes.get(raw_qcid)
                if qc_data is None:
                    if not qc_submitted:
                        new_qcid = raw_qcid
                        qc_advisories.append(
                            f"Quasi-class '{raw_qcid}' is not currently loaded; keeping stored reference."
                        )
                    else:
                        self._redir_with_notice(
                            "/",
                            sid,
                            f"Unknown quasi-class '{raw_qcid}'. Enable its plugin bundle under Data & Plugins.",
                            "warn",
                            "#race-class",
                        )
                        return
                else:
                    if cur_lvl == 0:
                        self._redir_with_notice(
                            "/",
                            sid,
                            f"Quasi-class '{qc_data['name']}' cannot be applied to a Level-0 Peon (select post-graduation).",
                            "warn",
                            "#race-class",
                        )
                        return
                    qc_elig = validate_quasi_class(char, cls_data, qc_data, strict_rules=hr["strict_rules"])
                    if hr["strict_rules"] and not qc_elig["valid"]:
                        reason = "; ".join(qc_elig["issues"][:2])
                        self._redir_with_notice(
                            "/",
                            sid,
                            f"Blocked under strict rules ({cls_data['name']} · {qc_data['name']}): {reason} Disable Strict rules in Campaign House Rules to allow advisory mode.",
                            "warn",
                            "#race-class",
                        )
                        return
                    new_qcid = qc_data["id"]
                    qc_label = f" · {qc_data['name']}"
                    qc_advisories.extend(qc_elig["advisories"])

            char["race_id"] = new_rid
            char["class_id"] = new_cid
            char["quasi_class_id"] = new_qcid
            # Re-roll HP for new HD if switching race/class (Level-0 peons stay on 1d4)
            con_mod = ability_mod(char["ability_scores"]["CON"], GAME)
            if cur_lvl == 0:
                hd = 4
                peon_die = roll_single_hp_die(4, is_first=True, max_first=False, reroll_1s=bool(hr["reroll_hp_1s"]), rng=rng)
                hp, rolls = max(1, peon_die + con_mod), [peon_die]
            else:
                hd = effective_hit_die(race, cls_data)
                hp_after_9 = int(cls_data.get("hp_after_9", 2))
                hp, rolls = roll_hit_points(
                    cur_lvl,
                    hd,
                    con_mod,
                    bool(hr["max_hp_first"]),
                    hp_after_9=hp_after_9,
                    rng=rng,
                    reroll_1s=bool(hr["reroll_hp_1s"]),
                )
            char["hp"] = hp
            char["hp_rolls"] = rolls
            char["hp_override"] = None
            STORAGE.save_session(sid, char)
            all_advisories = list(elig.get("advisories") or []) + qc_advisories
            if all_advisories:
                self._redir_with_notice(
                    "/",
                    sid,
                    f"Updated to {race['name']} {cls_data['name']}{qc_label} (Advisory: {all_advisories[0]}; HP re-rolled on d{hd}).",
                    "warn",
                    "#race-class",
                )
            else:
                self._redir_with_notice(
                    "/",
                    sid,
                    f"Updated to {race['name']} {cls_data['name']}{qc_label} (HP re-rolled on d{hd}).",
                    "ok",
                    "#race-class",
                )
            return

        if path == "/action/update_house_rules":
            updates = {
                "max_hp_first": self._first(form, "max_hp_first") == "1",
                "reroll_hp_1s": self._first(form, "reroll_hp_1s") == "1",
                "wis_mental_saves": self._first(form, "wis_mental_saves") == "1",
                "strict_rules": self._first(form, "strict_rules") == "1",
                "include_coin_weight": self._first(form, "include_coin_weight") == "1",
                "show_descending_ac": self._first(form, "show_descending_ac") == "1",
                "encumbrance_mode": self._first(form, "encumbrance_mode", "weight"),
                "dac_base": clamp_int(self._first(form, "dac_base", "19"), 19, 20, 19),
            }
            merged = apply_house_rules(char, updates, GAME)
            race = GAME.races[char["race_id"]]
            cls_data = GAME.classes[char["class_id"]]
            hd = effective_hit_die(race, cls_data)
            hp_after_9 = int(cls_data.get("hp_after_9", 2))
            con_mod = ability_mod(char["ability_scores"]["CON"], GAME)
            lvl = int(char.get("level", 1))
            rolls = list(char.get("hp_rolls") or [])
            hp_changed = False
            if lvl == 0:
                if merged["reroll_hp_1s"] and rolls and rolls[0] == 1:
                    rolls[0] = roll_single_hp_die(4, is_first=True, max_first=False, reroll_1s=True, rng=rng)
                    hp_changed = True
                if hp_changed:
                    char["hp_rolls"] = rolls
                    char["hp"] = max(1, rolls[0] + con_mod)
            else:
                if merged["max_hp_first"] and rolls and rolls[0] != hd:
                    rolls[0] = hd
                    hp_changed = True
                if merged["reroll_hp_1s"] and hd > 1 and rolls:
                    for idx, val in enumerate(rolls):
                        if val == 1:
                            rolls[idx] = roll_single_hp_die(
                                hd,
                                is_first=(idx == 0),
                                max_first=bool(merged["max_hp_first"]),
                                reroll_1s=True,
                                rng=rng,
                            )
                            hp_changed = True
                if hp_changed:
                    char["hp_rolls"] = rolls
                    char["hp"] = calculate_hp(lvl, hd, con_mod, rolls, hp_after_9=hp_after_9)
            STORAGE.save_session(sid, char)
            mode_label = "Slots" if merged["encumbrance_mode"] == "slots" else "Weight"
            strict_label = "Strict" if merged["strict_rules"] else "Relaxed"
            self._redir_with_notice(
                "/",
                sid,
                f"Saved Campaign House Rules ({mode_label} encumbrance · {strict_label} rules · DAC base {merged['dac_base']}).",
                "ok",
                "#identity",
            )
            return

        if path == "/action/level_up":
            ok, msg, _ = advance_character_level(char, GAME, rng=rng)
            STORAGE.save_session(sid, char)
            origin = self._first(form, "from", "")
            target = "/sheet" if origin == "sheet" else "/"
            anchor = "" if origin == "sheet" else "#identity"
            self._redir_with_notice(target, sid, msg, "ok" if ok else "warn", anchor)
            return

        if path == "/action/level_down":
            ok, msg = revert_character_level(char, GAME)
            STORAGE.save_session(sid, char)
            origin = self._first(form, "from", "")
            target = "/sheet" if origin == "sheet" else "/"
            anchor = "" if origin == "sheet" else "#identity"
            self._redir_with_notice(target, sid, msg, "info" if ok else "warn", anchor)
            return

        if path == "/action/update_identity":
            char["name"] = self._first(form, "name", "")[:80].strip()
            char["player"] = self._first(form, "player", "")[:80].strip()
            char["alignment"] = self._first(form, "alignment", "Lawful")[:40].strip()
            char["deity"] = self._first(form, "deity", "")[:80].strip()
            char["age"] = self._first(form, "age", "")[:30].strip()
            char["height"] = self._first(form, "height", "")[:30].strip()
            char["weight"] = self._first(form, "weight", "")[:30].strip()
            char["notes"] = self._first(form, "notes", "")[:2000]
            char["xp"] = clamp_int(self._first(form, "xp", "0"), 0, 9_999_999, 0)
            old_lvl = int(char.get("level", 1))
            new_lvl = clamp_int(self._first(form, "level", "1"), 0, 20, 1)
            char["level"] = new_lvl
            max_first = self._first(form, "max_hp_first") == "1"
            hr = apply_house_rules(char, {"max_hp_first": max_first}, GAME)
            char["starting_gold"] = clamp_int(self._first(form, "starting_gold", "0"), 0, 999_999, 0)
            hp_ov = self._first(form, "hp_override", "").strip()
            char["hp_override"] = clamp_int(hp_ov, 1, 999, 1) if hp_ov else None
            if new_lvl != old_lvl:
                con_mod = ability_mod(char["ability_scores"]["CON"], GAME)
                if new_lvl == 0:
                    peon_die = roll_single_hp_die(4, is_first=True, max_first=False, reroll_1s=bool(hr["reroll_hp_1s"]), rng=rng)
                    char["hp_rolls"] = [peon_die]
                    char["hp"] = max(1, peon_die + con_mod)
                    pdata = char.setdefault("plugin_data", {})
                    if "funnel_occupations" not in pdata and "funnel_occupations" in GAME.random_tables:
                        pdata["funnel_occupations"] = RandomTableHandler.roll_table_set(
                            GAME.random_tables["funnel_occupations"], rng
                        )
                else:
                    race = GAME.races[char["race_id"]]
                    cls_data = GAME.classes[char["class_id"]]
                    hd = effective_hit_die(race, cls_data)
                    hp_after_9 = int(cls_data.get("hp_after_9", 2))
                    hd_levels = min(new_lvl, 9)
                    rolls = [] if old_lvl == 0 else list(char.get("hp_rolls") or [])
                    while len(rolls) < hd_levels:
                        rolls.append(
                            roll_single_hp_die(
                                hd,
                                is_first=(len(rolls) == 0),
                                max_first=bool(hr["max_hp_first"]),
                                reroll_1s=bool(hr["reroll_hp_1s"]),
                                rng=rng,
                            )
                        )
                    char["hp_rolls"] = rolls[:hd_levels]
                    char["hp"] = calculate_hp(new_lvl, hd, con_mod, char["hp_rolls"], hp_after_9=hp_after_9)
            cls_data_cur = GAME.classes.get(char.get("class_id", "fighter"), {})
            elig_cur = retinue_eligibility(new_lvl, char["ability_scores"]["CHA"], cls_data_cur, GAME)
            if not elig_cur["retainer_eligible"]:
                char["retainers"] = []
            elif isinstance(char.get("retainers"), list):
                char["retainers"] = char["retainers"][: elig_cur["max_retainers"]]
            if not elig_cur["follower_eligible"]:
                char["followers"] = None
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, "Character details updated.", "ok", "#identity")
            return

        if path == "/action/random_name":
            # Preserve any unsaved identity fields if submitted via formaction from Section 3
            if "player" in form:
                char["player"] = self._first(form, "player", "")[:80].strip()
            if "alignment" in form:
                char["alignment"] = self._first(form, "alignment", char.get("alignment", "Lawful"))[:40].strip()
            if "deity" in form:
                char["deity"] = self._first(form, "deity", "")[:80].strip()
            if "age" in form:
                char["age"] = self._first(form, "age", "")[:30].strip()
            if "height" in form:
                char["height"] = self._first(form, "height", "")[:30].strip()
            if "weight" in form:
                char["weight"] = self._first(form, "weight", "")[:30].strip()
            if "notes" in form:
                char["notes"] = self._first(form, "notes", "")[:2000]
            if "starting_gold" in form:
                char["starting_gold"] = clamp_int(self._first(form, "starting_gold", "0"), 0, 999_999, 0)
            if "xp" in form:
                char["xp"] = clamp_int(self._first(form, "xp", "0"), 0, 9_999_999, 0)
            if "level" in form:
                char["level"] = clamp_int(self._first(form, "level", str(char.get("level", 1))), 0, 20, 1)
            rid = char.get("race_id", "human")
            char["name"] = generate_random_name(
                rid, GAME, rng, current_name=char.get("name", ""), include_surname=True
            )
            STORAGE.save_session(sid, char)
            origin = self._first(form, "from", "")
            if origin == "sheet":
                self._redir_with_notice("/sheet", sid, f"Renamed to {char['name']}.", "ok")
            elif origin in ("masthead", "preview"):
                self._redir_with_notice("/", sid, f"Renamed to {char['name']}.", "ok")
            else:
                self._redir_with_notice("/", sid, f"Renamed to {char['name']}.", "ok", "#identity")
            return

        if path == "/action/roll_hp":
            hr = resolve_house_rules(char, GAME)
            race = GAME.races[char["race_id"]]
            cls_data = GAME.classes[char["class_id"]]
            hd = effective_hit_die(race, cls_data)
            hp_after_9 = int(cls_data.get("hp_after_9", 2))
            con_mod = ability_mod(char["ability_scores"]["CON"], GAME)
            lvl = int(char.get("level", 1))
            if lvl == 0:
                peon_die = roll_single_hp_die(4, is_first=True, max_first=False, reroll_1s=bool(hr["reroll_hp_1s"]), rng=rng)
                hp, rolls = max(1, peon_die + con_mod), [peon_die]
                hd_str = "1d4 (Level-0 Peon)"
            else:
                hp, rolls = roll_hit_points(
                    lvl,
                    hd,
                    con_mod,
                    bool(hr["max_hp_first"]),
                    hp_after_9=hp_after_9,
                    rng=rng,
                    reroll_1s=bool(hr["reroll_hp_1s"]),
                )
                flat = max(0, lvl - 9) * hp_after_9
                hd_str = f"{len(rolls)}d{hd}+{flat}" if flat else f"{len(rolls)}d{hd}"
            char["hp"] = hp
            char["hp_rolls"] = rolls
            char["hp_override"] = None
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, f"Rolled {hp} HP ({hd_str}).", "ok", "#identity")
            return

        if path == "/action/roll_gold":
            gold, dice = roll_starting_gold(GAME, rng)
            char["starting_gold"] = gold
            char["gold_dice"] = dice
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, f"Rolled {gold} starting gold pieces.", "ok", "#identity")
            return

        if path == "/action/roll_background":
            target_pid = self._first(form, "plugin_id", "").strip()
            clear_flag = self._first(form, "clear", "") == "1"
            if target_pid and clear_flag:
                char.setdefault("plugin_data", {}).pop(target_pid, None)
                STORAGE.save_session(sid, char)
                self._redir_with_notice(
                    "/",
                    sid,
                    f"Cleared {target_pid.replace('_', ' ')} details.",
                    "info",
                    "#identity",
                )
                return

            rollers = [
                r for r in GAME.registry.background_rollers if not target_pid or r["plugin_id"] == target_pid
            ]
            rolled_labels: list[str] = []
            ineligible_targeted = False
            for roller in rollers:
                if not is_roller_eligible(roller, char, GAME):
                    if target_pid:
                        ineligible_targeted = True
                    continue
                try:
                    res = invoke_background_roller(roller["fn"], rng, char, GAME)
                    if isinstance(res, dict) and res:
                        char.setdefault("plugin_data", {})[roller["plugin_id"]] = res
                        rolled_labels.append(roller["label"])
                except Exception:
                    pass
            STORAGE.save_session(sid, char)
            if ineligible_targeted and not rolled_labels:
                rt_meta = GAME.random_tables.get(target_pid) or {}
                if rt_meta.get("purpose") == "secondary_skill" and int(char.get("level", 1)) <= 0:
                    msg = "Secondary skills cannot be rolled on a Level-0 Peon (graduate to Level 1 first)."
                else:
                    cls_name = GAME.classes.get(char.get("class_id", ""), {}).get("name", "Current class")
                    msg = f"{cls_name} is not eligible for this plugin hook."
                self._redir_with_notice(
                    "/",
                    sid,
                    msg,
                    "warn",
                    "#identity",
                )
                return
            notice_msg = (
                f"Updated via {', '.join(rolled_labels)}."
                if rolled_labels
                else "Rolled new plugin details."
            )
            self._redir_with_notice("/", sid, notice_msg, "ok", "#identity")
            return

        if path == "/action/starter_pack":
            _, msg = apply_starter_pack(char, GAME)
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, msg, "ok", "#equipment")
            return

        if path == "/action/clear_gear":
            char["armor_id"] = "none"
            char["shield_id"] = "none"
            char["weapons"] = []
            char["gear"] = []
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, "Cleared equipped armor, weapons, and gear.", "info", "#equipment")
            return

        if path == "/action/update_armor":
            aid = self._first(form, "armor_id", "none")
            shid = self._first(form, "shield_id", "none")
            hr = resolve_house_rules(char, GAME)
            cand_aid = aid if aid in GAME.armor_map() else char.get("armor_id", "none")
            cand_shid = shid if shid in GAME.shield_map() else char.get("shield_id", "none")
            race = GAME.races[char["race_id"]]
            cls_data = GAME.classes[char["class_id"]]
            active_qc = (
                GAME.quasi_classes.get(str(char.get("quasi_class_id") or "").strip().lower())
                if int(char.get("level", 1)) != 0
                else None
            )
            armor_warnings = check_equipment_restrictions(
                {"armor_id": cand_aid, "shield_id": cand_shid, "weapons": []},
                race,
                cls_data,
                GAME,
                quasi_class=active_qc,
            )
            if hr["strict_rules"] and armor_warnings:
                self._redir_with_notice(
                    "/",
                    sid,
                    f"Blocked under strict rules: {armor_warnings[0]} Disable Strict rules in Campaign House Rules to allow advisory mode.",
                    "warn",
                    "#equipment",
                )
                return
            char["armor_id"] = cand_aid
            char["shield_id"] = cand_shid
            STORAGE.save_session(sid, char)
            if armor_warnings:
                self._redir_with_notice("/", sid, f"Updated armor and shield (Advisory: {armor_warnings[0]}).", "warn", "#equipment")
            else:
                self._redir_with_notice("/", sid, "Updated armor and shield.", "ok", "#equipment")
            return

        if path == "/action/add_weapon":
            wid = self._first(form, "weapon_id", "")
            if wid in GAME.weapon_map():
                hr = resolve_house_rules(char, GAME)
                race = GAME.races[char["race_id"]]
                cls_data = GAME.classes[char["class_id"]]
                active_qc = (
                    GAME.quasi_classes.get(str(char.get("quasi_class_id") or "").strip().lower())
                    if int(char.get("level", 1)) != 0
                    else None
                )
                weapon_warnings = check_equipment_restrictions(
                    {"armor_id": "none", "shield_id": "none", "weapons": [wid]},
                    race,
                    cls_data,
                    GAME,
                    quasi_class=active_qc,
                )
                if hr["strict_rules"] and weapon_warnings:
                    self._redir_with_notice(
                        "/",
                        sid,
                        f"Cannot equip {GAME.weapon_map()[wid]['name']} under strict rules: {weapon_warnings[0]}",
                        "warn",
                        "#equipment",
                    )
                    return
                char.setdefault("weapons", []).append(wid)
                STORAGE.save_session(sid, char)
                if weapon_warnings:
                    self._redir_with_notice(
                        "/",
                        sid,
                        f"Added {GAME.weapon_map()[wid]['name']} (Advisory: {weapon_warnings[0]}).",
                        "warn",
                        "#equipment",
                    )
                else:
                    self._redir_with_notice("/", sid, f"Added {GAME.weapon_map()[wid]['name']}.", "ok", "#equipment")
                return
            self._redir_with_notice("/", sid, "Unknown weapon.", "warn", "#equipment")
            return

        if path == "/action/remove_weapon":
            idx = clamp_int(self._first(form, "index", "-1"), -1, 999, -1)
            weapons = list(char.get("weapons", []))
            if 0 <= idx < len(weapons):
                removed = weapons.pop(idx)
                char["weapons"] = weapons
                STORAGE.save_session(sid, char)
                name = GAME.weapon_map().get(removed, {}).get("name", removed)
                self._redir_with_notice("/", sid, f"Removed {name}.", "info", "#equipment")
                return
            self._redir_with_notice("/", sid, "Item not found.", "info", "#equipment")
            return

        if path == "/action/add_gear":
            gid = self._first(form, "gear_id", "")
            if gid in GAME.gear_map():
                char.setdefault("gear", []).append(gid)
                STORAGE.save_session(sid, char)
                self._redir_with_notice("/", sid, f"Added {GAME.gear_map()[gid]['name']}.", "ok", "#equipment")
                return
            self._redir_with_notice("/", sid, "Unknown gear item.", "warn", "#equipment")
            return

        if path == "/action/remove_gear":
            idx = clamp_int(self._first(form, "index", "-1"), -1, 999, -1)
            gear = list(char.get("gear", []))
            if 0 <= idx < len(gear):
                removed = gear.pop(idx)
                char["gear"] = gear
                STORAGE.save_session(sid, char)
                name = GAME.gear_map().get(removed, {}).get("name", removed)
                self._redir_with_notice("/", sid, f"Removed {name}.", "info", "#equipment")
                return
            self._redir_with_notice("/", sid, "Item not found.", "info", "#equipment")
            return

        if path == "/action/update_spells":
            if int(char.get("level", 1)) <= 0:
                char["cantrips_known"] = []
                char["spells_known"] = []
                STORAGE.save_session(sid, char)
                self._redir_with_notice("/", sid, "Level-0 Peons cannot prepare cantrips or spells.", "warn", "#equipment")
                return
            char["cantrips_known"] = form.get("cantrips_known", [])[:40]
            char["spells_known"] = form.get("spells_known", [])[:60]
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, "Updated known cantrips and spells.", "ok", "#equipment")
            return

        if path == "/action/roll_magic_items":
            race = GAME.races[char["race_id"]]
            cls_data = GAME.classes[char["class_id"]]
            lvl = int(char.get("level", 1))
            items, summary = roll_magic_items(race, cls_data, lvl, GAME, rng=rng)
            char["magic_items"] = items
            char["magic_item_roll"] = summary
            STORAGE.save_session(sid, char)
            self._redir_with_notice(
                "/",
                sid,
                f"Rolled magic items ({summary['chance_pct']}%/slot at Level {lvl}): {len(items)} item(s) awarded.",
                "ok",
                "#equipment",
            )
            return

        if path == "/action/update_languages":
            race = GAME.races.get(char.get("race_id", "human")) or next(iter(GAME.races.values()))
            int_score = int(char["ability_scores"]["INT"])
            int_mod = ability_mod(int_score, GAME)
            slots = max(0, int_mod)

            if self._first(form, "clear_inactive") == "1":
                char["bonus_languages"] = list(compute_sheet(char, GAME).get("bonus_languages_active") or [])
                STORAGE.save_session(sid, char)
                self._redir_with_notice("/", sid, "Cleared inactive saved bonus language(s).", "ok", "#bonus-languages")
                return

            if slots == 0:
                self._redir_with_notice(
                    "/",
                    sid,
                    f"No bonus language slots available at INT {int_score} (requires INT 13+).",
                    "warn",
                    "#bonus-languages",
                )
                return

            base_keys = {str(l).strip().casefold() for l in race.get("base_languages", ["Common"]) if str(l).strip()}
            allowed_map = {
                str(l).strip().casefold(): str(l).strip()
                for l in GAME.rules.get("bonus_languages", [])
                if str(l).strip()
            }
            valid_selected: list[str] = []
            seen_keys: set[str] = set()
            ignored: list[str] = []
            for raw_lang in form.get("bonus_languages", []):
                clean = str(raw_lang).strip()
                key = clean.casefold()
                if not clean or key in seen_keys:
                    continue
                if key in base_keys or key not in allowed_map:
                    ignored.append(clean)
                    continue
                valid_selected.append(allowed_map[key])
                seen_keys.add(key)

            if len(valid_selected) > slots:
                picked = ", ".join(valid_selected)
                self._redir_with_notice(
                    "/",
                    sid,
                    f"Selected {len(valid_selected)} bonus language(s) ({picked}), but INT {int_score} allows only {slots}. Uncheck extra language(s) before saving.",
                    "warn",
                    "#bonus-languages",
                )
                return

            char["bonus_languages"] = valid_selected
            STORAGE.save_session(sid, char)
            if valid_selected:
                msg = f"Saved {len(valid_selected)}/{slots} bonus language(s): {', '.join(valid_selected)}."
            else:
                msg = f"Cleared bonus languages (0/{slots} INT slots used)."
            kind = "ok"
            if ignored:
                msg += f" Ignored innate/unavailable: {', '.join(ignored)}."
                kind = "warn"
            self._redir_with_notice("/", sid, msg, kind, "#bonus-languages")
            return

        if path == "/action/roll_retainers":
            raw_cnt = self._first(form, "count", "auto").strip().lower()
            cnt = None if raw_cnt in ("", "auto") else clamp_int(raw_cnt, 1, 7, 1)
            retainers, msg = generate_character_retainers(char, GAME, count=cnt, rng=rng)
            char["retainers"] = retainers
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, msg, "ok" if retainers else "warn", "#retinue")
            return

        if path == "/action/roll_followers":
            followers, msg = generate_character_followers(char, GAME, rng=rng)
            if followers is not None:
                char["followers"] = followers
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, msg, "ok" if followers is not None else "warn", "#retinue")
            return

        if path == "/action/remove_retainer":
            idx = clamp_int(self._first(form, "index", "-1"), -1, 99, -1)
            rets = list(char.get("retainers") or [])
            if 0 <= idx < len(rets):
                removed = rets.pop(idx)
                char["retainers"] = rets
                STORAGE.save_session(sid, char)
                self._redir_with_notice("/", sid, f"Dismissed retainer {removed.get('name', '')}.", "info", "#retinue")
                return
            self._redir_with_notice("/", sid, "Retainer not found.", "warn", "#retinue")
            return

        if path == "/action/clear_retinue":
            char["retainers"] = []
            char["followers"] = None
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/", sid, "Cleared hired retainers and stronghold followers.", "info", "#retinue")
            return

        if path == "/action/save":
            STORAGE.save_character(char)
            STORAGE.save_session(sid, char)
            self._redir_with_notice("/roster", sid, f"Saved '{char.get('name') or 'Character'}' to your roster.", "ok")
            return

        if path == "/action/load_saved":
            cid = self._first(form, "char_id", "")
            saved_char = STORAGE.get_saved_character(cid)
            if saved_char:
                STORAGE.save_session(sid, saved_char)
                self._redir_with_notice("/", sid, f"Loaded '{saved_char.get('name') or 'Character'}' into the editor.", "ok")
                return
            self._redir_with_notice("/roster", sid, "Character not found.", "warn")
            return

        if path == "/action/delete_saved":
            cid = self._first(form, "char_id", "")
            if STORAGE.delete_saved_character(cid):
                self._redir_with_notice("/roster", sid, "Deleted saved character.", "info")
                return
            self._redir_with_notice("/roster", sid, "Character not found.", "warn")
            return

        if path == "/action/save_roster":
            saved_all = STORAGE.list_saved_characters()
            wanted_ids = [cid.strip() for cid in form.get("id", []) if cid.strip()]
            if wanted_ids:
                saved_map = {str(c.get("id", "")): c for c in saved_all}
                selected = [saved_map[cid] for cid in wanted_ids if cid in saved_map]
            else:
                selected = saved_all
            if not selected:
                self._redir_with_notice("/roster", sid, "Save or select at least one character before saving a roster.", "warn")
                return
            custom_name = self._first(form, "name", "")[:80].strip()
            roster_bundle = build_party_from_members(selected, GAME, name=custom_name)
            rid = STORAGE.save_roster(roster_bundle)
            self._redir_with_notice(
                "/roster",
                sid,
                f"Persisted roster '{roster_bundle['name']}' ({len(selected)} member(s), id {rid}).",
                "ok",
            )
            return

        if path == "/action/load_roster":
            rid = self._first(form, "roster_id", "") or self._first(form, "rid", "")
            roster = STORAGE.get_roster(rid)
            if roster:
                STORAGE.save_party(sid, roster)
                self._redir_with_notice("/party", sid, f"Loaded persisted roster '{roster.get('name') or rid}' into Party view.", "ok")
                return
            self._redir_with_notice("/roster", sid, "Saved roster not found.", "warn")
            return

        if path == "/action/delete_roster":
            rid = self._first(form, "roster_id", "") or self._first(form, "rid", "")
            if STORAGE.delete_roster(rid):
                self._redir_with_notice("/roster", sid, "Deleted saved roster.", "info")
                return
            self._redir_with_notice("/roster", sid, "Saved roster not found.", "warn")
            return

        # ── Party Generator actions ──
        if path == "/action/generate_party":
            size = clamp_int(self._first(form, "party_size", "5"), 3, 10, 5)
            min_lvl = clamp_int(self._first(form, "min_level", "1"), 1, 20, 1)
            max_lvl = clamp_int(self._first(form, "max_level", "3"), 1, 20, 3)
            method = self._first(form, "roll_method", "4d6_drop_lowest")
            r_ftr = clamp_int(self._first(form, "ratio_fighter", str(DEFAULT_ROLE_RATIO["fighter"])), 0, 20, DEFAULT_ROLE_RATIO["fighter"])
            r_cst = clamp_int(self._first(form, "ratio_spellcaster", str(DEFAULT_ROLE_RATIO["spellcaster"])), 0, 20, DEFAULT_ROLE_RATIO["spellcaster"])
            r_spc = clamp_int(self._first(form, "ratio_specialist", str(DEFAULT_ROLE_RATIO["specialist"])), 0, 20, DEFAULT_ROLE_RATIO["specialist"])
            ratio_fallback = False
            if r_ftr + r_cst + r_spc <= 0:
                role_ratio = dict(DEFAULT_ROLE_RATIO)
                ratio_fallback = True
            else:
                role_ratio = {"fighter": r_ftr, "spellcaster": r_cst, "specialist": r_spc}
            hr_updates: dict[str, Any] = {
                "max_hp_first": self._first(form, "max_hp_first") == "1",
                "reroll_hp_1s": self._first(form, "reroll_hp_1s") == "1",
                "wis_mental_saves": self._first(form, "wis_mental_saves") == "1",
                "include_coin_weight": self._first(form, "include_coin_weight") == "1",
                "show_descending_ac": self._first(form, "show_descending_ac") == "1",
                "encumbrance_mode": self._first(form, "encumbrance_mode", "weight"),
            }
            if "strict_rules" in form:
                hr_updates["strict_rules"] = self._first(form, "strict_rules") == "1"
            if "dac_base" in form:
                hr_updates["dac_base"] = clamp_int(self._first(form, "dac_base", "19"), 19, 20, 19)
            party_hr = resolve_house_rules(None, GAME, overrides=hr_updates)
            party = generate_party(
                GAME,
                size=size,
                min_level=min_lvl,
                max_level=max_lvl,
                method=method,
                house_rules=party_hr,
                role_ratio=role_ratio,
                rng=rng,
            )
            STORAGE.save_party(sid, party)
            METRICS.inc_party_generated("web")
            c = party["counts"]
            ratio_note = " (all-zero ratio reset to 5:2:2)" if ratio_fallback else ""
            self._redir_with_notice(
                "/party",
                sid,
                f"Generated {party['size']} adventurers ({c['fighter']} fighters, {c['spellcaster']} spellcasters, {c['specialist']} specialists){ratio_note}.",
                "warn" if ratio_fallback else "ok",
            )
            return

        if path == "/action/save_party":
            party = self._get_or_create_party(sid)
            members = party.get("members", [])
            if self._first(form, "filter_selected", "") == "1":
                picked_indices = []
                for raw_i in form.get("member_idx", []):
                    i_val = clamp_int(raw_i, -1, len(members) - 1, -1)
                    if 0 <= i_val < len(members) and i_val not in picked_indices:
                        picked_indices.append(i_val)
                if not picked_indices:
                    self._redir_with_notice("/party", sid, "Select at least one party member to save (or click Select All).", "warn", "#manifest")
                    return
                to_save = [members[i_val] for i_val in picked_indices]
            else:
                to_save = members
            saved_count = 0
            for member in to_save:
                STORAGE.save_character(dict(member))
                saved_count += 1
            self._redir_with_notice("/roster", sid, f"Saved {saved_count} party member(s) to your roster.", "ok")
            return

        if path == "/action/load_party_member":
            party = self._get_or_create_party(sid)
            idx = clamp_int(self._first(form, "index", "-1"), -1, 99, -1)
            members = party.get("members", [])
            if 0 <= idx < len(members):
                STORAGE.save_session(sid, dict(members[idx]))
                self._redir_with_notice("/", sid, f"Loaded '{members[idx].get('name') or 'Member'}' into the editor.", "ok")
                return
            self._redir_with_notice("/party", sid, "Party member not found.", "warn")
            return

        # ── Level-0 Funnel Squad actions ──
        if path == "/action/generate_funnel":
            count = clamp_int(self._first(form, "count", "4"), 1, 10, 4)
            method = self._first(form, "roll_method", "3d6_order")
            funnel_hr = resolve_house_rules(char, GAME)
            funnel = build_funnel_bundle(
                GAME,
                count=count,
                method=method,
                house_rules=funnel_hr,
                rng=rng,
            )
            STORAGE.save_funnel(sid, funnel)
            METRICS.inc_party_generated("web")
            self._redir_with_notice(
                "/party",
                sid,
                f"Rolled {funnel['count']} Level-0 peons ({funnel['roll_method']}). Print the 4-Up grid or graduate survivors to Level 1.",
                "ok",
                "#funnel",
            )
            return

        if path == "/action/graduate_peon":
            funnel = self._get_or_create_funnel(sid)
            members = list(funnel.get("members") or [])
            idx = clamp_int(self._first(form, "index", "-1"), -1, len(members) - 1, -1)
            target_class_id = self._first(form, "target_class_id", "").strip().lower()
            if not (0 <= idx < len(members)):
                self._redir_with_notice("/party", sid, "Funnel peon not found.", "warn", "#funnel")
                return
            ok, msg, updated = graduate_funnel_character(members[idx], target_class_id, GAME, rng=rng)
            if ok:
                members[idx] = updated
                funnel["members"] = members
                STORAGE.save_funnel(sid, funnel)
            self._redir_with_notice("/party", sid, msg, "ok" if ok else "warn", "#funnel")
            return

        if path == "/action/load_funnel_member":
            funnel = self._get_or_create_funnel(sid)
            idx = clamp_int(self._first(form, "index", "-1"), -1, 99, -1)
            members = funnel.get("members", [])
            if 0 <= idx < len(members):
                STORAGE.save_session(sid, dict(members[idx]))
                self._redir_with_notice("/", sid, f"Loaded '{members[idx].get('name') or 'Peon'}' into the editor.", "ok")
                return
            self._redir_with_notice("/party", sid, "Funnel peon not found.", "warn", "#funnel")
            return

        if path == "/action/save_funnel_member":
            funnel = self._get_or_create_funnel(sid)
            idx = clamp_int(self._first(form, "index", "-1"), -1, 99, -1)
            members = funnel.get("members", [])
            if 0 <= idx < len(members):
                peon_copy = dict(members[idx])
                STORAGE.save_character(peon_copy)
                self._redir_with_notice("/roster", sid, f"Saved '{peon_copy.get('name') or 'Peon'}' to your roster.", "ok")
                return
            self._redir_with_notice("/party", sid, "Funnel peon not found.", "warn", "#funnel")
            return

        # ── Encounter Generator actions ──
        if path == "/action/generate_encounter":
            category = self._first(form, "category", "any")
            terrain = self._first(form, "terrain", "any")
            scale = self._first(form, "scale", "standard")
            enc_id_raw = self._first(form, "encounter_id", "random").strip().lower()
            forced_id = None if enc_id_raw in ("", "random") else enc_id_raw
            enc = generate_encounter(
                GAME,
                encounter_id=forced_id,
                category=category,
                terrain=terrain,
                scale=scale,
                include_magic_items=True,
                rng=rng,
            )
            STORAGE.save_encounter(sid, enc)
            METRICS.inc_encounter_generated("web")
            rx = enc["reaction"]
            self._redir_with_notice(
                "/encounters",
                sid,
                f"Rolled: {enc['title']} ({enc['total_individuals']} individuals · Reaction {rx['total']} {rx['label']}).",
                "ok",
            )
            return

        # ── Data & Plugins actions ──
        if path == "/action/reload_data":
            GAME.reload()
            METRICS.inc_plugin_reload()
            self._redir_with_notice(
                "/extensions",
                sid,
                f"Reloaded {len(GAME.races)} races, {len(GAME.classes)} classes, {len(GAME.encounters)} encounters, {len(GAME.random_tables)} random tables, and {len(GAME.plugins_meta)} plugins.",
                "ok",
            )
            return

        if path == "/action/toggle_plugin":
            pid = self._first(form, "plugin_id", "").strip()
            with PLUGIN_CONFIG_LOCK:
                enabled = read_enabled_plugins(GAME.plugins_config)
                if pid in enabled:
                    enabled.remove(pid)
                    msg = f"Disabled plugin '{pid}'."
                else:
                    enabled.add(pid)
                    msg = f"Enabled plugin '{pid}'."
                write_enabled_plugins(GAME.plugins_config, enabled)
                GAME.reload()
                METRICS.inc_plugin_reload()
            self._redir_with_notice("/extensions", sid, msg, "ok")
            return

        if path == "/action/add_race":
            ok, msg = GAME.save_custom_race(self._first(form, "race_json", ""))
            self._redir_with_notice("/extensions", sid, msg, "ok" if ok else "warn")
            return

        if path == "/action/add_class":
            ok, msg = GAME.save_custom_class(self._first(form, "class_json", ""))
            self._redir_with_notice("/extensions", sid, msg, "ok" if ok else "warn")
            return

        if path == "/action/add_encounter":
            ok, msg = GAME.save_custom_encounter(self._first(form, "encounter_json", ""))
            self._redir_with_notice("/extensions", sid, msg, "ok" if ok else "warn")
            return

        if path == "/action/add_random_table":
            ok, msg = GAME.save_custom_random_table(self._first(form, "random_table_json", ""))
            self._redir_with_notice("/extensions", sid, msg, "ok" if ok else "warn")
            return

        if path == "/action/roll_random_table":
            rtid = self._first(form, "table_id", "").strip().lower()
            tset = GAME.random_tables.get(rtid)
            if not tset:
                self._redir_with_notice("/extensions", sid, f"Random table '{rtid}' not found.", "warn")
                return
            rolled = RandomTableHandler.roll_table_set(tset, random.Random())
            lines = RandomTableHandler.format_notes(tset, rolled)
            summary = " · ".join(lines) if lines else "No sub-table triggered on this roll."
            self._redir_with_notice("/extensions", sid, f"{tset['name']}: {summary}", "ok")
            return

        if path == "/action/delete_race":
            rid = self._first(form, "race_id", "")
            ok, msg = GAME.delete_custom_race(rid)
            self._redir_with_notice("/extensions", sid, msg, "info" if ok else "warn")
            return

        if path == "/action/delete_class":
            cid = self._first(form, "class_id", "")
            ok, msg = GAME.delete_custom_class(cid)
            self._redir_with_notice("/extensions", sid, msg, "info" if ok else "warn")
            return

        if path == "/action/delete_encounter":
            eid = self._first(form, "encounter_id", "")
            ok, msg = GAME.delete_custom_encounter(eid)
            self._redir_with_notice("/extensions", sid, msg, "info" if ok else "warn")
            return

        if path == "/action/delete_random_table":
            rtid = self._first(form, "table_id", "")
            ok, msg = GAME.delete_custom_random_table(rtid)
            self._redir_with_notice("/extensions", sid, msg, "info" if ok else "warn")
            return

        # ── Spell Lists Manager actions ──
        if path == "/action/create_spell_list":
            lid = self._first(form, "list_id", "").strip().lower()
            name = self._first(form, "name", "").strip()
            desc = self._first(form, "description", "").strip()
            clone_from = self._first(form, "clone_from", "").strip().lower()
            if clone_from:
                ok, msg = GAME.clone_spell_list(clone_from, lid, name, desc)
            else:
                ok, msg = GAME.save_spell_list(lid, name, {}, desc)
            q = {"sid": sid, "msg": msg, "kind": "ok" if ok else "warn"}
            if ok and lid:
                q["list"] = lid
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        if path == "/action/update_spell_list_meta":
            lid = self._first(form, "list_id", "").strip().lower()
            name = self._first(form, "name", "").strip()
            desc = self._first(form, "description", "").strip()
            ok, msg = GAME.update_spell_list_meta(lid, name, desc)
            q = {"sid": sid, "list": lid, "msg": msg, "kind": "ok" if ok else "warn"}
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        if path == "/action/clone_spell_list":
            src = self._first(form, "source_id", "").strip().lower()
            new_id = self._first(form, "new_id", "").strip().lower()
            new_name = self._first(form, "new_name", "").strip()
            ok, msg = GAME.clone_spell_list(src, new_id, new_name)
            q = {"sid": sid, "list": (new_id if ok else src), "msg": msg, "kind": "ok" if ok else "warn"}
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        if path == "/action/import_spell_list":
            override_id = self._first(form, "override_id", "").strip().lower()
            override_name = self._first(form, "override_name", "").strip()
            uploaded_content = self._first(form, "spell_file", "").strip()
            uploaded_name = self._first(form, "spell_file__filename", "").strip()
            pasted_json = self._first(form, "spell_list_json", "").strip()
            raw_json = uploaded_content if uploaded_content else pasted_json
            if not raw_json:
                self._redir_with_notice(
                    "/spells", sid, "Upload a .json file or paste spell list JSON to import.", "warn"
                )
                return
            if uploaded_content and not override_id and uploaded_name.lower().endswith(".json"):
                candidate_stem = Path(uploaded_name).stem.strip().lower()
                # Only use filename stem as fallback for level-keyed raw JSON
                try:
                    preview = json.loads(raw_json)
                    if isinstance(preview, dict) and preview and all(str(k).strip().isdigit() for k in preview.keys()):
                        override_id = candidate_stem
                except Exception:
                    pass
            ok, msg, saved_ids = GAME.save_spell_list_json(
                raw_json, override_id=override_id, override_name=override_name
            )
            q = {"sid": sid, "msg": msg, "kind": "ok" if ok else "warn"}
            if ok and saved_ids:
                q["list"] = saved_ids[0]
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        if path == "/action/save_spell_list_json":
            override_id = self._first(form, "override_id", "").strip().lower()
            raw_json = self._first(form, "spell_list_json", "")
            ok, msg, saved_ids = GAME.save_spell_list_json(raw_json, override_id=override_id)
            target_list = saved_ids[0] if (ok and saved_ids) else override_id
            q = {"sid": sid, "msg": msg, "kind": "ok" if ok else "warn"}
            if target_list:
                q["list"] = target_list
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        if path == "/action/delete_spell_list":
            lid = self._first(form, "list_id", "").strip().lower()
            ok, msg = GAME.delete_spell_list(lid)
            q = {"sid": sid, "msg": msg, "kind": "info" if ok else "warn"}
            if lid in GAME.spells:
                q["list"] = lid
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}")
            return

        if path == "/action/save_spell":
            lid = self._first(form, "list_id", "").strip().lower()
            sp_level = self._first(form, "spell_level", "1").strip()
            orig_name = self._first(form, "original_name", "").strip()
            orig_level = self._first(form, "original_level", "").strip()
            spell_obj = {
                "name": self._first(form, "spell_name", ""),
                "range": self._first(form, "spell_range", ""),
                "duration": self._first(form, "spell_duration", ""),
                "desc": self._first(form, "spell_desc", ""),
            }
            ok, msg = GAME.add_or_update_spell(
                lid, sp_level, spell_obj, original_name=orig_name, original_level=orig_level
            )
            q = {"sid": sid, "list": lid, "msg": msg, "kind": "ok" if ok else "warn"}
            if not ok and orig_name:
                q["edit_spell"] = orig_name
                q["edit_level"] = orig_level
            elif ok:
                q["level"] = sp_level
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        if path == "/action/delete_spell":
            lid = self._first(form, "list_id", "").strip().lower()
            sp_level = self._first(form, "spell_level", "").strip()
            sp_name = self._first(form, "spell_name", "").strip()
            ok, msg = GAME.delete_spell(lid, sp_level, sp_name)
            q = {"sid": sid, "list": lid, "msg": msg, "kind": "info" if ok else "warn"}
            self._redirect(f"/spells?{urllib.parse.urlencode(q)}#spell-workspace")
            return

        self._redirect(f"/?sid={urllib.parse.quote(sid)}")


def main() -> None:
    global GAME, STORAGE, METRICS
    parser = argparse.ArgumentParser(description="Basic Fantasy Folio — Native Python Web Server")
    parser.add_argument("--host", default=os.environ.get("BFRPG_HOST") or os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("BFRPG_PORT") or os.environ.get("PORT", "3000")))
    parser.add_argument("--workers", type=int, default=MAX_WORKERS)
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--storage-dir", default=str(STORAGE_DIR))
    parser.add_argument("--storage-backend", choices=("json", "sqlite"), default=STORAGE.backend)
    args = parser.parse_args()

    cli_data = Path(args.data_dir)
    cli_storage = Path(args.storage_dir)
    if cli_data.resolve() != DATA_DIR.resolve() or cli_storage.resolve() != STORAGE_DIR.resolve():
        GAME = GameData(ROOT_DIR, data_dir=cli_data, storage_dir=cli_storage)
    if cli_storage.resolve() != STORAGE.storage_dir.resolve() or args.storage_backend != STORAGE.backend:
        STORAGE = Storage(cli_storage, backend=args.storage_backend)
    workers = max(4, min(256, int(args.workers)))
    METRICS.max_workers = workers

    httpd = PooledThreadingHTTPServer((args.host, args.port), FolioHandler, max_workers=workers)
    log_event(
        LOGGER,
        "server_start",
        host=args.host,
        port=args.port,
        workers=workers,
        listen_backlog=httpd.request_queue_size,
        storage_backend=STORAGE.backend,
        storage_dir=str(STORAGE.storage_dir),
        data_dir=str(GAME.data_dir),
        log_format=os.environ.get("LOG_FORMAT", "json"),
        races=len(GAME.races),
        classes=len(GAME.classes),
        encounters=len(GAME.encounters),
        plugins_enabled=sum(1 for p in GAME.plugins_meta if p.get("enabled")),
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log_event(LOGGER, "server_shutdown", host=args.host, port=args.port)
        httpd.server_close()


if __name__ == "__main__":
    main()
