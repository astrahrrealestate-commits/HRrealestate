/** Floating compose windows (Gmail-style): which are open, and the rules for opening, autosaving and suggesting. */
import { addressIn } from "@/lib/emailRecipients";

export const MAX_COMPOSE_WINDOWS = 3;

/** What a window starts with: empty, prefilled (e.g. from a contact), or an existing EstateOS draft. */
export interface ComposeInitial {
  draftId?: string;
  to?: string;
  cc?: string[];
  bcc?: string[];
  subject?: string;
  body?: string;
}

export interface ComposeWindowState {
  id: string;
  mode: "normal" | "minimized" | "maximized";
  initial: ComposeInitial;
}

/** Opens `next` in front and minimizes the rest; an already open draft is brought forward; the oldest drops off. */
export function addWindow(list: readonly ComposeWindowState[], next: ComposeWindowState): ComposeWindowState[] {
  const draftId = next.initial.draftId;
  const existing = draftId ? list.find((w) => w.initial.draftId === draftId) : undefined;
  if (existing) {
    return list.map((w) => ({ ...w, mode: w.id === existing.id ? "normal" : "minimized" }));
  }
  const others = list.map((w) => ({ ...w, mode: "minimized" as const }));
  return [...others, next].slice(-MAX_COMPOSE_WINDOWS);
}

/** The Drafts API keeps a draft only with one valid To and a non-empty body. */
export function canAutosave(fields: { to: string; body: string }): boolean {
  return Boolean(addressIn(fields.to)) && fields.body.trim().length > 0;
}

export interface ContactSuggestion {
  name: string;
  email: string;
  unit?: string;
}

/** Contacts with an email whose name or address contains the query, minus the addresses already chosen. */
export function matchContacts(
  contacts: readonly { name?: string; email?: string; unit?: string }[],
  query: string,
  chosen: readonly string[] = [],
  limit = 6
): ContactSuggestion[] {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  const taken = new Set(chosen.map((a) => a.trim().toLowerCase()));
  const out: ContactSuggestion[] = [];
  for (const c of contacts) {
    const email = (c.email ?? "").trim();
    if (!email || taken.has(email.toLowerCase())) continue;
    const name = (c.name ?? "").trim();
    if (!name.toLowerCase().includes(q) && !email.toLowerCase().includes(q)) continue;
    out.push({ name, email, ...(c.unit ? { unit: c.unit } : {}) });
    if (out.length >= limit) break;
  }
  return out;
}
