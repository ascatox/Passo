import { describe, expect, it } from "vitest";
import { DraftSaver } from "./autosave";
import { clearAllDrafts, clearDraft, stashDraft, stashedDraft, type StashStorage } from "./draftStash";

class Mem implements StashStorage {
  m = new Map<string, string>();
  getItem(k: string) { return this.m.get(k) ?? null; }
  setItem(k: string, v: string) { this.m.set(k, v); }
  removeItem(k: string) { this.m.delete(k); }
  key(i: number) { return [...this.m.keys()][i] ?? null; }
  get length() { return this.m.size; }
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe("bozza salvata alla chiusura (Fase 7a)", () => {
  it("unsaved() contiene la modifica in volo e quella in coda dietro", async () => {
    let release: () => void = () => {};
    const saver = new DraftSaver(1, {
      send: (patch) => new Promise<{ version: number }>((resolve) => {
        release = () => resolve({ version: 2, ...patch });
      }),
      onSaved: () => {},
      onConflict: () => {},
      onError: () => {},
      debounceMs: 0,
    });
    saver.schedule({ title: "Dinamica" });
    await sleep(5); // la prima PATCH è in volo
    saver.schedule({ subject: "Fisica" }); // in coda dietro
    expect(saver.unsaved()).toEqual({ title: "Dinamica", subject: "Fisica" });

    // La pagina si chiude ora: si tiene tutto nella memoria della scheda.
    const st = new Mem();
    stashDraft("d1", saver.unsaved(), st);
    expect(stashedDraft("d1", st)).toEqual({ title: "Dinamica", subject: "Fisica" });

    release();
    await sleep(5);
    expect(saver.unsaved()).toEqual({ subject: "Fisica" });
  });

  it("niente da salvare: nessuna traccia; uscita dall'account: tutto cancellato", () => {
    const st = new Mem();
    st.setItem("passo.view", "import");
    stashDraft("d1", { title: "x" }, st);
    stashDraft("d2", { title: "y" }, st);
    stashDraft("d1", {}, st);
    expect(stashedDraft("d1", st)).toBeNull();
    clearDraft("d9", st);
    clearAllDrafts(st);
    expect(stashedDraft("d2", st)).toBeNull();
    expect(st.getItem("passo.view")).toBe("import");
  });
});
