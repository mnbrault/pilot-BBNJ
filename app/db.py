"""SQLite persistence — the local-first source of truth.

Every submission is written here *first*, synchronously, before any network
call. Nothing depends on connectivity to be saved. The sync worker later reads
rows whose ``sync_status = 'pending'`` and pushes them to IPFS.

WAL mode is enabled so the request handlers and the background sync worker can
read/write concurrently without blocking each other.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid           TEXT    NOT NULL UNIQUE,
    cert_hash      TEXT    NOT NULL,
    gps_lat        REAL,
    gps_lon        REAL,
    position_source TEXT   NOT NULL DEFAULT 'unknown',
    timestamp_utc  TEXT    NOT NULL,
    sample_type    TEXT    NOT NULL,
    depth_m        REAL,
    notes          TEXT    NOT NULL DEFAULT '',
    metadata_json  TEXT    NOT NULL,
    sync_status    TEXT    NOT NULL DEFAULT 'pending',  -- pending | synced | error
    ipfs_cid       TEXT,
    sync_attempts  INTEGER NOT NULL DEFAULT 0,
    last_error     TEXT,
    created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_samples_sync_status ON samples(sync_status);
"""


def init_db() -> None:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(SCHEMA)


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(settings.db_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def insert_sample(record: dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO samples
                (uuid, cert_hash, gps_lat, gps_lon, position_source,
                 timestamp_utc, sample_type, depth_m, notes, metadata_json,
                 sync_status)
            VALUES
                (:uuid, :cert_hash, :gps_lat, :gps_lon, :position_source,
                 :timestamp_utc, :sample_type, :depth_m, :notes, :metadata_json,
                 'pending')
            """,
            record,
        )


def get_sample(uuid: str) -> sqlite3.Row | None:
    with _connect() as conn:
        cur = conn.execute("SELECT * FROM samples WHERE uuid = ?", (uuid,))
        return cur.fetchone()


def list_pending(limit: int) -> list[sqlite3.Row]:
    with _connect() as conn:
        cur = conn.execute(
            "SELECT * FROM samples WHERE sync_status = 'pending' "
            "ORDER BY id ASC LIMIT ?",
            (limit,),
        )
        return cur.fetchall()


def mark_synced(uuid: str, cid: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE samples SET sync_status='synced', ipfs_cid=?, last_error=NULL, "
            "sync_attempts = sync_attempts + 1 WHERE uuid = ?",
            (cid, uuid),
        )


def mark_error(uuid: str, error: str) -> None:
    """Record a failed sync attempt but keep the row 'pending' so it is retried
    (zero data loss). ``last_error`` and ``sync_attempts`` aid diagnostics."""
    with _connect() as conn:
        conn.execute(
            "UPDATE samples SET last_error=?, sync_attempts = sync_attempts + 1 "
            "WHERE uuid = ?",
            (error[:1000], uuid),
        )


def counts() -> dict[str, int]:
    with _connect() as conn:
        cur = conn.execute(
            "SELECT sync_status, COUNT(*) AS n FROM samples GROUP BY sync_status"
        )
        rows = {r["sync_status"]: r["n"] for r in cur.fetchall()}
    total = sum(rows.values())
    return {
        "total": total,
        "pending": rows.get("pending", 0),
        "synced": rows.get("synced", 0),
        "error": rows.get("error", 0),
    }


EXPORT_COLUMNS = [
    "uuid", "cert_hash", "sample_type", "depth_m", "gps_lat", "gps_lon",
    "position_source", "timestamp_utc", "notes", "sync_status", "ipfs_cid",
    "created_at",
]


def all_rows() -> list[sqlite3.Row]:
    """Every sample, oldest first — used for CSV export."""
    with _connect() as conn:
        cur = conn.execute(
            f"SELECT {', '.join(EXPORT_COLUMNS)} FROM samples ORDER BY id ASC"
        )
        return cur.fetchall()


def backup_to(dst_path: str) -> None:
    """Write a *consistent* snapshot of the DB via SQLite's backup API.

    Safe to run while the app writes (WAL) — unlike a raw file copy, this can't
    capture a half-written page. Used by the periodic backup worker.
    """
    src = sqlite3.connect(settings.db_path, timeout=30)
    dst = sqlite3.connect(dst_path)
    try:
        with dst:
            src.backup(dst)
    finally:
        src.close()
        dst.close()
