"use client";

import React from "react";
import { Check } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatClock } from "@/lib/clock";
import { PersonaKnowledgeModal } from "@/components/inbox/PersonaKnowledgeModal";
import { SendConfirmModal } from "@/components/common/SendConfirmModal";
import { useComposer } from "./composer/useComposer";
import { MobileComposer } from "./composer/MobileComposer";
import { DesktopCollapsedBar } from "./composer/DesktopCollapsedBar";
import { DesktopReplyPanel } from "./composer/DesktopReplyPanel";
import { FullEditorDialog } from "./composer/FullEditorDialog";
import type { ComposerProps } from "./composer/types";

export type { ComposerProps } from "./composer/types";

/**
 * Composer implements Sections 5.2, 5.6, 5.6.1 & 6.2:
 * - Sticky at the bottom of the conversation, never scrolls away.
 * - State 1: AI draft ready with editable textarea, draft switcher tabs, Reject, Edit, Accept and send.
 * - State 2: Sent state ("✓ Sent via WhatsApp / Gmail · 08:21 · Undo" for 30s).
 * - State 3: Normal reply input with channel indicator and "Draft with AI".
 * - Mobile responsive: 16px font (no iOS zoom), full-height edit sheet, mobile button stack.
 *
 * State and actions live in `useComposer`; each layout (mobile, desktop collapsed / expanded, full editor) is its own
 * module under `./composer` and reads the same controller, so a change to the reply box is made once.
 */
export function Composer(props: ComposerProps) {
  const c = useComposer(props);
  const {
    fileInputRef,
    handleFilesSelected,
    isSent,
    undoSeconds,
    className,
    activeChannel,
    sentTimestamp,
    isDesktopExpanded,
    isEditingFull,
    pendingConfirm,
    recipientName,
    recipientEmail,
    recipientPhone,
    subject,
    handleConfirmSend,
    setPendingConfirm,
    isPersonaModalOpen,
    setIsPersonaModalOpen,
    draftPersona,
  } = c;

  return (
    <>
      <input
        ref={fileInputRef}
        type="file"
        multiple
        className="hidden"
        aria-label="Attach file"
        onChange={(e) => void handleFilesSelected(e.target.files)}
      />
      {/* Sent Status Banner */}
      {isSent && undoSeconds > 0 && (
        <div
          className={cn(
            "shrink-0 border-t border-[var(--line)] bg-[var(--pane)] px-4 sm:px-6 py-2.5 text-[12.5px] animate-in fade-in duration-150 select-none",
            className
          )}
        >
          <div className="w-full max-w-[760px] mx-auto flex items-center gap-2 text-[var(--ink-2)]">
            <Check className="w-3.5 h-3.5 text-emerald-600 flex-shrink-0" strokeWidth={2.5} />
            <span>
              Sent via {activeChannel === "gmail" ? "Gmail" : "WhatsApp"} · <span className="font-mono">{sentTimestamp || formatClock(new Date())}</span>
            </span>
          </div>
        </div>
      )}
      <MobileComposer c={c} />
      {!isDesktopExpanded ? <DesktopCollapsedBar c={c} /> : <DesktopReplyPanel c={c} />}
      {isEditingFull && <FullEditorDialog c={c} />}
      <SendConfirmModal
        isOpen={pendingConfirm !== null}
        channel={pendingConfirm?.channel ?? activeChannel}
        recipient={
          recipientName
            ? `${recipientName}${recipientEmail || recipientPhone ? ` (${recipientEmail || recipientPhone})` : ""}`
            : recipientEmail || recipientPhone
        }
        toAddress={recipientEmail ?? ""}
        lockedRecipients={pendingConfirm?.recipients}
        subject={pendingConfirm?.recipients?.subject || subject}
        body={pendingConfirm?.text ?? ""}
        attachmentCount={pendingConfirm?.attachmentIds.length ?? 0}
        onConfirm={(recipients) => handleConfirmSend("send", recipients)}
        onSaveDraft={(recipients) => handleConfirmSend("draft", recipients)}
        onCancel={() => setPendingConfirm(null)}
      />
      <PersonaKnowledgeModal
        isOpen={isPersonaModalOpen}
        onClose={() => setIsPersonaModalOpen(false)}
        draftPersona={draftPersona}
      />
    </>
  );
}
