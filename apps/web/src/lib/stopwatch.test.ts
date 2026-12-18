import { describe, expect, it } from "vitest";
import { Stopwatch } from "./stopwatch";
import { newKey } from "./ids";

describe("Stopwatch (S1-14)", () => {
  it("esclude il tempo a schermo bloccato", () => {
    let t = 1_000;
    const sw = Stopwatch.start(() => t);
    t += 20_000;
    sw.hide();
    t += 60_000;
    sw.show();
    t += 10_000;
    const { wallMs, activeMs } = sw.read();
    expect(wallMs).toBe(90_000);
    expect(activeMs).toBe(wallMs - 60_000);
  });
});

describe("newKey (S1-12)", () => {
  it("funziona anche senza randomUUID", () => {
    const original = globalThis.crypto.randomUUID;
    Object.defineProperty(globalThis.crypto, "randomUUID", { value: undefined, configurable: true });
    try {
      const k = newKey();
      expect(k).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    } finally {
      Object.defineProperty(globalThis.crypto, "randomUUID", { value: original, configurable: true });
    }
  });
});
