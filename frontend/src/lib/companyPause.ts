/**
 * The company-wide pause on sending. Astra no longer runs a typed "pause" without the planner (ADR 0026), so the
 * control is a button that works whether or not any model does.
 */
import { BACKEND_BASE_URL, apiFetch } from "@/lib/backend";

export type PauseResult = { ok: true; paused: boolean } | { ok: false; error: string };

/** Null when the state cannot be read: never shown as "running". */
export async function getSendingPaused(): Promise<boolean | null> {
  try {
    const res = await apiFetch(`${BACKEND_BASE_URL}/api/v1/company`, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) return null;
    const body = (await res.json()) as { paused?: unknown };
    return typeof body.paused === "boolean" ? body.paused : null;
  } catch {
    return null;
  }
}

export async function setSendingPaused(paused: boolean): Promise<PauseResult> {
  try {
    const res = await apiFetch(`${BACKEND_BASE_URL}/api/v1/company/${paused ? "pause" : "resume"}`, {
      method: "POST",
      signal: AbortSignal.timeout(15000),
    });
    if (res.status === 403) return { ok: false, error: "Only an administrator can pause or resume sending." };
    if (!res.ok) return { ok: false, error: `Sending was not ${paused ? "paused" : "resumed"} (HTTP ${res.status}).` };
    return { ok: true, paused };
  } catch {
    return { ok: false, error: "Could not reach the server. Check the state before relying on it." };
  }
}
