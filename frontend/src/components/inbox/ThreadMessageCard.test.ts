import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ThreadMessageCard } from "./ThreadMessageCard";

describe("ThreadMessageCard top NL/EN translation switch", () => {
  it("renders the NL/EN switch at the top of a WhatsApp message and omits the bottom Hide English toggle", () => {
    const html = renderToStaticMarkup(
      React.createElement(ThreadMessageCard, {
        msg: {
          id: "m1",
          sender: "tenant",
          senderName: "Sanne de Vries",
          senderContact: "+31655500101",
          sentAt: "2026-12-05T17:55:00Z",
          timeFormatted: "17:55",
          body: "Goedemorgen, de verwarming in de woonkamer doet het niet meer.",
          bodyEnglish: "Good morning, the heating in the living room is dead.",
          language: "nl",
          channel: "whatsapp",
        },
        prevMsg: null,
        index: 0,
        threadSenderName: "Sanne de Vries",
        currentDayLabel: "Today",
        displayTime: "17:55",
        canCollapse: true,
        onCollapse: () => {},
        renderAttachments: () => null,
        onReply: () => {},
        onForward: () => {},
      })
    );
    expect(html).toContain('aria-label="Message language"');
    expect(html).toContain('aria-label="Collapse message"');
    expect(html).toContain(">NL<");
    expect(html).toContain(">EN<");
    expect(html).toContain("17:55");
    expect(html).toContain("border-b border-[var(--line)]");
    expect(html).toContain("Goedemorgen, de verwarming in de woonkamer doet het niet meer.");
    expect(html).not.toContain("Collapse Sanne");
    expect(html).not.toContain("Hide English");
    expect(html).not.toContain("Show English translation");
  });

  it("renders the NL/EN switch in the header of a Gmail message alongside Forward", () => {
    const html = renderToStaticMarkup(
      React.createElement(ThreadMessageCard, {
        msg: {
          id: "m2",
          sender: "tenant",
          senderName: "A. Jansen",
          senderContact: "a.jansen@gmail.com",
          sentAt: "2026-12-05T09:00:00Z",
          timeFormatted: "09:00",
          body: "Er lekt water uit het plafond.",
          bodyEnglish: "Water is leaking from the ceiling.",
          language: "nl",
          channel: "gmail",
          subject: "Lekkage",
          to: ["beheer@hrrealestate.nl"],
        },
        prevMsg: null,
        index: 0,
        threadSenderName: "A. Jansen",
        currentDayLabel: "Today",
        displayTime: "09:00",
        renderAttachments: () => null,
        onReply: () => {},
        onForward: () => {},
      })
    );
    expect(html).toContain('aria-label="Message language"');
    expect(html).toContain("Forward");
    expect(html).not.toContain("Hide English");
  });
});
