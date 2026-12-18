import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryStore } from "./offline";
import { flush, newer, record } from "./studySync";

vi.mock("../api/auth", () => ({ accessToken: async () => "t", sessionRejected: () => undefined }));

function respond(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => vi.unstubAllGlobals());

describe("coda degli eventi di sessione", () => {
  it("resta in coda senza rete e parte, nello stesso ordine, quando la rete torna", async () => {
    const store = new MemoryStore();
    await record("u1", "s1", { type: "STEP_DONE", stepId: "dati" }, store, new Date("2026-12-17T14:01:00Z"));
    await record("u1", "s1", { type: "PAUSE", reason: "USER" }, store, new Date("2026-12-17T14:02:00Z"));
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    const off = await flush("u1", { store });
    expect(off).toMatchObject({ offline: true, pending: 2 });

    const sent: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
      sent.push(JSON.parse(String(init.body)));
      return respond(200, { accepted: 2, duplicates: 0, ignored: 0, session: { id: "s1", state: "PAUSED" } });
    }));
    const on = await flush("u1", { store });
    expect(on).toMatchObject({ offline: false, pending: 0 });
    expect((sent[0] as { events: { seq: number; type: string }[] }).events.map((e) => [e.seq, e.type]))
      .toEqual([[1, "STEP_DONE"], [2, "PAUSE"]]);
    expect(await store.get("session:u1")).toMatchObject({ id: "s1", state: "PAUSED" });
  });

  it("scarta gli eventi rifiutati in modo definitivo, tiene quelli di altri utenti", async () => {
    const store = new MemoryStore();
    await record("u1", "s1", { type: "HEARTBEAT" }, store);
    await record("u2", "s9", { type: "HEARTBEAT" }, store);
    vi.stubGlobal("fetch", vi.fn(async () => respond(404, { status: 404, code: "NOT_FOUND", title: "x" })));
    expect(await flush("u1", { store })).toMatchObject({ offline: false, pending: 0 });
    expect(await store.queued("u2")).toHaveLength(1);
  });
});

describe("quale vista della sessione è più recente", () => {
  const v = (revision: number, events: number) => ({ revision, events }) as never;
  it("una revisione più alta vince anche con meno eventi (fonte eliminata)", () => {
    expect(newer(v(2, 5), v(1, 7))).toBe(true);
    expect(newer(v(1, 9), v(2, 5))).toBe(false);
  });
  it("a parità di revisione contano gli eventi", () => {
    expect(newer(v(0, 6), v(0, 5))).toBe(true);
    expect(newer(v(0, 4), v(0, 5))).toBe(false);
  });
});
