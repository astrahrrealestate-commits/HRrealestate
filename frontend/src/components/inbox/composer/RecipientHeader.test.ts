import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Composer } from "@/components/inbox/Composer";
import { SendConfirmModal } from "@/components/common/SendConfirmModal";
import { LanguageProvider } from "@/context/LanguageContext";
import type { ComposerProps } from "./types";

const render = (props: ComposerProps) =>
  renderToStaticMarkup(React.createElement(LanguageProvider, null, React.createElement(Composer, props)));

describe("reply box recipient header", () => {
  it("shows who an email reply goes to, by name and address, before he sends", () => {
    const html = render({
      threadKey: "t-1",
      channel: "gmail",
      recipientName: "Anna de Vries",
      recipientEmail: "anna@example.nl",
      subject: "Lekkage",
    });
    expect(html).toContain('aria-label="Edit recipients"');
    expect(html).toContain("Anna de Vries");
    expect(html).toContain("&lt;anna@example.nl&gt;");
  });

  it("starts Reply all with the message's other addresses in Cc", () => {
    const html = render({
      threadKey: "t-2",
      channel: "gmail",
      recipientEmail: "anna@example.nl",
      replyAllCc: ["b@example.nl", "c@example.nl"],
      initialReplyAll: true,
    });
    expect(html).toContain("b@example.nl");
    expect(html).toContain("+1");
    expect(html).toContain('aria-pressed="true"');
  });

  it("offers Reply all, off, when the message had other addresses", () => {
    const html = render({
      threadKey: "t-3",
      channel: "gmail",
      recipientEmail: "anna@example.nl",
      replyAllCc: ["b@example.nl"],
    });
    expect(html).toContain('aria-pressed="false"');
    expect(html).toContain("Reply all (+1)");
  });

  it("asks for a recipient when the thread has no address", () => {
    expect(render({ threadKey: "t-4", channel: "gmail" })).toContain("Add a recipient");
  });

  it("shows the WhatsApp number read-only, with no address fields", () => {
    const html = render({ threadKey: "t-5", channel: "whatsapp", recipientName: "Jan", recipientPhone: "0612345678" });
    expect(html).toContain("0612345678");
    expect(html).not.toContain('aria-label="Edit recipients"');
  });
});

describe("send confirmation with recipients chosen in the reply box", () => {
  it("shows them read-only instead of editable fields", () => {
    const html = renderToStaticMarkup(
      React.createElement(SendConfirmModal, {
        isOpen: true,
        channel: "gmail",
        recipient: "Anna",
        body: "Beste Anna",
        lockedRecipients: { shownTo: "anna@example.nl", cc: ["b@example.nl"], bcc: [] },
        onConfirm: () => {},
        onCancel: () => {},
      })
    );
    expect(html).toContain("anna@example.nl");
    expect(html).toContain("b@example.nl");
    expect(html).not.toContain("<input");
    expect(html).not.toContain(">Bcc<");
  });
});
