import { AlertTriangle, CheckCircle2, Clock, Truck } from "lucide-react";
import type { VanTracking } from "../types";

interface VanListPanelProps {
  vans: VanTracking[];
  selectedVanId: string | null;
  staleThresholdSeconds: number;
  liveAgesByVan: Record<string, number | null>;
  onSelectVan: (vanId: string) => void;
}

function formatEta(seconds: number): string {
  const rounded = Math.max(0, Math.round(seconds));
  const mins = Math.floor(rounded / 60);
  const secs = rounded % 60;
  return mins > 0 ? `${mins}m ${secs.toString().padStart(2, "0")}s` : `${secs}s`;
}

export function VanListPanel({
  vans,
  selectedVanId,
  staleThresholdSeconds,
  liveAgesByVan,
  onSelectVan,
}: VanListPanelProps) {
  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <Truck size={17} />
          Active Courier Fleet (3 Vans)
        </h2>
        <span className="card-meta">Click a van to highlight route</span>
      </div>

      <div className="card-body van-list">
        {vans.map((van) => {
          const isSelected = selectedVanId === van.van_id;
          const age = liveAgesByVan[van.van_id] ?? van.location_age_seconds;
          const isStale = age !== null && age > staleThresholdSeconds;
          const hasData = age !== null;

          return (
            <div
              key={van.van_id}
              role="button"
              tabIndex={0}
              className={`van-card ${isSelected ? "selected" : ""} ${isStale ? "stale" : ""}`}
              onClick={() => onSelectVan(van.van_id)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectVan(van.van_id);
                }
              }}
            >
              <div className="van-top">
                <div className="van-identity">
                  <span className="van-swatch" style={{ backgroundColor: van.color }} />
                  <div>
                    <div className="van-name">
                      {van.van_id} — {van.van_name}
                    </div>
                    <div className="van-sub">
                      Parcel <strong>{van.primary_parcel_id}</strong> · Driver {van.driver_name}
                    </div>
                  </div>
                </div>

                {!hasData ? (
                  <span className="badge badge-neutral">AWAITING GPS</span>
                ) : isStale ? (
                  <span className="badge badge-stale">
                    <AlertTriangle size={12} />
                    LOCATION STALE
                  </span>
                ) : (
                  <span className="badge badge-fresh">
                    <CheckCircle2 size={12} />
                    FRESH
                  </span>
                )}
              </div>

              <div className="progress-track" aria-label={`Route progress ${Math.round(van.route_progress * 100)}%`}>
                <div
                  className="progress-fill"
                  style={{
                    width: `${Math.min(100, Math.round(van.route_progress * 100))}%`,
                    backgroundColor: isStale ? "#dc2626" : van.color,
                  }}
                />
              </div>

              <div className="van-metrics-row tabular">
                <div>
                  <div className="metric-label">Route Progress</div>
                  <div className="metric-val">{Math.round(van.route_progress * 100)}%</div>
                </div>

                <div>
                  <div className="metric-label">
                    Delivery ETA {isStale && <span style={{ color: "#dc2626" }}>(STALE)</span>}
                  </div>
                  <div className="metric-val">
                    {formatEta(van.eta_seconds)}{" "}
                    <span style={{ fontWeight: 500, fontSize: "0.74rem", color: "#475569" }}>
                      → {van.eta_target}
                    </span>
                  </div>
                </div>

                <div>
                  <div className="metric-label">Last Updated</div>
                  <div
                    className="metric-val"
                    style={{
                      color: isStale ? "#b91c1c" : hasData ? "#065f46" : "#64748b",
                      display: "flex",
                      alignItems: "center",
                      gap: "4px",
                    }}
                  >
                    <Clock size={12} />
                    {age !== null ? `${age.toFixed(1)}s ago` : "—"}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
