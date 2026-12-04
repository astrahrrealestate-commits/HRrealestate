import { describe, expect, it } from "vitest";
import { inboxShortcut, parseInboxSearch } from "./inboxSearch";

describe("parseInboxSearch", () => {
  it("leaves plain text alone", () => {
    expect(parseInboxSearch("leaking tap")).toEqual({ text: "leaking tap", filterIds: [], tab: null });
  });

  it("maps Gmail-style operators onto the filter ticks and keeps the rest as text", () => {
    const parsed = parseInboxSearch("from:tenants in:gmail type:maintenance is:urgent boiler");
    expect(parsed.text).toBe("boiler");
    expect(parsed.filterIds).toEqual(["who_tenants", "ch_gmail", "type_maintenance", "urg_emergency", "urg_high"]);
    expect(parsed.tab).toBeNull();
  });

  it("is:unread / is:snoozed / is:done pick the tab; email means gmail", () => {
    expect(parseInboxSearch("is:unread").tab).toBe("unread");
    expect(parseInboxSearch("IS:Snoozed").tab).toBe("snoozed");
    expect(parseInboxSearch("is:done").tab).toBe("done");
    expect(parseInboxSearch("in:email").filterIds).toEqual(["ch_gmail"]);
    expect(parseInboxSearch("from:contractor").filterIds).toEqual(["who_contractors"]);
  });

  it("keeps unknown operators as search text", () => {
    expect(parseInboxSearch("from:anna@x.nl").text).toBe("from:anna@x.nl");
    expect(parseInboxSearch("type:nonsense").filterIds).toEqual([]);
  });
});

describe("inboxShortcut", () => {
  const key = (k: string, mods: Partial<KeyboardEvent> = {}) =>
    inboxShortcut({ key: k, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...mods });

  it("maps Gmail keys", () => {
    expect(key("j")).toBe("next");
    expect(key("k")).toBe("prev");
    expect(key("c")).toBe("compose");
    expect(key("e")).toBe("done");
    expect(key("b")).toBe("snooze");
    expect(key("U", { shiftKey: true })).toBe("unread");
    expect(key("r")).toBe("reply");
    expect(key("?", { shiftKey: true })).toBe("help");
    expect(key("Escape")).toBe("close");
  });

  it("ignores keys with Ctrl / Cmd / Alt", () => {
    expect(key("c", { ctrlKey: true })).toBeNull();
    expect(key("e", { metaKey: true })).toBeNull();
    expect(key("j", { altKey: true })).toBeNull();
  });
});
