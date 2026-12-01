/** To/Cc/Bcc typed in the send dialog. The backend and the sender check every address again. */

export interface SendRecipients {
  /** What the owner typed in To; it replaces the usual recipient. */
  to?: string;
  /** The To he saw and left alone: the sender sends nothing if it would go somewhere else. */
  shownTo?: string;
  cc: string[];
  bcc: string[];
  /** Optional edited subject for brand-new emails (ignored on thread replies). */
  subject?: string;
}

const EMAIL_ADDR_RE = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;]+$/;

/** A bare address, or the one in trailing angle brackets. A display name is the sender's own text and never counts. */
export function addressIn(value: string | undefined): string {
  const text = (value ?? "").trim();
  const bracketed = /<([^<>]+)>$/.exec(text);
  const candidate = bracketed ? bracketed[1].trim() : text;
  return EMAIL_ADDR_RE.test(candidate) ? candidate : "";
}

function parseList(raw: string): { valid: string[]; invalid: string[] } {
  const parts = raw.split(",").map((p) => p.trim()).filter(Boolean);
  const unique = new Map<string, string>();
  for (const part of parts) {
    if (EMAIL_ADDR_RE.test(part) && !unique.has(part.toLowerCase())) unique.set(part.toLowerCase(), part);
  }
  return { valid: [...unique.values()], invalid: parts.filter((p) => !EMAIL_ADDR_RE.test(p)) };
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
  const cc = parseList(fields.cc);
  const bcc = parseList(fields.bcc);
  const bad = [...cc.invalid, ...bcc.invalid];
  if (bad.length > 0) return { error: `Invalid email address: ${bad[0]}` };
  const chosen = fields.typed === null ? { shownTo: to } : { to };
  return { recipients: { ...chosen, cc: cc.valid, bcc: bcc.valid } };
}
