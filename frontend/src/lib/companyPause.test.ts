import { afterEach, describe, expect, it, vi } from "vitest";
import { getSendingPaused, setSendingPaused } from "./companyPause";

describe("the pause control", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("reads whether sending is paused", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ paused: true })));
    expect(await getSendingPaused()).toBe(true);
  });

  it("says nothing is known rather than 'running' when the state cannot be read", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 503 })));
    expect(await getSendingPaused()).toBeNull();
  });

  it.each([
    [true, "/api/v1/company/pause"],
    [false, "/api/v1/company/resume"],
  ])("posts %s to its own route with the client header", async (paused, path) => {
    const fetchMock = vi.fn<typeof fetch>(async () => Response.json({ paused }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await setSendingPaused(paused)).toEqual({ ok: true, paused });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain(path);
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("X-EstateOS-Client")).toBe("dashboard");
  });

  it("explains a refusal for a profile that may not pause", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("no", { status: 403 })));
    expect(await setSendingPaused(true)).toEqual({ ok: false, error: "Only an administrator can pause or resume sending." });
  });
});
