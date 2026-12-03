import { afterEach, describe, expect, it, vi } from "vitest";
import { askAgent, type ConversationDetailResponse } from "./api";
import { answerOfTurn, recoverAnswer } from "./askRecovery";

const turn = (id: string, sender: "user" | "assistant", text: string) => ({ id, sender, text, timestamp: "10:00" });

const detail = (turns: ConversationDetailResponse["turns"]): ConversationDetailResponse => ({
  id: "c1",
  title: "Boiler",
  pinned: false,
  last_turn_at: "2026-12-03T10:00:00Z",
  focus_state: {},
  turns,
});

const finished = detail([
  turn("old", "user", "q"),
  turn("old-a", "assistant", "old answer"),
  turn("t1", "user", "q"),
  turn("a1", "assistant", "the boiler is fixed"),
]);

describe("answerOfTurn", () => {
  it("returns this answer turn, not an earlier answer to the same words", () => {
    const found = answerOfTurn(finished, "a1");
    expect(found?.answer).toBe("the boiler is fixed");
    expect(found?.conversation_id).toBe("c1");
  });

  it("returns nothing while the turn is not stored yet", () => {
    expect(answerOfTurn(detail([]), "a1")).toBeNull();
    expect(answerOfTurn(detail([turn("t1", "user", "q")]), "a1")).toBeNull();
  });

  it("is not fooled by another turn that finished between the question and its answer", () => {
    const mixed = detail([
      turn("tz", "user", "z"),
      turn("t1", "user", "q"),
      turn("az", "assistant", "the other answer"),
      turn("a1", "assistant", "mine"),
    ]);
    expect(answerOfTurn(mixed, "a1")?.answer).toBe("mine");
  });
});

describe("recoverAnswer", () => {
  const accepted = { conversationId: "c1", turnId: "a1" };

  it("keeps looking until the finished answer is there", async () => {
    const load = vi.fn().mockResolvedValueOnce(null).mockResolvedValueOnce(detail([])).mockResolvedValue(finished);
    const found = await recoverAnswer(accepted, load, { wait: async () => {} });
    expect(found?.answer).toBe("the boiler is fixed");
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("gives up after its window", async () => {
    const load = vi.fn().mockResolvedValue(detail([]));
    expect(await recoverAnswer(accepted, load, { wait: async () => {}, intervalMs: 10, windowMs: 30 })).toBeNull();
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("stops at once when the owner cancels", async () => {
    const controller = new AbortController();
    controller.abort();
    const load = vi.fn();
    expect(await recoverAnswer(accepted, load, { wait: async () => {}, signal: controller.signal })).toBeNull();
    expect(load).not.toHaveBeenCalled();
  });
});

describe("askAgent when the stream drops", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  const accepted = 'event: status\ndata: {"stage":"accepted","conversation_id":"c1","turn_id":"a1"}\n\n';

  function stubFetch(stream: () => Response) {
    const fetchMock = vi.fn(async (url: string) =>
      String(url).includes("/conversations/") ? Response.json(finished) : stream()
    );
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  const sse = (body: ReadableStream | string) =>
    new Response(body, { headers: { "Content-Type": "text/event-stream" } });

  it("shows the answer the server finished instead of calling the server unreachable", async () => {
    vi.useFakeTimers();
    stubFetch(() => {
      let sent = false;
      return sse(
        new ReadableStream({
          pull(controller) {
            if (sent) return controller.error(new TypeError("network error"));
            sent = true;
            controller.enqueue(new TextEncoder().encode(accepted));
          },
        })
      );
    });
    const pending = askAgent("q");
    await vi.runAllTimersAsync();
    expect((await pending).answer).toBe("the boiler is fixed");
  });

  it("recovers too when the stream simply ends without a result", async () => {
    vi.useFakeTimers();
    stubFetch(() => sse(accepted));
    const pending = askAgent("q");
    await vi.runAllTimersAsync();
    expect((await pending).answer).toBe("the boiler is fixed");
  });

  it("reads the answer back when its own time limit ends the stream", async () => {
    vi.useFakeTimers();
    stubFetch(() => {
      let sent = false;
      return sse(
        new ReadableStream({
          pull(controller) {
            if (sent) return controller.error(new DOMException("Timed out", "TimeoutError"));
            sent = true;
            controller.enqueue(new TextEncoder().encode(accepted));
          },
        })
      );
    });
    const pending = askAgent("q");
    await vi.runAllTimersAsync();
    expect((await pending).answer).toBe("the boiler is fixed");
  });

  it("keeps the conversation when the answer never arrives, so the chat is not orphaned", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => (String(url).includes("/conversations/") ? Response.json(detail([])) : sse(accepted)))
    );
    const pending = askAgent("q");
    await vi.runAllTimersAsync();
    expect((await pending).conversation_id).toBe("c1");
  });

  it("says plainly that the server could not be reached when nothing was accepted", async () => {
    stubFetch(() => {
      throw new TypeError("Failed to fetch");
    });
    const result = await askAgent("q");
    expect(result.debugInfo?.pipeline_stage).toBe("network_error");
    expect(result.answer).toMatch(/restarting or deploying/);
  });
});
