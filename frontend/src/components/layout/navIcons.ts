import type React from "react";
import {
  BookOpen,
  Building,
  Building2,
  CircleDollarSign,
  Contact,
  FileEdit,
  Home,
  Inbox,
  Mail,
  MessageCircle,
  Send,
  Settings,
  ShieldAlert,
  Users,
  Wrench,
} from "lucide-react";
import type { NavIconKey } from "@/lib/navigation";

export const NAV_ICON_MAP: Record<NavIconKey, React.ElementType> = {
  dashboard: Home,
  emails: Mail,
  inbox: Inbox,
  sent: Send,
  drafts: FileEdit,
  spam: ShieldAlert,
  chats: MessageCircle,
  properties_management: Building,
  properties: Building2,
  tenants: Users,
  contacts: Contact,
  maintenance: Wrench,
  money: CircleDollarSign,
  knowledge: BookOpen,
  settings: Settings,
};
