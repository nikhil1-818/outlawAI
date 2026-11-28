import type {
  AlertsResponse,
  ParcelDetails,
  ProcessingRecentResponse,
  RoutesMetadata,
  TrackingResponse,
} from "./types";

declare global {
  interface Window {
    __APP_CONFIG__?: {
      API_BASE_URL?: string;
      OPERATOR_TOKEN?: string;
    };
  }
}

export function getApiBaseUrl(): string {
  const runtimeUrl = window.__APP_CONFIG__?.API_BASE_URL;
  if (runtimeUrl && runtimeUrl.trim() !== "") {
    return runtimeUrl.replace(/\/+$/, "");
  }
  const envUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (envUrl && envUrl.trim() !== "") {
    return envUrl.replace(/\/+$/, "");
  }
  return "";
}

function getOperatorHeaders(): Record<string, string> {
  const token =
    window.__APP_CONFIG__?.OPERATOR_TOKEN ||
    (import.meta.env.VITE_OPERATOR_TOKEN as string | undefined) ||
    "";
  return token.trim() ? { "X-Operator-Token": token.trim() } : {};
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const base = getApiBaseUrl();
  const response = await fetch(`${base}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const api = {
  getRoutes: () => fetchJson<RoutesMetadata>("/api/routes"),
  getTracking: () => fetchJson<TrackingResponse>("/api/tracking"),
  getAlerts: () => fetchJson<AlertsResponse>("/api/alerts"),
  getProcessingRecent: (limit = 12) =>
    fetchJson<ProcessingRecentResponse>(`/api/processing/recent?limit=${limit}`),
  getParcel: (parcelId: string) =>
    fetchJson<ParcelDetails>(`/api/parcels/${encodeURIComponent(parcelId.trim())}`),

  startDemo: () =>
    fetchJson<{ status: string }>("/api/demo/start", {
      method: "POST",
      headers: getOperatorHeaders(),
    }),
  enableSlowdown: () =>
    fetchJson<{ status: string }>("/api/demo/slowdown", {
      method: "POST",
      headers: getOperatorHeaders(),
    }),
  resumeProcessing: () =>
    fetchJson<{ status: string }>("/api/demo/resume", {
      method: "POST",
      headers: getOperatorHeaders(),
    }),
  resetDemo: () =>
    fetchJson<{ status: string }>("/api/demo/reset", {
      method: "POST",
      headers: getOperatorHeaders(),
    }),
};
