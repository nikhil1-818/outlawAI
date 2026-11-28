"""Standalone Location Processor service.

Consumes queued GPS events from SQLite, updates each van's latest processed
position, ETA, and delivery-zone alerts idempotently, and exposes a small
internal HTTP control surface. Slow mode lives strictly in process memory so
a container/process restart always boots back into normal mode while queued
events in SQLite survive.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastapi import FastAPI

from .config import settings
from .db import db_session, init_db, utc_now_iso
from .routes_data import VAN_ROUTES, compute_eta, is_in_delivery_zone

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [location-processor] %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)


class ProcessorRuntimeState:
    """In-memory slow mode flag (intentionally non-persistent across restarts)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._slow_mode = False
        self.started_at = utc_now_iso()
        self.wake_event = threading.Event()
        self.stop_event = threading.Event()

    @property
    def slow_mode(self) -> bool:
        with self._lock:
            return self._slow_mode

    @property
    def mode_name(self) -> str:
        return "slow" if self.slow_mode else "normal"

    def set_slow_mode(self, enabled: bool) -> str:
        with self._lock:
            self._slow_mode = enabled
        self.wake_event.set()
        return self.mode_name


runtime_state = ProcessorRuntimeState()


def recover_interrupted_events(conn: sqlite3.Connection) -> int:
    """Reset any events left in 'processing' state back to 'pending' on startup."""
    cursor = conn.execute(
        """
        UPDATE gps_queue
        SET status = 'pending', processing_started_at = NULL
        WHERE status = 'processing'
        """
    )
    return cursor.rowcount


def process_single_event(
    conn: sqlite3.Connection,
    event_row: sqlite3.Row | dict[str, Any],
    processing_started_at: str,
    started_perf: float,
    mode_name: str,
) -> bool:
    """Process one GPS event idempotently inside a transaction.

    - Never overwrites a newer seq for the same run_id.
    - Never duplicates a delivery-zone alert for the same (run_id, van_id, zone_name).
    - Skips stale events from an older run after a reset, while marking them completed.
    """
    van_id = event_row["van_id"]
    run_id = event_row["run_id"]
    seq = int(event_row["seq"])
    x = float(event_row["x"])
    y = float(event_row["y"])
    progress = float(event_row["route_progress"])
    event_id = event_row["event_id"]
    generated_at = event_row["generated_at"]

    route = VAN_ROUTES.get(van_id)
    eta_seconds, eta_target = (
        compute_eta(van_id, progress, settings.route_cycle_seconds) if route else (0.0, "Unknown")
    )

    conn.execute("BEGIN IMMEDIATE;")
    try:
        demo = conn.execute("SELECT run_id FROM demo_state WHERE id = 1").fetchone()
        active_run_id = demo["run_id"] if demo else run_id

        if run_id == active_run_id and route is not None:
            current = conn.execute(
                "SELECT run_id, last_seq FROM van_latest_position WHERE van_id = ?",
                (van_id,),
            ).fetchone()

            should_update = (
                current is None
                or current["run_id"] != run_id
                or seq > int(current["last_seq"])
            )

            now_done = utc_now_iso()
            if should_update:
                conn.execute(
                    """
                    UPDATE van_latest_position
                    SET run_id = ?, last_seq = ?, last_event_id = ?,
                        x = ?, y = ?, route_progress = ?,
                        eta_seconds = ?, eta_target = ?,
                        last_gps_generated_at = ?, last_processed_at = ?
                    WHERE van_id = ?
                    """,
                    (
                        run_id,
                        seq,
                        event_id,
                        x,
                        y,
                        progress,
                        eta_seconds,
                        eta_target,
                        generated_at,
                        now_done,
                        van_id,
                    ),
                )

            if is_in_delivery_zone(van_id, x, y):
                alert_id = f"alert-{run_id}-{van_id}"
                message = (
                    f"{route.van_name} ({van_id}) entered {route.delivery_zone.name} "
                    f"with parcel {route.primary_parcel_id}"
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO delivery_alerts (
                        alert_id, run_id, van_id, parcel_id, zone_name,
                        event_id, message, triggered_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        alert_id,
                        run_id,
                        van_id,
                        route.primary_parcel_id,
                        route.delivery_zone.name,
                        event_id,
                        message,
                        now_done,
                    ),
                )
        else:
            now_done = utc_now_iso()

        duration_ms = round((time.perf_counter() - started_perf) * 1000.0, 2)
        conn.execute(
            """
            UPDATE gps_queue
            SET status = 'completed',
                processing_started_at = ?,
                completed_at = ?,
                processing_duration_ms = ?
            WHERE event_id = ?
            """,
            (processing_started_at, now_done, duration_ms, event_id),
        )
        conn.execute(
            """
            INSERT INTO processor_heartbeat (
                id, status, mode, started_at, last_heartbeat_at,
                processed_total, last_processing_duration_ms, processing_duration_sum_ms
            ) VALUES (1, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                mode = excluded.mode,
                started_at = excluded.started_at,
                last_heartbeat_at = excluded.last_heartbeat_at,
                processed_total = processor_heartbeat.processed_total + 1,
                last_processing_duration_ms = excluded.last_processing_duration_ms,
                processing_duration_sum_ms = processor_heartbeat.processing_duration_sum_ms + excluded.processing_duration_sum_ms
            """,
            (
                "slowdown" if mode_name == "slow" else "healthy",
                mode_name,
                runtime_state.started_at,
                now_done,
                duration_ms,
                duration_ms,
            ),
        )
        conn.execute("COMMIT;")
        return True
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def claim_next_pending_event(conn: sqlite3.Connection) -> tuple[sqlite3.Row | None, str]:
    """Atomically claim the oldest pending GPS event from gps_queue."""
    started_at = utc_now_iso()
    conn.execute("BEGIN IMMEDIATE;")
    try:
        row = conn.execute(
            """
            SELECT id, event_id, run_id, seq, van_id, x, y,
                   route_progress, waypoint_index, generated_at
            FROM gps_queue
            WHERE status = 'pending'
            ORDER BY id ASC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            conn.execute("ROLLBACK;")
            return None, started_at

        conn.execute(
            """
            UPDATE gps_queue
            SET status = 'processing', processing_started_at = ?
            WHERE id = ?
            """,
            (started_at, row["id"]),
        )
        conn.execute("COMMIT;")
        return row, started_at
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def prune_old_completed_events(conn: sqlite3.Connection, keep_latest: int = 1000) -> int:
    """Keep completed queue history bounded during long runs without touching pending rows."""
    cursor = conn.execute(
        """
        DELETE FROM gps_queue
        WHERE status = 'completed'
          AND id NOT IN (
              SELECT id FROM gps_queue
              WHERE status = 'completed'
              ORDER BY id DESC
              LIMIT ?
          )
        """,
        (keep_latest,),
    )
    return cursor.rowcount


def write_heartbeat(conn: sqlite3.Connection) -> None:
    """Update processor liveness and current in-memory mode."""
    now = utc_now_iso()
    mode = runtime_state.mode_name
    status = "slowdown" if mode == "slow" else "healthy"
    conn.execute(
        """
        INSERT INTO processor_heartbeat (
            id, status, mode, started_at, last_heartbeat_at,
            processed_total, last_processing_duration_ms, processing_duration_sum_ms
        ) VALUES (1, ?, ?, ?, ?, 0, 0.0, 0.0)
        ON CONFLICT(id) DO UPDATE SET
            status = excluded.status,
            mode = excluded.mode,
            started_at = excluded.started_at,
            last_heartbeat_at = excluded.last_heartbeat_at
        """,
        (status, mode, runtime_state.started_at, now),
    )


def processor_worker_loop() -> None:
    """Background worker consuming GPS events from SQLite."""
    init_db()
    with db_session() as conn:
        recovered = recover_interrupted_events(conn)
        if recovered:
            logger.info("Recovered %d interrupted event(s) back to pending", recovered)
        write_heartbeat(conn)

    logger.info("Location processor started in %s mode", runtime_state.mode_name)
    last_hb_ts = 0.0
    last_prune_ts = time.monotonic()

    while not runtime_state.stop_event.is_set():
        runtime_state.wake_event.clear()
        try:
            with db_session() as conn:
                now_mono = time.monotonic()
                if now_mono - last_hb_ts >= 0.5:
                    write_heartbeat(conn)
                    last_hb_ts = now_mono
                if now_mono - last_prune_ts >= 15.0:
                    prune_old_completed_events(conn)
                    last_prune_ts = now_mono

                event_row, started_at = claim_next_pending_event(conn)

            if event_row is None:
                # Wait briefly for new events or a mode change without holding a DB connection
                runtime_state.wake_event.wait(timeout=0.15)
                continue

            started_perf = time.perf_counter()
            if runtime_state.slow_mode:
                # Sleep in small chunks so Stop or Resume Processing wakes immediately
                deadline = time.monotonic() + settings.slow_process_delay_seconds
                while not runtime_state.stop_event.is_set() and runtime_state.slow_mode:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    if time.monotonic() - last_hb_ts >= 0.5:
                        with db_session() as conn:
                            write_heartbeat(conn)
                        last_hb_ts = time.monotonic()
                    runtime_state.wake_event.wait(timeout=min(0.2, remaining))
                    runtime_state.wake_event.clear()

            with db_session() as conn:
                process_single_event(
                    conn,
                    event_row=event_row,
                    processing_started_at=started_at,
                    started_perf=started_perf,
                    mode_name=runtime_state.mode_name,
                )
            last_hb_ts = time.monotonic()

            if not runtime_state.slow_mode and settings.normal_process_interval_seconds > 0:
                time.sleep(settings.normal_process_interval_seconds)
        except sqlite3.Error as exc:
            logger.warning("SQLite transient error in processor: %s", exc)
            time.sleep(0.3)
        except Exception:
            logger.exception("Unexpected error in processor loop")
            time.sleep(0.5)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    worker = threading.Thread(target=processor_worker_loop, daemon=True, name="processor-worker")
    worker.start()
    yield
    runtime_state.stop_event.set()
    runtime_state.wake_event.set()
    worker.join(timeout=3.0)


app = FastAPI(title="Location Processor Control", lifespan=lifespan)


@app.get("/health")
def processor_health() -> dict[str, Any]:
    return {
        "service": "location-processor",
        "status": "slowdown" if runtime_state.slow_mode else "healthy",
        "mode": runtime_state.mode_name,
        "started_at": runtime_state.started_at,
        "timestamp": utc_now_iso(),
    }


@app.get("/internal/mode")
def get_mode() -> dict[str, Any]:
    return {"mode": runtime_state.mode_name, "slow_mode": runtime_state.slow_mode}


@app.post("/internal/slowdown")
def enable_slowdown() -> dict[str, Any]:
    mode = runtime_state.set_slow_mode(True)
    with db_session() as conn:
        write_heartbeat(conn)
    logger.warning("Location processor switched to SLOW mode")
    return {"mode": mode, "slow_mode": True}


@app.post("/internal/resume")
def resume_normal() -> dict[str, Any]:
    mode = runtime_state.set_slow_mode(False)
    with db_session() as conn:
        write_heartbeat(conn)
    logger.info("Location processor resumed NORMAL mode")
    return {"mode": mode, "slow_mode": False}


if __name__ == "__main__":
    uvicorn.run(
        "app.location_processor:app",
        host=settings.processor_host,
        port=settings.processor_port,
        log_level="info",
    )
