import { describe, expect, it } from "vitest";
import {
  MAX_SILENT_RESTARTS,
  VOICE_RESTART_DELAY_MS,
  VOICE_RETRY_DELAY_MS,
  resolveOnEndRestart,
} from "./useVoiceInput";

describe("useVoiceInput onend restart lifecycle", () => {
  it("delays restarts cleanly and keeps listening across thinking pauses beyond 3 timeouts", () => {
    expect(VOICE_RESTART_DELAY_MS).toBeGreaterThanOrEqual(100);
    expect(VOICE_RETRY_DELAY_MS).toBeGreaterThan(VOICE_RESTART_DELAY_MS);
    expect(MAX_SILENT_RESTARTS).toBeGreaterThanOrEqual(10);

    const d = resolveOnEndRestart({
      wantListening: true,
      heardSomething: false,
      silentRestarts: 4,
      latestTranscript: "Check arrears for",
    });
    expect(d).toEqual({
      action: "restart",
      nextSilentRestarts: 5,
      nextPrefix: "Check arrears for ",
      delayMs: VOICE_RESTART_DELAY_MS,
    });
  });

  it("resets silent restart count when speech was heard", () => {
    const d = resolveOnEndRestart({
      wantListening: true,
      heardSomething: true,
      silentRestarts: 6,
      latestTranscript: "Draft email",
    });
    expect(d).toEqual({
      action: "restart",
      nextSilentRestarts: 0,
      nextPrefix: "Draft email ",
      delayMs: VOICE_RESTART_DELAY_MS,
    });
  });

  it("stops with silence_timeout once MAX_SILENT_RESTARTS is exceeded and stops immediately on user stop", () => {
    const timedOut = resolveOnEndRestart({
      wantListening: true,
      heardSomething: false,
      silentRestarts: MAX_SILENT_RESTARTS,
      latestTranscript: "",
    });
    expect(timedOut).toEqual({
      action: "stop",
      nextSilentRestarts: MAX_SILENT_RESTARTS + 1,
      reason: "silence_timeout",
    });

    const userStopped = resolveOnEndRestart({
      wantListening: false,
      heardSomething: true,
      silentRestarts: 0,
      latestTranscript: "Hello",
    });
    expect(userStopped).toEqual({
      action: "stop",
      nextSilentRestarts: 0,
      reason: "user_stopped",
    });
  });
});
