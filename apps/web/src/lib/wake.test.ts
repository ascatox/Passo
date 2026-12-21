import { describe, expect, it } from "vitest";
import { isWaking, waitUntilReady } from "./wake";

describe("risveglio dello staging (B25)", () => {
  it("502, 503, 504 e rete assente sono un risveglio; 401, 403, 500 no", () => {
    expect([502, 503, 504, undefined].every(isWaking)).toBe(true);
    expect([401, 403, 404, 500].some(isWaking)).toBe(false);
  });

  it("attende finché /readyz risponde 200", async () => {
    const answers = [0, 502, 503, 200];
    let t = 0;
    const ok = await waitUntilReady({
      probe: async () => answers.shift() ?? 200,
      now: () => t,
      sleep: async (ms) => {
        t += ms;
      },
      intervalMs: 3000,
    });
    expect(ok).toBe(true);
    expect(t).toBe(9000);
  });

  it("si arrende dopo il tempo massimo", async () => {
    let t = 0;
    let calls = 0;
    const ok = await waitUntilReady({
      probe: async () => {
        calls += 1;
        return 502;
      },
      now: () => t,
      sleep: async (ms) => {
        t += ms;
      },
      intervalMs: 3000,
      timeoutMs: 30_000,
    });
    expect(ok).toBe(false);
    expect(calls).toBe(11);
  });
});
