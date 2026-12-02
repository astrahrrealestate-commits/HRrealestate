import { afterEach, describe, expect, it, vi } from "vitest";
import { commitEnhancedDraft, enhanceThreadDraft, undoEnhancedDraft } from "./api";

describe("enhanceThreadDraft", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("posts instruction and current_text to the thread enhance endpoint", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          ok: true,
          draftText: "Beste Jan, ik stuur vandaag een monteur.",
          variants: [
            "Beste Jan, ik stuur vandaag een monteur.",
            "Beste Jan, we plannen de monteur zo snel mogelijk in.",
          ],
          commitments: ["Send technician today"],
          sourcesUsed: ["Doc: Huurcontract"],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await enhanceThreadDraft("case-123", {
      instruction: "Shorter",
      current_text: "Beste Jan, dank voor uw mail.",
      preview: true,
    });

    expect(res.ok).toBe(true);
    expect(res.variants).toHaveLength(2);
    expect(res.sourcesUsed).toEqual(["Doc: Huurcontract"]);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).toContain("/api/inbox/threads/case-123/enhance");
    expect((init as RequestInit).method).toBe("POST");
    expect(JSON.parse(String((init as RequestInit).body))).toMatchObject({ preview: true });
  });

  it("commits and undoes enhanced drafts cleanly", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true, draftText: "Kept.", variants: ["Kept."], commitments: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true, draftText: "Orig.", variants: ["Orig."], commitments: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    const kept = await commitEnhancedDraft("case-123", { variants: ["Kept."], commitments: [] });
    expect(kept.ok).toBe(true);
    const undone = await undoEnhancedDraft("case-123");
    expect(undone.ok).toBe(true);
    expect(undone.draftText).toBe("Orig.");
    expect(String(fetchSpy.mock.calls[0][0])).toContain("/enhance/commit");
    expect(String(fetchSpy.mock.calls[1][0])).toContain("/enhance/undo");
  });

  it("returns problem detail on validation error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ detail: "Message has not finished analysis yet." }), {
        status: 422,
        headers: { "Content-Type": "application/json" },
      })
    );

    const res = await enhanceThreadDraft("case-123", {
      instruction: "Add clause",
      current_text: "Hi",
    });

    expect(res.ok).toBe(false);
    expect(res.problem).toBe("Message has not finished analysis yet.");
  });
});
