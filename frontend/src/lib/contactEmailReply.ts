import { approveInboxDraft, ensureContactEmailCase, sendThreadReply } from "@/lib/api";
import { sendOutcome } from "@/lib/delivery";
import type { SendRecipients } from "@/lib/emailRecipients";
import type { ContactEmailItem } from "@/data/contactsMockData";

export interface DispatchContactEmailResult {
  ok: boolean;
  mode?: "send" | "draft";
  error?: string;
}

/**
 * Dispatches an email reply from Contacts or Tenants through the canonical approval/sender pipeline
 * (never direct send), supporting To/Cc/Bcc and draft-only save mode.
 */
export async function dispatchContactEmailReply(params: {
  contactId: string;
  email: ContactEmailItem;
  body: string;
  choice?: string;
  sendMode: "send" | "draft";
  recipients?: SendRecipients;
}): Promise<DispatchContactEmailResult> {
  const { contactId, email, body, choice = "d1", sendMode, recipients } = params;
  const trimmed = body.trim();
  if (!trimmed) {
    return { ok: false, error: "Reply body cannot be empty." };
  }

  if (email.approvalId) {
    const validChoice = (
      ["d1", "d2", "d3", "ok", "edit", "rej"].includes(choice) ? choice : "d1"
    ) as "d1" | "d2" | "d3" | "ok" | "edit" | "rej";
    const res = await approveInboxDraft(
      email.approvalId,
      validChoice,
      trimmed,
      email.id,
      undefined,
      sendMode,
      recipients
    );
    const outcome = sendOutcome(res);
    if (outcome.kind === "sent") {
      return { ok: true, mode: "send" };
    }
    if (outcome.kind === "draft_saved") {
      return { ok: true, mode: "draft" };
    }
    return { ok: false, error: outcome.message || "Could not dispatch reply." };
  }

  const caseId = email.caseId || (await ensureContactEmailCase(contactId, email.id));
  if (!caseId) {
    return { ok: false, error: "Could not link this email to a case for sending." };
  }

  const res = await sendThreadReply(
    caseId,
    trimmed,
    "gmail",
    email.id,
    undefined,
    sendMode,
    recipients
  );
  if (!res.ok) {
    return { ok: false, error: res.message || "Failed to send reply." };
  }
  return { ok: true, mode: res.deliveryMode || sendMode };
}
