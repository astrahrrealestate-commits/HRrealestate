/**
 * One thing at a time. `enter()` is true for the first caller and false for everyone else until it calls `leave()`.
 * A ref-backed gate, not React state: two sends in the same tick (Enter, then a chip) both see the old state, but they
 * cannot both pass this.
 */
export interface Gate {
  enter(): boolean;
  leave(): void;
  readonly busy: boolean;
}

export function createGate(): Gate {
  let busy = false;
  return {
    enter() {
      if (busy) return false;
      busy = true;
      return true;
    },
    leave() {
      busy = false;
    },
    get busy() {
      return busy;
    },
  };
}
