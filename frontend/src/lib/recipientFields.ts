/** The To / Cc / Bcc fields of the reply box, as chips. Checking and the ADR 0022 To rules stay in emailRecipients. */
import { dialogRecipients, type SendRecipients } from "@/lib/emailRecipients";

const lower = (s: string) => s.trim().toLowerCase();

/** Adds pasted or typed addresses to a chip list: split on , ; space or new line, no duplicates (case-insensitive). */
export function addAddresses(list: readonly string[], raw: string): string[] {
  const out = [...list];
  const seen = new Set(out.map(lower));
  for (const part of raw.split(/[\s,;]+/)) {
    const addr = part.trim();
    if (!addr || seen.has(lower(addr))) continue;
    seen.add(lower(addr));
    out.push(addr);
  }
  return out;
}

/** True when Cc already holds every address of the message being answered. */
export function hasReplyAll(cc: readonly string[], replyAllCc: readonly string[]): boolean {
  if (replyAllCc.length === 0) return false;
  const inCc = new Set(cc.map(lower));
  return replyAllCc.every((a) => inCc.has(lower(a)));
}

/** Reply all on: add the missing addresses. Off: take only those addresses out again, keeping what he typed. */
export function toggleReplyAll(cc: readonly string[], replyAllCc: readonly string[]): string[] {
  if (hasReplyAll(cc, replyAllCc)) {
    const remove = new Set(replyAllCc.map(lower));
    return cc.filter((a) => !remove.has(lower(a)));
  }
  return addAddresses(cc, replyAllCc.join(","));
}

/** The subject a reply goes out with: the thread's, with one "Re:" in front. */
export function replySubject(subject: string | undefined): string {
  const s = (subject ?? "").trim();
  if (!s) return "";
  return /^re:/i.test(s) ? s : `Re: ${s}`;
}

/** The subject a forward goes out with: the original subject with one "Fwd:" in front. */
export function forwardSubject(subject: string | undefined): string {
  const s = (subject ?? "").trim().replace(/^(?:re:\s*)+/i, "").trim();
  if (!s) return "Fwd:";
  return /^fwd:/i.test(s) ? s : `Fwd: ${s}`;
}

/** Formats a Gmail-style forwarded message block for the email body. */
export function formatForwardedBlock(msg: {
  senderName?: string;
  senderContact?: string;
  sentAt?: string;
  timeFormatted?: string;
  subject?: string;
  to?: readonly string[];
  cc?: readonly string[];
  body?: string;
}): string {
  const from =
    msg.senderContact && msg.senderName && msg.senderName !== msg.senderContact
      ? `${msg.senderName} <${msg.senderContact}>`
      : msg.senderContact || msg.senderName || "Unknown sender";
  const dateStr = msg.sentAt
    ? (() => {
        const d = new Date(msg.sentAt);
        return Number.isNaN(d.getTime()) ? msg.timeFormatted || msg.sentAt : d.toUTCString();
      })()
    : msg.timeFormatted || "";
  const lines = [
    "",
    "",
    "---------- Forwarded message ---------",
    `From: ${from}`,
    ...(dateStr ? [`Date: ${dateStr}`] : []),
    ...(msg.subject ? [`Subject: ${msg.subject}`] : []),
    ...(msg.to && msg.to.length > 0 ? [`To: ${msg.to.join(", ")}`] : []),
    ...(msg.cc && msg.cc.length > 0 ? [`Cc: ${msg.cc.join(", ")}`] : []),
    "",
    (msg.body ?? "").trim(),
  ];
  return lines.join("\n");
}

/**
 * Reads the fields into what the send API takes. `typedTo` is null while he has not edited To: the address he saw is
 * then reported as `shownTo`, so the sender sends nothing if the thread would go elsewhere (ADR 0022).
 */
export function readRecipientFields(fields: {
  prefilled: string;
  typedTo: string | null;
  cc: readonly string[];
  bcc: readonly string[];
}): { recipients?: SendRecipients; error?: string } {
  return dialogRecipients({
    prefilled: fields.prefilled,
    typed: fields.typedTo,
    cc: fields.cc.join(", "),
    bcc: fields.bcc.join(", "),
  });
}
