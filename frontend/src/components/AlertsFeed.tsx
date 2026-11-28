import { BellRing } from "lucide-react";
import type { DeliveryAlert } from "../types";

interface AlertsFeedProps {
  alerts: DeliveryAlert[];
}

export function AlertsFeed({ alerts }: AlertsFeedProps) {
  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <BellRing size={17} />
          Delivery Zone Alerts
        </h2>
        <span className="card-meta tabular">{alerts.length} / 3 vans arrived</span>
      </div>

      <div className="card-body">
        {alerts.length === 0 ? (
          <div style={{ color: "#64748b", fontSize: "0.84rem", textAlign: "center", padding: "12px 0" }}>
            No delivery zone arrivals yet in this run. Each van triggers one alert upon zone entry.
          </div>
        ) : (
          <div className="alerts-list">
            {alerts.map((alert) => (
              <div key={alert.alert_id} className="alert-item">
                <div className="alert-item-header">
                  <span>
                    {alert.van_id} · {alert.zone_name}
                  </span>
                  <span className="badge badge-fresh">{alert.parcel_id}</span>
                </div>
                <div>{alert.message}</div>
                <div className="alert-meta tabular">
                  Event <code>{alert.event_id}</code> · {alert.triggered_at}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
