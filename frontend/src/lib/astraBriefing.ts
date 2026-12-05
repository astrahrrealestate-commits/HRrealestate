import { formatCategoryLabel } from "@/components/ui/ThreadRow";
import type { AiInsightData, InsightFact } from "@/components/inbox/AiInsight";
import type { InboxThread } from "@/types/inbox";

/**
 * Maps an InboxThread into the structured top-of-email Astra briefing card model,
 * deduplicating the Intent row when it is already shown as the top summary brief
 * and normalizing labels (e.g. Unit -> Property).
 */
export function buildAstraBriefingData(thread: InboxThread): AiInsightData {
  const rawIntentFact = thread.aiUnderstanding?.customFacts?.find(
    (f) => f.label === "Intent"
  )?.value;

  const summary = (
    thread.caseSummary ||
    thread.aiUnderstanding?.problem ||
    rawIntentFact ||
    ""
  ).trim();

  const baseFacts: InsightFact[] = thread.aiUnderstanding?.customFacts
    ? thread.aiUnderstanding.customFacts
        .filter((f) => !(f.label === "Ticket" && f.value?.startsWith("#")))
        .filter((f) => !(f.label === "Intent" && summary && f.value?.trim() === summary))
        .map((f) => ({
          label: f.label === "Unit" ? "Property" : f.label,
          value: f.value,
          isAlert: f.isAlert,
        }))
    : [
        ...(thread.unitLabel ? [{ label: "Property", value: thread.unitLabel }] : []),
        { label: "Sender", value: thread.senderName },
        {
          label: "Category",
          value: formatCategoryLabel(thread.category) || thread.category.toUpperCase(),
        },
        {
          label: "Priority",
          value: (thread.urgency || "normal").toUpperCase(),
          isAlert: thread.urgency === "emergency" || thread.urgency === "high",
        },
        { label: "Channel", value: thread.channel === "gmail" ? "Gmail" : "WhatsApp" },
      ];

  const contractor = thread.aiUnderstanding?.suggestedContractor;
  const facts =
    contractor && !baseFacts.some((f) => f.label === "Contractor")
      ? [...baseFacts, { label: "Contractor", value: contractor }]
      : baseFacts;

  return {
    summary: summary || undefined,
    urgency: thread.urgency,
    contractorName: contractor || undefined,
    facts,
    whatWillHappen: thread.whenYouApprove,
  };
}
