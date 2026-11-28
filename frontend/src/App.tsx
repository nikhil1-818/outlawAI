import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { AlertsFeed } from "./components/AlertsFeed";
import { ControlPanel } from "./components/ControlPanel";
import { ParcelSearchPanel } from "./components/ParcelSearchPanel";
import { ProcessingPanel } from "./components/ProcessingPanel";
import { StreetGridMap } from "./components/StreetGridMap";
import { VanListPanel } from "./components/VanListPanel";
import type {
  DeliveryAlert,
  ProcessingRecentResponse,
  RoutesMetadata,
  TrackingResponse,
} from "./types";

export default function App() {
  const [routes, setRoutes] = useState<RoutesMetadata | null>(null);
  const [tracking, setTracking] = useState<TrackingResponse | null>(null);
  const [alerts, setAlerts] = useState<DeliveryAlert[]>([]);
  const [processing, setProcessing] = useState<ProcessingRecentResponse | null>(null);
  const [selectedVanId, setSelectedVanId] = useState<string | null>("VAN-01");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [tickNowMs, setTickNowMs] = useState<number>(() => Date.now());

  const serverClockOffsetMs = useRef<number>(0);

  const refreshTelemetry = useCallback(async () => {
    try {
      const [trk, alrt, proc] = await Promise.all([
        api.getTracking(),
        api.getAlerts(),
        api.getProcessingRecent(10),
      ]);
      const serverTs = Date.parse(trk.timestamp);
      if (!Number.isNaN(serverTs)) {
        serverClockOffsetMs.current = serverTs - Date.now();
      }
      setTracking(trk);
      setAlerts(alrt.alerts);
      setProcessing(proc);
      setErrorBanner(null);
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? `Unable to reach Delivery API: ${err.message}`
          : "Unable to reach Delivery API"
      );
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .getRoutes()
      .then((data) => {
        if (active) setRoutes(data);
      })
      .catch(() => {
        // Initial routes error will surface via telemetry poll banner
      });
    void refreshTelemetry();

    const pollTimer = window.setInterval(() => {
      void refreshTelemetry();
    }, 650);

    const clockTimer = window.setInterval(() => {
      setTickNowMs(Date.now());
    }, 250);

    return () => {
      active = false;
      window.clearInterval(pollTimer);
      window.clearInterval(clockTimer);
    };
  }, [refreshTelemetry]);

  const liveAgesByVan = useMemo(() => {
    const map: Record<string, number | null> = {};
    if (!tracking) return map;
    const adjustedServerNow = tickNowMs + serverClockOffsetMs.current;
    for (const van of tracking.vans) {
      if (!van.last_gps_generated_at) {
        map[van.van_id] = null;
      } else {
        const genMs = Date.parse(van.last_gps_generated_at);
        map[van.van_id] = Number.isNaN(genMs)
          ? van.location_age_seconds
          : Math.max(0, (adjustedServerNow - genMs) / 1000);
      }
    }
    return map;
  }, [tracking, tickNowMs]);

  async function runControl(name: string, fn: () => Promise<unknown>) {
    setBusyAction(name);
    setErrorBanner(null);
    try {
      await fn();
      await refreshTelemetry();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusyAction(null);
    }
  }

  const defaultProcessor = {
    status: "offline",
    mode: "offline" as const,
    started_at: null,
    last_heartbeat_at: null,
    heartbeat_age_seconds: null,
    alive: false,
    processed_total: 0,
    last_processing_duration_ms: 0,
  };

  const defaultSummary = {
    pending_count: 0,
    oldest_pending_age_seconds: 0,
    recent_processed_10s: 0,
    run_gps_input_count: 0,
    run_processed_count: 0,
  };

  return (
    <div className="app-shell">
      <ControlPanel
        controlState={tracking?.control_state ?? "idle"}
        demoStatus={tracking?.demo_status ?? "idle"}
        processor={tracking?.processor ?? defaultProcessor}
        runId={tracking?.run_id ?? ""}
        busyAction={busyAction}
        onStart={() => void runControl("start", api.startDemo)}
        onSlowdown={() => void runControl("slowdown", api.enableSlowdown)}
        onResume={() => void runControl("resume", api.resumeProcessing)}
        onReset={() => void runControl("reset", api.resetDemo)}
      />

      {errorBanner && (
        <div className="error-banner" role="alert">
          {errorBanner}
        </div>
      )}

      <main className="dashboard-grid">
        <div className="col-stack">
          <StreetGridMap
            routes={routes}
            vans={tracking?.vans ?? []}
            selectedVanId={selectedVanId}
            staleThresholdSeconds={tracking?.stale_threshold_seconds ?? 6.0}
            liveAgesByVan={liveAgesByVan}
            onSelectVan={setSelectedVanId}
          />

          <ProcessingPanel
            processor={processing?.processor ?? tracking?.processor ?? defaultProcessor}
            summary={processing?.summary ?? tracking?.queue ?? defaultSummary}
            events={processing?.events ?? []}
          />
        </div>

        <div className="col-stack">
          <VanListPanel
            vans={tracking?.vans ?? []}
            selectedVanId={selectedVanId}
            staleThresholdSeconds={tracking?.stale_threshold_seconds ?? 6.0}
            liveAgesByVan={liveAgesByVan}
            onSelectVan={setSelectedVanId}
          />

          <ParcelSearchPanel onSelectVan={setSelectedVanId} />

          <AlertsFeed alerts={alerts} />
        </div>
      </main>
    </div>
  );
}
