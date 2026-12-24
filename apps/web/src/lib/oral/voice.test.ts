import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { chunks, MARGIN_MS, pickVoice, timeoutFor, type UtteranceLike, Voice, type VoiceDeps, type VoiceLike } from "./voice";

const LOCAL: VoiceLike = { name: "Alice", lang: "it-IT", localService: true };
const NETWORK: VoiceLike = { name: "Google italiano", lang: "it-IT", localService: false, default: true };
const ENGLISH: VoiceLike = { name: "Alex", lang: "en-US", localService: true };

function fake(voices: VoiceLike[] = [LOCAL]) {
  const log: string[] = [];
  const spoken: UtteranceLike[] = [];
  const page: Record<string, () => void> = {};
  const changed: (() => void)[] = [];
  const listens = {
    addEventListener: (t: string, f: () => void) => { page[t] = f; },
    removeEventListener: () => undefined,
  };
  const document = { visibilityState: "visible", ...listens };
  let list = voices;
  const synth = {
    getVoices: () => list,
    speak: (u: UtteranceLike) => { log.push("speak"); spoken.push(u); },
    cancel: () => { log.push("cancel"); },
    addEventListener: (_: string, f: () => void) => { changed.push(f); },
  };
  const deps: VoiceDeps = {
    synth,
    utterance: (text) => ({ text, voice: null, lang: "", onend: null, onerror: null }) as UtteranceLike,
    document,
    window: listens,
    setTimeout: (f, ms) => setTimeout(f, ms),
    clearTimeout: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
  };
  const voice = new Voice(deps);
  const detach = voice.attach();
  return { voice, log, spoken, page, document, detach, load: (v: VoiceLike[]) => { list = v; changed.forEach((f) => f()); } };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("scelta della voce", () => {
  it("solo italiana e del dispositivo, mai di rete", () => {
    expect(pickVoice([NETWORK, ENGLISH])).toBeNull();
    expect(pickVoice([NETWORK, ENGLISH, LOCAL])).toBe(LOCAL);
    expect(pickVoice([{ ...LOCAL, localService: undefined as unknown as boolean }])).toBeNull();
    expect(pickVoice([{ ...LOCAL, lang: "it_IT" }])?.name).toBe("Alice");
  });

  it("aspetta le voci caricate in ritardo, poi si arrende", () => {
    const late = fake([]);
    expect(late.voice.snapshot().available).toBe("loading");
    late.load([LOCAL]);
    expect(late.voice.snapshot().available).toBe("yes");
    const none = fake([NETWORK]);
    vi.advanceTimersByTime(4000);
    expect(none.voice.snapshot().available).toBe("no");
    expect(none.voice.speak("q", "Ciao")).toBe(false);
    expect(none.log).toEqual([]);
  });
});

describe("lettura", () => {
  it("usa la voce locale, pezzo per pezzo, e ricorda ciò che si è ascoltato", async () => {
    const t = fake();
    const long = `${"Una frase abbastanza lunga da leggere con calma. ".repeat(6)}`;
    expect(chunks(long).length).toBeGreaterThan(1);
    expect(chunks(long).join(" ")).toBe(long.trim());
    expect(t.voice.speak("q", long)).toBe(true);
    for (let i = 0; i < chunks(long).length; i++) {
      expect(t.spoken[i].voice).toBe(LOCAL);
      t.spoken[i].onend!();
      await vi.advanceTimersByTimeAsync(0);
    }
    expect(t.voice.snapshot()).toMatchObject({ speaking: null, heard: ["q"] });
  });

  it("se «end» non arriva va avanti dopo il tempo massimo", async () => {
    const t = fake();
    t.voice.speak("q", "Che cosa avvenne a Filippi?");
    await vi.advanceTimersByTimeAsync(timeoutFor("Che cosa avvenne a Filippi?") + 1);
    expect(t.voice.snapshot().speaking).toBeNull();
    expect(t.log).toEqual(["speak", "cancel"]);
  });

  it("un errore della voce si segnala e non blocca", async () => {
    const t = fake();
    t.voice.speak("q", "Ciao");
    t.spoken[0].onerror!({ error: "synthesis-failed" });
    await vi.advanceTimersByTimeAsync(0);
    expect(t.voice.snapshot()).toMatchObject({ speaking: null, failed: true });
  });
});

describe("voce e microfono mai insieme", () => {
  it("prima del microfono: annulla, aspetta la fine e un margine", async () => {
    const t = fake();
    t.voice.speak("q", "Domanda lunga");
    t.voice.setMic(true);
    const opened = vi.fn();
    void t.voice.hush().then(opened);
    expect(t.log).toEqual(["speak", "cancel"]);
    await vi.advanceTimersByTimeAsync(200);
    expect(opened).not.toHaveBeenCalled(); // «end» non è ancora arrivato
    t.spoken[0].onerror!({ error: "canceled" });
    await vi.advanceTimersByTimeAsync(MARGIN_MS - 1);
    expect(opened).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(2);
    expect(opened).toHaveBeenCalled();
  });

  it("senza evento di fine non aspetta per sempre", async () => {
    const t = fake();
    t.voice.speak("q", "Domanda");
    const opened = vi.fn();
    void t.voice.hush().then(opened);
    await vi.advanceTimersByTimeAsync(1000 + MARGIN_MS + 1);
    expect(opened).toHaveBeenCalled();
  });

  it("finita da sola resta il margine; mai parlata, niente attesa", async () => {
    const t = fake();
    expect(t.voice.busy).toBe(false);
    t.voice.speak("q", "Sì");
    t.spoken[0].onend!();
    await vi.advanceTimersByTimeAsync(0);
    expect(t.voice.busy).toBe(true);
    await vi.advanceTimersByTimeAsync(MARGIN_MS + 1);
    expect(t.voice.busy).toBe(false);
  });

  it("con il microfono in uso non parla", () => {
    const t = fake();
    t.voice.setMic(true);
    expect(t.voice.speak("q", "Ciao")).toBe(false);
    expect(t.log).toEqual([]);
    t.voice.setMic(false);
    expect(t.log).toEqual([]); // il microfono che si chiude non fa partire niente
  });

  it("pagina nascosta o schermata chiusa: cancel", () => {
    const t = fake();
    t.voice.speak("q", "Ciao");
    t.document.visibilityState = "hidden";
    t.page.visibilitychange();
    expect(t.log).toEqual(["speak", "cancel"]);
    expect(t.voice.speak("q", "Ciao")).toBe(false);
    t.document.visibilityState = "visible";
    t.voice.speak("q", "Ciao");
    t.detach();
    expect(t.log).toEqual(["speak", "cancel", "speak", "cancel"]);
  });
});
