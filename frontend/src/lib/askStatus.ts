/**
 * Pure state/countdown helpers for adaptive live progress and ETA during an Ask Astra turn.
 */

export interface LiveAgentStatus {
  label: string | null;
  etaSeconds: number | null;
  updatedAtMs: number | null;
}

export interface AskStatusPayload {
  stage?: string;
  step?: string;
  label?: string;
  eta_seconds?: number;
}

export const INITIAL_LIVE_STATUS: LiveAgentStatus = {
  label: null,
  etaSeconds: null,
  updatedAtMs: null,
};

/** Merge an incoming SSE `status` event into `prev`, leaving state intact on idle `heartbeat` frames. */
export function reduceLiveStatus(
  prev: LiveAgentStatus,
  status: AskStatusPayload,
  nowMs: number = Date.now()
): LiveAgentStatus {
  if (status.stage === "heartbeat") return prev;
  const nextLabel =
    typeof status.label === "string" && status.label.trim().length > 0
      ? status.label.trim()
      : prev.label;
  const hasEta = typeof status.eta_seconds === "number" && Number.isFinite(status.eta_seconds);
  const nextEta = hasEta ? Math.max(1, Math.round(status.eta_seconds!)) : prev.etaSeconds;
  const nextUpdated = hasEta ? nowMs : prev.updatedAtMs;
  if (nextLabel === prev.label && nextEta === prev.etaSeconds && nextUpdated === prev.updatedAtMs) {
    return prev;
  }
  return { label: nextLabel, etaSeconds: nextEta, updatedAtMs: nextUpdated };
}

/** Render a bounded countdown suffix (`~Xs left`, clamping cleanly to `Almost done...` if overrun). */
export function formatEtaLabel(status: LiveAgentStatus, nowMs: number = 0): string | null {
  if (status.etaSeconds === null || status.updatedAtMs === null) return null;
  if (nowMs <= 0) {
    return status.etaSeconds > 1 ? `~${status.etaSeconds}s left` : "Almost done...";
  }
  const elapsedSec = Math.max(0, Math.floor((nowMs - status.updatedAtMs) / 1000));
  const remaining = status.etaSeconds - elapsedSec;
  if (remaining > 1) return `~${remaining}s left`;
  return "Almost done...";
}
