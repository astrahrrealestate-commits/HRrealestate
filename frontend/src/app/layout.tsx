import type { Metadata, Viewport } from "next";
import "./globals.css";
import { SuperAgentProvider } from "@/context/SuperAgentContext";
import { SidebarProvider } from "@/context/SidebarContext";
import { AuthProvider } from "@/context/AuthContext";
import { LanguageProvider } from "@/context/LanguageContext";
import { CommandPaletteProvider } from "@/context/CommandPaletteContext";
import { ComposeProvider } from "@/context/ComposeContext";
import { CommandPalette } from "@/components/layout/CommandPalette";
import { SectionGuard } from "@/components/layout/SectionGuard";
import { AppFrame } from "@/components/layout/AppFrame";
import { ThemeSync } from "@/components/layout/ThemeSync";
import { ApiHealthBanner } from "@/components/ui/ApiHealthBanner";

export const metadata: Metadata = {
  title: "HR Real Estate | AI Property Management",
  description: "Executive property management operating system for Harjot Singh.",
  icons: {
    icon: "/favicon.ico",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="h-full overflow-hidden antialiased">
      <body className="h-dvh overflow-hidden flex flex-col font-sans bg-[var(--bg)] text-[var(--ink)]">
        <LanguageProvider>
          <ThemeSync />
          <AuthProvider>
            <SuperAgentProvider>
              <SidebarProvider>
                <CommandPaletteProvider>
                  <ApiHealthBanner />
                  <ComposeProvider>
                    <AppFrame>
                      <SectionGuard>{children}</SectionGuard>
                    </AppFrame>
                  </ComposeProvider>
                  <CommandPalette />
                </CommandPaletteProvider>
              </SidebarProvider>
            </SuperAgentProvider>
          </AuthProvider>
        </LanguageProvider>
      </body>
    </html>
  );
}
