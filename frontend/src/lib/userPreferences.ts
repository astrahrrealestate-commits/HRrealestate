"use client";

import { useCallback, useEffect, useState } from "react";

export interface UserPreferences {
  displayName?: string;
  avatarDataUrl?: string;
}

export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

const PREFS_EVENT = "estateos-user-prefs-changed";
const THEME_EVENT = "estateos-theme-changed";
const THEME_STORAGE_KEY = "estateos_theme_preference";

function storageKey(email?: string | null): string {
  const norm = (email || "default").trim().toLowerCase() || "default";
  return `estateos_user_prefs:${norm}`;
}

export function getUserPreferences(email?: string | null): UserPreferences {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(storageKey(email));
    if (!raw) return {};
    const parsed = JSON.parse(raw) as UserPreferences;
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

export function saveUserPreferences(
  email: string | null | undefined,
  patch: Partial<UserPreferences>
): UserPreferences {
  const current = getUserPreferences(email);
  const next: UserPreferences = { ...current, ...patch };
  if (next.displayName !== undefined) {
    next.displayName = next.displayName.trim();
    if (!next.displayName) delete next.displayName;
  }
  if (!next.avatarDataUrl) {
    delete next.avatarDataUrl;
  }
  if (typeof window !== "undefined") {
    try {
      localStorage.setItem(storageKey(email), JSON.stringify(next));
      window.dispatchEvent(new CustomEvent(PREFS_EVENT));
    } catch {
      // Ignore storage quota errors
    }
  }
  return next;
}

export function useUserPreferences(email?: string | null): UserPreferences {
  const [prefs, setPrefs] = useState<UserPreferences>(() => getUserPreferences(email));

  useEffect(() => {
    setPrefs(getUserPreferences(email));
    const onChange = () => setPrefs(getUserPreferences(email));
    window.addEventListener(PREFS_EVENT, onChange);
    window.addEventListener("storage", onChange);
    return () => {
      window.removeEventListener(PREFS_EVENT, onChange);
      window.removeEventListener("storage", onChange);
    };
  }, [email]);

  return prefs;
}

export function getThemePreference(): ThemePreference {
  if (typeof window === "undefined") return "light";
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "light" || stored === "dark" || stored === "system") {
      return stored;
    }
    const legacy = localStorage.getItem("superagent_theme");
    if (legacy === "light" || legacy === "dark") {
      return legacy;
    }
  } catch {
    // Ignore storage errors
  }
  return "light";
}

export function resolveTheme(pref: ThemePreference): ResolvedTheme {
  if (pref === "dark") return "dark";
  if (pref === "light") return "light";
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)")?.matches) {
    return "dark";
  }
  return "light";
}

export function setThemePreference(pref: ThemePreference) {
  if (typeof window === "undefined") return;
  try {
    localStorage.setItem(THEME_STORAGE_KEY, pref);
    const resolved = resolveTheme(pref);
    localStorage.setItem("superagent_theme", resolved);
    document.documentElement.classList.toggle("dark", resolved === "dark");
    window.dispatchEvent(new CustomEvent(THEME_EVENT));
  } catch {
    // Ignore
  }
}

export function useAppTheme(): {
  preference: ThemePreference;
  resolved: ResolvedTheme;
  setTheme: (pref: ThemePreference) => void;
} {
  const [preference, setPreference] = useState<ThemePreference>("light");
  const [resolved, setResolved] = useState<ResolvedTheme>("light");

  useEffect(() => {
    const sync = () => {
      const pref = getThemePreference();
      const res = resolveTheme(pref);
      setPreference(pref);
      setResolved(res);
      document.documentElement.classList.toggle("dark", res === "dark");
    };
    sync();

    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const onSystemChange = () => sync();
    mq?.addEventListener?.("change", onSystemChange);
    window.addEventListener(THEME_EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      mq?.removeEventListener?.("change", onSystemChange);
      window.removeEventListener(THEME_EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  const setTheme = useCallback((pref: ThemePreference) => {
    setThemePreference(pref);
  }, []);

  return { preference, resolved, setTheme };
}

/** Resize an uploaded image file into a compact square data URL for profile avatars. */
export async function resizeAvatarFile(file: File, size = 192): Promise<string> {
  const dataUrl = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(new Error("Failed to read image"));
    reader.readAsDataURL(file);
  });

  return new Promise<string>((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = size;
      canvas.height = size;
      const ctx = canvas.getContext("2d");
      if (!ctx) {
        resolve(dataUrl);
        return;
      }
      const minSide = Math.min(img.width, img.height);
      const sx = (img.width - minSide) / 2;
      const sy = (img.height - minSide) / 2;
      ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
      resolve(canvas.toDataURL("image/jpeg", 0.88));
    };
    img.onerror = () => reject(new Error("Invalid image file"));
    img.src = dataUrl;
  });
}
