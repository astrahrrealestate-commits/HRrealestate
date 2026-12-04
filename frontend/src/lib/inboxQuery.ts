import { isBusinessCategory } from "@/lib/categoryLabels";

/**
 * The inbox's filter ticks as server parameters, and the server's counts back onto the ticks. The server filters and
 * counts every thread; the page only ever holds one page of them.
 */
export type Facets = Record<string, Record<string, number>>;

export interface FilterParams {
  urgency: string;
  category: string;
  who: string;
  channel: string;
  period: string;
}

/** Option id prefix (`urg_high`) to the server's filter group. */
const GROUP_OF: Record<string, keyof FilterParams> = {
  urg: "urgency",
  type: "category",
  who: "who",
  ch: "channel",
  period: "period",
};

/** The "Who" options whose name differs from the server's sender kind. */
const SENDER_KIND: Record<string, string> = {
  tenants: "tenant",
  contractors: "contractor",
  leads: "prospect",
  others: "contact",
};

function parse(optionId: string): { group: keyof FilterParams; value: string } | null {
  const cut = optionId.indexOf("_");
  const group = GROUP_OF[optionId.slice(0, cut)];
  if (cut < 0 || !group) return null;
  const raw = optionId.slice(cut + 1);
  return { group, value: group === "who" ? (SENDER_KIND[raw] ?? raw) : raw };
}

export function filterParams(selectedIds: readonly string[]): FilterParams {
  const chosen: Record<keyof FilterParams, string[]> = { urgency: [], category: [], who: [], channel: [], period: [] };
  for (const id of selectedIds) {
    const option = parse(id);
    if (option) chosen[option.group].push(option.value);
  }
  const join = (values: string[]) => (values.length ? values.join(",") : "all");
  return {
    urgency: join(chosen.urgency),
    category: join(chosen.category),
    who: join(chosen.who),
    channel: join(chosen.channel),
    period: join(chosen.period),
  };
}

export function facetCount(facets: Facets | undefined, optionId: string): number {
  const option = parse(optionId);
  return option ? (facets?.[option.group]?.[option.value] ?? 0) : 0;
}

/** The ticks a link like `/inbox?tab=needs_you&urgency=urgent&category=maintenance` opens with. */
export function urlFilterIds(urgency: string, category?: string): string[] {
  const ids: string[] = [];
  if (urgency === "urgent") ids.push("urg_emergency", "urg_high");
  else if (["emergency", "high", "low"].includes(urgency)) ids.push(`urg_${urgency}`);
  if (category && isBusinessCategory(category)) ids.push(`type_${category}`);
  return ids;
}
