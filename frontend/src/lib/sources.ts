/** The sources a researched Astra answer rests on (`sources` in POST /api/agent/ask). The backend only lists rows and
 * pages its own tools returned, and builds `href` itself (a mail's case thread, a filed document's Drive file). A chip
 * opens only one of our own pages or an https URL. */

export type SourceKind = "message" | "document" | "web" | "data";

/** How far a web page can be trusted, decided by the server from the page's host. */
export type SourceTrust = "official" | "reference" | "unverified";

export interface AnswerSource {
  kind: SourceKind;
  ref: string;
  label: string;
  href?: string | null;
  trust?: SourceTrust | null;
}

export interface SourceChip {
  key: string;
  kind: SourceKind;
  label: string;
  href: string | null;
  trust: SourceTrust | null;
}

const TRUST_TAGS: Record<SourceTrust, { text: string; hint: string }> = {
  official: { text: "Official", hint: "A government, court or legal body" },
  reference: { text: "Reference", hint: "A market or trade site: good for a price, not the rule itself" },
  unverified: { text: "Unverified", hint: "Not a known source: check it yourself before relying on it" },
};

/** The short tag and the hover text for a web source; none for anything else (mail, documents, data). */
export function trustTag(source: Pick<AnswerSource, "kind" | "trust">): { text: string; hint: string } | null {
  if (source.kind !== "web") return null;
  // A web page the server did not label is shown as unverified, never as trusted.
  return TRUST_TAGS[source.trust ?? "unverified"] ?? TRUST_TAGS.unverified;
}

function httpsOnly(raw: string): string | null {
  try {
    const url = new URL(raw);
    return url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

function safeLink(source: AnswerSource): string | null {
  const href = source.href ?? (source.kind === "web" ? source.ref : null);
  if (!href) return null;
  if (/^\/(?![/\\])/.test(href)) return href; // one of our own pages (never "//host" or "/\\host")
  return httpsOnly(href);
}

export function sourceChips(sources: AnswerSource[] | undefined | null): SourceChip[] {
  const seen = new Set<string>();
  const chips: SourceChip[] = [];
  for (const source of sources ?? []) {
    const label = source.label.trim();
    const key = `${source.kind}:${source.ref}`;
    if (!label || seen.has(key)) continue;
    seen.add(key);
    chips.push({ key, kind: source.kind, label, href: safeLink(source), trust: source.trust ?? null });
  }
  return chips;
}
