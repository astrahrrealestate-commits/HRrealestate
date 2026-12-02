import { describe, expect, it } from "vitest";
import {
  clearComposerDrafts,
  forgetComposerDraft,
  readComposerDraft,
  saveComposerDraft,
  sweepExpiredComposerDrafts,
} from "./composerDrafts";

class MemoryStorage implements Storage {
  private data = new Map<string, string>();
  get length() {
    return this.data.size;
  }
  clear() {
    this.data.clear();
  }
  getItem(key: string) {
    return this.data.get(key) ?? null;
  }
  key(index: number) {
    return [...this.data.keys()][index] ?? null;
  }
  removeItem(key: string) {
    this.data.delete(key);
  }
  setItem(key: string, value: string) {
    this.data.set(key, value);
  }
  // Object.keys(storage) lists stored keys in a browser
  keysForTest() {
    return [...this.data.keys()];
  }
}

function browserLike(): Storage {
  const inner = new MemoryStorage();
  return new Proxy(inner, {
    ownKeys: () => inner.keysForTest(),
    getOwnPropertyDescriptor: (_t, k) => ({ enumerable: true, configurable: true, value: String(k) }),
    get: (t, k, r) => (typeof (t as never)[k as never] === "function" ? (t as never)[k as never] : Reflect.get(t, k, r)),
  }) as Storage;
}

describe("composerDrafts", () => {
  it("keeps what he typed per thread and gives it back", () => {
    const s = new MemoryStorage();
    saveComposerDraft("case-1", "Beste Anouk, de monteur komt morgen.", s);
    saveComposerDraft("case-2", "Other", s);
    expect(readComposerDraft("case-1", s)).toBe("Beste Anouk, de monteur komt morgen.");
    expect(readComposerDraft("case-3", s)).toBeUndefined();
  });

  it("an emptied box forgets the text, and a confirmed send can forget it", () => {
    const s = new MemoryStorage();
    saveComposerDraft("case-1", "hello", s);
    saveComposerDraft("case-1", "   ", s);
    expect(readComposerDraft("case-1", s)).toBeUndefined();
    saveComposerDraft("case-1", "hello", s);
    forgetComposerDraft("case-1", s);
    expect(readComposerDraft("case-1", s)).toBeUndefined();
  });

  it("drops text older than two weeks and ignores a corrupt entry", () => {
    const s = new MemoryStorage();
    const t0 = Date.UTC(2026, 11, 1);
    saveComposerDraft("case-1", "old", s, t0);
    expect(readComposerDraft("case-1", s, t0 + 13 * 86_400_000)).toBe("old");
    expect(readComposerDraft("case-1", s, t0 + 15 * 86_400_000)).toBeUndefined();
    s.setItem("estateos.composer.v1:case-2", "{not json");
    expect(readComposerDraft("case-2", s)).toBeUndefined();
  });

  it("logout clears every draft and nothing else", () => {
    const s = browserLike();
    saveComposerDraft("case-1", "a", s);
    saveComposerDraft("case-2", "b", s);
    s.setItem("theme", "dark");
    clearComposerDrafts(s);
    expect(readComposerDraft("case-1", s)).toBeUndefined();
    expect(readComposerDraft("case-2", s)).toBeUndefined();
    expect(s.getItem("theme")).toBe("dark");
  });

  it("does nothing, without throwing, when storage is unavailable", () => {
    expect(() => saveComposerDraft("case-1", "a", null)).not.toThrow();
    expect(readComposerDraft("case-1", null)).toBeUndefined();
  });

  it("sweeps entries of threads nobody opens again once they are older than two weeks", () => {
    const s = browserLike();
    const t0 = Date.UTC(2026, 11, 1);
    saveComposerDraft("old", "x", s, t0);
    saveComposerDraft("fresh", "y", s, t0 + 13 * 86_400_000);
    s.setItem("estateos.composer.v1:broken", "{nope");
    s.setItem("theme", "dark");
    sweepExpiredComposerDrafts(s, t0 + 15 * 86_400_000);
    expect(readComposerDraft("old", s, t0)).toBeUndefined();
    expect(readComposerDraft("fresh", s, t0 + 15 * 86_400_000)).toBe("y");
    expect(s.getItem("estateos.composer.v1:broken")).toBeNull();
    expect(s.getItem("theme")).toBe("dark");
  });
});
