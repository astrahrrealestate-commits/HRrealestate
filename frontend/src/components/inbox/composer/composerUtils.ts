import type { DraftOption } from "@/types/dashboard";

export const MOBILE_COLLAPSED_MAX_HEIGHT = 180;
export const MOBILE_EXPANDED_MAX_HEIGHT = 240;
const DESKTOP_DEFAULT_MAX_HEIGHT = 220;

export function desktopComposerMaxHeight(): number {
  if (typeof window === "undefined") return DESKTOP_DEFAULT_MAX_HEIGHT;
  return Math.min(Math.max(Math.round(window.innerHeight * 0.28), 160), 230);
}

/** Resize a composer textarea smoothly to fit its content up to `maxHeightPx`, shrinking back when text decreases. */
export function syncTextareaHeight(
  el: HTMLTextAreaElement | null,
  maxHeightPx: number,
  pinCursorEnd = false
): void {
  if (!el) return;
  el.style.height = "auto";
  const nextHeight = Math.min(el.scrollHeight, maxHeightPx);
  el.style.height = `${nextHeight}px`;
  el.style.overflowY = el.scrollHeight > maxHeightPx ? "auto" : "hidden";
  if (pinCursorEnd && el.scrollHeight > maxHeightPx) {
    el.scrollTop = el.scrollHeight;
  }
}

export function shouldPinComposerEnd(el: HTMLTextAreaElement, isListening: boolean): boolean {
  if (isListening) return true;
  return document.activeElement === el && el.selectionStart >= el.value.length - 1;
}

/** Stable key of a draft tab: the server id when there is one, else its position. */
export const getDraftKey = (d: DraftOption, idx: number) => (d.id ? `${d.id}-${idx}` : `d${idx + 1}`);
