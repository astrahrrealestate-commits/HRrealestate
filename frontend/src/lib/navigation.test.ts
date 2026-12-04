import { describe, expect, it } from "vitest";
import {
  SIDEBAR_NAV_ENTRIES,
  filterNavigationByAccess,
  groupHasActiveChild,
  isHrefActive,
} from "./navigation";
import { sectionForPath } from "./sections";

describe("sidebar navigation structure and access filtering", () => {
  it("groups sidebar into Dashboard, Emails dropdown, Chats, Properties & Management dropdown, and Money (hiding Reports)", () => {
    const ids = SIDEBAR_NAV_ENTRIES.map((entry) => entry.id);
    expect(ids).toEqual(["dashboard", "emails", "chats", "properties_management", "money"]);

    const emails = SIDEBAR_NAV_ENTRIES.find((e) => e.id === "emails");
    expect(emails?.kind).toBe("group");
    if (emails?.kind === "group") {
      expect(emails.items.map((i) => i.href)).toEqual(["/inbox", "/sent", "/drafts", "/spam"]);
    }

    const mgmt = SIDEBAR_NAV_ENTRIES.find((e) => e.id === "properties_management");
    expect(mgmt?.kind).toBe("group");
    if (mgmt?.kind === "group") {
      expect(mgmt.items.map((i) => i.href)).toEqual([
        "/properties",
        "/tenants",
        "/contacts",
        "/maintenance",
      ]);
    }
  });

  it("filters out inaccessible groups and trims partial groups to permitted items", () => {
    const maintenanceOnly = filterNavigationByAccess(
      SIDEBAR_NAV_ENTRIES,
      (section) => section === "maintenance",
    );
    expect(maintenanceOnly).toHaveLength(1);
    expect(maintenanceOnly[0].id).toBe("properties_management");
    if (maintenanceOnly[0].kind === "group") {
      expect(maintenanceOnly[0].items.map((i) => i.id)).toEqual(["maintenance"]);
    }

    const none = filterNavigationByAccess(SIDEBAR_NAV_ENTRIES, () => false);
    expect(none).toEqual([]);
  });

  it("matches exact route segments and detects active parent groups", () => {
    expect(isHrefActive("/", "/")).toBe(true);
    expect(isHrefActive("/inbox", "/")).toBe(false);
    expect(isHrefActive("/inbox", "/inbox")).toBe(true);
    expect(isHrefActive("/inbox/123", "/inbox")).toBe(true);
    expect(isHrefActive("/sent", "/inbox")).toBe(false);

    const emails = SIDEBAR_NAV_ENTRIES.find((e) => e.id === "emails");
    expect(emails?.kind).toBe("group");
    if (emails?.kind === "group") {
      expect(groupHasActiveChild(emails, "/drafts")).toBe(true);
      expect(groupHasActiveChild(emails, "/spam")).toBe(true);
      expect(groupHasActiveChild(emails, "/sent")).toBe(true);
      expect(groupHasActiveChild(emails, "/chats")).toBe(false);
    }
  });

  it("maps email folder routes and existing routes accurately in sectionForPath", () => {
    expect(sectionForPath("/")).toBe("dashboard");
    expect(sectionForPath("/inbox")).toBe("inbox");
    expect(sectionForPath("/sent")).toBe("inbox");
    expect(sectionForPath("/drafts")).toBe("inbox");
    expect(sectionForPath("/spam")).toBe("inbox");
    expect(sectionForPath("/chats")).toBe("inbox");
    expect(sectionForPath("/reports")).toBe("reports");
    expect(sectionForPath("/knowledge")).toBe("reports");
    expect(sectionForPath("/settings")).toBe("settings");
  });
});
