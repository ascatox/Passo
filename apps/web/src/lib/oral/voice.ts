/**
 * La voce del tutor (CR-004 O6): la sintesi vocale del dispositivo, e solo quella.
 *
 * Regole: solo voci italiane con `localService === true` (mai voci di rete: il testo non esce dal dispositivo); non si
 * parla mentre il microfono è in uso; prima di aprire il microfono la voce si ferma e si aspetta che abbia finito,
 * più un margine; finita la voce non si accende niente da solo. Il testo resta sempre scritto: se la voce non c'è o
 * non risponde non si perde nulla. Tutto ciò che viene dal browser si inietta, per provarlo.
 */

export interface VoiceLike { name: string; lang: string; localService: boolean; default?: boolean }

export interface UtteranceLike {
  voice: VoiceLike | null;
  lang: string;
  onend: (() => void) | null;
  onerror: ((e?: { error?: string }) => void) | null;
}

export interface SynthLike {
  getVoices(): VoiceLike[];
  speak(u: UtteranceLike): void;
  cancel(): void;
  resume?(): void;
  addEventListener?(t: "voiceschanged", f: () => void): void;
  removeEventListener?(t: "voiceschanged", f: () => void): void;
}

interface Listens { addEventListener(t: string, f: () => void): void; removeEventListener(t: string, f: () => void): void }

export interface VoiceDeps {
  synth: SynthLike | null;
  utterance: (text: string) => UtteranceLike;
  document: Listens & { visibilityState: string };
  window: Listens;
  setTimeout: (f: () => void, ms: number) => unknown;
  clearTimeout: (h: unknown) => void;
}

export function browserVoiceDeps(): VoiceDeps {
  const synth = typeof window !== "undefined" && window.speechSynthesis && typeof SpeechSynthesisUtterance !== "undefined"
    ? (window.speechSynthesis as unknown as SynthLike) : null;
  return {
    synth,
    utterance: (text) => new SpeechSynthesisUtterance(text) as unknown as UtteranceLike,
    document,
    window,
    setTimeout: (f, ms) => window.setTimeout(f, ms),
    clearTimeout: (h) => window.clearTimeout(h as number),
  };
}

/** Margine tra la fine della voce e l'apertura del microfono. */
export const MARGIN_MS = 300;
const CANCEL_WAIT_MS = 1000; // dopo cancel() l'evento di fine a volte non arriva
const LOAD_WAIT_MS = [250, 1000, 3000]; // Safari carica le voci in ritardo, e non sempre lo dice
const CHUNK = 160; // Chrome si ferma sui testi lunghi

/** La voce da usare: italiana e del dispositivo. null se non c'è. */
export function pickVoice(voices: readonly VoiceLike[]): VoiceLike | null {
  const local = voices.filter((v) => v.localService === true && /^it([-_]|$)/i.test(v.lang));
  const exact = local.filter((v) => /^it[-_]it$/i.test(v.lang));
  const pool = exact.length ? exact : local;
  return pool.find((v) => v.default) ?? pool[0] ?? null;
}

/** Pezzi brevi, tagliati a fine frase se si può, altrimenti tra le parole. */
export function chunks(text: string, max = CHUNK): string[] {
  const out: string[] = [];
  let rest = text.trim();
  while (rest.length > max) {
    const head = rest.slice(0, max + 1);
    const stop = Math.max(...[". ", "? ", "! ", "; ", ": "].map((s) => head.lastIndexOf(s)));
    const cut = stop > max / 3 ? stop + 1 : head.lastIndexOf(" ") > 0 ? head.lastIndexOf(" ") : max;
    out.push(rest.slice(0, cut).trim());
    rest = rest.slice(cut).trim();
  }
  if (rest) out.push(rest);
  return out;
}

/** Quanto aspettare la fine di un pezzo prima di darla per persa. Largo: una voce lenta non va tagliata. */
export const timeoutFor = (text: string): number => 3000 + text.length * 120;

export interface VoiceState {
  available: "loading" | "yes" | "no";
  /** Che cosa sta leggendo, o null. */
  speaking: string | null;
  /** Già ascoltati: il comando diventa «Riascolta». */
  heard: string[];
  /** L'ultima lettura non è partita. */
  failed: boolean;
  /** Il microfono è in uso: non si parla. */
  mic: boolean;
}

export class Voice {
  private state: VoiceState;
  private readonly listeners = new Set<() => void>();
  private voice: VoiceLike | null = null;
  private generation = 0;
  private current: ((then: () => void) => void) | null = null; // avvisa quando il pezzo in lettura finisce
  private draining: Promise<void> | null = null; // la voce si sta spegnendo, margine compreso
  private timers: unknown[] = [];

  constructor(private readonly deps: VoiceDeps) {
    this.state = { available: deps.synth ? "loading" : "no", speaking: null, heard: [], failed: false, mic: false };
  }

  snapshot = (): VoiceState => this.state;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** Collega gli eventi della pagina e cerca le voci. Restituisce lo scollegamento, che ferma la voce. */
  attach(): () => void {
    const { synth, document, window } = this.deps;
    const hidden = () => { if (document.visibilityState === "hidden") this.stop(); };
    const leave = () => this.stop();
    const load = () => this.load();
    document.addEventListener("visibilitychange", hidden);
    window.addEventListener("pagehide", leave);
    synth?.addEventListener?.("voiceschanged", load);
    this.load();
    if (synth) {
      this.timers = LOAD_WAIT_MS.map((ms, i) => this.deps.setTimeout(() => {
        this.load();
        if (i === LOAD_WAIT_MS.length - 1 && !this.voice) this.set({ available: "no" });
      }, ms));
    }
    return () => {
      this.stop();
      document.removeEventListener("visibilitychange", hidden);
      window.removeEventListener("pagehide", leave);
      synth?.removeEventListener?.("voiceschanged", load);
      this.timers.forEach((t) => this.deps.clearTimeout(t));
    };
  }

  /** Il microfono si apre o si chiude. Mentre è aperto la voce tace. */
  setMic(mic: boolean): void {
    if (mic) this.stop();
    if (mic !== this.state.mic) this.set({ mic });
  }

  /** Legge il testo. false se non si può: senza voce, con il microfono in uso o a pagina nascosta. */
  speak(id: string, text: string): boolean {
    this.load();
    if (!this.deps.synth || !this.voice || this.state.mic || this.deps.document.visibilityState === "hidden") return false;
    this.stop();
    const mine = ++this.generation;
    this.set({ speaking: id, failed: false, heard: [...new Set([...this.state.heard, id])] });
    void this.read(mine, chunks(text));
    return true;
  }

  /** «Ferma», cambio schermata, pagina nascosta. */
  stop(): void {
    if (this.state.speaking === null) return;
    this.generation++;
    const waitEnd = this.current;
    this.current = null;
    this.set({ speaking: null });
    this.quiet((done) => {
      waitEnd?.(done);
      this.deps.setTimeout(done, CANCEL_WAIT_MS);
      this.deps.synth?.cancel();
    });
  }

  /** La voce si spegne: aspetta la fine (o il tempo massimo) e poi il margine. */
  private quiet(end: (done: () => void) => void): void {
    const tail = new Promise<void>((resolve) => {
      let done = false;
      end(() => {
        if (done) return;
        done = true;
        this.deps.setTimeout(resolve, MARGIN_MS);
      });
    });
    this.draining = tail;
    void tail.then(() => { if (this.draining === tail) this.draining = null; });
  }

  /** Da chiamare prima di aprire il microfono: ferma la voce e aspetta che il suono sia finito. */
  hush(): Promise<void> {
    this.stop();
    return this.draining ?? Promise.resolve();
  }

  /** true se la voce sta leggendo o si sta ancora spegnendo. */
  get busy(): boolean {
    return this.state.speaking !== null || this.draining !== null;
  }

  private async read(mine: number, parts: string[]): Promise<void> {
    for (const part of parts) {
      if (mine !== this.generation) return;
      const ok = await this.utter(part);
      if (mine !== this.generation) return;
      if (!ok) {
        this.set({ speaking: null, failed: true });
        return;
      }
    }
    this.current = null;
    this.set({ speaking: null });
    this.quiet((done) => done()); // finita da sola: anche qui un margine prima del microfono
  }

  private utter(text: string): Promise<boolean> {
    return new Promise((resolve) => {
      const synth = this.deps.synth!;
      const u = this.deps.utterance(text);
      u.voice = this.voice;
      u.lang = this.voice!.lang;
      let open = true;
      let drained: (() => void) | null = null; // messo da stop(): chi aspetta il silenzio
      const finish = (ok: boolean) => {
        if (open) {
          open = false;
          this.deps.clearTimeout(timer);
          resolve(ok);
        }
        drained?.();
        drained = null;
      };
      const ended = () => finish(true);
      // Safari a volte non manda «end»: dopo un tempo largo si va avanti.
      const timer = this.deps.setTimeout(() => { finish(true); synth.cancel(); }, timeoutFor(text));
      this.current = (then) => { if (open) drained = then; else then(); };
      u.onend = ended;
      u.onerror = (e) => finish(e?.error === "canceled" || e?.error === "interrupted");
      try {
        synth.resume?.();
        synth.speak(u);
      } catch {
        finish(false);
      }
    });
  }

  private load(): void {
    const found = this.deps.synth ? pickVoice(this.deps.synth.getVoices()) : null;
    if (found) {
      this.voice = found;
      if (this.state.available !== "yes") this.set({ available: "yes" });
    }
  }

  private set(patch: Partial<VoiceState>): void {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((l) => l());
  }
}

// --- preferenza -----------------------------------------------------------------------------------------------------

const KEY = "passo.oral.readAloud";

/** «Leggi le domande ad alta voce»: spenta all'inizio, vale per questo dispositivo. */
export function readAloud(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setReadAloud(on: boolean): void {
  try {
    if (on) localStorage.setItem(KEY, "1");
    else localStorage.removeItem(KEY);
  } catch {
    // memoria non disponibile: la scelta vale finché la pagina resta aperta
  }
}
