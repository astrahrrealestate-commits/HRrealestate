"use client";

import { useCallback, useEffect, useState } from "react";
import { getContactsList } from "@/lib/api";
import { matchContacts, type ContactSuggestion } from "@/lib/composeWindows";

type Contact = { name?: string; email?: string; unit?: string };

let cache: Promise<Contact[]> | null = null;

function loadContacts(): Promise<Contact[]> {
  cache ??= getContactsList("all").then((list) =>
    (Array.isArray(list) ? list : []).map((c: Record<string, unknown>) => ({
      name: typeof c.name === "string" ? c.name : undefined,
      email: typeof c.email === "string" ? c.email : undefined,
      unit: typeof c.unit === "string" ? c.unit : undefined,
    }))
  );
  // A failed load (offline) is not remembered: the next window tries again.
  cache.then((list) => {
    if (list.length === 0) cache = null;
  });
  return cache;
}

/** Address-book suggestions for To / Cc / Bcc, from the saved contacts (loaded once, only when enabled). */
export function useContactSuggestions(enabled = true): (query: string, chosen: string[]) => ContactSuggestion[] {
  const [contacts, setContacts] = useState<Contact[]>([]);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    void loadContacts().then((list) => {
      if (alive) setContacts(list);
    });
    return () => {
      alive = false;
    };
  }, [enabled]);
  return useCallback((query: string, chosen: string[]) => matchContacts(contacts, query, chosen), [contacts]);
}
