import { describe, expect, it } from "vitest";
import {
  addAddresses,
  formatForwardedBlock,
  forwardSubject,
  hasReplyAll,
  readRecipientFields,
  replySubject,
  toggleReplyAll,
} from "./recipientFields";

describe("addAddresses", () => {
  it("splits pasted text on commas, semicolons, spaces and new lines", () => {
    expect(addAddresses([], "a@x.nl, b@x.nl;c@x.nl\nd@x.nl  e@x.nl")).toEqual([
      "a@x.nl",
      "b@x.nl",
      "c@x.nl",
      "d@x.nl",
      "e@x.nl",
    ]);
  });

  it("keeps the first spelling of an address already in the field", () => {
    expect(addAddresses(["Jan@X.nl"], "jan@x.nl, piet@x.nl")).toEqual(["Jan@X.nl", "piet@x.nl"]);
  });

  it("keeps a mistyped entry so the owner sees it and can fix it", () => {
    expect(addAddresses([], "not-an-address")).toEqual(["not-an-address"]);
  });

  it("ignores empty input", () => {
    expect(addAddresses(["a@x.nl"], "  ,; ")).toEqual(["a@x.nl"]);
  });
});

describe("reply all", () => {
  const replyAll = ["b@x.nl", "c@x.nl"];

  it("is on only when every reply-all address is in Cc", () => {
    expect(hasReplyAll(["B@x.nl", "c@x.nl"], replyAll)).toBe(true);
    expect(hasReplyAll(["b@x.nl"], replyAll)).toBe(false);
    expect(hasReplyAll([], [])).toBe(false);
  });

  it("adds the missing addresses, keeping what he typed", () => {
    expect(toggleReplyAll(["own@x.nl", "b@x.nl"], replyAll)).toEqual(["own@x.nl", "b@x.nl", "c@x.nl"]);
  });

  it("removes only the reply-all addresses when it was on", () => {
    expect(toggleReplyAll(["own@x.nl", "b@x.nl", "C@x.nl"], replyAll)).toEqual(["own@x.nl"]);
  });
});

describe("replySubject", () => {
  it("prefixes Re: once", () => {
    expect(replySubject("Lekkage")).toBe("Re: Lekkage");
    expect(replySubject("RE: Lekkage")).toBe("RE: Lekkage");
    expect(replySubject("re:Lekkage")).toBe("re:Lekkage");
  });

  it("is empty without a subject", () => {
    expect(replySubject(undefined)).toBe("");
    expect(replySubject("   ")).toBe("");
  });
});

describe("readRecipientFields", () => {
  const prefilled = "anna@x.nl";

  it("reports the To he saw and left alone, so the sender can refuse a different one (ADR 0022)", () => {
    expect(readRecipientFields({ prefilled, typedTo: null, cc: ["b@x.nl"], bcc: [] })).toEqual({
      recipients: { shownTo: prefilled, cc: ["b@x.nl"], bcc: [] },
    });
  });

  it("sends a To he edited as his own choice", () => {
    expect(readRecipientFields({ prefilled, typedTo: "new@x.nl", cc: [], bcc: [] }).recipients?.to).toBe("new@x.nl");
  });

  it("refuses an empty To or a mistyped copy address", () => {
    expect(readRecipientFields({ prefilled: "", typedTo: null, cc: [], bcc: [] }).error).toBe(
      "Enter who this email goes to."
    );
    expect(readRecipientFields({ prefilled, typedTo: null, cc: ["oops"], bcc: [] }).error).toBe(
      "Invalid email address: oops"
    );
  });
});

describe("forwardSubject", () => {
  it("strips Re: and prefixes Fwd: once", () => {
    expect(forwardSubject("Bathroom leak")).toBe("Fwd: Bathroom leak");
    expect(forwardSubject("Re: Re: Bathroom leak")).toBe("Fwd: Bathroom leak");
    expect(forwardSubject("Fwd: Bathroom leak")).toBe("Fwd: Bathroom leak");
    expect(forwardSubject("   ")).toBe("Fwd:");
  });
});

describe("formatForwardedBlock", () => {
  it("formats a Gmail-style forwarded header and body", () => {
    const out = formatForwardedBlock({
      senderName: "A. Jansen",
      senderContact: "a.jansen@gmail.com",
      sentAt: "2026-12-05T09:00:00Z",
      subject: "Bathroom leak",
      to: ["beheer@hrrealestate.nl"],
      cc: ["partner@hrrealestate.nl"],
      body: "Water dripping from ceiling.",
    });
    expect(out).toContain("---------- Forwarded message ---------");
    expect(out).toContain("From: A. Jansen <a.jansen@gmail.com>");
    expect(out).toContain("Subject: Bathroom leak");
    expect(out).toContain("To: beheer@hrrealestate.nl");
    expect(out).toContain("Cc: partner@hrrealestate.nl");
    expect(out).toContain("Water dripping from ceiling.");
  });
});
