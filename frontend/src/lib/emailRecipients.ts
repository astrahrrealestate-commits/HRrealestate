/** To/Cc/Bcc typed in the send dialog. The backend and the sender check every address again. */

export interface SendRecipients {
  /** What the owner typed in To; it replaces the usual recipient. */
  to?: string;
  /** The To he saw and left alone: the sender sends nothing if it would go somewhere else. */
  shownTo?: string;
  cc: string[];
  bcc: string[];
  /** Optional edited subject for brand-new or forwarded emails (ignored on thread replies). */
  subject?: string;
  /** True when sending a standalone forwarded copy rather than replying in-thread. */
  forward?: boolean;
  /** Optional owner-chosen email signature appended at send time (Gmail only). */
  signature?: string;
}

const EMAIL_ADDR_RE = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;]+$/;

/** A bare address, or the one in trailing angle brackets. A display name is the sender's own text and never counts. */
export function addressIn(value: string | undefined): string {
  const text = (value ?? "").trim();
  const bracketed = /<([^<>]+)>$/.exec(text);
  const candidate = bracketed ? bracketed[1].trim() : text;
  return EMAIL_ADDR_RE.test(candidate) ? candidate : "";
}

export function parseEmailList(raw: string): { valid: string[]; invalid: string[] } {
  const parts = raw.split(",").map((p) => p.trim()).filter(Boolean);
  const unique = new Map<string, string>();
  for (const part of parts) {
    if (EMAIL_ADDR_RE.test(part) && !unique.has(part.toLowerCase())) unique.set(part.toLowerCase(), part);
  }
  return { valid: [...unique.values()], invalid: parts.filter((p) => !EMAIL_ADDR_RE.test(p)) };
}

/** Deduplicated Reply All Cc addresses, excluding primaryTo and any known own/mailbox addresses. */
export function computeReplyAllCc(params: {
  to?: readonly string[] | null;
  cc?: readonly string[] | null;
  primaryTo?: string | null;
  ownEmails?: readonly string[] | null;
}): string[] {
  const untag = (addr: string) => {
    const clean = addr.trim().toLowerCase();
    const at = clean.indexOf("@");
    if (at === -1) return clean;
    const local = clean.slice(0, at).split("+")[0];
    return `${local}${clean.slice(at)}`;
  };
  const excluded = new Set<string>();
  for (const own of params.ownEmails ?? []) {
    const parsed = addressIn(own) || own.trim();
    if (parsed) excluded.add(untag(parsed));
  }
  if (params.primaryTo) {
    const parsedPrimary = addressIn(params.primaryTo) || params.primaryTo.trim();
    if (parsedPrimary) excluded.add(untag(parsedPrimary));
  }
  const seen = new Map<string, string>();
  for (const raw of [...(params.to ?? []), ...(params.cc ?? [])]) {
    const addr = addressIn(raw) || (EMAIL_ADDR_RE.test((raw || "").trim()) ? raw.trim() : "");
    if (!addr || excluded.has(untag(addr))) continue;
    if (!seen.has(addr.toLowerCase())) seen.set(addr.toLowerCase(), addr);
  }
  return [...seen.values()];
}

export function dialogRecipients(fields: {
  prefilled: string;
  /** null while the owner has not edited the To field. */
  typed: string | null;
  cc: string;
  bcc: string;
}): { recipients?: SendRecipients; error?: string } {
  const to = (fields.typed ?? fields.prefilled).trim();
  if (!to) return { error: "Enter who this email goes to." };
  if (!EMAIL_ADDR_RE.test(to)) return { error: `Invalid email address: ${to}` };
  const cc = parseEmailList(fields.cc);
  const bcc = parseEmailList(fields.bcc);
  const bad = [...cc.invalid, ...bcc.invalid];
  if (bad.length > 0) return { error: `Invalid email address: ${bad[0]}` };
  const chosen = fields.typed === null ? { shownTo: to } : { to };
  return { recipients: { ...chosen, cc: cc.valid, bcc: bcc.valid } };
}
