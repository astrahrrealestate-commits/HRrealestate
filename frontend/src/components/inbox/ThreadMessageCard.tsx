"use client";

import React from "react";
import { CheckCheck, ChevronDown, Forward, Reply, ReplyAll } from "lucide-react";
import type { ThreadMessage } from "@/types/inbox";
import { Avatar } from "@/components/ui/Avatar";
import { MessageRecipients } from "@/components/inbox/MessageRecipients";
import { ExpandableMessageBody } from "@/components/inbox/ExpandableMessageBody";
import { MessageLangSwitch, useMessageTranslation } from "@/components/inbox/MessageLangSwitch";
import { cn } from "@/lib/utils";

interface ThreadMessageCardProps {
  msg: ThreadMessage;
  prevMsg: ThreadMessage | null;
  index: number;
  threadSenderName: string;
  currentDayLabel: string;
  displayTime: string;
  canCollapse?: boolean;
  onCollapse?: () => void;
  renderAttachments: (attachments: ThreadMessage["attachments"]) => React.ReactNode;
  onReply: (info: {
    id: string;
    text: string;
    sender: string;
    replyAll?: boolean;
    replyAllCc?: string[];
  }) => void;
  onForward: (msg: ThreadMessage) => void;
}

/**
 * Expanded message in the inbox timeline (Gmail card or WhatsApp bubble),
 * keeping timestamp, NL/EN switch, and collapse control cleanly aligned at the right end of the header.
 */
export function ThreadMessageCard({
  msg,
  prevMsg,
  index,
  threadSenderName,
  currentDayLabel,
  displayTime,
  canCollapse = false,
  onCollapse,
  renderAttachments,
  onReply,
  onForward,
}: ThreadMessageCardProps) {
  const isOwner = msg.sender === "owner";
  const tr = useMessageTranslation({
    body: msg.body,
    bodyHtml: msg.bodyHtml,
    language: msg.language,
    cachedEnglish: msg.bodyEnglish,
    cachedDutch: msg.bodyDutch,
  });

  const langSwitch = tr.canSwitch ? (
    <MessageLangSwitch
      activeLang={tr.activeLang}
      sourceLang={tr.sourceLang}
      onSelect={(lang) => void tr.selectLang(lang)}
    />
  ) : null;

  const collapseBtn =
    canCollapse && onCollapse ? (
      <button
        type="button"
        onClick={onCollapse}
        className="p-0.5 rounded text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] transition-colors cursor-pointer"
        title="Collapse message"
        aria-label="Collapse message"
      >
        <ChevronDown className="w-3.5 h-3.5" />
      </button>
    ) : null;

  if (msg.channel === "gmail") {
    return (
      <article className="border-b border-[var(--line)] pb-4 pt-1 min-w-0">
        <div className="py-2 space-y-1">
          <div className="flex items-start justify-between gap-2 min-w-0">
            <div className="flex items-center gap-2.5 min-w-0">
              <Avatar
                name={isOwner ? "Harjot Singh" : msg.senderName || threadSenderName}
                channel={msg.channel}
                size="sm"
                className="shrink-0"
              />
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 flex-wrap text-[12.5px]">
                  <bdi className="font-semibold text-[var(--ink)] truncate">
                    {isOwner ? "Harjot Singh" : msg.senderName}
                  </bdi>
                  {msg.senderContact && msg.senderContact !== msg.senderName && (
                    <bdi className="text-[11.5px] text-[var(--ink-3)] font-mono break-all">
                      &lt;{msg.senderContact}&gt;
                    </bdi>
                  )}
                  {isOwner && (
                    <span className="inline-flex items-center px-1.5 py-0.2 rounded border border-emerald-200 bg-emerald-50 text-[10px] font-semibold text-emerald-700">
                      Sent
                    </span>
                  )}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2 shrink-0 text-[11px] font-mono text-[var(--ink-3)]">
              {langSwitch}
              <span>
                {currentDayLabel} · {displayTime}
              </span>
              {collapseBtn}
            </div>
          </div>

          <div className="pl-9">
            <MessageRecipients
              from={
                msg.senderContact && msg.senderContact !== msg.senderName
                  ? `${isOwner ? "Harjot Singh" : msg.senderName} <${msg.senderContact}>`
                  : isOwner
                    ? "Harjot Singh"
                    : msg.senderName
              }
              to={msg.to}
              cc={msg.cc}
              date={`${currentDayLabel} · ${displayTime}`}
              subject={
                msg.subject && (index === 0 || (prevMsg?.subject && msg.subject !== prevMsg.subject))
                  ? msg.subject
                  : undefined
              }
            />
          </div>
        </div>

        <div className="pt-2 space-y-2.5 min-w-0">
          {msg.replyTo && (
            <div className="pl-2.5 py-1 border-l-2 border-[var(--accent)] bg-[var(--selected)]/70 rounded-r text-xs">
              <span className="font-semibold text-[11px] text-[var(--accent-ink)] block truncate">
                Replying to {msg.replyTo.sender}
              </span>
              <p className="text-[11.5px] text-[var(--ink-2)] line-clamp-2 italic truncate">
                &ldquo;{msg.replyTo.text}&rdquo;
              </p>
            </div>
          )}
          <ExpandableMessageBody body={tr.displayedBody} bodyHtml={tr.displayedHtml} isOwner={false} />
          {renderAttachments(msg.attachments)}
          <div className="flex flex-wrap items-center gap-3 pt-1 text-[11px] text-[var(--ink-3)]">
            <button
              type="button"
              onClick={() =>
                onReply({
                  id: msg.id,
                  text: msg.body?.replace(/^["']|["']$/g, "").slice(0, 80) || "",
                  sender: msg.senderName || threadSenderName || "Sender",
                  replyAll: false,
                  replyAllCc: msg.replyAllCc,
                })
              }
              className="inline-flex items-center gap-1 hover:text-[var(--ink)] transition-colors cursor-pointer"
              title="Reply to sender"
            >
              <Reply className="w-3 h-3" />
              <span>Reply</span>
            </button>
            {msg.replyAllCc && msg.replyAllCc.length > 0 && (
              <button
                type="button"
                onClick={() =>
                  onReply({
                    id: msg.id,
                    text: msg.body?.replace(/^["']|["']$/g, "").slice(0, 80) || "",
                    sender: msg.senderName || threadSenderName || "Sender",
                    replyAll: true,
                    replyAllCc: msg.replyAllCc,
                  })
                }
                className="inline-flex items-center gap-1 hover:text-[var(--ink)] transition-colors cursor-pointer"
                title={`Reply All (Cc: ${msg.replyAllCc.join(", ")})`}
              >
                <ReplyAll className="w-3 h-3" />
                <span>Reply All ({msg.replyAllCc.length})</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => onForward(msg)}
              className="inline-flex items-center gap-1 hover:text-[var(--ink)] transition-colors cursor-pointer"
              title="Forward this email"
            >
              <Forward className="w-3 h-3" />
              <span>Forward</span>
            </button>
          </div>
        </div>
      </article>
    );
  }

  if (isOwner) {
    return (
      <div className="flex flex-col space-y-1.5 min-w-0 border-b border-[var(--line)] pb-4">
        <div className="flex items-center justify-between gap-2 px-1">
          <span className="text-[11px] font-semibold text-[var(--ink-2)]">You</span>
          <div className="flex items-center gap-2 shrink-0 text-[11px] font-mono text-[var(--ink-3)]">
            {langSwitch}
            <span className="inline-flex items-center gap-1">
              <span>{displayTime}</span>
              <CheckCheck className="w-3.5 h-3.5 text-[var(--ink-3)]" />
            </span>
            {collapseBtn}
          </div>
        </div>
        <div className="flex justify-end">
          <div className="bg-[#1a73e8] sm:bg-[var(--pane)] sm:border sm:border-[var(--line)] text-white sm:text-[var(--ink)] rounded-2xl rounded-tr-xs px-3.5 sm:px-4 py-2.5 max-w-[85%] sm:max-w-[75%] min-w-0 overflow-hidden shadow-2xs">
            {msg.replyTo && (
              <div className="mb-2 pl-2.5 py-1 border-l-2 border-white/60 sm:border-[var(--accent)] bg-white/15 sm:bg-[var(--selected)]/70 rounded-r text-xs text-left">
                <span className="font-semibold text-[11px] text-white sm:text-[var(--accent-ink)] block truncate">
                  Replying to {msg.replyTo.sender}
                </span>
                <p className="text-[11.5px] text-white/90 sm:text-[var(--ink-2)] line-clamp-2 italic truncate">
                  &ldquo;{msg.replyTo.text}&rdquo;
                </p>
              </div>
            )}
            <ExpandableMessageBody body={tr.displayedBody} bodyHtml={tr.displayedHtml} isOwner={true} />
            {renderAttachments(msg.attachments)}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-start space-y-1.5 group min-w-0 border-b border-[var(--line)] pb-4">
      <div className="w-full flex items-center justify-between gap-2 px-1">
        <div className="flex flex-wrap items-baseline gap-x-1.5 min-w-0 text-[11px] text-[var(--ink-3)]">
          <bdi className="min-w-0 max-w-full truncate font-semibold text-[var(--ink-2)]">{msg.senderName}</bdi>
          {msg.senderContact && msg.senderContact !== msg.senderName && (
            <bdi className="max-w-full break-all">&lt;{msg.senderContact}&gt;</bdi>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0 text-[11px] font-mono text-[var(--ink-3)]">
          {langSwitch}
          <span>{displayTime}</span>
          {collapseBtn}
        </div>
      </div>
      <div
        className={cn(
          "relative bg-[var(--selected)] text-[var(--ink)] rounded-2xl rounded-tl-xs px-4 py-2.5 min-w-0 overflow-hidden",
          tr.displayedHtml ? "w-full max-w-[92%] sm:max-w-[85%]" : "max-w-[85%] sm:max-w-[75%]"
        )}
      >
        <ExpandableMessageBody body={tr.displayedBody} bodyHtml={tr.displayedHtml} isOwner={false} />
        {renderAttachments(msg.attachments)}
        <div className="flex items-center justify-start gap-3 text-[11px] font-mono text-[var(--ink-3)] mt-1.5">
          <button
            type="button"
            onClick={() =>
              onReply({
                id: msg.id,
                text: msg.body?.replace(/^["']|["']$/g, "").slice(0, 80) || "",
                sender: msg.senderName || threadSenderName || "Tenant",
              })
            }
            className="inline-flex items-center gap-1 text-[var(--ink-3)] hover:text-[var(--accent-ink)] transition-colors cursor-pointer"
            title="Quote and reply to this message"
          >
            <Reply className="w-3 h-3" />
            <span>Reply</span>
          </button>
        </div>
      </div>
    </div>
  );
}
