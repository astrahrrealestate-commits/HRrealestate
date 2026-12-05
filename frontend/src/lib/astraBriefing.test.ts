import { describe, expect, it } from "vitest";
import { buildAstraBriefingData } from "@/lib/astraBriefing";
import type { InboxThread } from "@/types/inbox";

function makeThread(overrides: Partial<InboxThread> = {}): InboxThread {
  return {
    id: "case-1",
    caseRef: "#cs-001",
    channel: "gmail",
    recipientRole: "tenant",
    recipientRoleDetail: "Tenant",
    externalMessageId: "msg-1",
    senderName: "A. Jansen",
    senderContact: "a.jansen@gmail.com",
    unitLabel: "Kerkstraat 12-2, Utrecht",
    buildingName: "Centrum",
    category: "maintenance",
    urgency: "high",
    status: "needs_approval",
    receivedAt: "2026-12-05T10:00:00Z",
    relativeTime: "Today",
    latestSnippet: "Water is dripping through the ceiling.",
    messages: [],
    ...overrides,
  };
}

describe("buildAstraBriefingData", () => {
  it("uses caseSummary as top brief, deduplicates matching Intent fact, and renames Unit to Property", () => {
    const data = buildAstraBriefingData(
      makeThread({
        caseSummary: "Active bathroom ceiling leak, needs a plumber today.",
        aiUnderstanding: {
          ticket: "#001",
          problem: "Active bathroom ceiling leak, needs a plumber today.",
          unit: "Kerkstraat 12-2, Utrecht",
          priority: "HIGH",
          suggestedContractor: "Van Dijk",
          customFacts: [
            { label: "Intent", value: "Active bathroom ceiling leak, needs a plumber today.", checked: true },
            { label: "Unit", value: "Kerkstraat 12-2, Utrecht", checked: true },
            { label: "Priority", value: "HIGH", checked: true, isAlert: true },
            { label: "Ticket", value: "#001", checked: true },
          ],
        },
      })
    );

    expect(data.summary).toBe("Active bathroom ceiling leak, needs a plumber today.");
    expect(data.facts).toEqual([
      { label: "Property", value: "Kerkstraat 12-2, Utrecht", isAlert: undefined },
      { label: "Priority", value: "HIGH", isAlert: true },
      { label: "Contractor", value: "Van Dijk" },
    ]);
  });

  it("falls back cleanly when aiUnderstanding is absent", () => {
    const data = buildAstraBriefingData(
      makeThread({
        caseSummary: "",
        urgency: "emergency",
      })
    );

    expect(data.summary).toBeUndefined();
    expect(data.facts).toEqual([
      { label: "Property", value: "Kerkstraat 12-2, Utrecht" },
      { label: "Sender", value: "A. Jansen" },
      { label: "Category", value: "Maintenance" },
      { label: "Priority", value: "EMERGENCY", isAlert: true },
      { label: "Channel", value: "Gmail" },
    ]);
  });
});
