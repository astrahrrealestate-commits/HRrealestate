"use client";

import { useAppTheme } from "@/lib/userPreferences";

/** Keeps the root <html> `dark` class synchronized with Settings -> Theme (Light / Dark / System Default). */
export function ThemeSync() {
  useAppTheme();
  return null;
}
