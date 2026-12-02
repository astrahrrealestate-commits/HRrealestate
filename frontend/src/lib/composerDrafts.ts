/**
 * The text Harjot typed (or edited) in a thread's reply box, kept in this browser so a reload, a failed or unconfirmed
 * send, or a thread marked done by mistake never costs him his words (ADR 0023). Only the text he wrote leaves memory;
 * it is dropped on a confirmed send, a reject, logout, and after two weeks.
 */
const PREFIX = "estateos.composer.v1:";
const MAX_AGE_MS = 14 * 24 * 60 * 60 * 1000;

type Entry = { text: string; savedAt: number };

let swept = false;

/** Entries of threads he never opened again would otherwise outlive their two weeks: drop them once per page load. */
export function sweepExpiredComposerDrafts(storage: Storage | null = store(), now = Date.now()): void {
  if (!storage) return;
  try {
    for (const key of Object.keys(storage).filter((k) => k.startsWith(PREFIX))) {
      let stale = false;
      try {
        const entry = JSON.parse(storage.getItem(key) ?? "null") as Partial<Entry> | null;
        stale = !entry || typeof entry.savedAt !== "number" || now - entry.savedAt > MAX_AGE_MS;
      } catch {
        stale = true; // unreadable: it can never be shown, so it goes (and does not stop the rest)
      }
      if (stale) storage.removeItem(key);
    }
  } catch {
    // storage blocked: nothing to sweep
  }
}

function sweepOnce(storage: Storage | null): void {
  if (swept || !storage) return;
  swept = true;
  sweepExpiredComposerDrafts(storage);
}

function store(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null; // storage blocked (private mode, policy): the box still works, it just does not survive a reload
  }
}

export function saveComposerDraft(threadKey: string, text: string, storage: Storage | null = store(), now = Date.now()): void {
  if (!storage || !threadKey) return;
  sweepOnce(storage);
  try {
    if (!text.trim()) storage.removeItem(PREFIX + threadKey);
    else storage.setItem(PREFIX + threadKey, JSON.stringify({ text, savedAt: now } satisfies Entry));
  } catch {
    // quota full or blocked: keeping the text in memory is all that is left
  }
}

export function readComposerDraft(threadKey: string, storage: Storage | null = store(), now = Date.now()): string | undefined {
  if (!storage || !threadKey) return undefined;
  sweepOnce(storage);
  try {
    const raw = storage.getItem(PREFIX + threadKey);
    if (!raw) return undefined;
    const entry = JSON.parse(raw) as Partial<Entry>;
    if (typeof entry.text !== "string" || typeof entry.savedAt !== "number" || now - entry.savedAt > MAX_AGE_MS) {
      storage.removeItem(PREFIX + threadKey);
      return undefined;
    }
    return entry.text;
  } catch {
    return undefined;
  }
}

export function forgetComposerDraft(threadKey: string, storage: Storage | null = store()): void {
  if (!storage || !threadKey) return;
  try {
    storage.removeItem(PREFIX + threadKey);
  } catch {
    // nothing to do
  }
}

/** Logout or another profile: nothing of his stays behind for the next person at this browser. */
export function clearComposerDrafts(storage: Storage | null = store()): void {
  if (!storage) return;
  try {
    for (const key of Object.keys(storage).filter((k) => k.startsWith(PREFIX))) storage.removeItem(key);
  } catch {
    // nothing to do
  }
}
