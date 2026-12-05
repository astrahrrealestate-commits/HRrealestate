"use client";

import React from "react";
import { Languages, Loader2, Maximize2, Minimize2, Minus, SendHorizontal, Trash2, X } from "lucide-react";
import { SendConfirmModal } from "@/components/common/SendConfirmModal";
import { AddressChipInput } from "@/components/inbox/composer/AddressChipInput";
import { SignatureControl } from "@/components/inbox/composer/SignatureControl";
import type { ComposeWindowState, ContactSuggestion } from "@/lib/composeWindows";
import { cn } from "@/lib/utils";
import { useComposeDraft } from "./useComposeDraft";

interface ComposeWindowProps {
  win: ComposeWindowState;
  onMode: (mode: ComposeWindowState["mode"]) => void;
  onClose: () => void;
  onToast: (message: string) => void;
  suggest: (query: string, chosen: string[]) => ContactSuggestion[];
}

const iconBtn =
  "w-7 h-7 inline-flex items-center justify-center rounded-md text-white/80 hover:text-white hover:bg-white/10 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70";
const linkBtn =
  "px-1.5 py-0.5 rounded text-[11.5px] text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer";

/** A Gmail-style compose window: To / Cc / Bcc with contact suggestions, subject, message; autosaves to Drafts. */
export function ComposeWindow({ win, onMode, onClose, onToast, suggest }: ComposeWindowProps) {
  const d = useComposeDraft(win.initial);
  const title = d.subject.trim() || "New message";
  const isMin = win.mode === "minimized";
  const isMax = win.mode === "maximized";

  const handleClose = async () => {
    if (!d.body.trim()) {
      if (d.isDirty && d.canKeep) await d.save();
      onClose();
      return;
    }
    if (!d.canKeep) {
      onMode("normal");
      d.setError("Add a valid To to keep this as a draft, or discard it.");
      return;
    }
    await d.save();
    onToast("Saved to Drafts");
    onClose();
  };

  const handleDiscard = async () => {
    if (await d.discard()) {
      if (d.draftId) onToast("Draft discarded");
      onClose();
    }
  };

  const handleConfirmSend = async () => {
    if (await d.confirmSend()) {
      onToast("Queued for sending. It shows in Sent once Gmail confirms it.");
      onClose();
    }
  };

  const status =
    d.saveState === "saving"
      ? "Saving…"
      : d.saveState === "saved" && !d.isDirty
        ? "Saved to Drafts"
        : d.saveState === "error"
          ? "Not saved"
          : "";

  const header = (
    <div
      className={cn(
        "h-10 shrink-0 flex items-center justify-between gap-2 pl-3.5 pr-1.5 bg-[#0A1B2F] text-white select-none",
        isMax ? "rounded-t-[12px]" : "sm:rounded-t-[12px]",
        isMin && "cursor-pointer rounded-t-[12px]"
      )}
      onClick={isMin ? () => onMode("normal") : undefined}
    >
      <span className="text-[13px] font-semibold truncate">{title}</span>
      <div className="flex items-center shrink-0" onClick={(e) => e.stopPropagation()}>
        <button
          type="button"
          className={cn(iconBtn, "hidden sm:inline-flex")}
          onClick={() => onMode(isMin ? "normal" : "minimized")}
          aria-label={isMin ? "Restore" : "Minimize"}
          title={isMin ? "Restore" : "Minimize (Esc)"}
        >
          <Minus className="w-4 h-4" />
        </button>
        <button
          type="button"
          className={cn(iconBtn, "hidden sm:inline-flex")}
          onClick={() => onMode(isMax ? "normal" : "maximized")}
          aria-label={isMax ? "Exit full screen" : "Full screen"}
          title={isMax ? "Exit full screen" : "Full screen"}
        >
          {isMax ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
        </button>
        <button type="button" className={iconBtn} onClick={() => void handleClose()} aria-label="Save and close" title="Save & close">
          <X className="w-4 h-4" />
        </button>
      </div>
    </div>
  );

  const panel = (
    <section
      role="dialog"
      aria-label={title}
      onKeyDown={(e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
          e.preventDefault();
          d.requestSend();
        } else if (e.key === "Escape" && !d.pendingSend && !isMin) {
          e.preventDefault();
          onMode("minimized");
        }
      }}
      className={cn(
        "flex flex-col bg-[var(--pane)] text-[var(--ink)] border border-[var(--line)] shadow-[0_12px_40px_rgba(10,27,47,0.28)] overflow-hidden",
        isMin && "w-[280px] rounded-t-[12px] border-b-0",
        win.mode === "normal" &&
          "fixed inset-0 z-50 sm:static sm:z-auto w-full sm:w-[540px] h-[100dvh] sm:h-[min(620px,82vh)] sm:rounded-t-[12px] sm:border-b-0",
        isMax && "w-[min(1040px,94vw)] h-[88vh] rounded-[12px]"
      )}
    >
      {header}
      {!isMin && (
        <>
          <div className="px-3.5 divide-y divide-[var(--line)]/70 shrink-0">
            <AddressChipInput
              label="To"
              single
              chips={d.to ? [d.to] : []}
              draft={d.toDraft}
              onDraftChange={d.setToDraft}
              onChange={(chips) => d.setTo(chips[0] ?? "")}
              placeholder="Name or email"
              autoFocus={!d.to}
              suggest={suggest}
              trailing={
                <div className="flex items-center gap-0.5 shrink-0 pt-px">
                  {!d.showCc && (
                    <button type="button" className={linkBtn} onClick={() => d.setShowCc(true)}>
                      Cc
                    </button>
                  )}
                  {!d.showBcc && (
                    <button type="button" className={linkBtn} onClick={() => d.setShowBcc(true)}>
                      Bcc
                    </button>
                  )}
                </div>
              }
            />
            {d.showCc && (
              <AddressChipInput
                label="Cc"
                chips={d.cc}
                draft={d.copyDrafts.cc}
                onDraftChange={(t) => d.setCopyDraft("cc", t)}
                onChange={(list) => d.setCopies("cc", list)}
                suggest={suggest}
                autoFocus={d.cc.length === 0}
              />
            )}
            {d.showBcc && (
              <AddressChipInput
                label="Bcc"
                chips={d.bcc}
                draft={d.copyDrafts.bcc}
                onDraftChange={(t) => d.setCopyDraft("bcc", t)}
                onChange={(list) => d.setCopies("bcc", list)}
                suggest={suggest}
                autoFocus={d.bcc.length === 0}
              />
            )}
            <label className="flex items-center gap-2 py-1.5">
              <span className="sr-only">Subject</span>
              <input
                type="text"
                value={d.subject}
                maxLength={300}
                onChange={(e) => d.setSubject(e.target.value)}
                placeholder="Subject"
                className="flex-1 h-7 bg-transparent text-[13.5px] font-medium text-[var(--ink)] placeholder:text-[var(--ink-3)] placeholder:font-normal focus:outline-none"
              />
            </label>
          </div>

          <textarea
            value={d.body}
            onChange={(e) => d.setBody(e.target.value)}
            maxLength={20000}
            aria-label="Message"
            placeholder="Write your message…"
            autoFocus={Boolean(d.to)}
            className="flex-1 min-h-0 w-full px-3.5 py-3 bg-transparent text-[14px] leading-relaxed text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none resize-none border-t border-[var(--line)]/70"
          />

          <div className="shrink-0 px-3.5 py-2 border-t border-[var(--line)]/70">
            <SignatureControl
              compact
              enabled={d.signatureEnabled}
              text={d.signatureText}
              suggestedText={d.suggestedSignature}
              onToggle={d.toggleSignature}
              onChangeText={d.changeSignatureText}
            />
          </div>

          {d.error && (
            <p role="alert" className="px-3.5 py-1.5 text-[12px] font-medium text-red-600 border-t border-red-100 bg-red-50/60">
              {d.error}
            </p>
          )}

          <div className="shrink-0 flex items-center gap-2 px-3 py-2.5 border-t border-[var(--line)] pb-[max(0.625rem,env(safe-area-inset-bottom))]">
            <button
              type="button"
              onClick={d.requestSend}
              disabled={d.isSending}
              title="Send (Ctrl/⌘ + Enter)"
              className="inline-flex items-center gap-1.5 h-9 px-5 rounded-full bg-[#1a73e8] hover:bg-[#1557b0] text-white text-[13px] font-semibold cursor-pointer disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1a73e8] focus-visible:ring-offset-2"
            >
              {d.isSending ? <Loader2 className="w-4 h-4 animate-spin" /> : <SendHorizontal className="w-4 h-4" />}
              <span>{d.isSending ? "Sending…" : "Send"}</span>
            </button>
            <button
              type="button"
              onClick={() => void d.translateToDutch()}
              disabled={!d.body.trim() || d.isTranslating}
              title="Translate the message to Dutch"
              className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg text-[12px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer disabled:opacity-50"
            >
              {d.isTranslating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Languages className="w-3.5 h-3.5" />}
              <span className="hidden sm:inline">Dutch</span>
            </button>
            {d.canUndoTranslation && (
              <button type="button" onClick={d.undoTranslate} className={linkBtn}>
                Undo
              </button>
            )}
            <span className="ml-auto text-[11.5px] text-[var(--ink-3)] truncate" aria-live="polite">
              {status}
            </span>
            <button
              type="button"
              onClick={() => void handleDiscard()}
              title="Discard draft"
              aria-label="Discard draft"
              className="w-8 h-8 inline-flex items-center justify-center rounded-lg text-[var(--ink-3)] hover:text-red-600 hover:bg-red-50 cursor-pointer"
            >
              <Trash2 className="w-4 h-4" />
            </button>
          </div>
        </>
      )}

      <SendConfirmModal
        isOpen={d.pendingSend !== null}
        channel="gmail"
        lockedRecipients={d.pendingSend ?? undefined}
        subject={d.subject.trim() || "Message from HR Real Estate"}
        body={d.body}
        isSending={d.isSending}
        onConfirm={() => void handleConfirmSend()}
        onCancel={d.cancelSend}
      />
    </section>
  );

  if (isMax) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30" onClick={() => onMode("normal")}>
        <div onClick={(e) => e.stopPropagation()}>{panel}</div>
      </div>
    );
  }
  return panel;
}
