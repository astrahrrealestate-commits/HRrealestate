/** Gmail-style search operators and keyboard shortcuts for the inbox. */
import { SHOWN_CATEGORIES } from "@/lib/categoryLabels";

export interface ParsedInboxSearch {
  /** What is left to search as text. */
  text: string;
  /** Filter ticks the operators stand for (same ids as the filter popover). */
  filterIds: string[];
  /** A tab the operators pick (`is:unread`), or null. */
  tab: string | null;
}

const WHO: Record<string, string> = {
  tenant: "who_tenants",
  tenants: "who_tenants",
  contractor: "who_contractors",
  contractors: "who_contractors",
  legal: "who_legal",
  vve: "who_vve",
  business: "who_business",
  lead: "who_leads",
  leads: "who_leads",
  other: "who_others",
  others: "who_others",
};
const CHANNEL: Record<string, string> = {
  gmail: "ch_gmail",
  email: "ch_gmail",
  mail: "ch_gmail",
  whatsapp: "ch_whatsapp",
  portal: "ch_portal",
};
const IS_TAB: Record<string, string> = { unread: "unread", snoozed: "snoozed", done: "done", needs_you: "needs_you" };
const CATEGORIES = new Set<string>(SHOWN_CATEGORIES);

/** `from:tenants in:gmail type:maintenance is:urgent is:unread boiler` → ticks, tab and the text "boiler". */
export function parseInboxSearch(raw: string): ParsedInboxSearch {
  const words: string[] = [];
  const filterIds: string[] = [];
  let tab: string | null = null;
  const add = (...ids: string[]) => ids.forEach((id) => !filterIds.includes(id) && filterIds.push(id));

  for (const word of raw.trim().split(/\s+/).filter(Boolean)) {
    const m = word.match(/^(from|in|type|is):(.+)$/i);
    const op = m?.[1].toLowerCase();
    const value = m?.[2].toLowerCase() ?? "";
    if (op === "from" && WHO[value]) add(WHO[value]);
    else if (op === "in" && CHANNEL[value]) add(CHANNEL[value]);
    else if (op === "type" && CATEGORIES.has(value)) add(`type_${value}`);
    else if (op === "is" && (value === "urgent" || value === "important")) add("urg_emergency", "urg_high");
    else if (op === "is" && value === "emergency") add("urg_emergency");
    else if (op === "is" && IS_TAB[value]) tab = IS_TAB[value];
    else words.push(word);
  }
  return { text: words.join(" "), filterIds, tab };
}

/** Fired by the "r" shortcut; the open thread's reply box opens and takes focus. */
export const REPLY_SHORTCUT_EVENT = "estateos:reply-shortcut";

export type InboxShortcut = "next" | "prev" | "compose" | "done" | "snooze" | "unread" | "reply" | "help" | "close";

/** Gmail's keys: j/k move, c compose, e done, b snooze, Shift+U unread, r reply, ? help, Esc close. */
export function inboxShortcut(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">): InboxShortcut | null {
  if (e.ctrlKey || e.metaKey || e.altKey) return null;
  switch (e.key) {
    case "j":
      return "next";
    case "k":
      return "prev";
    case "c":
      return "compose";
    case "e":
      return "done";
    case "b":
      return "snooze";
    case "U":
      return e.shiftKey ? "unread" : null;
    case "r":
      return "reply";
    case "?":
      return "help";
    case "Escape":
      return "close";
    default:
      return null;
  }
}

export const SHORTCUT_HELP: Array<[string, string]> = [
  ["j / k", "Next / previous conversation"],
  ["c", "Compose"],
  ["r", "Reply"],
  ["e", "Mark as done"],
  ["b", "Snooze"],
  ["Shift + U", "Mark as unread"],
  ["/", "Search"],
  ["Ctrl / ⌘ + Enter", "Send (in a compose window)"],
  ["?", "Show shortcuts"],
];

export const SEARCH_HELP: Array<[string, string]> = [
  ["from:tenants", "From tenants (contractors, legal, vve, business, leads, others)"],
  ["in:gmail", "Email only (whatsapp, portal)"],
  ["type:maintenance", "One area (finance, legal, business, administration, new_projects)"],
  ["is:urgent", "Urgent and emergency"],
  ["is:unread", "Unread (snoozed, done, needs_you)"],
];
