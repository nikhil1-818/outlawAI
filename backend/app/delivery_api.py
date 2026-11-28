"""FastAPI Delivery API for Live Parcel Delivery Control Room.

Serves read-only tracking, ETA, alerts, parcel search, health, and Prometheus
metrics for both the local operator UI and remote monitoring laptops, plus
local/authenticated demo controls.
"""

from __future__ import annotations

import ipaddress
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import db_session, init_db, reset_demo_state, seconds_since, utc_now_iso
from .routes_data import VAN_ROUTES, route_metadata_payload

init_db()

app = FastAPI(
    title="Live Parcel Delivery Control Room API",
    version="1.0.0",
    description="Courier tracking, parcel catalogue lookup, alerts, and queue telemetry.",
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    if host in {"localhost", "testclient"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_private_proxy(host: str | None) -> bool:
    """Return True if request came from Docker bridge / local container proxy."""
    if not host:
        return False
    try:
        addr = ipaddress.ip_address(host)
        return addr.is_private or addr.is_loopback
    except ValueError:
        return False


def require_operator_access(
    request: Request,
    x_operator_token: str | None = Header(default=None),
) -> None:
    """Restrict demo control mutations to local operator or valid operator token."""
    if settings.demo_control_token:
        if x_operator_token == settings.demo_control_token:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid X-Operator-Token header required for demo controls.",
        )

    client_host = request.client.host if request.client else None
    if _is_loopback_host(client_host):
        return

    # Allow requests proxied by local frontend Nginx when original client is loopback
    forwarded_for = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    host_header = request.headers.get("host", "").split(":")[0].strip()
    if _is_private_proxy(client_host) and (
        _is_loopback_host(forwarded_for) or host_header in {"localhost", "127.0.0.1"}
    ):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Demo controls are restricted to the local operator.",
    )


def _read_processor_status(conn) -> dict[str, Any]:
    hb = conn.execute("SELECT * FROM processor_heartbeat WHERE id = 1").fetchone()
    if hb is None:
        return {
            "status": "offline",
            "mode": "unknown",
            "started_at": None,
            "last_heartbeat_at": None,
            "heartbeat_age_seconds": None,
            "alive": False,
            "processed_total": 0,
            "last_processing_duration_ms": 0.0,
        }
    age = seconds_since(hb["last_heartbeat_at"])
    alive = age is not None and age <= settings.processor_heartbeat_timeout_seconds
    return {
        "status": hb["status"] if alive else "offline",
        "mode": hb["mode"] if alive else "offline",
        "started_at": hb["started_at"],
        "last_heartbeat_at": hb["last_heartbeat_at"],
        "heartbeat_age_seconds": age,
        "alive": alive,
        "processed_total": int(hb["processed_total"]),
        "last_processing_duration_ms": float(hb["last_processing_duration_ms"]),
    }


def _read_simulator_status(conn) -> dict[str, Any]:
    hb = conn.execute("SELECT * FROM simulator_heartbeat WHERE id = 1").fetchone()
    if hb is None:
        return {
            "status": "offline",
            "last_heartbeat_at": None,
            "heartbeat_age_seconds": None,
            "alive": False,
            "generated_total": 0,
        }
    age = seconds_since(hb["last_heartbeat_at"])
    alive = age is not None and age <= settings.processor_heartbeat_timeout_seconds
    return {
        "status": hb["status"] if alive else "offline",
        "last_heartbeat_at": hb["last_heartbeat_at"],
        "heartbeat_age_seconds": age,
        "alive": alive,
        "generated_total": int(hb["generated_total"]),
    }


def _read_queue_summary(conn, run_id: str, now: datetime) -> dict[str, Any]:
    pending_row = conn.execute(
        """
        SELECT COUNT(*) AS pending_count, MIN(generated_at) AS oldest_pending_at
        FROM gps_queue
        WHERE status IN ('pending', 'processing')
        """
    ).fetchone()
    pending_count = int(pending_row["pending_count"])
    oldest_pending_age = seconds_since(pending_row["oldest_pending_at"], now=now) or 0.0

    run_counts = conn.execute(
        """
        SELECT
            COUNT(*) AS input_count,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_count
        FROM gps_queue
        WHERE run_id = ?
        """,
        (run_id,),
    ).fetchone()

    cutoff_epoch = now.timestamp() - 10.0
    cutoff_iso = datetime.fromtimestamp(cutoff_epoch, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    recent_row = conn.execute(
        """
        SELECT COUNT(*) AS recent_count
        FROM gps_queue
        WHERE status = 'completed' AND completed_at >= ?
        """,
        (cutoff_iso,),
    ).fetchone()

    return {
        "pending_count": pending_count,
        "oldest_pending_age_seconds": oldest_pending_age,
        "recent_processed_10s": int(recent_row["recent_count"]),
        "run_gps_input_count": int(run_counts["input_count"] or 0),
        "run_processed_count": int(run_counts["completed_count"] or 0),
    }


def _derive_control_state(
    demo_status: str,
    processor: dict[str, Any],
    pending_count: int,
    any_van_stale: bool,
) -> str:
    if demo_status == "idle":
        return "idle"
    if not processor["alive"]:
        return "processor_offline"
    if processor["mode"] == "slow":
        return "degraded"
    if pending_count > 3 or any_van_stale:
        return "recovering"
    return "healthy"


@app.get("/health")
def get_health() -> dict[str, Any]:
    """Component health, including Location Processor's last heartbeat."""
    now_iso = utc_now_iso()
    with db_session() as conn:
        demo = conn.execute("SELECT * FROM demo_state WHERE id = 1").fetchone()
        processor = _read_processor_status(conn)
        simulator = _read_simulator_status(conn)
        pending_count = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM gps_queue WHERE status IN ('pending', 'processing')"
            ).fetchone()["cnt"]
        )

    overall = "ok"
    if not processor["alive"] or processor["mode"] == "slow":
        overall = "degraded"

    return {
        "status": overall,
        "timestamp": now_iso,
        "demo": {
            "state": demo["status"] if demo else "idle",
            "run_id": demo["run_id"] if demo else None,
            "stale_threshold_seconds": float(demo["stale_threshold_seconds"])
            if demo
            else settings.stale_threshold_seconds,
        },
        "components": {
            "delivery_api": {"status": "healthy"},
            "database": {"status": "healthy"},
            "gps_simulator": simulator,
            "location_processor": processor,
        },
        "queue_depth": pending_count,
    }


@app.get("/metrics")
def get_metrics() -> Response:
    """Prometheus-format telemetry for queue depth, ages, throughput, and freshness."""
    now = datetime.now(timezone.utc)
    with db_session() as conn:
        demo = conn.execute("SELECT run_id, status, stale_threshold_seconds FROM demo_state WHERE id = 1").fetchone()
        run_id = demo["run_id"] if demo else None
        demo_running = 1 if (demo and demo["status"] == "running") else 0
        stale_threshold = float(demo["stale_threshold_seconds"]) if demo else settings.stale_threshold_seconds

        pending_row = conn.execute(
            """
            SELECT COUNT(*) AS pending_count, MIN(generated_at) AS oldest_pending_at
            FROM gps_queue
            WHERE status IN ('pending', 'processing')
            """
        ).fetchone()
        queue_depth = int(pending_row["pending_count"])
        oldest_pending_age = seconds_since(pending_row["oldest_pending_at"], now=now) or 0.0

        sim_status = _read_simulator_status(conn)
        proc_status = _read_processor_status(conn)
        gps_input_total = int(sim_status["generated_total"])
        processed_total = int(proc_status["processed_total"])
        last_proc_ms = float(proc_status["last_processing_duration_ms"])
        slow_mode_val = 1 if proc_status["mode"] == "slow" else 0
        processor_alive = 1 if proc_status["alive"] else 0
        simulator_alive = 1 if sim_status["alive"] else 0

        proc_sum_row = conn.execute(
            "SELECT processing_duration_sum_ms FROM processor_heartbeat WHERE id = 1"
        ).fetchone()
        duration_sum_ms = float(proc_sum_row["processing_duration_sum_ms"]) if proc_sum_row else 0.0

        active_alerts = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM delivery_alerts WHERE run_id = ?",
                (run_id,),
            ).fetchone()["cnt"]
        )

        vans = conn.execute(
            "SELECT van_id, last_gps_generated_at FROM van_latest_position ORDER BY van_id ASC"
        ).fetchall()

    van_ages: list[tuple[str, float]] = []
    max_location_age = 0.0
    for row in vans:
        age = seconds_since(row["last_gps_generated_at"], now=now)
        val = age if age is not None else 0.0
        van_ages.append((row["van_id"], val))
        if val > max_location_age:
            max_location_age = val

    lines = [
        "# HELP parcel_queue_depth Number of pending or in-flight GPS events in the queue.",
        "# TYPE parcel_queue_depth gauge",
        f"parcel_queue_depth {queue_depth}",
        "# HELP parcel_oldest_pending_event_age_seconds Age in seconds of the oldest pending GPS event.",
        "# TYPE parcel_oldest_pending_event_age_seconds gauge",
        f"parcel_oldest_pending_event_age_seconds {oldest_pending_age}",
        "# HELP parcel_gps_input_events_total Total GPS events generated by the simulator.",
        "# TYPE parcel_gps_input_events_total counter",
        f"parcel_gps_input_events_total {gps_input_total}",
        "# HELP parcel_processed_events_total Total GPS events processed by the location processor.",
        "# TYPE parcel_processed_events_total counter",
        f"parcel_processed_events_total {processed_total}",
        "# HELP parcel_processing_duration_ms Most recent GPS event processing duration in milliseconds.",
        "# TYPE parcel_processing_duration_ms gauge",
        f"parcel_processing_duration_ms {last_proc_ms}",
        "# HELP parcel_processing_duration_seconds Summary of GPS event processing durations in seconds.",
        "# TYPE parcel_processing_duration_seconds summary",
        f"parcel_processing_duration_seconds_sum {round(duration_sum_ms / 1000.0, 6)}",
        f"parcel_processing_duration_seconds_count {processed_total}",
        "# HELP parcel_latest_location_age_seconds Age in seconds of each van's latest processed GPS timestamp.",
        "# TYPE parcel_latest_location_age_seconds gauge",
    ]
    for van_id, age_val in van_ages:
        lines.append(f'parcel_latest_location_age_seconds{{van_id="{van_id}"}} {age_val}')

    lines.extend(
        [
            "# HELP parcel_max_location_age_seconds Maximum processed location age across all vans.",
            "# TYPE parcel_max_location_age_seconds gauge",
            f"parcel_max_location_age_seconds {max_location_age}",
            "# HELP parcel_stale_threshold_seconds Configured location staleness threshold in seconds.",
            "# TYPE parcel_stale_threshold_seconds gauge",
            f"parcel_stale_threshold_seconds {stale_threshold}",
            "# HELP parcel_processor_slow_mode Whether location processor slow mode is active (1=slow, 0=normal).",
            "# TYPE parcel_processor_slow_mode gauge",
            f"parcel_processor_slow_mode {slow_mode_val}",
            "# HELP parcel_processor_alive Whether the location processor heartbeat is fresh (1=alive, 0=offline).",
            "# TYPE parcel_processor_alive gauge",
            f"parcel_processor_alive {processor_alive}",
            "# HELP parcel_simulator_alive Whether the GPS simulator heartbeat is fresh (1=alive, 0=offline).",
            "# TYPE parcel_simulator_alive gauge",
            f"parcel_simulator_alive {simulator_alive}",
            "# HELP parcel_demo_running Whether the demo simulator is actively streaming (1=running, 0=idle).",
            "# TYPE parcel_demo_running gauge",
            f"parcel_demo_running {demo_running}",
            "# HELP parcel_active_alerts Delivery zone alerts triggered in the current run.",
            "# TYPE parcel_active_alerts gauge",
            f"parcel_active_alerts {active_alerts}",
        ]
    )
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4; charset=utf-8")


@app.get("/api/routes")
def get_routes() -> dict[str, Any]:
    """Static street-grid geometry, depot coordinates, and delivery zones."""
    return route_metadata_payload()


@app.get("/api/tracking")
def get_tracking() -> dict[str, Any]:
    """Van positions, GPS event timestamps, location ages, ETAs, and freshness statuses."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat().replace("+00:00", "Z")

    with db_session() as conn:
        demo = conn.execute("SELECT * FROM demo_state WHERE id = 1").fetchone()
        run_id = demo["run_id"]
        demo_status = demo["status"]
        stale_threshold = float(demo["stale_threshold_seconds"])

        processor = _read_processor_status(conn)
        simulator = _read_simulator_status(conn)
        queue = _read_queue_summary(conn, run_id=run_id, now=now)
        van_rows = conn.execute(
            "SELECT * FROM van_latest_position ORDER BY van_id ASC"
        ).fetchall()

    vans_payload: list[dict[str, Any]] = []
    any_van_stale = False
    for row in van_rows:
        van_id = row["van_id"]
        route = VAN_ROUTES[van_id]
        age_sec = seconds_since(row["last_gps_generated_at"], now=now)
        if age_sec is None:
            freshness_status = "no_data"
            is_stale = False
        elif age_sec > stale_threshold:
            freshness_status = "stale"
            is_stale = True
            any_van_stale = True
        else:
            freshness_status = "fresh"
            is_stale = False

        vans_payload.append(
            {
                "van_id": van_id,
                "van_name": row["van_name"],
                "driver_name": route.driver_name,
                "primary_parcel_id": row["parcel_id"],
                "color": route.color,
                "x": float(row["x"]),
                "y": float(row["y"]),
                "route_progress": float(row["route_progress"]),
                "eta_seconds": float(row["eta_seconds"]),
                "eta_target": row["eta_target"],
                "eta_stale": is_stale,
                "last_seq": int(row["last_seq"]),
                "last_event_id": row["last_event_id"],
                "last_gps_generated_at": row["last_gps_generated_at"],
                "last_processed_at": row["last_processed_at"],
                "location_age_seconds": age_sec,
                "is_stale": is_stale,
                "freshness_status": freshness_status,
            }
        )

    control_state = _derive_control_state(
        demo_status=demo_status,
        processor=processor,
        pending_count=queue["pending_count"],
        any_van_stale=any_van_stale,
    )

    return {
        "timestamp": now_iso,
        "run_id": run_id,
        "demo_status": demo_status,
        "control_state": control_state,
        "stale_threshold_seconds": stale_threshold,
        "processor": processor,
        "simulator": simulator,
        "queue": queue,
        "vans": vans_payload,
    }


@app.get("/api/parcels")
def list_parcels() -> dict[str, Any]:
    """List demo parcel IDs from the separate parcel catalogue."""
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM parcels ORDER BY parcel_id ASC").fetchall()
    return {"timestamp": utc_now_iso(), "parcels": [dict(r) for r in rows]}


@app.get("/api/parcels/{parcel_id}")
def get_parcel(parcel_id: str) -> dict[str, Any]:
    """Parcel catalogue details (independent of Location Processor queue)."""
    t0 = time.perf_counter()
    normalized = parcel_id.strip().upper()
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM parcels WHERE UPPER(parcel_id) = ?",
            (normalized,),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Parcel '{parcel_id}' was not found in the catalogue.",
        )

    data = dict(row)
    data["lookup_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    data["checked_at"] = utc_now_iso()
    return data


@app.get("/api/alerts")
def get_alerts(limit: int = 50) -> dict[str, Any]:
    """Recent delivery-zone alerts with event IDs and UTC timestamps."""
    safe_limit = max(1, min(limit, 200))
    with db_session() as conn:
        demo = conn.execute("SELECT run_id FROM demo_state WHERE id = 1").fetchone()
        run_id = demo["run_id"] if demo else None
        rows = conn.execute(
            """
            SELECT alert_id, run_id, van_id, parcel_id, zone_name,
                   event_id, message, triggered_at
            FROM delivery_alerts
            WHERE run_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (run_id, safe_limit),
        ).fetchall()

    return {
        "timestamp": utc_now_iso(),
        "run_id": run_id,
        "count": len(rows),
        "alerts": [dict(r) for r in rows],
    }


@app.get("/api/processing/recent")
def get_processing_recent(limit: int = 15) -> dict[str, Any]:
    """Recent event timings showing generation, start, and completion timestamps."""
    safe_limit = max(1, min(limit, 100))
    now = datetime.now(timezone.utc)

    with db_session() as conn:
        demo = conn.execute("SELECT run_id FROM demo_state WHERE id = 1").fetchone()
        run_id = demo["run_id"]
        queue = _read_queue_summary(conn, run_id=run_id, now=now)
        processor = _read_processor_status(conn)
        rows = conn.execute(
            """
            SELECT event_id, run_id, van_id, seq, generated_at,
                   processing_started_at, completed_at, processing_duration_ms
            FROM gps_queue
            WHERE status = 'completed'
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()

    events = []
    for row in rows:
        gen_dt = row["generated_at"]
        start_dt = row["processing_started_at"]
        queue_wait_ms = None
        if gen_dt and start_dt:
            t_gen = datetime.fromisoformat(gen_dt.replace("Z", "+00:00"))
            t_start = datetime.fromisoformat(start_dt.replace("Z", "+00:00"))
            queue_wait_ms = round(max(0.0, (t_start - t_gen).total_seconds() * 1000.0), 1)
        events.append(
            {
                "event_id": row["event_id"],
                "run_id": row["run_id"],
                "van_id": row["van_id"],
                "seq": int(row["seq"]),
                "generated_at": gen_dt,
                "processing_started_at": start_dt,
                "completed_at": row["completed_at"],
                "processing_duration_ms": row["processing_duration_ms"],
                "queue_wait_ms": queue_wait_ms,
            }
        )

    return {
        "timestamp": now.isoformat().replace("+00:00", "Z"),
        "run_id": run_id,
        "processor": processor,
        "summary": queue,
        "events": events,
    }


def _call_processor(endpoint: str) -> dict[str, Any]:
    url = f"{settings.processor_url.rstrip('/')}{endpoint}"
    try:
        resp = httpx.post(url, timeout=3.0)
        resp.raise_for_status()
        return resp.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Location processor unavailable at {url}: {exc}",
        ) from exc


@app.post("/api/demo/start", dependencies=[Depends(require_operator_access)])
def start_demo() -> dict[str, Any]:
    """Start generating GPS events for the active run."""
    with db_session() as conn:
        demo = conn.execute("SELECT run_id, status FROM demo_state WHERE id = 1").fetchone()
        if demo and demo["status"] == "running":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Demo is already running.",
            )
        conn.execute(
            "UPDATE demo_state SET status = 'running', updated_at = ? WHERE id = 1",
            (utc_now_iso(),),
        )
        run_id = demo["run_id"] if demo else None
    return {"status": "running", "run_id": run_id, "timestamp": utc_now_iso()}


@app.post("/api/demo/slowdown", dependencies=[Depends(require_operator_access)])
def enable_slowdown() -> dict[str, Any]:
    """Switch the Location Processor into controlled slow mode."""
    with db_session() as conn:
        demo = conn.execute("SELECT status FROM demo_state WHERE id = 1").fetchone()
        if demo is None or demo["status"] != "running":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Start the demo before enabling slowdown.",
            )
    proc_resp = _call_processor("/internal/slowdown")
    return {"status": "degraded", "processor": proc_resp, "timestamp": utc_now_iso()}


@app.post("/api/demo/resume", dependencies=[Depends(require_operator_access)])
def resume_processing() -> dict[str, Any]:
    """Resume normal Location Processor speed to drain backlog."""
    proc_resp = _call_processor("/internal/resume")
    return {"status": "resumed", "processor": proc_resp, "timestamp": utc_now_iso()}


@app.post("/api/demo/reset", dependencies=[Depends(require_operator_access)])
def reset_demo() -> dict[str, Any]:
    """Stop simulation, resume normal processor mode, and clear queue/alerts/routes."""
    try:
        _call_processor("/internal/resume")
    except HTTPException:
        # Allow reset even if processor container is currently restarting.
        pass

    with db_session() as conn:
        new_run_id = reset_demo_state(conn)

    return {"status": "idle", "run_id": new_run_id, "timestamp": utc_now_iso()}
