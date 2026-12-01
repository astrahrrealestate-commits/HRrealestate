import type { ActiveDrawerInfo, ActivePageItem } from "@/context/SuperAgentContext";

/** What the Super Agent needs to know about the mail open in the Inbox. */
export interface ThreadContextSource {
  id: string;
  caseId?: string | null;
  approvalId?: string | null;
  senderName: string;
  unitLabel?: string;
  channel: string;
  subject?: string | null;
  latestSnippet?: string;
}

export interface PageContextTarget {
  setCurrentPageName: (name: string) => void;
  setSelectedContext: (label: string) => void;
  setActivePageItem: (item: ActivePageItem | null) => void;
  setActiveDrawerInfo: (info: ActiveDrawerInfo | null) => void;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function pageItem(thread: ThreadContextSource): ActivePageItem {
  const raw = (thread.caseId || (thread.id.startsWith("case-") ? thread.id.replace(/^case-/, "") : "")).trim();
  const isUuid = UUID.test(raw);
  const approval = thread.approvalId;
  const validApproval =
    approval && approval !== thread.id && approval !== `case-${raw}` && UUID.test(approval) ? approval : null;
  return { caseId: isUuid ? raw : null, threadId: !isUuid && thread.id ? thread.id : null, approvalId: validApproval };
}

/** Hands the open mail to the Super Agent; the returned function is the effect cleanup. */
export function bindThreadContext(agent: PageContextTarget, thread: ThreadContextSource | null): () => void {
  agent.setCurrentPageName("Inbox");
  if (thread) {
    agent.setSelectedContext(
      `Thread: ${thread.senderName} (${thread.unitLabel}) [Channel: ${thread.channel}, Subject: ${thread.subject || thread.latestSnippet}]`
    );
    agent.setActivePageItem(pageItem(thread));
    agent.setActiveDrawerInfo({ title: thread.senderName, kind: "Thread" });
  } else {
    agent.setSelectedContext("Omnichannel Inbox (All Communications)");
    agent.setActivePageItem(null);
    agent.setActiveDrawerInfo(null);
  }
  return () => {
    agent.setCurrentPageName(""); // the next page names itself; one that does not must not stay "Inbox"
    agent.setSelectedContext("The whole page");
    agent.setActivePageItem(null);
    agent.setActiveDrawerInfo(null);
  };
}
