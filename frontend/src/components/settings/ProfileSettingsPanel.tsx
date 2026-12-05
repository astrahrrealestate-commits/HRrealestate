"use client";

import React, { useEffect, useRef, useState } from "react";
import { Camera, Check, Loader2, Monitor, Moon, Sun, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/context/AuthContext";
import { useLanguage } from "@/context/LanguageContext";
import { FlagNL, FlagUK } from "@/components/ui/FlagIcons";
import { getOwnerPersona, saveEmailSignature } from "@/lib/api";
import {
  resizeAvatarFile,
  saveUserPreferences,
  useAppTheme,
  useUserPreferences,
  type ThemePreference,
} from "@/lib/userPreferences";

const THEME_OPTIONS: Array<{
  id: ThemePreference;
  label: string;
  icon: React.ElementType;
}> = [
  { id: "light", label: "Light", icon: Sun },
  { id: "dark", label: "Dark", icon: Moon },
  { id: "system", label: "System default", icon: Monitor },
];

export function ProfileSettingsPanel() {
  const { user } = useAuth();
  const { language, setLanguage } = useLanguage();
  const { preference: themePref, setTheme } = useAppTheme();
  const prefs = useUserPreferences(user?.email);

  const [nameInput, setNameInput] = useState<string>(prefs.displayName || user?.name || "");
  const [savedNotice, setSavedNotice] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [sigText, setSigText] = useState<string>("");
  const [sigEnabled, setSigEnabled] = useState<boolean>(true);
  const [suggestedSig, setSuggestedSig] = useState<string | null>(null);
  const [sigLoading, setSigLoading] = useState<boolean>(true);
  const [sigSaving, setSigSaving] = useState<boolean>(false);
  const [sigSaved, setSigSaved] = useState<boolean>(false);
  const [sigError, setSigError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setNameInput(prefs.displayName || user?.name || "");
  }, [prefs.displayName, user?.name]);

  useEffect(() => {
    let active = true;
    getOwnerPersona()
      .then((p) => {
        if (!active || !p) return;
        setSigText(p.email_signature ?? "");
        setSigEnabled(p.signature_enabled ?? true);
        setSuggestedSig(p.suggested_signature ?? null);
      })
      .finally(() => {
        if (active) setSigLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSaveSignature = async (e: React.FormEvent) => {
    e.preventDefault();
    setSigSaving(true);
    setSigError(null);
    const res = await saveEmailSignature({
      email_signature: sigText.trim() ? sigText : null,
      signature_enabled: sigEnabled,
    });
    setSigSaving(false);
    if ("persona" in res) {
      setSigText(res.persona.email_signature ?? "");
      setSigEnabled(res.persona.signature_enabled ?? true);
      setSigSaved(true);
      setTimeout(() => setSigSaved(false), 2000);
    } else {
      setSigError(res.error);
    }
  };

  const effectiveName = (nameInput || user?.name || "Owner").trim();
  const initials = effectiveName
    .split(/\s+/)
    .map((n) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const handleSaveName = (e: React.FormEvent) => {
    e.preventDefault();
    saveUserPreferences(user?.email, { displayName: nameInput });
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 2000);
  };

  const handleAvatarUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploadError(null);
    try {
      const resized = await resizeAvatarFile(file, 192);
      saveUserPreferences(user?.email, { avatarDataUrl: resized });
    } catch {
      setUploadError("Could not process that image. Please choose a PNG or JPG file.");
    }
  };

  const handleRemoveAvatar = () => {
    saveUserPreferences(user?.email, { avatarDataUrl: "" });
  };

  return (
    <div className="divide-y divide-[var(--line)] border border-[var(--line)] rounded-xl bg-[var(--pane)] overflow-hidden">
      {/* Row 1: Profile Picture */}
      <div className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4 min-w-0">
          <div className="w-14 h-14 rounded-full bg-[#0A1B2F] text-white flex items-center justify-center text-base font-bold overflow-hidden border border-[var(--line)] shrink-0">
            {prefs.avatarDataUrl ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={prefs.avatarDataUrl}
                alt={effectiveName}
                className="w-full h-full object-cover"
              />
            ) : (
              <span>{initials || "DO"}</span>
            )}
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-[var(--ink)]">Profile picture</h3>
            <p className="text-xs text-[var(--ink-3)] mt-0.5">
              Shown in the bottom-left menu and next to your Astra chat queries.
            </p>
            {uploadError && (
              <p className="text-xs text-rose-500 mt-1">{uploadError}</p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0 sm:self-center">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            onChange={handleAvatarUpload}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[var(--ink)] text-[var(--pane)] hover:opacity-90 transition-opacity cursor-pointer"
          >
            <Camera className="w-3.5 h-3.5" />
            <span>{prefs.avatarDataUrl ? "Change photo" : "Upload photo"}</span>
          </button>
          {prefs.avatarDataUrl && (
            <button
              type="button"
              onClick={handleRemoveAvatar}
              className="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-xs font-medium text-rose-500 hover:bg-rose-500/10 border border-[var(--line)] transition-colors cursor-pointer"
              title="Remove profile picture"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Remove</span>
            </button>
          )}
        </div>
      </div>

      {/* Row 2: User Name */}
      <form
        onSubmit={handleSaveName}
        className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
      >
        <div className="min-w-0 sm:max-w-[46%]">
          <label
            htmlFor="settings-user-name"
            className="text-sm font-semibold text-[var(--ink)] block"
          >
            User name
          </label>
          <p className="text-xs text-[var(--ink-3)] mt-0.5">
            Displayed in your workspace greeting and sidebar profile.
          </p>
        </div>

        <div className="flex items-center gap-2 w-full sm:w-[320px] shrink-0">
          <input
            id="settings-user-name"
            type="text"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            placeholder="Your full name"
            className="flex-1 min-w-0 px-3 py-2 text-[13px] rounded-lg border border-[var(--line)] bg-[var(--bg)] text-[var(--ink)] focus:outline-none focus:border-[var(--accent)]"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[var(--ink)] text-[var(--pane)] hover:opacity-90 transition-opacity cursor-pointer shrink-0"
          >
            {savedNotice ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-500" />
                <span>Saved</span>
              </>
            ) : (
              <span>Save</span>
            )}
          </button>
        </div>
      </form>

      {/* Row 3: Default Email Signature */}
      <form
        onSubmit={handleSaveSignature}
        className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-start justify-between gap-4"
      >
        <div className="min-w-0 sm:max-w-[46%] space-y-2">
          <div>
            <label
              htmlFor="settings-email-signature"
              className="text-sm font-semibold text-[var(--ink)] block"
            >
              Email signature
            </label>
            <p className="text-xs text-[var(--ink-3)] mt-0.5">
              Appended to Gmail replies, forwards, and new emails. You can also toggle or edit it per email.
            </p>
          </div>
          <label className="inline-flex items-center gap-2 text-xs font-medium text-[var(--ink-2)] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={sigEnabled}
              onChange={(e) => setSigEnabled(e.target.checked)}
              className="rounded border-[var(--line)] accent-[#0F172A] cursor-pointer"
            />
            <span>Include signature by default</span>
          </label>
          {suggestedSig && !sigText.trim() && (
            <div>
              <button
                type="button"
                onClick={() => setSigText(suggestedSig)}
                className="text-xs font-medium text-[#1a73e8] hover:underline cursor-pointer"
              >
                Use profile name &amp; phone
              </button>
            </div>
          )}
        </div>

        <div className="w-full sm:w-[320px] shrink-0 space-y-2">
          <textarea
            id="settings-email-signature"
            rows={3}
            maxLength={1000}
            disabled={sigLoading}
            value={sigText}
            onChange={(e) => setSigText(e.target.value)}
            placeholder={"Harjot Singh\n+31 6 1234 5678"}
            className="w-full px-3 py-2 text-[13px] rounded-lg border border-[var(--line)] bg-[var(--bg)] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:border-[var(--accent)] resize-y leading-relaxed"
          />
          <div className="flex items-center justify-between gap-2">
            {sigError ? (
              <span className="text-xs text-rose-500">{sigError}</span>
            ) : (
              <span className="text-[11px] text-[var(--ink-3)]">Leave empty to send without a default signature</span>
            )}
            <button
              type="submit"
              disabled={sigSaving || sigLoading}
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[var(--ink)] text-[var(--pane)] hover:opacity-90 transition-opacity cursor-pointer shrink-0 disabled:opacity-50"
            >
              {sigSaving ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : sigSaved ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-500" />
                  <span>Saved</span>
                </>
              ) : (
                <span>Save</span>
              )}
            </button>
          </div>
        </div>
      </form>

      {/* Row 4: Preferred Language */}
      <div className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-[var(--ink)]">Preferred language</h3>
          <p className="text-xs text-[var(--ink-3)] mt-0.5">
            Controls both the workspace interface and Astra voice recognition.
          </p>
        </div>

        <div className="inline-flex items-center rounded-lg bg-[var(--bg)] border border-[var(--line)] p-1 shrink-0 self-start sm:self-center">
          <button
            type="button"
            onClick={() => setLanguage("en")}
            className={cn(
              "px-3 py-1.5 rounded-md text-xs font-semibold transition-all cursor-pointer inline-flex items-center gap-1.5",
              language === "en"
                ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs border border-[var(--line)]"
                : "text-[var(--ink-3)] hover:text-[var(--ink)] border border-transparent"
            )}
          >
            <FlagUK className="w-3.5 h-2.5" />
            <span>English</span>
          </button>
          <button
            type="button"
            onClick={() => setLanguage("nl")}
            className={cn(
              "px-3 py-1.5 rounded-md text-xs font-semibold transition-all cursor-pointer inline-flex items-center gap-1.5",
              language === "nl"
                ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs border border-[var(--line)]"
                : "text-[var(--ink-3)] hover:text-[var(--ink)] border border-transparent"
            )}
          >
            <FlagNL className="w-3.5 h-2.5" />
            <span>Nederlands</span>
          </button>
        </div>
      </div>

      {/* Row 4: Theme */}
      <div className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-[var(--ink)]">Appearance</h3>
          <p className="text-xs text-[var(--ink-3)] mt-0.5">
            Choose Light, Dark, or follow your operating system setting.
          </p>
        </div>

        <div className="inline-flex items-center rounded-lg bg-[var(--bg)] border border-[var(--line)] p-1 shrink-0 self-start sm:self-center">
          {THEME_OPTIONS.map((opt) => {
            const Icon = opt.icon;
            const selected = themePref === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => setTheme(opt.id)}
                className={cn(
                  "px-3 py-1.5 rounded-md text-xs font-semibold transition-all cursor-pointer inline-flex items-center gap-1.5 whitespace-nowrap",
                  selected
                    ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs border border-[var(--line)]"
                    : "text-[var(--ink-3)] hover:text-[var(--ink)] border border-transparent"
                )}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{opt.label}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
