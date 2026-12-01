import { describe, expect, it } from "vitest";
import { bindAskAstraContext, clearAskAstraContext, type AskAstraAction } from "./askAstraContext";
import type { PageContextTarget } from "./inboxPageContext";

const CASE = "11111111-2222-3333-4444-555555555555";
const APPROVAL = "99999999-8888-7777-6666-555555555555";

const action: AskAstraAction = {
  category: "maintenance",
  title: "Lekkage Keizersgracht",
  urgency: "high",
  case_id: CASE,
  approval_id: APPROVAL,
  why: "Tenant waits",
  target_url: "/inbox?thread=abc123",
};

function fakeAgent() {
  const state = { page: "x", label: "x", item: "x" as unknown, drawer: "x" as unknown };
  const agent: PageContextTarget = {
    setCurrentPageName: (v) => (state.page = v),
    setSelectedContext: (v) => (state.label = v),
    setActivePageItem: (v) => (state.item = v),
    setActiveDrawerInfo: (v) => (state.drawer = v),
  };
  return { agent, state };
}

describe("askAstraContext", () => {
  it("gives Astra the clicked item's case, thread and approval", () => {
    const { agent, state } = fakeAgent();
    bindAskAstraContext(agent, action);
    expect(state.page).toBe("Dashboard (maintenance)");
    expect(state.item).toEqual({ caseId: CASE, threadId: "abc123", approvalId: APPROVAL });
    expect(state.drawer).toEqual({ title: "Lekkage Keizersgracht", kind: "Mail / Action" });
    expect(state.label).toContain(`case_id: ${CASE}`);
  });

  it("takes no thread from a case link or a link without a query", () => {
    const { agent, state } = fakeAgent();
    bindAskAstraContext(agent, { ...action, target_url: "/inbox?thread=case-1" });
    expect((state.item as { threadId: string | null }).threadId).toBeNull();
    bindAskAstraContext(agent, { ...action, target_url: undefined, case_id: undefined, approval_id: undefined });
    expect(state.item).toEqual({ caseId: null, threadId: null, approvalId: null });
  });

  it("forgets the clicked item when the page is left", () => {
    const { agent, state } = fakeAgent();
    bindAskAstraContext(agent, action);
    clearAskAstraContext(agent);
    expect(state).toEqual({ page: "", label: "The whole page", item: null, drawer: null });
  });
});
