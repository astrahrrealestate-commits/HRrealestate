import { describe, expect, it } from "vitest";
import { sendOutcome, waitForDelivery, type Delivery } from "./delivery";

const answers = (...states: (Delivery | null)[]) => {
  let calls = 0;
  const read = async () => states[Math.min(calls++, states.length - 1)];
  return { read, calls: () => calls };
};
const noPause = async () => {};
const queued: Delivery = { state: "queued", reason: null, target: null };

describe("waitForDelivery", () => {
  it("waits until the sender reports", async () => {
    const sent: Delivery = { state: "sent", reason: null, target: "a@example.test" };
    const source = answers(queued, queued, sent);
    expect(await waitForDelivery(source.read, noPause, 10)).toEqual(sent);
    expect(source.calls()).toBe(3);
  });

  it("returns a block at once, with its reason", async () => {
    const blocked: Delivery = { state: "blocked", reason: "no contact", target: null };
    expect(await waitForDelivery(answers(blocked).read, noPause, 10)).toEqual(blocked);
  });

  it("never claims sent when nothing is reported or the status cannot be read", async () => {
    expect((await waitForDelivery(answers(queued).read, noPause, 3)).state).toBe("queued");
    expect((await waitForDelivery(answers(null).read, noPause, 3)).state).toBe("queued");
  });
});

describe("sendOutcome", () => {
  const delivered = (state: Delivery["state"], reason: string | null = null) => ({ state, reason, target: null });
  const approved = { ok: true, status: "approved", deliveryMode: "send" as const, message: "Queued." };

  it("says sent only when the sender says sent", () => {
    expect(sendOutcome({ ...approved, delivered: delivered("sent") }).kind).toBe("sent");
    expect(sendOutcome({ ...approved, delivered: delivered("queued") }).kind).toBe("queued");
    expect(sendOutcome(approved).kind).toBe("queued");
    expect(sendOutcome({ ...approved, delivered: delivered("to_owner") }).kind).toBe("to_owner");
  });

  it.each(["held", "already_decided", "rejected"])("a %s answer is not a send", (status) => {
    expect(sendOutcome({ ok: status === "already_decided", status, message: "Nope." })).toEqual({
      kind: "refused",
      message: "Nope.",
    });
  });

  it("says a draft is saved only when the sender saved it", () => {
    const draft = { ...approved, deliveryMode: "draft" as const };
    expect(sendOutcome({ ...draft, delivered: delivered("sent") }).kind).toBe("draft_saved");
    expect(sendOutcome({ ...draft, delivered: delivered("queued") }).kind).toBe("queued");
    expect(sendOutcome({ ...draft, delivered: delivered("blocked", "no") }).kind).toBe("refused");
  });

  it("never tells him to redo a send that may have arrived", () => {
    const failed = (reason: string, state: Delivery["state"] = "failed") =>
      sendOutcome({ ok: false, status: "rejected", message: reason, delivered: delivered(state, reason) });
    for (const reason of ["may have been delivered: timeout", "delivery status unknown: check"]) {
      expect(failed(reason).message).toContain("Check the Gmail thread before sending again");
      expect(failed(reason).message).not.toContain("new draft");
    }
    expect(failed("no contact", "blocked").message).toContain("Ask for a new draft");
  });
});
