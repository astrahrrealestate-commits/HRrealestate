import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { ComposeWindowState } from "@/lib/composeWindows";
import { ComposeWindow } from "./ComposeWindow";

const noop = () => {};
const render = (win: ComposeWindowState) =>
  renderToStaticMarkup(
    React.createElement(ComposeWindow, { win, onMode: noop, onClose: noop, onToast: noop, suggest: () => [] })
  );

describe("ComposeWindow", () => {
  it("shows To, Cc/Bcc links, Subject, message and Send like Gmail", () => {
    const html = render({ id: "w1", mode: "normal", initial: {} });
    expect(html).toContain("New message");
    expect(html).toContain('aria-label="To"');
    expect(html).toContain(">Cc<");
    expect(html).toContain(">Bcc<");
    expect(html).toContain('placeholder="Subject"');
    expect(html).toContain('aria-label="Message"');
    expect(html).toContain(">Send<");
    expect(html).toContain("Add signature");
  });

  it("prefills an existing draft and opens Cc when it has copies", () => {
    const html = render({
      id: "w2",
      mode: "normal",
      initial: { draftId: "d1", to: "a@x.nl", cc: ["b@x.nl"], subject: "Lease", body: "Hello" },
    });
    expect(html).toContain("a@x.nl");
    expect(html).toContain("b@x.nl");
    expect(html).toContain('aria-label="Cc"');
    expect(html).toContain(">Lease<");
    expect(html).toContain("Hello");
  });

  it("minimized shows only the title bar", () => {
    const html = render({ id: "w3", mode: "minimized", initial: { subject: "Repair" } });
    expect(html).toContain("Repair");
    expect(html).not.toContain('aria-label="Message"');
    expect(html).not.toContain(">Send<");
  });
});
