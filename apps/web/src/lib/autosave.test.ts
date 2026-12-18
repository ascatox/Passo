import { describe, expect, it } from "vitest";
import { DraftSaver } from "./autosave";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Server finto con controllo di versione e latenza: un If-Match vecchio produce 412. */
function fakeServer(latencyMs: number) {
  const state = { version: 1, title: "", conflicts: 0, maxInFlight: 0, inFlight: 0 };
  const send = async (patch: Record<string, unknown>, version: number) => {
    state.inFlight += 1;
    state.maxInFlight = Math.max(state.maxInFlight, state.inFlight);
    await sleep(latencyMs);
    state.inFlight -= 1;
    if (version !== state.version) {
      state.conflicts += 1;
      throw Object.assign(new Error("412"), { status: 412 });
    }
    if (typeof patch.title === "string") state.title = patch.title;
    state.version += 1;
    return { version: state.version, title: state.title };
  };
  return { state, send };
}

describe("DraftSaver (S1-07)", () => {
  it("20 caratteri a 30 ms con 300 ms di latenza: zero 412 e titolo completo", async () => {
    const server = fakeServer(300);
    const saver = new DraftSaver(1, {
      send: server.send,
      onSaved: () => {},
      onConflict: () => {},
      onError: () => {},
      debounceMs: 0,
    });
    const text = "Dinamica da ripassar";
    for (let i = 1; i <= text.length; i++) {
      saver.schedule({ title: text.slice(0, i) });
      await sleep(30);
    }
    await saver.flush();
    expect(server.state.conflicts).toBe(0);
    expect(server.state.maxInFlight).toBe(1);
    expect(server.state.title).toBe(text);
    expect(saver.currentVersion).toBe(server.state.version);
    expect(saver.requests).toBeLessThan(text.length);
  });

  it("un 412 è segnalato solo per una modifica esterna", async () => {
    const server = fakeServer(5);
    let conflicts = 0;
    const saver = new DraftSaver(1, {
      send: server.send,
      onSaved: () => {},
      onConflict: () => (conflicts += 1),
      onError: () => {},
      debounceMs: 0,
    });
    server.state.version = 5; // un'altra scheda ha salvato
    saver.schedule({ title: "x" });
    await saver.flush();
    expect(conflicts).toBe(1);
  });

  it("un errore di rete non perde le modifiche", async () => {
    let fail = true;
    let saved = "";
    const saver = new DraftSaver(1, {
      send: async (patch, version) => {
        if (fail) throw Object.assign(new Error("rete"), { status: 0 });
        saved = String(patch.title);
        return { version: version + 1 };
      },
      onSaved: () => {},
      onConflict: () => {},
      onError: () => {},
      debounceMs: 0,
      retryMs: 20,
    });
    saver.schedule({ title: "abc" });
    await saver.flush();
    fail = false;
    await sleep(60);
    await saver.flush();
    expect(saved).toBe("abc");
  });
});
