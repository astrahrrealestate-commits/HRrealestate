import { describe, expect, it, vi } from "vitest";
import { sharedRequest } from "./sharedRequest";

describe("sharedRequest", () => {
  it("makes one call for callers that ask at the same moment", async () => {
    const request = vi.fn().mockResolvedValue(42);
    const [a, b] = await Promise.all([sharedRequest("k1", request), sharedRequest("k1", request)]);
    expect([a, b]).toEqual([42, 42]);
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("asks again once the first call has settled, so an answer is never stale", async () => {
    const request = vi.fn().mockResolvedValueOnce(1).mockResolvedValueOnce(2);
    expect(await sharedRequest("k2", request)).toBe(1);
    expect(await sharedRequest("k2", request)).toBe(2);
    expect(request).toHaveBeenCalledTimes(2);
  });

  it("keeps different keys apart and recovers after a failure", async () => {
    const failing = vi.fn().mockRejectedValue(new Error("down"));
    await expect(sharedRequest("k3", failing)).rejects.toThrow("down");
    const ok = vi.fn().mockResolvedValue("ok");
    expect(await sharedRequest("k3", ok)).toBe("ok");
    expect(await sharedRequest("k4", vi.fn().mockResolvedValue("other"))).toBe("other");
  });
});
