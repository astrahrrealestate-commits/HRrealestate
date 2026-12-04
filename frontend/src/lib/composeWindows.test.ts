import { describe, expect, it } from "vitest";
import {
  addWindow,
  canAutosave,
  matchContacts,
  MAX_COMPOSE_WINDOWS,
  type ComposeWindowState,
} from "./composeWindows";

const win = (id: string, extra: Partial<ComposeWindowState> = {}): ComposeWindowState => ({
  id,
  mode: "normal",
  initial: {},
  ...extra,
});

describe("addWindow", () => {
  it("opens a new window and minimizes the others, like Gmail", () => {
    const next = addWindow([win("a")], win("b"));
    expect(next.map((w) => [w.id, w.mode])).toEqual([
      ["a", "minimized"],
      ["b", "normal"],
    ]);
  });

  it("brings an already open draft forward instead of opening it twice", () => {
    const open = [win("a", { initial: { draftId: "d1" }, mode: "minimized" }), win("b")];
    const next = addWindow(open, win("c", { initial: { draftId: "d1" } }));
    expect(next).toHaveLength(2);
    expect(next.find((w) => w.id === "a")?.mode).toBe("normal");
  });

  it(`keeps at most ${MAX_COMPOSE_WINDOWS} windows, dropping the oldest`, () => {
    let list: ComposeWindowState[] = [];
    for (const id of ["a", "b", "c", "d"]) list = addWindow(list, win(id));
    expect(list.map((w) => w.id)).toEqual(["b", "c", "d"].slice(-MAX_COMPOSE_WINDOWS));
  });
});

describe("canAutosave", () => {
  it("needs one valid To and some text, as the Drafts API does", () => {
    expect(canAutosave({ to: "anna@x.nl", body: "Hoi" })).toBe(true);
    expect(canAutosave({ to: "", body: "Hoi" })).toBe(false);
    expect(canAutosave({ to: "anna", body: "Hoi" })).toBe(false);
    expect(canAutosave({ to: "anna@x.nl", body: "   " })).toBe(false);
  });
});

describe("matchContacts", () => {
  const contacts = [
    { name: "Anna de Vries", email: "anna@x.nl", unit: "A1" },
    { name: "Bram Jansen", email: "bram@y.nl" },
    { name: "No Mail", email: "" },
  ];

  it("finds contacts by name or address, case-insensitive, only those with an email", () => {
    expect(matchContacts(contacts, "ANN").map((c) => c.email)).toEqual(["anna@x.nl"]);
    expect(matchContacts(contacts, "y.nl").map((c) => c.email)).toEqual(["bram@y.nl"]);
    expect(matchContacts(contacts, "no")).toEqual([]);
  });

  it("leaves out addresses already chosen and needs at least one character", () => {
    expect(matchContacts(contacts, "a", ["anna@x.nl"]).map((c) => c.email)).toEqual(["bram@y.nl"]);
    expect(matchContacts(contacts, " ")).toEqual([]);
  });
});
