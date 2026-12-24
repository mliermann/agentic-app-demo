"""Thread-safe persistent storage for sessions, saved characters, rosters, parties, and encounters.

Supports two zero-dependency backends selectable via ``backend`` / ``BFRPG_STORAGE_BACKEND``:
  - ``json``   (default): Atomic JSON files on disk with thread + optional fcntl file locking.
  - ``sqlite``: Built-in Python SQLite database (WAL mode) for transactional multi-request persistence.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

SAFE_SID_RE = re.compile(r"^[a-zA-Z0-9_-]{6,48}$")
VALID_BACKENDS = ("json", "sqlite")


class Storage:
    """Thread-safe persistent storage for draft sessions, saved characters, and saved rosters."""

    def __init__(
        self,
        data_dir: Path,
        backend: str | None = None,
        db_path: Path | None = None,
    ) -> None:
        self.storage_dir = Path(data_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        chosen = (backend or os.environ.get("BFRPG_STORAGE_BACKEND", "json")).strip().lower()
        if chosen not in VALID_BACKENDS:
            chosen = "json"
        self.backend = chosen

        self._lock = threading.RLock()
        self.sessions_dir = self.storage_dir / "sessions"
        self.saved_dir = self.storage_dir / "saved_characters"
        self.rosters_dir = self.storage_dir / "saved_rosters"
        self.parties_dir = self.storage_dir / "parties"
        self.funnel_sessions_dir = self.storage_dir / "funnel_sessions"
        self.encounter_sessions_dir = self.storage_dir / "encounter_sessions"
        self.db_path = Path(db_path) if db_path else (self.storage_dir / "bfrpg_folio.db")

        if self.backend == "sqlite":
            self._init_sqlite()
        else:
            self.sessions_dir.mkdir(parents=True, exist_ok=True)
            self.saved_dir.mkdir(parents=True, exist_ok=True)
            self.rosters_dir.mkdir(parents=True, exist_ok=True)
            self.parties_dir.mkdir(parents=True, exist_ok=True)
            self.funnel_sessions_dir.mkdir(parents=True, exist_ok=True)
            self.encounter_sessions_dir.mkdir(parents=True, exist_ok=True)

    # ── SQLite Helpers ──

    @contextmanager
    def _db_conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA busy_timeout = 10000")
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_sqlite(self) -> None:
        with self._db_conn() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    sid TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_characters (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    saved_at TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS saved_rosters (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    saved_at TEXT NOT NULL,
                    updated_ts REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS parties (
                    sid TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS funnel_sessions (
                    sid TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS encounter_sessions (
                    sid TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    # ── JSON File Helpers (Atomic + Locked) ──

    def _safe_path(self, directory: Path, key: str) -> Path | None:
        if not key or not SAFE_SID_RE.match(key):
            return None
        target = (directory / f"{key}.json").resolve()
        if target.parent != directory.resolve():
            return None
        return target

    def _read_json_file(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            with self._lock:
                with path.open("r", encoding="utf-8") as fh:
                    if fcntl is not None:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
                    try:
                        return json.loads(fh.read())
                    finally:
                        if fcntl is not None:
                            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            return None

    def _write_json_file(self, path: Path, payload: dict[str, Any]) -> None:
        text = json.dumps(payload, indent=2) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            tmp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=str(path.parent),
                    prefix=f".{path.stem}_",
                    suffix=".tmp",
                    delete=False,
                ) as tmp:
                    tmp_path = Path(tmp.name)
                    if fcntl is not None:
                        fcntl.flock(tmp.fileno(), fcntl.LOCK_EX)
                    tmp.write(text)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                os.replace(str(tmp_path), str(path))
            except Exception:
                if tmp_path is not None and tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass
                raise

    # ── Session Identifiers ──

    def new_sid(self) -> str:
        return uuid.uuid4().hex[:16]

    # ── Draft Character Sessions ──

    def get_session(self, sid: str) -> dict[str, Any] | None:
        if not sid or not SAFE_SID_RE.match(sid):
            return None
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                row = conn.execute("SELECT payload FROM sessions WHERE sid = ?", (sid,)).fetchone()
                return json.loads(row["payload"]) if row else None
        path = self._safe_path(self.sessions_dir, sid)
        return self._read_json_file(path) if path else None

    def save_session(self, sid: str, char: dict[str, Any]) -> None:
        if not sid or not SAFE_SID_RE.match(sid):
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        char["updated_at"] = now_iso
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO sessions (sid, payload, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(sid) DO UPDATE SET
                        payload = excluded.payload,
                        updated_at = excluded.updated_at
                    """,
                    (sid, json.dumps(char), now_iso),
                )
            return
        path = self._safe_path(self.sessions_dir, sid)
        if path:
            self._write_json_file(path, char)

    # ── Saved Characters ──

    def save_character(self, char: dict[str, Any]) -> str:
        cid = str(char.get("id") or uuid.uuid4().hex[:10])
        if not SAFE_SID_RE.match(cid):
            cid = uuid.uuid4().hex[:10]
        saved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        char["id"] = cid
        char["saved_at"] = saved_at
        if self.backend == "sqlite":
            now_ts = datetime.now(timezone.utc).timestamp()
            with self._db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO saved_characters (id, name, payload, saved_at, updated_ts)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        payload = excluded.payload,
                        saved_at = excluded.saved_at,
                        updated_ts = excluded.updated_ts
                    """,
                    (cid, str(char.get("name") or ""), json.dumps(char), saved_at, now_ts),
                )
            return cid
        path = self._safe_path(self.saved_dir, cid)
        if path:
            self._write_json_file(path, char)
        return cid

    def get_saved_character(self, cid: str) -> dict[str, Any] | None:
        if not cid or not SAFE_SID_RE.match(cid):
            return None
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                row = conn.execute("SELECT payload FROM saved_characters WHERE id = ?", (cid,)).fetchone()
                return json.loads(row["payload"]) if row else None
        path = self._safe_path(self.saved_dir, cid)
        return self._read_json_file(path) if path else None

    def list_saved_characters(self) -> list[dict[str, Any]]:
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                rows = conn.execute(
                    "SELECT payload FROM saved_characters ORDER BY updated_ts DESC, rowid DESC"
                ).fetchall()
                return [json.loads(r["payload"]) for r in rows]
        with self._lock:
            items: list[dict[str, Any]] = []
            paths = sorted(
                self.saved_dir.glob("*.json"),
                key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
                reverse=True,
            )
            for path in paths:
                obj = self._read_json_file(path)
                if obj is not None:
                    items.append(obj)
            return items

    def delete_saved_character(self, cid: str) -> bool:
        if not cid or not SAFE_SID_RE.match(cid):
            return False
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                cur = conn.execute("DELETE FROM saved_characters WHERE id = ?", (cid,))
                return cur.rowcount > 0
        with self._lock:
            path = self._safe_path(self.saved_dir, cid)
            if path and path.exists():
                path.unlink()
                return True
            return False

    # ── Saved Rosters (Persistent Roster Groups) ──

    def save_roster(self, roster: dict[str, Any]) -> str:
        rid = str(roster.get("id") or uuid.uuid4().hex[:10])
        if not SAFE_SID_RE.match(rid):
            rid = uuid.uuid4().hex[:10]
        saved_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        payload = dict(roster)
        payload["id"] = rid
        payload["name"] = str(payload.get("name") or "Adventuring Roster").strip() or "Adventuring Roster"
        payload["saved_at"] = saved_at
        payload.setdefault("character_ids", [str(m.get("id", "")) for m in payload.get("members", []) if m.get("id")])
        if self.backend == "sqlite":
            now_ts = datetime.now(timezone.utc).timestamp()
            with self._db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO saved_rosters (id, name, payload, saved_at, updated_ts)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        payload = excluded.payload,
                        saved_at = excluded.saved_at,
                        updated_ts = excluded.updated_ts
                    """,
                    (rid, payload["name"], json.dumps(payload), saved_at, now_ts),
                )
            return rid
        path = self._safe_path(self.rosters_dir, rid)
        if path:
            self._write_json_file(path, payload)
        return rid

    def get_roster(self, rid: str) -> dict[str, Any] | None:
        if not rid or not SAFE_SID_RE.match(rid):
            return None
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                row = conn.execute("SELECT payload FROM saved_rosters WHERE id = ?", (rid,)).fetchone()
                return json.loads(row["payload"]) if row else None
        path = self._safe_path(self.rosters_dir, rid)
        return self._read_json_file(path) if path else None

    def list_rosters(self) -> list[dict[str, Any]]:
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                rows = conn.execute(
                    "SELECT payload FROM saved_rosters ORDER BY updated_ts DESC, rowid DESC"
                ).fetchall()
                return [json.loads(r["payload"]) for r in rows]
        with self._lock:
            items: list[dict[str, Any]] = []
            if not self.rosters_dir.exists():
                return items
            paths = sorted(
                self.rosters_dir.glob("*.json"),
                key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
                reverse=True,
            )
            for path in paths:
                obj = self._read_json_file(path)
                if obj is not None:
                    items.append(obj)
            return items

    def delete_roster(self, rid: str) -> bool:
        if not rid or not SAFE_SID_RE.match(rid):
            return False
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                cur = conn.execute("DELETE FROM saved_rosters WHERE id = ?", (rid,))
                return cur.rowcount > 0
        with self._lock:
            path = self._safe_path(self.rosters_dir, rid)
            if path and path.exists():
                path.unlink()
                return True
            return False

    # ── Parties ──

    def get_party(self, sid: str) -> dict[str, Any] | None:
        if not sid or not SAFE_SID_RE.match(sid):
            return None
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                row = conn.execute("SELECT payload FROM parties WHERE sid = ?", (sid,)).fetchone()
                return json.loads(row["payload"]) if row else None
        path = self._safe_path(self.parties_dir, sid)
        return self._read_json_file(path) if path else None

    def save_party(self, sid: str, party: dict[str, Any]) -> None:
        if not sid or not SAFE_SID_RE.match(sid):
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        party["updated_at"] = now_iso
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO parties (sid, payload, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(sid) DO UPDATE SET
                        payload = excluded.payload,
                        updated_at = excluded.updated_at
                    """,
                    (sid, json.dumps(party), now_iso),
                )
            return
        path = self._safe_path(self.parties_dir, sid)
        if path:
            self._write_json_file(path, party)

    # ── Funnel Squads ──

    def get_funnel(self, sid: str) -> dict[str, Any] | None:
        if not sid or not SAFE_SID_RE.match(sid):
            return None
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                row = conn.execute("SELECT payload FROM funnel_sessions WHERE sid = ?", (sid,)).fetchone()
                return json.loads(row["payload"]) if row else None
        path = self._safe_path(self.funnel_sessions_dir, sid)
        return self._read_json_file(path) if path else None

    def save_funnel(self, sid: str, funnel: dict[str, Any]) -> None:
        if not sid or not SAFE_SID_RE.match(sid):
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        funnel["updated_at"] = now_iso
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO funnel_sessions (sid, payload, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(sid) DO UPDATE SET
                        payload = excluded.payload,
                        updated_at = excluded.updated_at
                    """,
                    (sid, json.dumps(funnel), now_iso),
                )
            return
        path = self._safe_path(self.funnel_sessions_dir, sid)
        if path:
            self._write_json_file(path, funnel)

    # ── Encounters ──

    def get_encounter(self, sid: str) -> dict[str, Any] | None:
        if not sid or not SAFE_SID_RE.match(sid):
            return None
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                row = conn.execute("SELECT payload FROM encounter_sessions WHERE sid = ?", (sid,)).fetchone()
                return json.loads(row["payload"]) if row else None
        path = self._safe_path(self.encounter_sessions_dir, sid)
        return self._read_json_file(path) if path else None

    def save_encounter(self, sid: str, encounter: dict[str, Any]) -> None:
        if not sid or not SAFE_SID_RE.match(sid):
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        encounter["updated_at"] = now_iso
        if self.backend == "sqlite":
            with self._db_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO encounter_sessions (sid, payload, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(sid) DO UPDATE SET
                        payload = excluded.payload,
                        updated_at = excluded.updated_at
                    """,
                    (sid, json.dumps(encounter), now_iso),
                )
            return
        path = self._safe_path(self.encounter_sessions_dir, sid)
        if path:
            self._write_json_file(path, encounter)

    # ── Diagnostics ──

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "storage_dir": str(self.storage_dir),
            "saved_characters": len(self.list_saved_characters()),
            "saved_rosters": len(self.list_rosters()),
        }
