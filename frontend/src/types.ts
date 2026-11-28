export type ControlState =
  | "idle"
  | "healthy"
  | "degraded"
  | "recovering"
  | "processor_offline";

export interface Waypoint {
  x: number;
  y: number;
}

export interface DeliveryZoneInfo {
  name: string;
  x: number;
  y: number;
  radius: number;
}

export interface StaticVanRoute {
  van_id: string;
  van_name: string;
  driver_name: string;
  primary_parcel_id: string;
  color: string;
  waypoints: Waypoint[];
  delivery_zone: DeliveryZoneInfo;
}

export interface RoutesMetadata {
  grid_width: number;
  grid_height: number;
  depot: {
    name: string;
    x: number;
    y: number;
  };
  vans: StaticVanRoute[];
}

export interface VanTracking {
  van_id: string;
  van_name: string;
  driver_name: string;
  primary_parcel_id: string;
  color: string;
  x: number;
  y: number;
  route_progress: number;
  eta_seconds: number;
  eta_target: string;
  eta_stale: boolean;
  last_seq: number;
  last_event_id: string | null;
  last_gps_generated_at: string | null;
  last_processed_at: string | null;
  location_age_seconds: number | null;
  is_stale: boolean;
  freshness_status: "fresh" | "stale" | "no_data";
}

export interface ProcessorStatus {
  status: string;
  mode: "normal" | "slow" | "offline" | "unknown";
  started_at: string | null;
  last_heartbeat_at: string | null;
  heartbeat_age_seconds: number | null;
  alive: boolean;
  processed_total: number;
  last_processing_duration_ms: number;
}

export interface SimulatorStatus {
  status: string;
  last_heartbeat_at: string | null;
  heartbeat_age_seconds: number | null;
  alive: boolean;
  generated_total: number;
}

export interface QueueSummary {
  pending_count: number;
  oldest_pending_age_seconds: number;
  recent_processed_10s: number;
  run_gps_input_count: number;
  run_processed_count: number;
}

export interface TrackingResponse {
  timestamp: string;
  run_id: string;
  demo_status: "idle" | "running";
  control_state: ControlState;
  stale_threshold_seconds: number;
  processor: ProcessorStatus;
  simulator: SimulatorStatus;
  queue: QueueSummary;
  vans: VanTracking[];
}

export interface ParcelDetails {
  parcel_id: string;
  van_id: string;
  recipient_name: string;
  delivery_address: string;
  zone_name: string;
  contents_summary: string;
  weight_kg: number;
  priority: string;
  scheduled_window: string;
  lookup_ms: number;
  checked_at: string;
}

export interface DeliveryAlert {
  alert_id: string;
  run_id: string;
  van_id: string;
  parcel_id: string;
  zone_name: string;
  event_id: string;
  message: string;
  triggered_at: string;
}

export interface AlertsResponse {
  timestamp: string;
  run_id: string;
  count: number;
  alerts: DeliveryAlert[];
}

export interface RecentProcessedEvent {
  event_id: string;
  run_id: string;
  van_id: string;
  seq: number;
  generated_at: string;
  processing_started_at: string | null;
  completed_at: string | null;
  processing_duration_ms: number | null;
  queue_wait_ms: number | null;
}

export interface ProcessingRecentResponse {
  timestamp: string;
  run_id: string;
  processor: ProcessorStatus;
  summary: QueueSummary;
  events: RecentProcessedEvent[];
}
