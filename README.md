# Live Parcel Delivery Control Room

An offline-ready courier operations dashboard and telemetry backend for three fictional delivery vans (`VAN-01`, `VAN-02`, `VAN-03`). Built to demonstrate **Healthy**, **Degraded (Location Processor Slowdown)**, and **Recovered** pipeline states with real SQLite-backed queueing, real processing delays, independent parcel catalogue lookup, and read-only LAN endpoints for a second monitoring laptop.

---

## Architecture Overview

1. **GPS Simulator (`backend/app/gps_simulator.py`)**
   - Generates numbered GPS events for all three vans every `1.0s` (`3 events/sec`) when the demo is running.
   - Writes events into the persistent `gps_queue` table in SQLite.
   - Continues generating events during a Location Processor slowdown.

2. **Location Processor (`backend/app/location_processor.py`)**
   - Runs in its own container (`location-processor`) so it can be restarted independently.
   - Consumes pending events from `gps_queue` and updates `van_latest_position` and `delivery_alerts`.
   - Stores slow mode **strictly in process memory** (`slow_mode = False` on startup), so restarting the container automatically restores normal mode while preserving queued events in SQLite.
   - Processes events idempotently: never replaces a newer sequence number with an older one and never duplicates a delivery-zone alert within the same run.

3. **Delivery API (`backend/app/delivery_api.py`)**
   - Serves tracking, ETA, alerts, health, Prometheus metrics, and recent processing telemetry.
   - Serves `GET /api/parcels/{parcel_id}` from a separate `parcels` catalogue table so parcel lookup remains instant during processor slowdowns or restarts.
   - Restricts `POST /api/demo/*` controls to the local operator (or callers providing `X-Operator-Token`). Does not expose Docker controls.

4. **Control Room UI (`frontend/`)**
   - React + TypeScript offline schematic street grid (`1000x600` SVG) with moving van markers, selectable routes, live `Last updated` age timers, `Location stale` callouts, stale-aware ETAs, delivery alerts feed, parcel search, and queue telemetry.

---

## Prerequisites

### Recommended (Docker Compose)
- **Docker** and **Docker Compose v2** (`docker compose`)
- Ports `3000` (Frontend UI) and `8000` (Delivery API) free on the demo laptop (configurable via `.env`)

### Alternative (Local Python + Node without Docker)
- **Python 3.11+**
- **Node.js 20+** and **npm**

---

## Startup & Shutdown Commands

### Option A: Docker Compose (Recommended)

```bash
# Optional: customize ports or thresholds
cp .env.example .env

# Build and start all 4 containers
docker compose up --build -d

# View live logs
docker compose logs -f

# Restart ONLY the Location Processor container (step 6 of walkthrough)
docker compose restart location-processor

# Stop and remove containers (add -v to also wipe SQLite volume)
docker compose down
```

### Option B: Local Python + Node (Without Docker)

On Windows PowerShell, you can start, restart-processor, and stop all 4 processes with one command:

```powershell
# Start all 4 local processes and print localhost + LAN URLs
.\start_demo.ps1

# Restart ONLY the Location Processor (step 6 of walkthrough)
.\restart_processor.ps1

# Stop all local demo processes
.\stop_demo.ps1
```

Or manually in four terminals:

```bash
# Terminal 1: Install backend dependencies once & start Location Processor
cd backend
pip install -r requirements.txt
set DATABASE_PATH=../data/control_room.db   # On Linux/macOS use: export DATABASE_PATH=../data/control_room.db
python -m app.location_processor

# Terminal 2: Start GPS Simulator
cd backend
set DATABASE_PATH=../data/control_room.db
python -m app.gps_simulator

# Terminal 3: Start Delivery API
cd backend
set DATABASE_PATH=../data/control_room.db
set PROCESSOR_URL=http://127.0.0.1:8001
uvicorn app.delivery_api:app --host 0.0.0.0 --port 8000

# Terminal 4: Start React Frontend
cd frontend
npm install
npm run dev
```

---

## Local URLs & Demo Parcel IDs

- **Control Room UI (Docker)**: `http://localhost:3000`
- **Control Room UI (Local Vite dev)**: `http://localhost:5173`
- **Delivery API (LAN-accessible)**: `http://localhost:8000`
- **Interactive OpenAPI Docs**: `http://localhost:8000/docs`

### Demo Parcel IDs

| Parcel ID | Assigned Van | Zone | Recipient |
| :--- | :--- | :--- | :--- |
| `PCL-101` | `VAN-01` (Northstar Express) | Northgate Tech Park | Nadia Lin — Meridian Robotics |
| `PCL-104` | `VAN-01` (Northstar Express) | Northgate Tech Park | David Cho — Apex BioLabs |
| `PCL-202` | `VAN-02` (Midtown Rapid) | Midtown Market Hub | Clara Morales — Midtown Roasters |
| `PCL-205` | `VAN-02` (Midtown Rapid) | Midtown Market Hub | Owen Gallagher — City Pharmacy |
| `PCL-303` | `VAN-03` (Harbor Runner) | Harbor Freight Pier | Samir Patel — Pier 7 Marine Supply |
| `PCL-306` | `VAN-03` (Harbor Runner) | Harbor Freight Pier | Hannah Brooks — Dockside Customs |

---

## Connecting a Second Laptop on the Same LAN

The Delivery API binds to `0.0.0.0:${API_PORT:-8000}` so a separate monitoring application on a second laptop on the same trusted Wi-Fi / LAN can poll its read-only endpoints.

> **Important:** `localhost` on the second laptop refers to the second laptop itself, not the demo laptop. Always use the demo laptop's LAN IP address.

### 1. Find the Demo Laptop's LAN IP

- **Windows (PowerShell / CMD):**
  ```powershell
  ipconfig
  ```
  Look for `IPv4 Address` under your active Wi-Fi or Ethernet adapter (for example `192.168.1.42`).
- **macOS:**
  ```bash
  ipconfig getifaddr en0
  ```
- **Linux:**
  ```bash
  hostname -I
  ```

### 2. Verify Connectivity from the Second Laptop

Open a browser or run `curl` on the second laptop:

```bash
curl http://<DEMO_LAPTOP_IP>:8000/health
```

If Windows Firewall prompts on first run, allow Python/Docker on Private networks for port `8000`.

### 3. Configuring the Frontend API Base URL

- By default, the frontend calls relative `/api/*` paths (proxied by Nginx in Docker or Vite in dev).
- To point the frontend at another host/port at runtime (Docker), set `VITE_API_BASE_URL=http://<DEMO_LAPTOP_IP>:8000` in `.env` before `docker compose up -d`.
- For local builds, set `VITE_API_BASE_URL` when building or running Vite.

---

## Documented Read-Only API Endpoints

All timestamps are **UTC ISO-8601** (`Z`). Demo control endpoints (`POST /api/demo/*`) are restricted to the local operator unless `X-Operator-Token` matches `DEMO_CONTROL_TOKEN`.

### `GET /health`

Returns component health, including the Location Processor's last heartbeat and current mode.

```json
{
  "status": "ok",
  "timestamp": "2026-11-28T09:15:10.120451Z",
  "demo": {
    "state": "running",
    "run_id": "run-4a91c02e",
    "stale_threshold_seconds": 6.0
  },
  "components": {
    "delivery_api": { "status": "healthy" },
    "database": { "status": "healthy" },
    "gps_simulator": {
      "status": "running",
      "last_heartbeat_at": "2026-11-28T09:15:09.812011Z",
      "heartbeat_age_seconds": 0.31,
      "alive": true,
      "generated_total": 45
    },
    "location_processor": {
      "status": "healthy",
      "mode": "normal",
      "started_at": "2026-11-28T09:14:30.004120Z",
      "last_heartbeat_at": "2026-11-28T09:15:09.991230Z",
      "heartbeat_age_seconds": 0.13,
      "alive": true,
      "processed_total": 45,
      "last_processing_duration_ms": 2.41
    }
  },
  "queue_depth": 0
}
```

### `GET /metrics`

Prometheus exposition format (`text/plain; version=0.0.4`):

```text
# HELP parcel_queue_depth Number of pending or in-flight GPS events in the queue.
# TYPE parcel_queue_depth gauge
parcel_queue_depth 14
# HELP parcel_oldest_pending_event_age_seconds Age in seconds of the oldest pending GPS event.
# TYPE parcel_oldest_pending_event_age_seconds gauge
parcel_oldest_pending_event_age_seconds 7.82
# HELP parcel_gps_input_events_total Total GPS events generated by the simulator.
# TYPE parcel_gps_input_events_total counter
parcel_gps_input_events_total 84
# HELP parcel_processed_events_total Total GPS events processed by the location processor.
# TYPE parcel_processed_events_total counter
parcel_processed_events_total 70
# HELP parcel_processing_duration_ms Most recent GPS event processing duration in milliseconds.
# TYPE parcel_processing_duration_ms gauge
parcel_processing_duration_ms 1254.18
# HELP parcel_processing_duration_seconds Summary of GPS event processing durations in seconds.
# TYPE parcel_processing_duration_seconds summary
parcel_processing_duration_seconds_sum 6.3145
parcel_processing_duration_seconds_count 70
# HELP parcel_latest_location_age_seconds Age in seconds of each van's latest processed GPS timestamp.
# TYPE parcel_latest_location_age_seconds gauge
parcel_latest_location_age_seconds{van_id="VAN-01"} 8.11
parcel_latest_location_age_seconds{van_id="VAN-02"} 7.94
parcel_latest_location_age_seconds{van_id="VAN-03"} 8.05
# HELP parcel_max_location_age_seconds Maximum processed location age across all vans.
# TYPE parcel_max_location_age_seconds gauge
parcel_max_location_age_seconds 8.11
# HELP parcel_stale_threshold_seconds Configured location staleness threshold in seconds.
# TYPE parcel_stale_threshold_seconds gauge
parcel_stale_threshold_seconds 6.0
# HELP parcel_processor_slow_mode Whether location processor slow mode is active (1=slow, 0=normal).
# TYPE parcel_processor_slow_mode gauge
parcel_processor_slow_mode 1
# HELP parcel_processor_alive Whether the location processor heartbeat is fresh (1=alive, 0=offline).
# TYPE parcel_processor_alive gauge
parcel_processor_alive 1
# HELP parcel_simulator_alive Whether the GPS simulator heartbeat is fresh (1=alive, 0=offline).
# TYPE parcel_simulator_alive gauge
parcel_simulator_alive 1
# HELP parcel_demo_running Whether the demo simulator is actively streaming (1=running, 0=idle).
# TYPE parcel_demo_running gauge
parcel_demo_running 1
# HELP parcel_active_alerts Delivery zone alerts triggered in the current run.
# TYPE parcel_active_alerts gauge
parcel_active_alerts 0
```

### `GET /api/tracking`

Returns processed van coordinates, latest processed GPS event timestamps, computed location ages, freshness statuses, ETAs, and queue summary.

```json
{
  "timestamp": "2026-11-28T09:15:25.500112Z",
  "run_id": "run-4a91c02e",
  "demo_status": "running",
  "control_state": "healthy",
  "stale_threshold_seconds": 6.0,
  "processor": {
    "status": "healthy",
    "mode": "normal",
    "started_at": "2026-11-28T09:14:30.004120Z",
    "last_heartbeat_at": "2026-11-28T09:15:25.410220Z",
    "heartbeat_age_seconds": 0.09,
    "alive": true,
    "processed_total": 75,
    "last_processing_duration_ms": 2.18
  },
  "simulator": {
    "status": "running",
    "last_heartbeat_at": "2026-11-28T09:15:25.100450Z",
    "heartbeat_age_seconds": 0.4,
    "alive": true,
    "generated_total": 75
  },
  "queue": {
    "pending_count": 0,
    "oldest_pending_age_seconds": 0.0,
    "recent_processed_10s": 30,
    "run_gps_input_count": 75,
    "run_processed_count": 75
  },
  "vans": [
    {
      "van_id": "VAN-01",
      "van_name": "Northstar Express",
      "driver_name": "Elena Vance",
      "primary_parcel_id": "PCL-101",
      "color": "#2563EB",
      "x": 542.4,
      "y": 90.0,
      "route_progress": 0.2483,
      "eta_seconds": 21.6,
      "eta_target": "Northgate Tech Park",
      "eta_stale": false,
      "last_seq": 25,
      "last_event_id": "evt-run-4a91c02e-VAN-01-00025",
      "last_gps_generated_at": "2026-11-28T09:15:25.100450Z",
      "last_processed_at": "2026-11-28T09:15:25.141900Z",
      "location_age_seconds": 0.4,
      "is_stale": false,
      "freshness_status": "fresh"
    }
  ]
}
```

### `GET /api/parcels/{parcel_id}`

Queries the independent parcel catalogue table. Remains responsive even when the Location Processor is slowed down or stopped.

```json
{
  "parcel_id": "PCL-101",
  "van_id": "VAN-01",
  "recipient_name": "Nadia Lin — Meridian Robotics",
  "delivery_address": "410 Northgate Ave, Suite 3B",
  "zone_name": "Northgate Tech Park",
  "contents_summary": "Optical LiDAR calibration kit",
  "weight_kg": 4.2,
  "priority": "Priority Express",
  "scheduled_window": "14:00 - 15:00 UTC",
  "lookup_ms": 0.85,
  "checked_at": "2026-11-28T09:15:40.102344Z"
}
```

### `GET /api/alerts`

Returns delivery-zone arrival alerts for the active run (at most one alert per van per run).

```json
{
  "timestamp": "2026-11-28T09:16:02.411900Z",
  "run_id": "run-4a91c02e",
  "count": 1,
  "alerts": [
    {
      "alert_id": "alert-run-4a91c02e-VAN-01",
      "run_id": "run-4a91c02e",
      "van_id": "VAN-01",
      "parcel_id": "PCL-101",
      "zone_name": "Northgate Tech Park",
      "event_id": "evt-run-4a91c02e-VAN-01-00043",
      "message": "Northstar Express (VAN-01) entered Northgate Tech Park with parcel PCL-101",
      "triggered_at": "2026-11-28T09:16:01.908112Z"
    }
  ]
}
```

### `GET /api/processing/recent`

Returns recent completed GPS event timings (`generated_at`, `processing_started_at`, `completed_at`, queue wait, and processing duration).

```json
{
  "timestamp": "2026-11-28T09:16:10.002100Z",
  "run_id": "run-4a91c02e",
  "processor": {
    "status": "healthy",
    "mode": "normal",
    "heartbeat_age_seconds": 0.14,
    "alive": true
  },
  "summary": {
    "pending_count": 0,
    "oldest_pending_age_seconds": 0.0,
    "recent_processed_10s": 30,
    "run_gps_input_count": 120,
    "run_processed_count": 120
  },
  "events": [
    {
      "event_id": "evt-run-4a91c02e-VAN-03-00040",
      "run_id": "run-4a91c02e",
      "van_id": "VAN-03",
      "seq": 40,
      "generated_at": "2026-11-28T09:16:09.512000Z",
      "processing_started_at": "2026-11-28T09:16:09.540100Z",
      "completed_at": "2026-11-28T09:16:09.542500Z",
      "processing_duration_ms": 2.4,
      "queue_wait_ms": 28.1
    }
  ]
}
```

---

## Repeatable Demo Walkthrough

1. **Start Demo:** Open `http://localhost:3000` and click **Start Demo**. Confirm the state changes to `HEALTHY — LIVE STREAM` and all three vans move smoothly along their street-grid routes with fresh location ages (`< 2s`) and updating ETAs.
2. **Search Parcel & Select Van:** In **Parcel Catalogue Search**, enter `PCL-202` (or click its quick-pick chip), click **Search**, and click **Select VAN-02** to highlight its route on the grid.
3. **Enable Slowdown:** Click **Enable Slowdown**. Confirm the state turns `DEGRADED — SLOWDOWN ACTIVE`, GPS input continues, `Pending GPS Events` climbs, and `Oldest Pending Age` increases.
4. **Verify Stale Location & Working Search:** Wait ~8–10 seconds until location age crosses `6.0s`. Confirm **LOCATION STALE** appears beside the van markers and in the van list, and the last known ETA remains visible labeled `(STALE)`. Run a Parcel Search for `PCL-303` and confirm it returns immediately (`< 5 ms`).
5. **Resume Processing:** Click **Resume Processing**. Confirm `Pending GPS Events` drains rapidly back to `0`, `VAN-02` receives a fresh position (`FRESH`), and its ETA updates again.
6. **Restart Only the Processor Container:** Run:
   ```bash
   docker compose restart location-processor
   ```
   (Or trigger slowdown first, then restart `location-processor`.) Confirm the processor briefly goes offline and comes back up in **NORMAL** mode while all queued events in SQLite survive and drain automatically.
7. **Reset Demo:** Click **Reset Demo**. Confirm routes return to starting positions near Central Depot, alerts clear, and `Pending GPS Events` resets cleanly so the walkthrough can be repeated.

---

## File Map

```text
.
├── .env.example
├── docker-compose.yml
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── config.py             # Environment configuration & timings
│   │   ├── db.py                 # SQLite WAL initialization, schema, reset helpers
│   │   ├── routes_data.py        # Street grid geometry, routes, zones, ETA math, parcel seed
│   │   ├── gps_simulator.py      # Independent GPS event generator loop
│   │   ├── location_processor.py # Queue consumer, in-memory slow mode, internal HTTP control
│   │   └── delivery_api.py       # Public read-only endpoints + local demo control endpoints
│   └── tests/
│       └── test_backend.py       # Automated tests for API, idempotency, slowdown, recovery & reset
└── frontend/
    ├── Dockerfile
    ├── docker-entrypoint.sh
    ├── nginx.conf
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── index.html
    └── src/
        ├── App.tsx               # Polling loop, live clock offset, layout
        ├── api.ts                # Typed API client & configurable base URL
        ├── types.ts              # Shared TypeScript interfaces
        ├── index.css             # Logistics-console styling
        └── components/
            ├── ControlPanel.tsx      # State pill & demo control buttons
            ├── StreetGridMap.tsx     # Offline SVG street grid with van markers & routes
            ├── VanListPanel.tsx      # Fleet cards, progress, ETA, freshness timers
            ├── ProcessingPanel.tsx   # Queue depth, pending age, recent timings table
            ├── ParcelSearchPanel.tsx # Independent parcel catalogue lookup
            └── AlertsFeed.tsx        # Delivery zone arrival alerts
```
