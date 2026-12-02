"use client";

import React, { useState, useEffect } from "react";
import { X, Mail, MessageSquare, ExternalLink, Loader2, Languages, FileText } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { createGmailDraft, getContactsList, translateText } from "@/lib/api";
import { parseEmailList } from "@/lib/emailRecipients";
import { cn } from "@/lib/utils";

interface ComposeContact {
  id: string;
  name: string;
  email?: string;
  phone?: string;
  unit?: string;
}

interface InboxComposeModalProps {
  isOpen: boolean;
  onClose: () => void;
  onToast?: (msg: string) => void;
}

export function InboxComposeModal({ isOpen, onClose, onToast }: InboxComposeModalProps) {
  const [channel, setChannel] = useState<"gmail" | "whatsapp">("gmail");
  const [to, setTo] = useState("");
  const [cc, setCc] = useState("");
  const [bcc, setBcc] = useState("");
  const [showCopies, setShowCopies] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [contacts, setContacts] = useState<ComposeContact[]>([]);
  const [isSending, setIsSending] = useState(false);
  const [isTranslating, setIsTranslating] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    getContactsList("all")
      .then((list) => {
        if (Array.isArray(list)) {
          setContacts(
            list.slice(0, 40).map((c: any) => ({
              id: String(c.id ?? c.name ?? ""),
              name: String(c.name ?? ""),
              email: c.email || undefined,
              phone: c.phone || undefined,
              unit: c.unit || undefined,
            }))
          );
        }
      })
      .catch(() => {});
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleTranslateDutch = async () => {
    if (!body.trim() || isTranslating) return;
    setIsTranslating(true);
    try {
      const res = await translateText(body.trim(), "nl");
      if (res?.text) setBody(res.text);
    } finally {
      setIsTranslating(false);
    }
  };

  const resetAndClose = () => {
    setTo("");
    setCc("");
    setBcc("");
    setShowCopies(false);
    setCopyError(null);
    setSubject("");
    setBody("");
    onClose();
  };

  const validatedCopies = (): { ccList: string[]; bccList: string[] } | null => {
    const parsedCc = parseEmailList(cc);
    const parsedBcc = parseEmailList(bcc);
    const bad = [...parsedCc.invalid, ...parsedBcc.invalid];
    if (bad.length > 0) {
      setCopyError(`Invalid email address: ${bad[0]}`);
      return null;
    }
    setCopyError(null);
    return { ccList: parsedCc.valid, bccList: parsedBcc.valid };
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!to.trim() || !body.trim()) return;
    if (channel === "gmail") {
      const copies = validatedCopies();
      if (!copies) return;
      setIsSending(true);
      try {
        const res = await createGmailDraft({
          to_email: to.trim(),
          subject: subject.trim() || "Message from HR Real Estate",
          body: body.trim(),
          cc: copies.ccList,
          bcc: copies.bccList,
        });
        window.open(res.web_url, "_blank", "noopener,noreferrer");
        onToast?.("Opened Gmail compose window.");
        resetAndClose();
      } finally {
        setIsSending(false);
      }
      return;
    }
    setIsSending(true);
    try {
      const digits = to.replace(/[^0-9]/g, "");
      window.open(
        `https://wa.me/${digits}?text=${encodeURIComponent(body.trim())}`,
        "_blank",
        "noopener,noreferrer"
      );
      onToast?.("Opened WhatsApp chat.");
      resetAndClose();
    } finally {
      setIsSending(false);
    }
  };

  const handleSaveDraft = async () => {
    if (!to.trim() || !body.trim() || isSending) return;
    const copies = channel === "gmail" ? validatedCopies() : { ccList: [], bccList: [] };
    if (!copies) return;
    setIsSending(true);
    try {
      const res = await createGmailDraft({
        to_email: to.trim(),
        subject: subject.trim() || "Message from HR Real Estate",
        body: body.trim(),
        cc: copies.ccList,
        bcc: copies.bccList,
      });
      window.open(res.web_url, "_blank", "noopener,noreferrer");
      onToast?.("Draft ready in Gmail.");
      resetAndClose();
    } finally {
      setIsSending(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4">
      <div className="fixed inset-0 bg-black/35 backdrop-blur-[1px]" onClick={onClose} />
      <form
        onSubmit={handleSend}
        className="relative z-10 w-full sm:max-w-lg bg-[var(--pane)] border border-[var(--line)] rounded-t-[16px] sm:rounded-[14px] shadow-2xl flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150"
      >
        <div className="px-4 py-3 border-b border-[var(--line)] bg-[var(--bg)]/60 flex items-center justify-between">
          <span className="font-heading font-bold text-[15px] text-[var(--ink)]">
            New Message
          </span>
          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-[7px] border border-[var(--line)] bg-[var(--pane)] p-0.5 text-[11.5px]">
              <button
                type="button"
                onClick={() => setChannel("gmail")}
                className={cn(
                  "px-2.5 py-1 rounded-[5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors",
                  channel === "gmail"
                    ? "bg-[#0A1B2F] text-white font-semibold"
                    : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                )}
              >
                <Mail className="w-3 h-3" />
                <span>Gmail</span>
              </button>
              <button
                type="button"
                onClick={() => setChannel("whatsapp")}
                className={cn(
                  "px-2.5 py-1 rounded-[5px] inline-flex items-center gap-1.5 cursor-pointer transition-colors",
                  channel === "whatsapp"
                    ? "bg-[#0A1B2F] text-white font-semibold"
                    : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                )}
              >
                <MessageSquare className="w-3 h-3" />
                <span>WhatsApp</span>
              </button>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded-md text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer"
              aria-label="Close compose"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-4 space-y-3 text-[13px]">
          <div className="space-y-1">
            <div className="flex items-center justify-between">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                {channel === "gmail" ? "To (Email)" : "To (Phone)"}
              </label>
              {channel === "gmail" && (
                <button
                  type="button"
                  onClick={() => setShowCopies((prev) => !prev)}
                  className="text-[11px] font-medium text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer"
                >
                  {showCopies ? "Hide Cc / Bcc" : "+ Cc / Bcc"}
                </button>
              )}
            </div>
            <input
              type="text"
              list="inbox-compose-contacts"
              value={to}
              onChange={(e) => setTo(e.target.value)}
              placeholder={channel === "gmail" ? "tenant@example.nl" : "+31 6 12 34 56 78"}
              required
              className="w-full h-9 px-3 rounded-[var(--radius-ctl)] bg-[var(--bg)] border border-[var(--line)] text-[var(--ink)] focus:outline-none focus:bg-[var(--pane)] focus:border-[var(--ink)]"
            />
            <datalist id="inbox-compose-contacts">
              {contacts.map((c) => {
                const val = channel === "gmail" ? c.email : c.phone;
                if (!val) return null;
                return (
                  <option key={c.id} value={val}>
                    {c.name} {c.unit ? `· ${c.unit}` : ""}
                  </option>
                );
              })}
            </datalist>
          </div>

          {channel === "gmail" && showCopies && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <div className="space-y-1">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                  Cc
                </label>
                <input
                  type="text"
                  value={cc}
                  onChange={(e) => {
                    setCc(e.target.value);
                    if (copyError) setCopyError(null);
                  }}
                  placeholder="cc1@example.nl, cc2@example.nl"
                  className="w-full h-9 px-3 rounded-[var(--radius-ctl)] bg-[var(--bg)] border border-[var(--line)] text-[var(--ink)] focus:outline-none focus:bg-[var(--pane)] focus:border-[var(--ink)]"
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                  Bcc
                </label>
                <input
                  type="text"
                  value={bcc}
                  onChange={(e) => {
                    setBcc(e.target.value);
                    if (copyError) setCopyError(null);
                  }}
                  placeholder="bcc@example.nl"
                  className="w-full h-9 px-3 rounded-[var(--radius-ctl)] bg-[var(--bg)] border border-[var(--line)] text-[var(--ink)] focus:outline-none focus:bg-[var(--pane)] focus:border-[var(--ink)]"
                />
              </div>
              {copyError && (
                <p className="sm:col-span-2 text-[11px] text-red-600 font-medium">{copyError}</p>
              )}
            </div>
          )}

          {channel === "gmail" && (
            <div className="space-y-1">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                Subject
              </label>
              <input
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Regarding your property..."
                className="w-full h-9 px-3 rounded-[var(--radius-ctl)] bg-[var(--bg)] border border-[var(--line)] text-[var(--ink)] focus:outline-none focus:bg-[var(--pane)] focus:border-[var(--ink)]"
              />
            </div>
          )}

          <div className="space-y-1">
            <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
              Message
            </label>
            <textarea
              rows={5}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Write your message..."
              required
              className="w-full p-3 rounded-[var(--radius-ctl)] bg-[var(--bg)] border border-[var(--line)] text-[var(--ink)] focus:outline-none focus:bg-[var(--pane)] focus:border-[var(--ink)] resize-y leading-relaxed"
            />
          </div>
        </div>

        <div className="px-4 py-3 border-t border-[var(--line)] bg-[var(--bg)]/40 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => void handleTranslateDutch()}
            disabled={!body.trim() || isTranslating}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-[11.5px] font-semibold text-[var(--ink-2)] cursor-pointer disabled:opacity-50"
          >
            {isTranslating ? <Loader2 className="w-3 h-3 animate-spin" /> : <Languages className="w-3 h-3" />}
            <span>Translate to Dutch</span>
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            {channel === "gmail" && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={handleSaveDraft}
                disabled={!to.trim() || !body.trim() || isSending}
                icon={<FileText className="w-3.5 h-3.5 text-[var(--ink-2)]" />}
              >
                Save as Draft
              </Button>
            )}
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={!to.trim() || !body.trim() || isSending}
              icon={<ExternalLink className="w-3.5 h-3.5" />}
            >
              {channel === "gmail" ? "Open in Gmail" : "Open in WhatsApp"}
            </Button>
          </div>
        </div>
      </form>
    </div>
  );
}
