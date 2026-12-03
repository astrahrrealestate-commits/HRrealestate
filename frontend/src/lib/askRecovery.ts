/**
 * Fetches the answer of a turn whose stream dropped (ADR 0025). The server keeps working after the connection is gone
 * and stores the turn, so the finished answer is read back from the conversation instead of calling the server
 * unreachable. Nothing is asked twice: a retried question could create a second draft.
 */
import type { AskAgentResponse, ConversationDetailResponse } from "./api";

export interface AcceptedTurn {
  conversationId: string;
  turnId: string;
}

export interface RecoveryOptions {
  signal?: AbortSignal;
  intervalMs?: number;
  windowMs?: number;
  wait?: (ms: number) => Promise<void>;
}

export const RECOVERY_INTERVAL_MS = 3000;
export const RECOVERY_WINDOW_MS = 300000;

/** The `accepted` status frame, when this is one. */
export function acceptedTurn(status: Record<string, unknown>): AcceptedTurn | null {
  const { stage, conversation_id: conversationId, turn_id: turnId } = status;
  if (stage !== "accepted" || typeof conversationId !== "string" || typeof turnId !== "string") return null;
  return { conversationId, turnId };
}

export function answerOfTurn(detail: ConversationDetailResponse, turnId: string): AskAgentResponse | null {
  const reply = detail.turns.find((t) => t.id === turnId && t.sender === "assistant");
  if (!reply) return null;
  return {
    conversation_id: detail.id,
    conversation_title: detail.title,
    answer: reply.text,
    steps: reply.steps,
    previewCard: reply.previewCard,
    previewCards: reply.previewCards,
    cards: reply.cards,
    actions: reply.actions,
    suggestedPrompts: reply.suggestedPrompts,
    sources: reply.sources,
    focus_state: detail.focus_state,
    executedAt: new Date().toISOString(),
  };
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export async function recoverAnswer(
  accepted: AcceptedTurn,
  load: (conversationId: string) => Promise<ConversationDetailResponse | null>,
  { signal, intervalMs = RECOVERY_INTERVAL_MS, windowMs = RECOVERY_WINDOW_MS, wait = sleep }: RecoveryOptions = {}
): Promise<AskAgentResponse | null> {
  for (let waited = 0; waited < windowMs && !signal?.aborted; waited += intervalMs) {
    await wait(intervalMs);
    const detail = await load(accepted.conversationId);
    const found = detail && answerOfTurn(detail, accepted.turnId);
    if (found) return found;
  }
  return null;
}
