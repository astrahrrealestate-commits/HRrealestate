import { describe, expect, it } from "vitest";
import { addressIn, computeReplyAllCc, dialogRecipients } from "./emailRecipients";

describe("addressIn", () => {
  it("takes a bare address or the one in trailing brackets", () => {
    expect(addressIn("joost@example.test")).toBe("joost@example.test");
    expect(addressIn("Joost <joost@example.test>")).toBe("joost@example.test");
  });

  it("never lifts an address out of a display name", () => {
    expect(addressIn("jan@echte-huurder.nl (boef@evil.test)")).toBe("");
    expect(addressIn("jan@echte-huurder.nl <boef@evil.test>")).toBe("boef@evil.test");
    expect(addressIn("Joost Bakker")).toBe("");
    expect(addressIn(undefined)).toBe("");
  });
});

describe("dialogRecipients", () => {
  const prefilled = "joost@example.test";

  it("reports the shown address when the owner did not touch it, so the sender can check it", () => {
    expect(dialogRecipients({ prefilled, typed: null, cc: "", bcc: "" })).toEqual({
      recipients: { shownTo: prefilled, cc: [], bcc: [] },
    });
  });

  it("sends whatever the owner typed as the To, even the same address", () => {
    expect(dialogRecipients({ prefilled, typed: prefilled, cc: "", bcc: "" }).recipients?.to).toBe(prefilled);
    const cc = "a@example.test, A@example.test";
    expect(dialogRecipients({ prefilled, typed: " new@example.test ", cc, bcc: "b@example.test" })).toEqual({
      recipients: { to: "new@example.test", cc: ["a@example.test"], bcc: ["b@example.test"] },
    });
  });

  it.each([
    { typed: "", cc: "" },
    { typed: "geen adres", cc: "" },
    { typed: "a@example.test, b@example.test", cc: "" },
    { typed: null, cc: "x@@y" },
  ])("refuses $typed / $cc", ({ typed, cc }) => {
    expect(dialogRecipients({ prefilled, typed, cc, bcc: "" }).error).toBeTruthy();
  });
});

describe("computeReplyAllCc", () => {
  it("keeps other To and Cc addresses while excluding primaryTo, duplicates, and own/plus-tagged mailboxes", () => {
    expect(
      computeReplyAllCc({
        to: ["owner@hrrealestate.nl", "owner+inbox@hrrealestate.nl", "partner@bank.nl"],
        cc: ["Notary <notary@office.nl>", "PARTNER@bank.nl", "tenant@example.nl"],
        primaryTo: "Tenant <tenant@example.nl>",
        ownEmails: ["owner@hrrealestate.nl"],
      })
    ).toEqual(["partner@bank.nl", "notary@office.nl"]);
  });
});
