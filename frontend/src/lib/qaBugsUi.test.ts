import { describe, expect, it } from "vitest";
import { contextKeyOf } from "../context/SuperAgentContext";

describe("Bug 19 & 20 regressions", () => {
  it("contextKeyOf gives every thread/ticket/drawer item a distinct conversation scope", () => {
    expect(contextKeyOf(null, null)).toBeNull();
    expect(contextKeyOf({ caseId: "case-1" }, null)).toBe("case:case-1");
    expect(contextKeyOf({ threadId: "case-2" }, null)).toBe("thread:case-2");
    expect(contextKeyOf(null, { kind: "Thread", title: "Kitchen Leak" })).toBe("drawer:Thread:Kitchen Leak");
  });

  it("currency matcher keeps decimal amounts together instead of splitting €1,574.35", () => {
    const EURO_AMOUNT_RE = /(€\s?\d+(?:[.,]\d+)*(?:,-)?)/g;
    const parts = "Amount due is €1,574.35 before Friday.".split(EURO_AMOUNT_RE);
    expect(parts).toContain("€1,574.35");
    expect("Betaal € 1.250,- voor 1 mei.".match(EURO_AMOUNT_RE)).toEqual(["€ 1.250,-"]);
  });
});
