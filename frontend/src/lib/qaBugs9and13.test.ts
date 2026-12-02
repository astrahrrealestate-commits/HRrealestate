import { describe, expect, it } from "vitest";
import { replyTicket } from "./replyTicket";
import { createGate } from "./singleFlight";

/** What the send button does around the gate: the first send runs, a second while it runs does nothing. */
function sender() {
  const gate = createGate();
  const ran: string[] = [];
  let release: () => void = () => {};
  const send = async (text: string): Promise<boolean> => {
    if (!gate.enter()) return false;
    try {
      ran.push(text);
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      return true;
    } finally {
      gate.leave();
    }
  };
  return { gate, ran, send, finish: () => release() };
}

describe("Bug 9: a second message while one is running", () => {
  it("runs the first send and ignores an Enter and a suggestion chip fired in the same tick", async () => {
    const s = sender();
    const results = [s.send("first"), s.send("enter again"), s.send("chip")];
    expect(s.ran).toEqual(["first"]);
    expect(await Promise.all([results[1], results[2]])).toEqual([false, false]);
    s.finish();
    expect(await results[0]).toBe(true);
  });

  it("lets the next message through once the first has finished, and not before", async () => {
    const s = sender();
    const first = s.send("first");
    expect(s.gate.busy).toBe(true);
    s.finish();
    await first;
    expect(s.gate.busy).toBe(false);
    const second = s.send("second");
    expect(s.ran).toEqual(["first", "second"]);
    s.finish();
    await second;
  });

  it("frees the gate when the request throws, so one failure does not lock the chat", async () => {
    const gate = createGate();
    const failing = async () => {
      if (!gate.enter()) return;
      try {
        throw new Error("network");
      } finally {
        gate.leave();
      }
    };
    await expect(failing()).rejects.toThrow("network");
    expect(gate.enter()).toBe(true);
  });
});

describe("Bug 13: an email address is never the tenant's phone number", () => {
  const ticket = { tenantName: "Anouk Visser", tenantPhone: "+31611111111", tenantDraft: "", contractorName: "Bouw BV" };

  it("leaves the phone empty for a sender who wrote from an email address, even with stray spaces", () => {
    for (const contact of ["jan@example.test", "  jan@example.test  "]) {
      const shown = replyTicket(ticket, { senderName: "Jan de Vries", senderContact: contact });
      expect(shown.tenantPhone).toBe("");
    }
  });

  it("keeps the number the ticket already had when the same tenant writes from an email address", () => {
    const shown = replyTicket(ticket, { senderName: "Anouk Visser", senderContact: "anouk@example.test" });
    expect(shown.tenantPhone).toBe("+31611111111");
    expect(shown.tenantPhone).not.toContain("@");
  });

  it("shows a WhatsApp number as the phone", () => {
    const shown = replyTicket(ticket, { senderName: "Jan de Vries", senderContact: "+31 6 12345678" });
    expect(shown.tenantPhone).toBe("+31 6 12345678");
  });
});
