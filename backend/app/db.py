"""SQLite database initialization, WAL configuration, and shared state helpers."""

from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from .config import settings
from .routes_data import PARCEL_CATALOGUE, VAN_ROUTES, compute_eta, sample_route


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format with Z suffix."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_utc_iso(ts: str | None) -> datetime | None:
    """Parse an ISO-8601 UTC timestamp string into an aware datetime."""
    if not ts:
        return None
    normalized = ts.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def seconds_since(ts: str | None, now: datetime | None = None) -> float | None:
    """Return elapsed seconds from ts until now (UTC), clamped at >= 0."""
    parsed = parse_utc_iso(ts)
    if parsed is None:
        return None
    ref = now or datetime.now(timezone.utc)
    return round(max(0.0, (ref - parsed).total_seconds()), 2)


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection tuned for multi-container WAL concurrency."""
    path = db_path or settings.database_path
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


@contextmanager
def db_session(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a SQLite connection and closing it on exit."""
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> None:
    """Create tables if missing and seed initial demo state and parcel catalogue."""
    with db_session(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS demo_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                run_id TEXT NOT NULL,
                status TEXT NOT NULL,
                gps_interval_seconds REAL NOT NULL,
                stale_threshold_seconds REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS parcels (
                parcel_id TEXT PRIMARY KEY,
                van_id TEXT NOT NULL,
                recipient_name TEXT NOT NULL,
                delivery_address TEXT NOT NULL,
                zone_name TEXT NOT NULL,
                contents_summary TEXT NOT NULL,
                weight_kg REAL NOT NULL,
                priority TEXT NOT NULL,
                scheduled_window TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS gps_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT UNIQUE NOT NULL,
                run_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                van_id TEXT NOT NULL,
                x REAL NOT NULL,
                y REAL NOT NULL,
                route_progress REAL NOT NULL,
                waypoint_index INTEGER NOT NULL,
                generated_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                processing_started_at TEXT,
                completed_at TEXT,
                processing_duration_ms REAL
            );

            CREATE INDEX IF NOT EXISTS idx_gps_queue_status_id
                ON gps_queue(status, id);

            CREATE INDEX IF NOT EXISTS idx_gps_queue_run_status
                ON gps_queue(run_id, status);

            CREATE TABLE IF NOT EXISTS van_latest_position (
                van_id TEXT PRIMARY KEY,
                van_name TEXT NOT NULL,
                parcel_id TEXT NOT NULL,
                run_id TEXT NOT NULL,
                last_seq INTEGER NOT NULL,
                last_event_id TEXT,
                x REAL NOT NULL,
                y REAL NOT NULL,
                route_progress REAL NOT NULL,
                eta_seconds REAL NOT NULL,
                eta_target TEXT NOT NULL,
                last_gps_generated_at TEXT,
                last_processed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS delivery_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_id TEXT UNIQUE NOT NULL,
                run_id TEXT NOT NULL,
                van_id TEXT NOT NULL,
                parcel_id TEXT NOT NULL,
                zone_name TEXT NOT NULL,
                event_id TEXT NOT NULL,
                message TEXT NOT NULL,
                triggered_at TEXT NOT NULL,
                UNIQUE(run_id, van_id, zone_name)
            );

            CREATE TABLE IF NOT EXISTS processor_heartbeat (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                status TEXT NOT NULL,
                mode TEXT NOT NULL,
                started_at TEXT NOT NULL,
                last_heartbeat_at TEXT NOT NULL,
                processed_total INTEGER NOT NULL DEFAULT 0,
                last_processing_duration_ms REAL NOT NULL DEFAULT 0.0,
                processing_duration_sum_ms REAL NOT NULL DEFAULT 0.0
            );

            CREATE TABLE IF NOT EXISTS simulator_heartbeat (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                status TEXT NOT NULL,
                last_heartbeat_at TEXT NOT NULL,
                generated_total INTEGER NOT NULL DEFAULT 0
            );
            """
        )

        # Safe migration if an existing database was created before processing_duration_sum_ms existed
        proc_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(processor_heartbeat)").fetchall()
        }
        if "processing_duration_sum_ms" not in proc_cols:
            conn.execute(
                "ALTER TABLE processor_heartbeat ADD COLUMN processing_duration_sum_ms REAL NOT NULL DEFAULT 0.0;"
            )

        now = utc_now_iso()
        existing_demo = conn.execute("SELECT run_id FROM demo_state WHERE id = 1").fetchone()
        if existing_demo is None:
            initial_run_id = f"run-{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO demo_state (
                    id, run_id, status, gps_interval_seconds, stale_threshold_seconds, updated_at
                ) VALUES (1, ?, 'idle', ?, ?, ?)
                """,
                (
                    initial_run_id,
                    settings.gps_interval_seconds,
                    settings.stale_threshold_seconds,
                    now,
                ),
            )
            seed_van_positions(conn, initial_run_id)
        else:
            existing_vans = conn.execute("SELECT COUNT(*) AS cnt FROM van_latest_position").fetchone()["cnt"]
            if existing_vans == 0:
                seed_van_positions(conn, existing_demo["run_id"])

        for parcel in PARCEL_CATALOGUE:
            conn.execute(
                """
                INSERT OR REPLACE INTO parcels (
                    parcel_id, van_id, recipient_name, delivery_address, zone_name,
                    contents_summary, weight_kg, priority, scheduled_window
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    parcel["parcel_id"],
                    parcel["van_id"],
                    parcel["recipient_name"],
                    parcel["delivery_address"],
                    parcel["zone_name"],
                    parcel["contents_summary"],
                    parcel["weight_kg"],
                    parcel["priority"],
                    parcel["scheduled_window"],
                ),
            )


def seed_van_positions(conn: sqlite3.Connection, run_id: str) -> None:
    """Reset van_latest_position rows to starting coordinates for a run."""
    for van_id, route in VAN_ROUTES.items():
        x, y, _ = sample_route(van_id, route.initial_progress)
        eta_seconds, eta_target = compute_eta(van_id, route.initial_progress, settings.route_cycle_seconds)
        conn.execute(
            """
            INSERT OR REPLACE INTO van_latest_position (
                van_id, van_name, parcel_id, run_id, last_seq, last_event_id,
                x, y, route_progress, eta_seconds, eta_target,
                last_gps_generated_at, last_processed_at
            ) VALUES (?, ?, ?, ?, 0, NULL, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                van_id,
                route.van_name,
                route.primary_parcel_id,
                run_id,
                x,
                y,
                route.initial_progress,
                eta_seconds,
                eta_target,
            ),
        )


def reset_demo_state(conn: sqlite3.Connection) -> str:
    """Clear queued events, alerts, and van positions, creating a fresh idle run."""
    new_run_id = f"run-{uuid.uuid4().hex[:8]}"
    now = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE;")
    try:
        conn.execute("DELETE FROM gps_queue;")
        conn.execute("DELETE FROM delivery_alerts;")
        conn.execute(
            """
            UPDATE demo_state
            SET run_id = ?, status = 'idle', updated_at = ?
            WHERE id = 1
            """,
            (new_run_id, now),
        )
        seed_van_positions(conn, new_run_id)
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise
    return new_run_id
