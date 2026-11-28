import { Cpu } from "lucide-react";
import type { ProcessorStatus, QueueSummary, RecentProcessedEvent } from "../types";

interface ProcessingPanelProps {
  processor: ProcessorStatus;
  summary: QueueSummary;
  events: RecentProcessedEvent[];
}

function formatUtcTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toISOString().slice(11, 23) + "Z";
}

export function ProcessingPanel({ processor, summary, events }: ProcessingPanelProps) {
  const hasBacklog = summary.pending_count > 3;

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <Cpu size={17} />
          Location Processor & Queue Telemetry
        </h2>
        <span className="card-meta tabular">
          {!processor.alive ? (
            <span className="badge badge-stale">PROCESSOR OFFLINE</span>
          ) : processor.mode === "slow" ? (
            <span className="badge badge-stale">MODE: SLOWDOWN</span>
          ) : (
            <span className="badge badge-fresh">MODE: NORMAL</span>
          )}
        </span>
      </div>

      <div className="card-body">
        <div className="kpi-grid tabular">
          <div className={`kpi-tile ${hasBacklog ? "alert" : ""}`}>
            <div className="metric-label">Pending GPS Events</div>
            <div className="kpi-value">{summary.pending_count}</div>
          </div>

          <div className={`kpi-tile ${summary.oldest_pending_age_seconds > 5 ? "alert" : ""}`}>
            <div className="metric-label">Oldest Pending Age</div>
            <div className="kpi-value">{summary.oldest_pending_age_seconds.toFixed(1)}s</div>
          </div>

          <div className="kpi-tile">
            <div className="metric-label">Processed (Last 10s)</div>
            <div className="kpi-value">{summary.recent_processed_10s}</div>
          </div>

          <div className="kpi-tile">
            <div className="metric-label">Processor Heartbeat</div>
            <div className="kpi-value">
              {processor.heartbeat_age_seconds !== null
                ? `${processor.heartbeat_age_seconds.toFixed(1)}s`
                : "—"}
            </div>
          </div>
        </div>

        <div className="events-table-wrap">
          <table className="events-table tabular">
            <thead>
              <tr>
                <th>Event ID</th>
                <th>Van</th>
                <th>Generated (UTC)</th>
                <th>Completed (UTC)</th>
                <th>Queue Wait</th>
                <th>Proc Time</th>
              </tr>
            </thead>
            <tbody>
              {events.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", color: "#64748b", padding: "14px" }}>
                    No processed GPS events yet. Click Start Demo to begin streaming.
                  </td>
                </tr>
              ) : (
                events.slice(0, 6).map((evt) => (
                  <tr key={evt.event_id}>
                    <td>
                      <code>{evt.event_id.slice(-14)}</code>
                    </td>
                    <td>
                      <strong>{evt.van_id}</strong>
                    </td>
                    <td>{formatUtcTime(evt.generated_at)}</td>
                    <td>{formatUtcTime(evt.completed_at)}</td>
                    <td>{evt.queue_wait_ms !== null ? `${evt.queue_wait_ms.toFixed(0)} ms` : "—"}</td>
                    <td>
                      {evt.processing_duration_ms !== null
                        ? `${evt.processing_duration_ms.toFixed(1)} ms`
                        : "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
