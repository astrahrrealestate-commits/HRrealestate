import { describe, expect, it } from "vitest";
import { INITIAL_LIVE_STATUS, formatEtaLabel, reduceLiveStatus } from "./askStatus";

describe("askStatus adaptive live progress & ETA", () => {
  it("ignores idle heartbeat frames without losing label or ETA", () => {
    const s1 = reduceLiveStatus(
      INITIAL_LIVE_STATUS,
      { stage: "executing", label: "Querying verified portfolio data...", eta_seconds: 8 },
      10_000
    );
    expect(s1).toEqual({
      label: "Querying verified portfolio data...",
      etaSeconds: 8,
      updatedAtMs: 10_000,
    });

    const afterHeartbeat = reduceLiveStatus(s1, { stage: "heartbeat" }, 12_000);
    expect(afterHeartbeat).toBe(s1);
  });

  it("ticks ETA countdown cleanly and clamps to Almost done instead of zero or negative", () => {
    const s = reduceLiveStatus(
      INITIAL_LIVE_STATUS,
      { stage: "executing", label: "Preparing draft reply...", eta_seconds: 6 },
      1_000
    );
    expect(formatEtaLabel(s, 0)).toBe("~6s left");
    expect(formatEtaLabel(s, 1_000)).toBe("~6s left");
    expect(formatEtaLabel(s, 4_000)).toBe("~3s left");
    expect(formatEtaLabel(s, 6_000)).toBe("Almost done...");
    expect(formatEtaLabel(s, 15_000)).toBe("Almost done...");
  });

  it("returns null ETA when only an initial label is set", () => {
    const init = reduceLiveStatus(INITIAL_LIVE_STATUS, { stage: "thinking", label: "Analyzing request..." }, 500);
    expect(init.label).toBe("Analyzing request...");
    expect(formatEtaLabel(init, 2_000)).toBeNull();
  });
});
