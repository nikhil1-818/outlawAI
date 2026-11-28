import { MapPin } from "lucide-react";
import type { RoutesMetadata, VanTracking } from "../types";

interface StreetGridMapProps {
  routes: RoutesMetadata | null;
  vans: VanTracking[];
  selectedVanId: string | null;
  staleThresholdSeconds: number;
  liveAgesByVan: Record<string, number | null>;
  onSelectVan: (vanId: string) => void;
}

/* Key landmarks placed at intersections — just enough context, not noisy */
const LANDMARKS = [
  { x: 120, y: 285, label: "Karol Bagh" },
  { x: 320, y: 125, label: "Chandni Chowk" },
  { x: 560, y: 75, label: "Civil Lines" },
  { x: 520, y: 345, label: "ITO" },
  { x: 280, y: 365, label: "Connaught Place" },
  { x: 840, y: 265, label: "Lajpat Nagar" },
  { x: 320, y: 505, label: "Sarojini Nagar" },
  { x: 600, y: 505, label: "Okhla" },
  { x: 900, y: 405, label: "Nehru Place" },
];

export function StreetGridMap({
  routes,
  vans,
  selectedVanId,
  staleThresholdSeconds,
  liveAgesByVan,
  onSelectVan,
}: StreetGridMapProps) {
  const width = routes?.grid_width ?? 1000;
  const height = routes?.grid_height ?? 600;
  const routeMap = new Map(routes?.vans.map((r) => [r.van_id, r]) ?? []);

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <MapPin size={17} />
          Delhi Delivery Routes — Live Tracking
        </h2>
        <span className="card-meta tabular">
          Stale ≥ {staleThresholdSeconds.toFixed(0)}s · Click van to select
        </span>
      </div>

      <div className="map-wrapper">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="map-svg"
          role="img"
          aria-label="Delhi delivery route map with live van positions"
        >
          {/* Clean dark background */}
          <rect width={width} height={height} fill="#0f1729" rx="8" />

          {/* Three district bands — very subtle */}
          <rect x="0" y="0" width={width} height="232" fill="#1a2744" fillOpacity="0.3" rx="8" />
          <rect x="0" y="232" width={width} height="175" fill="#16332b" fillOpacity="0.25" />
          <rect x="0" y="407" width={width} height="193" fill="#2d2415" fillOpacity="0.25" rx="8" />

          {/* District labels — tiny, top-left of each band */}
          <text x="20" y="22" fill="#4a6080" fontSize="10" fontWeight="700" letterSpacing="2">
            NORTH DELHI
          </text>
          <text x="20" y="252" fill="#3d6b5a" fontSize="10" fontWeight="700" letterSpacing="2">
            CENTRAL DELHI
          </text>
          <text x="20" y="427" fill="#6b5a3d" fontSize="10" fontWeight="700" letterSpacing="2">
            SOUTH DELHI
          </text>

          {/* Landmark dots — small subtle markers for context */}
          {LANDMARKS.map((lm) => (
            <g key={lm.label}>
              <circle cx={lm.x} cy={lm.y} r="2.5" fill="#475569" />
              <text
                x={lm.x}
                y={lm.y - 8}
                textAnchor="middle"
                fill="#64748b"
                fontSize="9"
                fontWeight="500"
              >
                {lm.label}
              </text>
            </g>
          ))}

          {/* Delivery Zone Targets — clean dashed circles */}
          {routes?.vans.map((r) => {
            const isSelected = selectedVanId === r.van_id;
            const zr = r.delivery_zone.radius * 0.75;
            return (
              <g key={`zone-${r.van_id}`}>
                {/* Soft filled area */}
                <circle
                  cx={r.delivery_zone.x}
                  cy={r.delivery_zone.y}
                  r={zr}
                  fill={r.color}
                  fillOpacity={isSelected ? 0.15 : 0.06}
                  stroke={r.color}
                  strokeWidth={isSelected ? 1.5 : 1}
                  strokeDasharray="4 3"
                  strokeOpacity={isSelected ? 0.6 : 0.3}
                />
                {/* Zone name label */}
                <text
                  x={r.delivery_zone.x}
                  y={r.delivery_zone.y - zr - 8}
                  textAnchor="middle"
                  fill={r.color}
                  fontSize="10"
                  fontWeight="700"
                  opacity={isSelected ? 1 : 0.7}
                >
                  📍 {r.delivery_zone.name}
                </text>
              </g>
            );
          })}

          {/* Route Paths — the main visual element */}
          {routes?.vans.map((r) => {
            const points = r.waypoints.map((w) => `${w.x},${w.y}`).join(" ");
            const isSelected = selectedVanId === r.van_id;
            const dimmed = selectedVanId !== null && !isSelected;
            return (
              <g key={`route-${r.van_id}`}>
                {/* Glow behind selected route */}
                {isSelected && (
                  <polyline
                    points={points}
                    fill="none"
                    stroke={r.color}
                    strokeWidth="14"
                    strokeLinejoin="round"
                    strokeLinecap="round"
                    strokeOpacity="0.08"
                  />
                )}
                {/* Main route line */}
                <polyline
                  points={points}
                  fill="none"
                  stroke={r.color}
                  strokeWidth={isSelected ? 5 : 3}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  strokeOpacity={dimmed ? 0.15 : isSelected ? 0.85 : 0.45}
                />
                {/* Animated dash on selected */}
                {isSelected && (
                  <polyline
                    points={points}
                    fill="none"
                    stroke="#ffffff"
                    strokeWidth="1.5"
                    strokeDasharray="6 5"
                    strokeLinejoin="round"
                    className="animated-route"
                    strokeOpacity="0.5"
                  />
                )}
                {/* Route waypoint dots */}
                {r.waypoints.map((w, i) => (
                  <circle
                    key={`wp-${r.van_id}-${i}`}
                    cx={w.x}
                    cy={w.y}
                    r={isSelected ? 3 : 2}
                    fill={r.color}
                    fillOpacity={dimmed ? 0.15 : isSelected ? 0.6 : 0.3}
                  />
                ))}
              </g>
            );
          })}

          {/* Depot */}
          {routes?.depot && (
            <g>
              <rect
                x={routes.depot.x - 12}
                y={routes.depot.y - 12}
                width="24"
                height="24"
                rx="5"
                fill="#f8fafc"
                stroke="#475569"
                strokeWidth="1.5"
              />
              <text
                x={routes.depot.x}
                y={routes.depot.y + 4}
                textAnchor="middle"
                fill="#0f172a"
                fontSize="9"
                fontWeight="800"
              >
                HQ
              </text>
              <text
                x={routes.depot.x}
                y={routes.depot.y + 28}
                textAnchor="middle"
                fill="#94a3b8"
                fontSize="9"
                fontWeight="600"
              >
                Depot
              </text>
            </g>
          )}

          {/* Van Markers — big, clear, on top of everything */}
          {vans.map((van) => {
            const isSelected = selectedVanId === van.van_id;
            const age = liveAgesByVan[van.van_id] ?? van.location_age_seconds;
            const isStale = age !== null && age > staleThresholdSeconds;
            const staticRoute = routeMap.get(van.van_id);
            const color = staticRoute?.color || van.color;
            const vanNum = van.van_id.replace("VAN-0", "");

            return (
              <g
                key={van.van_id}
                transform={`translate(${van.x}, ${van.y})`}
                onClick={() => onSelectVan(van.van_id)}
                style={{ cursor: "pointer" }}
              >
                {/* Selection ring */}
                {isSelected && (
                  <circle r="24" fill="none" stroke="#ffffff" strokeWidth="1.5" strokeDasharray="3 3" strokeOpacity="0.5" />
                )}

                {/* Marker */}
                <circle
                  r="15"
                  fill={isStale ? "#b91c1c" : color}
                  stroke={isStale ? "#fca5a5" : "#ffffff"}
                  strokeWidth="2.5"
                />
                <text y="5" textAnchor="middle" fill="#ffffff" fontSize="12" fontWeight="800">
                  {vanNum}
                </text>

                {/* ID label */}
                <g transform="translate(20, -20)">
                  <rect
                    width="68"
                    height="18"
                    rx="4"
                    fill="#0f1729"
                    fillOpacity="0.95"
                    stroke={isStale ? "#ef4444" : color}
                    strokeWidth="1"
                  />
                  <text x="6" y="13" fill="#e2e8f0" fontSize="10" fontWeight="700">
                    {van.van_id}
                  </text>
                </g>

                {/* Stale badge */}
                {isStale && (
                  <g transform="translate(20, 2)">
                    <rect
                      width="66"
                      height="16"
                      rx="3"
                      fill="#dc2626"
                      stroke="#fecaca"
                      strokeWidth="0.8"
                    />
                    <text x="5" y="12" fill="#ffffff" fontSize="9" fontWeight="800">
                      ⚠ STALE {age?.toFixed(0)}s
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Clean legend bar */}
      <div className="map-legend">
        <div className="legend-items">
          {routes?.vans.map((r) => (
            <span
              key={`legend-${r.van_id}`}
              style={{
                cursor: "pointer",
                opacity: selectedVanId === r.van_id ? 1 : 0.7,
                fontWeight: selectedVanId === r.van_id ? 700 : 500,
              }}
              onClick={() => onSelectVan(r.van_id)}
            >
              <span className="legend-dot" style={{ backgroundColor: r.color }} />
              <strong>{r.van_id}</strong> {r.van_name} → {r.delivery_zone.name}
            </span>
          ))}
        </div>
        <span>
          {selectedVanId
            ? `Tracking ${selectedVanId}`
            : "Click van to select"}
        </span>
      </div>
    </section>
  );
}
