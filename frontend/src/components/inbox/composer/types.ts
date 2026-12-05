import type { SendRecipients } from "@/lib/emailRecipients";
import type { DraftOption } from "@/types/dashboard";
import type { DraftPersona, ThreadMessage } from "@/types/inbox";

export type SendResult = void | Promise<boolean | "draft_saved" | "unconfirmed" | void>;
export type ComposeMode = "reply" | "reply_all" | "forward";

export interface ForwardTarget {
  nonce: number;
  message: ThreadMessage;
}

export interface ComposerProps {
  /** Which thread this composer is for: text typed in one thread comes back when the owner returns to it. */
  threadKey?: string;
  caseId?: string;
  targetMessageId?: string;
  draftText?: string;
  drafts?: DraftOption[];
  draftPersona?: DraftPersona; // set when the drafts were written in the owner's persona
  detectedLanguage?: string;
  channel?: "whatsapp" | "gmail" | string;
  recipientName?: string;
  recipientPhone?: string;
  recipientEmail?: string;
  subject?: string;
  externalThreadId?: string;
  replyAllCc?: string[];
  initialReplyAll?: boolean;
  isReply?: boolean;
  /** Default message to forward when clicking Forward in the draft footer (typically latest message). */
  defaultForwardMessage?: ThreadMessage | null;
  /** Triggered when the owner clicks Forward on a specific timeline message. */
  forwardTarget?: ForwardTarget | null;
  onClearForwardTarget?: () => void;
  replyingTo?: { id: string; text: string; sender: string } | null;
  onClearReplyingTo?: () => void;
  onAcceptAndSend?: (text: string, channel: string, replyToMessageId?: string, attachmentIds?: string[], sendMode?: "send" | "draft", recipients?: SendRecipients) => SendResult;
  onReject?: () => void;
  /** False (e.g. the thread is still refreshing) stops a send or reject before any text is cleared. */
  canSend?: () => boolean;
  onSendManualReply?: (text: string, channel: string, replyToMessageId?: string, attachmentIds?: string[], sendMode?: "send" | "draft", recipients?: SendRecipients) => SendResult;
  onEnhanced?: () => void;
  onUndo?: () => void;
  draftHoldReason?: string | null;
  isSent?: boolean;
  sentTimestamp?: string;
  className?: string;
}
