import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MessageRecipients } from "./MessageRecipients";

const render = (props: React.ComponentProps<typeof MessageRecipients>) =>
  renderToStaticMarkup(React.createElement(MessageRecipients, props));

describe("MessageRecipients", () => {
  it("collapses to the first recipient's name and a count, like Gmail", () => {
    const html = render({ to: ['"Anna de Vries" <anna@x.nl>'], cc: ["b@x.nl", "c@x.nl"] });
    expect(html).toContain("to Anna de Vries");
    expect(html).toContain(", +2");
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("<dl");
  });

  it("opens into From / To / Cc / Subject details", () => {
    const html = render({ from: "Harjot <h@x.nl>", to: ["anna@x.nl"], cc: ["b@x.nl"], subject: "Lease", defaultOpen: true });
    expect(html).toContain("From:");
    expect(html).toContain("To:");
    expect(html).toContain("Cc:");
    expect(html).toContain("Subject:");
    expect(html).toContain("b@x.nl");
  });

  it("renders nothing without recipients or subject", () => {
    expect(render({})).toBe("");
  });
});
