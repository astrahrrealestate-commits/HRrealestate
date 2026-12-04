export interface SettingItem {
  id: string;
  title: string;
  description: string;
  valueType: "toggle" | "select" | "text";
  currentValue: string | boolean;
  options?: string[];
}

export interface SettingGroup {
  id: string;
  title: string;
  description: string;
  settings: SettingItem[];
}

export const SETTING_GROUPS: SettingGroup[] = [
  {
    id: "profile",
    title: "Profile & Appearance",
    description: "Display name, profile picture, preferred language, and workspace theme.",
    settings: [],
  },
  {
    id: "governance",
    title: "Safety & AI Rules",
    description: "Outbound sending pause controls and AI standing instructions.",
    settings: [],
  },
  {
    id: "knowledge",
    title: "Knowledge Base",
    description: "Writing persona, tone guidelines, and uploaded property documents.",
    settings: [],
  },
  {
    id: "connections",
    title: "Connections",
    description: "Gmail, Google Calendar, Google Drive, WhatsApp Business, and BRIXX sync.",
    settings: [],
  },
];
