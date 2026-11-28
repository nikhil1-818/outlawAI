import { Activity, PauseCircle, Play, RotateCcw, Zap } from "lucide-react";
import type { ControlState, ProcessorStatus } from "../types";

interface ControlPanelProps {
  controlState: ControlState;
  demoStatus: "idle" | "running";
  processor: ProcessorStatus;
  runId: string;
  busyAction: string | null;
  onStart: () => void;
  onSlowdown: () => void;
  onResume: () => void;
  onReset: () => void;
}

const STATE_LABELS: Record<ControlState, string> = {
  idle: "IDLE — READY TO START",
  healthy: "HEALTHY — LIVE STREAM",
  degraded: "DEGRADED — SLOWDOWN ACTIVE",
  recovering: "RECOVERED — DRAINING BACKLOG",
  processor_offline: "PROCESSOR OFFLINE",
};

export function ControlPanel({
  controlState,
  demoStatus,
  processor,
  runId,
  busyAction,
  onStart,
  onSlowdown,
  onResume,
  onReset,
}: ControlPanelProps) {
  const canStart = demoStatus === "idle" && busyAction === null;
  const canSlowdown =
    demoStatus === "running" &&
    processor.alive &&
    processor.mode !== "slow" &&
    busyAction === null;
  const canResume =
    demoStatus === "running" &&
    processor.alive &&
    processor.mode === "slow" &&
    busyAction === null;
  const canReset = busyAction === null;

  return (
    <header className="top-bar">
      <div className="brand-group">
        <div>
          <h1 className="brand-title">Live Parcel Delivery Control Room</h1>
          <div className="brand-subtitle tabular">
            Dispatch Telemetry Console · Run <code>{runId || "—"}</code>
          </div>
        </div>

        <span className={`state-pill ${controlState}`} data-testid="control-state-badge">
          <Activity size={14} />
          {STATE_LABELS[controlState]}
        </span>
      </div>

      <div className="control-strip" role="group" aria-label="Demo controls">
        <button
          type="button"
          className="btn btn-start"
          disabled={!canStart}
          onClick={onStart}
        >
          <Play size={15} />
          Start Demo
        </button>

        <button
          type="button"
          className="btn btn-slow"
          disabled={!canSlowdown}
          onClick={onSlowdown}
        >
          <PauseCircle size={15} />
          Enable Slowdown
        </button>

        <button
          type="button"
          className="btn btn-resume"
          disabled={!canResume}
          onClick={onResume}
        >
          <Zap size={15} />
          Resume Processing
        </button>

        <button
          type="button"
          className="btn btn-reset"
          disabled={!canReset}
          onClick={onReset}
        >
          <RotateCcw size={15} />
          Reset Demo
        </button>
      </div>
    </header>
  );
}
