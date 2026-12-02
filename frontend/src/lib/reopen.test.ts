import { describe, expect, it } from "vitest";
import { reopenMessage } from "./reopen";

describe("reopenMessage", () => {
  it("says the draft is back only when the server restored it", () => {
    expect(reopenMessage({ ok: true, draftsRestored: true })).toContain("draft is back");
  });

  it("says why the draft did not come back when the thread moved on", () => {
    const text = reopenMessage({ ok: true, draftsRestored: false });
    expect(text).toContain("not restored");
    expect(text).not.toContain("draft is back");
  });

  it("is an error when the server refused", () => {
    expect(reopenMessage({ ok: false })).toBe("Could not reopen the thread. Try again.");
  });
});
