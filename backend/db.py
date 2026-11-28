"""Lightweight SQLite (WAL) persistence for device-bound anonymous history & 2h TTL cleanup."""

import json
import sqlite3
import threading
import time
from typing import Any

from .config import DB_PATH

ACTIVE_JOB_STATUSES = ("queued", "generating", "rendering", "verifying")


class StudioDB:
    """Thread-safe zero-dependency SQLite WAL store for single-container deployment."""

    def __init__(self, db_path=DB_PATH):
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=15.0, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL;")
        con.execute("PRAGMA synchronous=NORMAL;")
        return con

    def _init_schema(self):
        with self._lock, self._conn() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    files_deleted INTEGER NOT NULL DEFAULT 0,
                    payload_json TEXT NOT NULL
                );
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_device ON jobs(device_id, created_at DESC);")
            con.execute("CREATE INDEX IF NOT EXISTS idx_jobs_expires ON jobs(files_deleted, expires_at);")

    def upsert_job(self, job: dict[str, Any]):
        now = round(time.time(), 2)
        job["updated_at"] = now
        with self._lock, self._conn() as con:
            con.execute(
                """
                INSERT INTO jobs (job_id, device_id, status, created_at, updated_at, expires_at, files_deleted, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status,
                    updated_at=excluded.updated_at,
                    expires_at=excluded.expires_at,
                    files_deleted=excluded.files_deleted,
                    payload_json=excluded.payload_json
                """,
                (
                    job["job_id"],
                    job["device_id"],
                    job["status"],
                    float(job["created_at"]),
                    now,
                    float(job["expires_at"]),
                    1 if job.get("files_deleted") else 0,
                    json.dumps(job, ensure_ascii=False),
                ),
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as con:
            row = con.execute("SELECT payload_json FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return json.loads(row["payload_json"]) if row else None

    def list_device_jobs(self, device_id: str, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._conn() as con:
            rows = con.execute(
                "SELECT payload_json FROM jobs WHERE device_id = ? ORDER BY created_at DESC LIMIT ?",
                (device_id, limit),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]

    def get_active_device_job(self, device_id: str) -> dict[str, Any] | None:
        with self._lock, self._conn() as con:
            row = con.execute(
                "SELECT payload_json FROM jobs WHERE device_id = ? AND status IN ('queued', 'generating', 'rendering', 'verifying') ORDER BY created_at DESC LIMIT 1",
                (device_id,),
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None

    def count_active_device_renders(self, device_id: str) -> int:
        with self._lock, self._conn() as con:
            row = con.execute(
                "SELECT COUNT(1) AS cnt FROM jobs WHERE device_id = ? AND status IN ('queued', 'generating', 'rendering', 'verifying')",
                (device_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def list_expired_with_files(self, now_ts: float) -> list[dict[str, Any]]:
        with self._lock, self._conn() as con:
            rows = con.execute(
                "SELECT payload_json FROM jobs WHERE files_deleted = 0 AND expires_at <= ? AND status NOT IN ('queued', 'generating', 'rendering', 'verifying')",
                (now_ts,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]


db = StudioDB()
