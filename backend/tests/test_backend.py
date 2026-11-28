"""Automated tests for Live Parcel Delivery Control Room backend."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import config, db, delivery_api, gps_simulator, location_processor, routes_data  # noqa: E402


@pytest.fixture()
def temp_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    db_file = str(tmp_path / "test_control_room.db")
    monkeypatch.setattr(config, "settings", config.Settings(database_path=db_file))
    monkeypatch.setattr(db, "settings", config.settings)
    monkeypatch.setattr(delivery_api, "settings", config.settings)
    monkeypatch.setattr(location_processor, "settings", config.settings)
    monkeypatch.setattr(gps_simulator, "settings", config.settings)
    db.init_db(db_file)
    return db_file


def test_read_only_endpoints_and_parcel_lookup(temp_db_path: str) -> None:
    client = TestClient(delivery_api.app)

    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["demo"]["state"] == "idle"
    assert "location_processor" in body["components"]

    routes = client.get("/api/routes")
    assert routes.status_code == 200
    assert len(routes.json()["vans"]) == 3

    tracking = client.get("/api/tracking")
    assert tracking.status_code == 200
    assert len(tracking.json()["vans"]) == 3
    assert tracking.json()["control_state"] == "idle"

    parcel = client.get("/api/parcels/pcl-101")
    assert parcel.status_code == 200
    assert parcel.json()["parcel_id"] == "PCL-101"
    assert parcel.json()["van_id"] == "VAN-01"

    missing = client.get("/api/parcels/PCL-999")
    assert missing.status_code == 404

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "parcel_queue_depth" in metrics.text
    assert "parcel_oldest_pending_event_age_seconds" in metrics.text
    assert "parcel_gps_input_events_total" in metrics.text
    assert "parcel_processed_events_total" in metrics.text
    assert "parcel_latest_location_age_seconds" in metrics.text
    assert "parcel_processor_alive" in metrics.text
    assert "parcel_simulator_alive" in metrics.text
    assert "parcel_demo_running" in metrics.text
    assert "parcel_active_alerts" in metrics.text


def test_idempotent_event_processing_and_alert_deduplication(temp_db_path: str) -> None:
    with db.db_session(temp_db_path) as conn:
        run_id = conn.execute("SELECT run_id FROM demo_state WHERE id = 1").fetchone()["run_id"]
        zone = routes_data.VAN_ROUTES["VAN-01"].delivery_zone

        # Insert seq 10 inside delivery zone and seq 9 outside
        conn.execute(
            """
            INSERT INTO gps_queue (event_id, run_id, seq, van_id, x, y, route_progress, waypoint_index, generated_at, status)
            VALUES
              ('evt-10', ?, 10, 'VAN-01', ?, ?, 0.45, 5, '2026-11-28T00:00:10Z', 'pending'),
              ('evt-09', ?, 9,  'VAN-01', 120.0, 140.0, 0.15, 1, '2026-11-28T00:00:09Z', 'pending'),
              ('evt-11', ?, 11, 'VAN-01', ?, ?, 0.46, 5, '2026-11-28T00:00:11Z', 'pending')
            """,
            (run_id, zone.x, zone.y, run_id, run_id, zone.x + 2, zone.y),
        )

        evt10 = conn.execute("SELECT * FROM gps_queue WHERE event_id = 'evt-10'").fetchone()
        evt09 = conn.execute("SELECT * FROM gps_queue WHERE event_id = 'evt-09'").fetchone()
        evt11 = conn.execute("SELECT * FROM gps_queue WHERE event_id = 'evt-11'").fetchone()

        location_processor.process_single_event(conn, evt10, "2026-11-28T00:00:10Z", time.perf_counter(), "normal")
        # Out-of-order older seq 9 must not overwrite seq 10
        location_processor.process_single_event(conn, evt09, "2026-11-28T00:00:10Z", time.perf_counter(), "normal")
        van = conn.execute("SELECT last_seq, x FROM van_latest_position WHERE van_id = 'VAN-01'").fetchone()
        assert van["last_seq"] == 10
        assert van["x"] == zone.x

        # Repeated zone entry on seq 11 must not duplicate alert
        location_processor.process_single_event(conn, evt11, "2026-11-28T00:00:11Z", time.perf_counter(), "normal")
        alerts = conn.execute("SELECT * FROM delivery_alerts WHERE run_id = ? AND van_id = 'VAN-01'", (run_id,)).fetchall()
        assert len(alerts) == 1


def test_recover_interrupted_events_on_restart(temp_db_path: str) -> None:
    with db.db_session(temp_db_path) as conn:
        run_id = conn.execute("SELECT run_id FROM demo_state WHERE id = 1").fetchone()["run_id"]
        conn.execute(
            """
            INSERT INTO gps_queue (event_id, run_id, seq, van_id, x, y, route_progress, waypoint_index, generated_at, status, processing_started_at)
            VALUES ('evt-inflight', ?, 1, 'VAN-02', 200.0, 300.0, 0.1, 1, '2026-11-28T00:00:01Z', 'processing', '2026-11-28T00:00:01Z')
            """,
            (run_id,),
        )
        recovered = location_processor.recover_interrupted_events(conn)
        assert recovered == 1
        row = conn.execute("SELECT status FROM gps_queue WHERE event_id = 'evt-inflight'").fetchone()
        assert row["status"] == "pending"


def test_operator_token_guard_for_demo_controls(temp_db_path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    secured = config.Settings(database_path=temp_db_path, demo_control_token="secret-op")
    monkeypatch.setattr(delivery_api, "settings", secured)
    client = TestClient(delivery_api.app)

    denied = client.post("/api/demo/start")
    assert denied.status_code == 403

    allowed = client.post("/api/demo/start", headers={"X-Operator-Token": "secret-op"})
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "running"


def test_full_end_to_end_walkthrough_with_processor_restart(tmp_path: Path) -> None:
    """Launch real simulator, processor, and API processes and run steps 1-7."""
    db_file = str(tmp_path / "e2e.db")
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_PATH": db_file,
            "PROCESSOR_HOST": "127.0.0.1",
            "PROCESSOR_PORT": "18001",
            "PROCESSOR_URL": "http://127.0.0.1:18001",
            "API_HOST": "127.0.0.1",
            "API_PORT": "18000",
            "GPS_INTERVAL_SECONDS": "0.35",
            "NORMAL_PROCESS_INTERVAL_SECONDS": "0.02",
            "SLOW_PROCESS_DELAY_SECONDS": "0.9",
            "STALE_THRESHOLD_SECONDS": "1.6",
            "PROCESSOR_HEARTBEAT_TIMEOUT_SECONDS": "3.0",
            "ROUTE_CYCLE_SECONDS": "25.0",
        }
    )

    proc_proc = subprocess.Popen(
        [sys.executable, "-m", "app.location_processor"],
        cwd=str(BACKEND_DIR),
        env=env,
    )
    sim_proc = subprocess.Popen(
        [sys.executable, "-m", "app.gps_simulator"],
        cwd=str(BACKEND_DIR),
        env=env,
    )
    api_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.delivery_api:app", "--host", "127.0.0.1", "--port", "18000"],
        cwd=str(BACKEND_DIR),
        env=env,
    )

    api_base = "http://127.0.0.1:18000"
    try:
        # Wait for API and processor heartbeat
        deadline = time.time() + 15.0
        while time.time() < deadline:
            try:
                r = httpx.get(f"{api_base}/health", timeout=1.5)
                if r.status_code == 200 and r.json()["components"]["location_processor"]["alive"]:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        else:
            pytest.fail("Backend services did not become healthy in time")

        # 1. Start Demo and verify vans move
        assert httpx.post(f"{api_base}/api/demo/start", timeout=2.0).status_code == 200
        time.sleep(1.2)
        trk1 = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()
        assert trk1["control_state"] == "healthy"
        assert all(v["last_seq"] >= 1 and not v["is_stale"] for v in trk1["vans"])

        # 2. Search parcel while healthy
        p_ok = httpx.get(f"{api_base}/api/parcels/PCL-202", timeout=2.0)
        assert p_ok.status_code == 200
        assert p_ok.json()["van_id"] == "VAN-02"

        # 3. Enable Slowdown -> queue grows
        assert httpx.post(f"{api_base}/api/demo/slowdown", timeout=2.0).status_code == 200
        time.sleep(2.4)
        trk2 = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()
        assert trk2["processor"]["mode"] == "slow"
        assert trk2["queue"]["pending_count"] >= 3

        # 4. Wait until locations turn stale while Parcel Search still succeeds
        stale_seen = False
        wait_stale = time.time() + 8.0
        while time.time() < wait_stale:
            trk_s = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()
            if any(v["is_stale"] for v in trk_s["vans"]):
                stale_seen = True
                break
            time.sleep(0.3)
        assert stale_seen, "Expected at least one van location to become stale during slowdown"
        assert httpx.get(f"{api_base}/api/parcels/PCL-303", timeout=2.0).status_code == 200

        # 5. Resume Processing -> backlog drains and locations become fresh again
        assert httpx.post(f"{api_base}/api/demo/resume", timeout=2.0).status_code == 200
        drained = False
        wait_drain = time.time() + 10.0
        while time.time() < wait_drain:
            trk_r = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()
            if trk_r["queue"]["pending_count"] <= 2 and all(not v["is_stale"] for v in trk_r["vans"]):
                drained = True
                break
            time.sleep(0.25)
        assert drained, "Expected queue to drain and vans to recover freshness"

        # 6. Enable slowdown, build queue, then restart ONLY location_processor -> queued events survive & mode resets to normal
        assert httpx.post(f"{api_base}/api/demo/slowdown", timeout=2.0).status_code == 200
        time.sleep(1.6)
        proc_proc.terminate()
        proc_proc.wait(timeout=5)

        queued_while_down = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()["queue"]["pending_count"]
        assert queued_while_down >= 3

        proc_proc = subprocess.Popen(
            [sys.executable, "-m", "app.location_processor"],
            cwd=str(BACKEND_DIR),
            env=env,
        )
        recovered_after_restart = False
        wait_restart = time.time() + 10.0
        while time.time() < wait_restart:
            trk_p = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()
            if (
                trk_p["processor"]["alive"]
                and trk_p["processor"]["mode"] == "normal"
                and trk_p["queue"]["pending_count"] <= 2
            ):
                recovered_after_restart = True
                break
            time.sleep(0.25)
        assert recovered_after_restart, "Processor should boot in normal mode and drain surviving queued events"

        # 7. Reset Demo -> idle, queue empty, alerts cleared
        reset_resp = httpx.post(f"{api_base}/api/demo/reset", timeout=2.0)
        assert reset_resp.status_code == 200
        trk_end = httpx.get(f"{api_base}/api/tracking", timeout=2.0).json()
        alerts_end = httpx.get(f"{api_base}/api/alerts", timeout=2.0).json()
        assert trk_end["demo_status"] == "idle"
        assert trk_end["queue"]["pending_count"] == 0
        assert alerts_end["count"] == 0
    finally:
        for p in (proc_proc, sim_proc, api_proc):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    p.kill()
