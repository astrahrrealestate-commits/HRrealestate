/** "Approved" is not "sent": wait briefly for the sender to say what happened. */

export interface Delivery {
  state: "queued" | "sent" | "to_owner" | "failed" | "blocked";
  reason: string | null;
  target: string | null;
}

export interface SendOutcome {
  kind: "sent" | "to_owner" | "queued" | "draft_saved" | "refused";
  message: string;
}

const PAUSE_MS = 1500;
const ATTEMPTS = 12;
const MAY_HAVE_ARRIVED = ["may have been delivered", "delivery status unknown"];

const pauseFor = () => new Promise<void>((resolve) => setTimeout(resolve, PAUSE_MS));

export async function waitForDelivery(
  read: () => Promise<Delivery | null>,
  pause: () => Promise<void> = pauseFor,
  attempts: number = ATTEMPTS
): Promise<Delivery> {
  for (let i = 0; i < attempts; i += 1) {
    const found = await read().catch(() => null);
    if (found && found.state !== "queued") return found;
    await pause();
  }
  return { state: "queued", reason: null, target: null };
}

/** What to do after the sender refused or failed. A send that may have arrived is never to be redone blindly. */
function afterFailure(reason: string): string {
  if (MAY_HAVE_ARRIVED.some((hint) => reason.includes(hint))) return "Check the Gmail thread before sending again.";
  if (reason.includes("approval is still valid")) return "See Alerts.";
  return "Ask for a new draft to try again.";
}

export function sendOutcome(result: {
  ok?: boolean;
  status: string;
  deliveryMode?: "send" | "draft";
  message?: string;
  delivered?: Delivery;
}): SendOutcome {
  const { delivered } = result;
  if (delivered?.state === "failed" || delivered?.state === "blocked") {
    const reason = delivered.reason ?? "Not sent.";
    return { kind: "refused", message: `${reason} ${afterFailure(reason)}` };
  }
  if (result.ok === false || ["rejected", "held", "already_decided"].includes(result.status)) {
    return { kind: "refused", message: result.message || "Not sent." };
  }
  const draft = result.status === "draft_saved" || result.deliveryMode === "draft";
  if (draft && delivered?.state === "queued") {
    return { kind: "queued", message: "Draft not confirmed saved yet. Check Alerts and Gmail." };
  }
  if (draft) {
    return { kind: "draft_saved", message: "Draft saved to Gmail. Not sent yet." };
  }
  if (delivered?.state === "sent") {
    return { kind: "sent", message: `Sent to ${delivered.target ?? "the recipient"}.` };
  }
  if (delivered?.state === "to_owner") {
    return { kind: "to_owner", message: "Not sent to anyone else: the copy-ready text is in your feed." };
  }
  return { kind: "queued", message: "Queued, not confirmed sent yet. Check Alerts if it does not arrive." };
}
