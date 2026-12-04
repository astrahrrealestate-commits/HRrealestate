"use client";

import React, { useRef, useState } from "react";
import { X } from "lucide-react";
import { addressIn } from "@/lib/emailRecipients";
import { addAddresses } from "@/lib/recipientFields";
import type { ContactSuggestion } from "@/lib/composeWindows";
import { cn } from "@/lib/utils";

interface AddressChipInputProps {
  label: string;
  chips: string[];
  /** Shown instead of the address on a chip, e.g. the contact's name on the thread's own address. */
  chipLabel?: (address: string) => string | undefined;
  draft: string;
  onDraftChange: (text: string) => void;
  onChange: (chips: string[]) => void;
  /** One address only (To). */
  single?: boolean;
  placeholder?: string;
  autoFocus?: boolean;
  trailing?: React.ReactNode;
  /** Contacts matching what is typed (name or address), offered below the field. */
  suggest?: (query: string, chosen: string[]) => ContactSuggestion[];
}

/** A Gmail-style address field: typed text becomes a chip on Enter, comma, Tab, paste or blur; a bad address is red. */
export function AddressChipInput({
  label,
  chips,
  chipLabel,
  draft,
  onDraftChange,
  onChange,
  single = false,
  placeholder,
  autoFocus,
  trailing,
  suggest,
}: AddressChipInputProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [focused, setFocused] = useState(false);
  const [activeIdx, setActiveIdx] = useState(0);

  const commit = (raw: string) => {
    if (!raw.trim()) return;
    const next = addAddresses(single ? [] : chips, raw);
    onChange(single ? next.slice(-1) : next);
    onDraftChange("");
  };

  const showInput = !single || chips.length === 0;
  const suggestions = focused && suggest ? suggest(draft, chips) : [];
  const active = Math.min(activeIdx, Math.max(suggestions.length - 1, 0));
  const pick = (s: ContactSuggestion) => {
    commit(s.email);
    setActiveIdx(0);
  };

  return (
    <div
      className="flex items-start gap-2 py-1.5 min-w-0 cursor-text"
      onClick={() => inputRef.current?.focus()}
    >
      <span className="w-12 shrink-0 pt-[3px] text-[11.5px] text-[var(--ink-3)]">{label}</span>
      <div className="flex-1 min-w-0 flex flex-wrap items-center gap-1">
        {chips.map((addr, idx) => {
          const valid = Boolean(addressIn(addr));
          const name = chipLabel?.(addr);
          return (
            <span
              key={`${addr}-${idx}`}
              title={valid ? addr : `Not a valid email address: ${addr}`}
              className={cn(
                "inline-flex items-center gap-1 max-w-full pl-2 pr-0.5 h-6 rounded-full border text-[12px]",
                valid
                  ? "border-[var(--line)] bg-[var(--bg)] text-[var(--ink)]"
                  : "border-red-300 bg-red-50 text-red-700"
              )}
            >
              <span className="truncate">{name || addr}</span>
              {name && <span className="hidden sm:inline truncate text-[var(--ink-3)]">&lt;{addr}&gt;</span>}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onChange(chips.filter((_, i) => i !== idx));
                }}
                aria-label={`Remove ${addr}`}
                className="w-5 h-5 rounded-full inline-flex items-center justify-center text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
              >
                <X className="w-3 h-3" />
              </button>
            </span>
          );
        })}
        {showInput && (
          <div className="relative flex-1 min-w-[140px]">
          <input
            ref={inputRef}
            type="text"
            inputMode="email"
            autoComplete="email"
            autoFocus={autoFocus}
            aria-label={label}
            value={draft}
            placeholder={chips.length === 0 ? placeholder : undefined}
            onChange={(e) => {
              const value = e.target.value;
              setActiveIdx(0);
              if (/[,;]$/.test(value)) commit(value.slice(0, -1));
              else onDraftChange(value);
            }}
            onFocus={() => setFocused(true)}
            role={suggest ? "combobox" : undefined}
            aria-autocomplete={suggest ? "list" : undefined}
            aria-expanded={suggestions.length > 0}
            onKeyDown={(e) => {
              if (suggestions.length > 0 && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
                e.preventDefault();
                const step = e.key === "ArrowDown" ? 1 : -1;
                setActiveIdx((active + step + suggestions.length) % suggestions.length);
                return;
              }
              if (suggestions.length > 0 && (e.key === "Enter" || e.key === "Tab")) {
                e.preventDefault();
                pick(suggestions[active]);
                return;
              }
              if (e.key === "Escape" && suggestions.length > 0) {
                e.stopPropagation();
                setFocused(false);
                return;
              }
              if ((e.key === "Enter" || e.key === "Tab") && draft.trim()) {
                e.preventDefault();
                commit(draft);
              } else if (e.key === "Backspace" && !draft && chips.length > 0) {
                onChange(chips.slice(0, -1));
              }
            }}
            onBlur={() => {
              setFocused(false);
              commit(draft);
            }}
            onPaste={(e) => {
              const text = e.clipboardData.getData("text");
              if (/[\s,;]/.test(text.trim())) {
                e.preventDefault();
                commit(`${draft} ${text}`);
              }
            }}
            className="w-full h-6 bg-transparent text-[13px] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none"
          />
          {suggestions.length > 0 && (
            <ul
              role="listbox"
              aria-label={`${label} suggestions`}
              className="absolute left-0 top-full mt-1 z-30 w-[min(320px,80vw)] py-1 rounded-lg border border-[var(--line)] bg-[var(--pane)] shadow-lg"
            >
              {suggestions.map((s, idx) => (
                <li
                  key={s.email}
                  role="option"
                  aria-selected={idx === active}
                  onMouseDown={(e) => {
                    e.preventDefault(); // keep focus: the blur would commit the half-typed text first
                    pick(s);
                  }}
                  onMouseEnter={() => setActiveIdx(idx)}
                  className={cn(
                    "px-3 py-1.5 cursor-pointer min-w-0",
                    idx === active ? "bg-[var(--selected)]" : "hover:bg-[var(--selected)]/60"
                  )}
                >
                  <div className="text-[12.5px] font-medium text-[var(--ink)] truncate">
                    {s.name || s.email}
                    {s.unit && <span className="ml-1.5 text-[11px] font-normal text-[var(--ink-3)]">{s.unit}</span>}
                  </div>
                  {s.name && <div className="text-[11.5px] text-[var(--ink-3)] truncate">{s.email}</div>}
                </li>
              ))}
            </ul>
          )}
          </div>
        )}
      </div>
      {trailing}
    </div>
  );
}
