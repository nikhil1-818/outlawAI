import { useState, type FormEvent } from "react";
import { PackageSearch } from "lucide-react";
import { api } from "../api";
import type { ParcelDetails } from "../types";

interface ParcelSearchPanelProps {
  onSelectVan: (vanId: string) => void;
}

const DEMO_PARCEL_IDS = ["PCL-101", "PCL-202", "PCL-303", "PCL-104", "PCL-205", "PCL-306"];

export function ParcelSearchPanel({ onSelectVan }: ParcelSearchPanelProps) {
  const [query, setQuery] = useState("PCL-101");
  const [result, setResult] = useState<ParcelDetails | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function runLookup(parcelId: string) {
    if (!parcelId.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getParcel(parcelId);
      setResult(data);
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Parcel lookup failed");
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void runLookup(query);
  }

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <PackageSearch size={17} />
          Parcel Catalogue Search
        </h2>
        <span className="badge badge-info">Independent of Processor</span>
      </div>

      <div className="card-body">
        <form onSubmit={handleSubmit} className="search-row">
          <input
            type="text"
            className="search-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Enter parcel ID (e.g. PCL-101)"
            aria-label="Parcel ID"
          />
          <button type="submit" className="btn btn-resume" disabled={loading}>
            {loading ? "Searching..." : "Search"}
          </button>
        </form>

        <div className="quick-chips">
          {DEMO_PARCEL_IDS.map((pid) => (
            <button
              key={pid}
              type="button"
              className="chip-btn"
              onClick={() => {
                setQuery(pid);
                void runLookup(pid);
              }}
            >
              {pid}
            </button>
          ))}
        </div>

        {error && (
          <div className="parcel-result" style={{ borderColor: "#fca5a5", background: "#fef2f2", color: "#991b1b" }}>
            {error}
          </div>
        )}

        {result && (
          <div className="parcel-result" data-testid="parcel-search-result">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px" }}>
              <div>
                <strong style={{ fontSize: "1rem" }}>{result.parcel_id}</strong>{" "}
                <span className="badge badge-fresh">{result.priority}</span>
              </div>
              <button
                type="button"
                className="btn btn-secondary"
                style={{ padding: "4px 10px", fontSize: "0.78rem" }}
                onClick={() => onSelectVan(result.van_id)}
              >
                Select {result.van_id}
              </button>
            </div>

            <div className="parcel-grid">
              <div>
                <div className="metric-label">Recipient</div>
                <div>{result.recipient_name}</div>
              </div>
              <div>
                <div className="metric-label">Assigned Van</div>
                <div>
                  <strong>{result.van_id}</strong> ({result.zone_name})
                </div>
              </div>
              <div>
                <div className="metric-label">Address</div>
                <div>{result.delivery_address}</div>
              </div>
              <div>
                <div className="metric-label">Contents & Weight</div>
                <div>
                  {result.contents_summary} ({result.weight_kg} kg)
                </div>
              </div>
              <div>
                <div className="metric-label">Delivery Window</div>
                <div className="tabular">{result.scheduled_window}</div>
              </div>
              <div>
                <div className="metric-label">Catalogue Latency</div>
                <div className="tabular" style={{ color: "#065f46", fontWeight: 700 }}>
                  {result.lookup_ms.toFixed(2)} ms
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
