import { describe, expect, it } from "vitest";
import { createGate } from "./singleFlight";

describe("createGate", () => {
  it("lets one caller in until it leaves", () => {
    const gate = createGate();
    expect(gate.enter()).toBe(true);
    expect(gate.enter()).toBe(false);
    expect(gate.busy).toBe(true);
    gate.leave();
    expect(gate.busy).toBe(false);
    expect(gate.enter()).toBe(true);
  });
});
