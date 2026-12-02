"use client";

import React, { createContext, useContext, useState, useEffect, useRef, ReactNode } from "react";
import { useRouter, usePathname } from "next/navigation";
import { apiFetch, BACKEND_BASE_URL, onAccessDenied } from "@/lib/backend";
import { profileKey } from "@/lib/profile";
import { clearComposerDrafts } from "@/lib/composerDrafts";
import { clearViews } from "@/lib/viewCache";

export interface AuthUser {
  email: string;
  name: string;
  role: string;
  company_id?: string;
  /** Section keys this profile may open (every section for a superadmin). */
  sections: string[];
  isAdmin: boolean;
}

interface AuthContextType {
  user: AuthUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  /** Whether the signed-in profile may open a section ("admin" = team management). True while nobody is known
   * (local development without a session, or the API offline): the API refuses what is not allowed. */
  canAccess: (section: string) => boolean;
  /** The Super Agent answers from the whole portfolio, so only a profile that opens every data section may use it
   * (the API enforces the same rule). */
  canUseAgent: boolean;
}

/** Mirrors DATA_SECTION_KEYS in app/api/v1/sections.py: every section except settings. */
const AGENT_SECTIONS = ["dashboard", "inbox", "properties", "tenants", "contacts", "maintenance", "money", "reports"];

const AuthContext = createContext<AuthContextType>({
  user: null,
  isLoading: true,
  isAuthenticated: false,
  logout: async () => {},
  refreshUser: async () => {},
  canAccess: () => true,
  canUseAgent: true,
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  // Set only when the API explicitly answered "not authenticated" (not on a network/offline error, where we don't
  // actually know the auth state and ApiHealthBanner already covers telling the owner the backend is unreachable).
  const [unauthenticated, setUnauthenticated] = useState(false);
  // Whose data the view cache and the mounted pages hold (null until someone is known).
  const knownProfile = useRef<string | null>(null);
  const hasAsked = useRef(false);

  const fetchCurrentUser = async () => {
    try {
      const res = await apiFetch(`${BACKEND_BASE_URL}/api/auth/me`, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "include",
      });

      if (res.ok) {
        const data = await res.json();
        if (data.authenticated && data.email) {
          const next: AuthUser = {
            email: data.email,
            name: data.name || data.email.split("@")[0],
            role: data.role || "manager",
            company_id: data.company_id,
            sections: Array.isArray(data.sections) ? data.sections : [],
            isAdmin: data.is_admin === true,
          };
          const key = profileKey(next);
          if (knownProfile.current !== null && knownProfile.current !== key) {
            // A hard reload: it also drops the pages React keeps mounted, not only the view cache.
            clearViews();
            clearComposerDrafts();
            window.location.reload();
            return;
          }
          knownProfile.current = key;
          setUser(next);
          setUnauthenticated(false);
          return;
        }
      }
      // Only a 401 or "not authenticated" says he is signed out; a 429 or 5xx while re-checking says nothing.
      if (hasAsked.current && !res.ok && res.status !== 401) return;
      clearViews();
      clearComposerDrafts();
      if (knownProfile.current !== null) {
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full load on purpose
        window.location.assign("/login");
        return;
      }
      setUser(null);
      setUnauthenticated(true);
    } catch {
      // Backend offline or network error: unknown auth state, so don't force a redirect to /login over it.
      if (knownProfile.current === null) setUser(null);
    } finally {
      hasAsked.current = true;
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchCurrentUser();
    // Ask again who is signed in when an endpoint refuses, or the tab comes back (another tab may have signed in
    // as someone else): what is cached must never outlive the access it was loaded with.
    let lastCheck = 0;
    const recheck = () => {
      if (Date.now() - lastCheck < 5000) return;
      lastCheck = Date.now();
      void fetchCurrentUser();
    };
    const onVisible = () => {
      if (!document.hidden) recheck();
    };
    const unsubscribe = onAccessDenied(recheck);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      unsubscribe();
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  // The Next.js edge middleware cannot see this session: on the split-host deployment (frontend and backend are
  // sibling hosts behind hrrealestate.nl) the cookie the backend sets is host-only on the backend's own host, so it
  // never reaches a request made to the frontend's host. This client-side check, once /api/auth/me has resolved, is
  // the only place the login/dashboard redirect can actually happen there.
  useEffect(() => {
    if (isLoading) return;
    if (user && pathname === "/login") {
      router.replace("/");
    } else if (unauthenticated && pathname !== "/login") {
      router.replace("/login");
    }
  }, [isLoading, user, unauthenticated, pathname, router]);

  const logout = async () => {
    try {
      await apiFetch(`${BACKEND_BASE_URL}/api/auth/logout`, {
        method: "POST",
        credentials: "include",
      });
    } catch {
      // Ignore network errors on logout
    }
    // Also clear client cookie if possible
    document.cookie = "eo_session=; Path=/; Expires=Thu, 01 Jan 1970 00:00:01 GMT;";
    clearViews();
    clearComposerDrafts();
    // A full load, so nothing still in flight or kept mounted can show this person's data again.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full load on purpose
    window.location.assign("/login");
  };

  const canAccess = (section: string) => {
    if (isLoading) return false; // never flash a restricted person's nav while their profile loads
    if (!user) return true;
    if (section === "admin") return user.isAdmin;
    return user.isAdmin || user.sections.includes(section);
  };

  const canUseAgent = !user || user.isAdmin || AGENT_SECTIONS.every((section) => user.sections.includes(section));

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: !!user,
        logout,
        refreshUser: fetchCurrentUser,
        canAccess,
        canUseAgent,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
