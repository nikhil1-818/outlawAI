"""Standalone GPS Simulator service.

Generates numbered GPS events for three delivery vans at a steady interval
whenever demo_state.status == 'running'. Runs independently of the Location
Processor so events continue accumulating even during a processor slowdown.
"""

from __future__ import annotations

import logging
import signal
import sqlite3
import time

from .config import settings
from .db import db_session, init_db, utc_now_iso
from .routes_data import VAN_ROUTES, sample_route

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [gps-simulator] %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)


def generate_tick_for_run(conn: sqlite3.Connection, run_id: str, cycle_seconds: float, interval_seconds: float) -> int:
    """Emit one numbered GPS event per van for the given run_id. Returns count inserted."""
    now = utc_now_iso()
    step_progress = interval_seconds / max(1.0, cycle_seconds)

    conn.execute("BEGIN IMMEDIATE;")
    try:
        # Re-check run_id & status inside transaction to avoid writing into a reset run.
        state = conn.execute("SELECT run_id, status FROM demo_state WHERE id = 1").fetchone()
        if state is None or state["status"] != "running" or state["run_id"] != run_id:
            conn.execute("ROLLBACK;")
            return 0

        inserted = 0
        for van_id, route in VAN_ROUTES.items():
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM gps_queue WHERE run_id = ? AND van_id = ?",
                (run_id, van_id),
            ).fetchone()
            next_seq = int(row["max_seq"]) + 1
            progress = (route.initial_progress + next_seq * step_progress) % 1.0
            x, y, waypoint_idx = sample_route(van_id, progress)
            event_id = f"evt-{run_id}-{van_id}-{next_seq:05d}"

            conn.execute(
                """
                INSERT OR IGNORE INTO gps_queue (
                    event_id, run_id, seq, van_id, x, y,
                    route_progress, waypoint_index, generated_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (event_id, run_id, next_seq, van_id, x, y, round(progress, 6), waypoint_idx, now),
            )
            inserted += 1

        conn.execute(
            """
            INSERT INTO simulator_heartbeat (id, status, last_heartbeat_at, generated_total)
            VALUES (1, 'running', ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = 'running',
                last_heartbeat_at = excluded.last_heartbeat_at,
                generated_total = simulator_heartbeat.generated_total + excluded.generated_total
            """,
            (now, inserted),
        )
        conn.execute("COMMIT;")
        return inserted
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def update_simulator_heartbeat(conn: sqlite3.Connection, status: str) -> None:
    """Record simulator liveness when idle."""
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO simulator_heartbeat (id, status, last_heartbeat_at, generated_total)
        VALUES (1, ?, ?, 0)
        ON CONFLICT(id) DO UPDATE SET
            status = excluded.status,
            last_heartbeat_at = excluded.last_heartbeat_at
        """,
        (status, now),
    )


def run_simulator_loop() -> None:
    """Main loop for the standalone GPS Simulator process."""
    init_db()
    stop_requested = False

    def _handle_stop(signum: int, _frame: object) -> None:
        nonlocal stop_requested
        logger.info("Received signal %s, shutting down GPS simulator", signum)
        stop_requested = True

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    logger.info("GPS simulator started (interval=%.2fs)", settings.gps_interval_seconds)

    while not stop_requested:
        tick_start = time.monotonic()
        sleep_for = 0.35

        try:
            with db_session() as conn:
                state = conn.execute(
                    "SELECT run_id, status, gps_interval_seconds FROM demo_state WHERE id = 1"
                ).fetchone()
                if state is not None and state["status"] == "running":
                    interval = float(state["gps_interval_seconds"])
                    generate_tick_for_run(
                        conn,
                        run_id=state["run_id"],
                        cycle_seconds=settings.route_cycle_seconds,
                        interval_seconds=interval,
                    )
                    sleep_for = interval
                else:
                    update_simulator_heartbeat(conn, "idle")
                    sleep_for = 0.35
        except sqlite3.Error as exc:
            logger.warning("SQLite transient error in simulator: %s", exc)
            sleep_for = 0.5

        elapsed = time.monotonic() - tick_start
        remaining = max(0.05, sleep_for - elapsed)
        deadline = time.monotonic() + remaining
        while not stop_requested and time.monotonic() < deadline:
            time.sleep(min(0.1, deadline - time.monotonic()))


if __name__ == "__main__":
    run_simulator_loop()
