import { describe, expect, it } from "vitest";
import { bindThreadContext, type PageContextTarget, type ThreadContextSource } from "./inboxPageContext";

const CASE = "11111111-2222-3333-4444-555555555555";
const APPROVAL = "99999999-8888-7777-6666-555555555555";

const thread: ThreadContextSource = {
  id: `case-${CASE}`,
  caseId: CASE,
  approvalId: APPROVAL,
  senderName: "Sanne de Vries",
  unitLabel: "A-12",
  channel: "gmail",
  subject: "Lekkage",
  latestSnippet: "Er lekt water",
};

function fakeAgent() {
  const state = { page: "", label: "", item: null as unknown, drawer: null as unknown };
  const agent: PageContextTarget = {
    setCurrentPageName: (v) => (state.page = v),
    setSelectedContext: (v) => (state.label = v),
    setActivePageItem: (v) => (state.item = v),
    setActiveDrawerInfo: (v) => (state.drawer = v),
  };
  return { agent, state };
}

describe("bindThreadContext", () => {
  it("gives the Super Agent the open mail's case and approval", () => {
    const { agent, state } = fakeAgent();
    bindThreadContext(agent, thread);
    expect(state.item).toEqual({ caseId: CASE, threadId: null, approvalId: APPROVAL });
    expect(state.label).toBe("Thread: Sanne de Vries (A-12) [Channel: gmail, Subject: Lekkage]");
    expect(state.drawer).toEqual({ title: "Sanne de Vries", kind: "Thread" });
  });

  it("forgets the open mail when the inbox is left", () => {
    const { agent, state } = fakeAgent();
    const leave = bindThreadContext(agent, thread);
    leave();
    expect(state.item).toBeNull();
    expect(state.drawer).toBeNull();
    expect(state.label).toBe("The whole page");
    expect(state.page).toBe("");
  });

  it("holds no item when no mail is open", () => {
    const { agent, state } = fakeAgent();
    bindThreadContext(agent, null);
    expect(state.item).toBeNull();
    expect(state.label).toBe("Omnichannel Inbox (All Communications)");
  });
});
