import type { PageContextTarget } from "./inboxPageContext";

/** The part of a dashboard action that Astra needs when the owner asks about it. */
export interface AskAstraAction {
  category: string;
  title: string;
  urgency: string;
  why?: string | null;
  case_id?: string | null;
  approval_id?: string | null;
  target_url?: string | null;
}

function threadOf(targetUrl: string | null | undefined): string | null {
  if (!targetUrl?.includes("?")) return null;
  const thread = new URLSearchParams(targetUrl.split("?")[1]).get("thread");
  return thread && !thread.startsWith("case-") ? thread : null;
}

/** Hands the clicked dashboard item to the Super Agent. */
export function bindAskAstraContext(agent: PageContextTarget, action: AskAstraAction): void {
  agent.setCurrentPageName(`Dashboard (${action.category})`);
  agent.setActiveDrawerInfo({ title: action.title, kind: "Mail / Action" });
  agent.setSelectedContext(
    `Page: Dashboard (${action.category} tab) | Item: ${action.title} | Urgency: ${action.urgency}${action.case_id ? ` | case_id: ${action.case_id}` : ""}${action.why ? ` | Details: ${action.why}` : ""}${action.target_url ? ` | Link: ${action.target_url}` : ""}`
  );
  agent.setActivePageItem({
    caseId: action.case_id || null,
    threadId: threadOf(action.target_url),
    approvalId: action.approval_id || null,
  });
}

/** Forgets the clicked item; run when the page is left, so the next page does not ask about it. */
export function clearAskAstraContext(agent: PageContextTarget): void {
  agent.setCurrentPageName(""); // the next page names itself
  agent.setSelectedContext("The whole page");
  agent.setActivePageItem(null);
  agent.setActiveDrawerInfo(null);
}
