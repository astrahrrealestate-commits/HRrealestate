import type { SectionKey } from "@/lib/sections";

export type NavIconKey =
  | "dashboard"
  | "emails"
  | "inbox"
  | "sent"
  | "drafts"
  | "spam"
  | "chats"
  | "properties_management"
  | "properties"
  | "tenants"
  | "contacts"
  | "maintenance"
  | "money"
  | "knowledge"
  | "settings";

export type NavBadgeKey = "emails" | "chats";

export interface NavLinkItem {
  kind: "link";
  id: string;
  labelKey: string;
  defaultLabel: string;
  href: string;
  section: SectionKey;
  icon: NavIconKey;
  badgeKey?: NavBadgeKey;
}

export interface NavGroupItem {
  kind: "group";
  id: "emails" | "properties_management";
  labelKey: string;
  defaultLabel: string;
  icon: NavIconKey;
  badgeKey?: "emails";
  items: readonly NavLinkItem[];
}

export type NavEntry = NavLinkItem | NavGroupItem;

/**
 * Primary sidebar navigation structure.
 * Reports is intentionally hidden from navigation while its route & section key stay registered for RBAC parity.
 */
export const SIDEBAR_NAV_ENTRIES: readonly NavEntry[] = [
  {
    kind: "link",
    id: "dashboard",
    labelKey: "nav.dashboard",
    defaultLabel: "Dashboard",
    href: "/",
    section: "dashboard",
    icon: "dashboard",
  },
  {
    kind: "group",
    id: "emails",
    labelKey: "nav.emails",
    defaultLabel: "Emails",
    icon: "emails",
    badgeKey: "emails",
    items: [
      {
        kind: "link",
        id: "inbox",
        labelKey: "nav.inbox",
        defaultLabel: "Inbox",
        href: "/inbox",
        section: "inbox",
        icon: "inbox",
        badgeKey: "emails",
      },
      {
        kind: "link",
        id: "sent",
        labelKey: "nav.sent",
        defaultLabel: "Sent",
        href: "/sent",
        section: "inbox",
        icon: "sent",
      },
      {
        kind: "link",
        id: "drafts",
        labelKey: "nav.drafts",
        defaultLabel: "Drafts",
        href: "/drafts",
        section: "inbox",
        icon: "drafts",
      },
      {
        kind: "link",
        id: "spam",
        labelKey: "nav.spam",
        defaultLabel: "Spam",
        href: "/spam",
        section: "inbox",
        icon: "spam",
      },
    ],
  },
  {
    kind: "link",
    id: "chats",
    labelKey: "nav.chats",
    defaultLabel: "WhatsApp",
    href: "/chats",
    section: "inbox",
    icon: "chats",
    badgeKey: "chats",
  },
  {
    kind: "group",
    id: "properties_management",
    labelKey: "nav.properties_management",
    defaultLabel: "Properties & Management",
    icon: "properties_management",
    items: [
      {
        kind: "link",
        id: "properties",
        labelKey: "nav.properties",
        defaultLabel: "Properties",
        href: "/properties",
        section: "properties",
        icon: "properties",
      },
      {
        kind: "link",
        id: "tenants",
        labelKey: "nav.tenants",
        defaultLabel: "Tenants",
        href: "/tenants",
        section: "tenants",
        icon: "tenants",
      },
      {
        kind: "link",
        id: "contacts",
        labelKey: "nav.contacts",
        defaultLabel: "Contacts",
        href: "/contacts",
        section: "contacts",
        icon: "contacts",
      },
      {
        kind: "link",
        id: "maintenance",
        labelKey: "nav.maintenance",
        defaultLabel: "Maintenance",
        href: "/maintenance",
        section: "maintenance",
        icon: "maintenance",
      },
    ],
  },
  {
    kind: "link",
    id: "money",
    labelKey: "nav.money",
    defaultLabel: "Money",
    href: "/money",
    section: "money",
    icon: "money",
  },
];

/** Exact route-segment match so sibling prefixes never highlight each other. */
export function isHrefActive(pathname: string, href: string): boolean {
  const normalized = pathname || "/";
  if (href === "/") return normalized === "/";
  return normalized === href || normalized.startsWith(`${href}/`);
}

/** True when any link inside a collapsible nav group matches the current route. */
export function groupHasActiveChild(group: NavGroupItem, pathname: string): boolean {
  return group.items.some((item) => isHrefActive(pathname, item.href));
}

/** Filter sidebar entries by section permission and omit empty groups. */
export function filterNavigationByAccess(
  entries: readonly NavEntry[],
  canAccess: (section: string) => boolean,
): NavEntry[] {
  const visible: NavEntry[] = [];
  for (const entry of entries) {
    if (entry.kind === "link") {
      if (canAccess(entry.section)) visible.push(entry);
      continue;
    }
    const allowedItems = entry.items.filter((item) => canAccess(item.section));
    if (allowedItems.length > 0) {
      visible.push({ ...entry, items: allowedItems });
    }
  }
  return visible;
}
