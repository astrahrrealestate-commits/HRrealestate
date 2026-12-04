import { describe, expect, it } from "vitest";
import { facetCount, filterParams, urlFilterIds } from "./inboxQuery";
import { matchesFilters } from "./inboxFilters";
import { isNeedsYou } from "./selectors";
import type { InboxThread } from "@/types/inbox";

describe("inbox filters sent to the server", () => {
  it("sends every ticked option of every group, so the server filters all threads", () => {
    const ids = ["urg_emergency", "urg_low", "type_finance", "type_new_projects", "who_leads", "who_others",
      "ch_gmail", "period_2026-10", "period_this_week"];

    expect(filterParams(ids)).toEqual({
      urgency: "emergency,low",
      category: "finance,new_projects",
      who: "prospect,contact",
      channel: "gmail",
      period: "2026-10,this_week",
    });
  });

  it("sends nothing for groups with no tick", () => {
    expect(filterParams([])).toEqual({ urgency: "all", category: "all", who: "all", channel: "all", period: "all" });
  });

  it("reads each option's count from the server's facets", () => {
    const facets = { urgency: { high: 3 }, who: { prospect: 2 }, category: {}, period: { "2026-10": 7 } };

    expect(facetCount(facets, "urg_high")).toBe(3);
    expect(facetCount(facets, "who_leads")).toBe(2);
    expect(facetCount(facets, "period_2026-10")).toBe(7);
    expect(facetCount(facets, "type_legal")).toBe(0);
    expect(facetCount(undefined, "ch_gmail")).toBe(0);
  });

  it("opens the inbox with the urgent and category filters a dashboard link asks for", () => {
    expect(urlFilterIds("urgent")).toEqual(["urg_emergency", "urg_high"]);
    expect(urlFilterIds("", "maintenance")).toEqual(["type_maintenance"]);
    expect(urlFilterIds("urgent", "finance")).toEqual(["urg_emergency", "urg_high", "type_finance"]);
    expect(urlFilterIds("", "invalid")).toEqual([]);
    expect(urlFilterIds("")).toEqual([]);
  });

  it("puts a message in the month of the company's clock, not the browser's", () => {
    const lateEvening = { receivedAt: "2026-10-31T23:30:00Z" } as unknown as InboxThread; // 1 Nov in Amsterdam

    expect(matchesFilters(lateEvening, ["period_2026-11"])).toBe(true);
    expect(matchesFilters(lateEvening, ["period_2026-10"])).toBe(false);
  });

  it("keeps a thread whose draft was dismissed in the needs-you queue", () => {
    expect(isNeedsYou({ status: "rejected" })).toBe(true);
    expect(isNeedsYou({ status: "approved" })).toBe(false);
  });
});
