/**
 * Registratore di «Ripeti con Passo» (CR-004 O1). Isolato e testabile: tutto ciò che viene dal browser si inietta.
 *
 * Regole: il microfono si chiede solo quando qualcuno chiama start() (da un gesto); la pausa chiude il segmento e
 * ferma le tracce, così ciò che si dice in pausa non esiste; un'interruzione ferma tutto e non riparte mai da sola;
 * il silenzio non fa niente. L'audio resta in memoria: il registratore non scrive da nessuna parte.
 */

export const MIME_CANDIDATES = ["audio/webm;codecs=opus", "audio/mp4", "audio/webm", "audio/ogg"] as const;
const BITS_PER_SECOND = 32_000; // voce: 10 minuti stanno sotto i 3 MB
const TIMESLICE_MS = 1000;
const MUTE_GRACE_MS = 3000;
const WARN_SECONDS_BEFORE = 30;
const WARN_BYTES_RATIO = 0.9;
const TICK_MS = 500;
const STOP_TIMEOUT_MS = 2000;

export type RecorderState = "idle" | "requesting" | "recording" | "paused" | "interrupted" | "closed";

export type StartProblem = "DENIED" | "NO_DEVICE" | "INSECURE" | "UNSUPPORTED" | "FAILED";

export type Interruption = "HIDDEN" | "PAGE_CLOSED" | "TRACK_ENDED" | "MUTED" | "RECORDER_ERROR" | "OTHER_SCREEN";

export interface Segment {
  ord: number;
  blob: Blob;
  mimeType: string;
  startedMs: number; // rispetto ai secondi attivi: le pause non contano
  durationMs: number;
}

export interface TrackLike {
  stop(): void;
  onended: (() => void) | null;
  onmute: (() => void) | null;
  onunmute: (() => void) | null;
}
export interface StreamLike { getTracks(): TrackLike[] }
export interface MediaRecorderLike {
  readonly state: string;
  readonly mimeType: string;
  ondataavailable: ((e: { data: Blob }) => void) | null;
  onstop: (() => void) | null;
  onerror: (() => void) | null;
  start(timeslice?: number): void;
  stop(): void;
}
export interface MediaRecorderCtor {
  new (stream: StreamLike, options?: { mimeType?: string; audioBitsPerSecond?: number }): MediaRecorderLike;
  isTypeSupported(mime: string): boolean;
}

export interface RecorderDeps {
  getUserMedia: ((constraints: { audio: boolean | object }) => Promise<StreamLike>) | null;
  MediaRecorder: MediaRecorderCtor | null;
  canPlayType: (mime: string) => string;
  secure: boolean;
  document: { visibilityState: string; addEventListener(t: string, f: () => void): void; removeEventListener(t: string, f: () => void): void };
  window: { addEventListener(t: string, f: () => void): void; removeEventListener(t: string, f: () => void): void };
  now: () => number;
  setTimeout: (f: () => void, ms: number) => unknown;
  clearTimeout: (h: unknown) => void;
  setInterval: (f: () => void, ms: number) => unknown;
  clearInterval: (h: unknown) => void;
}

export function browserDeps(): RecorderDeps {
  const media = typeof navigator !== "undefined" ? navigator.mediaDevices : undefined;
  const probe = document.createElement("audio");
  return {
    getUserMedia: media?.getUserMedia ? (c) => media.getUserMedia(c) as unknown as Promise<StreamLike> : null,
    MediaRecorder: typeof MediaRecorder === "undefined" ? null : (MediaRecorder as unknown as MediaRecorderCtor),
    canPlayType: (m) => probe.canPlayType(m),
    secure: window.isSecureContext !== false,
    document,
    window,
    now: () => performance.now(),
    setTimeout: (f, ms) => window.setTimeout(f, ms),
    clearTimeout: (h) => window.clearTimeout(h as number),
    setInterval: (f, ms) => window.setInterval(f, ms),
    clearInterval: (h) => window.clearInterval(h as number),
  };
}

/** Il primo formato che il browser sa sia registrare sia riascoltare. */
export function pickMime(deps: Pick<RecorderDeps, "MediaRecorder" | "canPlayType">): string | null {
  const R = deps.MediaRecorder;
  if (!R) return null;
  return MIME_CANDIDATES.find((m) => R.isTypeSupported(m) && deps.canPlayType(m) !== "") ?? null;
}

export function support(deps: RecorderDeps): { ok: true; mimeType: string } | { ok: false; problem: StartProblem } {
  if (!deps.secure) return { ok: false, problem: "INSECURE" };
  const mimeType = pickMime(deps);
  if (!deps.getUserMedia || !mimeType) return { ok: false, problem: "UNSUPPORTED" };
  return { ok: true, mimeType };
}

function problemOf(err: unknown): StartProblem {
  const name = (err as { name?: string } | null)?.name;
  if (name === "NotAllowedError" || name === "SecurityError") return "DENIED";
  if (name === "NotFoundError" || name === "NotReadableError" || name === "OverconstrainedError") return "NO_DEVICE";
  return "FAILED";
}

export interface RecorderEvents {
  onState: (state: RecorderState, why?: Interruption) => void;
  onSegment: (segment: Segment) => void;
  onLimitSoon?: () => void;
  onLimit?: () => void;
}

export interface Limits { maxSegmentSeconds: number; maxSegmentBytes: number }

interface Take {
  stream: StreamLike;
  recorder: MediaRecorderLike;
  chunks: Blob[];
  bytes: number;
  startedAt: number;
  startedMs: number;
  warned: boolean;
  done: Promise<void>;
  finish: () => void;
  discarded: boolean;
  stoppedAt: number | null;
}

export class Recorder {
  state: RecorderState = "idle";
  private take: Take | null = null;
  private activeMs = 0;
  private nextOrd = 0;
  private generation = 0; // una richiesta di microfono superata (pausa, uscita) non deve accendere nulla
  private ticker: unknown = null;
  private muteTimer: unknown = null;
  private pending: Promise<void> = Promise.resolve();

  constructor(private readonly deps: RecorderDeps, private readonly limits: Limits, private readonly events: RecorderEvents) {
    deps.document.addEventListener("visibilitychange", this.onVisibility);
    deps.window.addEventListener("pagehide", this.onPageHide);
  }

  /** Secondi di registrazione effettiva, senza pause. */
  get activeSeconds(): number {
    const running = this.take && this.take.stoppedAt === null ? this.deps.now() - this.take.startedAt : 0;
    return Math.floor((this.activeMs + running) / 1000);
  }

  /** Da chiamare solo da un gesto dello studente: apre il microfono e inizia un segmento nuovo. */
  async start(): Promise<StartProblem | null> {
    if (this.state === "recording" || this.state === "requesting" || this.state === "closed") return null;
    const s = support(this.deps);
    if (!s.ok) return s.problem;
    const before = this.state;
    const mine = ++this.generation;
    this.set("requesting");
    let stream: StreamLike | null = null;
    try {
      stream = await this.deps.getUserMedia!({ audio: true });
      if (mine !== this.generation) {
        stopTracks(stream);
        return null;
      }
      if (this.deps.document.visibilityState === "hidden") {
        stopTracks(stream);
        this.set("interrupted", "HIDDEN");
        return null;
      }
      this.begin(stream, s.mimeType);
      return null;
    } catch (err) {
      if (stream) stopTracks(stream);
      if (mine !== this.generation) return null;
      this.set(before);
      return problemOf(err);
    }
  }

  /** «Pausa»: chiude il segmento e spegne il microfono. */
  async pause(): Promise<void> {
    if (this.state === "requesting") {
      this.generation++;
      this.set("paused");
      return;
    }
    if (this.state !== "recording") return;
    this.set("paused");
    await this.close();
  }

  /** Ferma tutto e non riparte da solo: serve un nuovo gesto. */
  async interrupt(why: Interruption): Promise<void> {
    if (this.state !== "recording" && this.state !== "requesting") return;
    this.generation++;
    this.set("interrupted", why);
    await this.close();
  }

  /** «Ho finito»: chiude l'ultimo segmento e aspetta che sia consegnato. */
  async finish(): Promise<void> {
    if (this.state === "closed") return;
    this.generation++;
    this.set("closed");
    await this.close();
    await this.pending;
    this.detach();
  }

  /** «Scarta» o uscita: tracce ferme, niente viene consegnato. */
  discard(): void {
    this.generation++;
    if (this.take) {
      this.take.discarded = true;
      void this.close();
    }
    this.state = "closed";
    this.detach();
  }

  private begin(stream: StreamLike, mimeType: string): void {
    const recorder = new this.deps.MediaRecorder!(stream, { mimeType, audioBitsPerSecond: BITS_PER_SECOND });
    let finish!: () => void;
    const done = new Promise<void>((resolve) => { finish = resolve; });
    const take: Take = {
      stream, recorder, chunks: [], bytes: 0, startedAt: this.deps.now(), startedMs: this.activeMs, warned: false,
      done, finish, discarded: false, stoppedAt: null,
    };
    let delivered = false;
    const deliver = () => {
      if (delivered) return;
      delivered = true;
      const durationMs = Math.round((take.stoppedAt ?? this.deps.now()) - take.startedAt);
      if (!take.discarded && take.bytes > 0) {
        const type = recorder.mimeType || mimeType;
        this.events.onSegment({
          ord: this.nextOrd++, blob: new Blob(take.chunks, { type }), mimeType: type,
          startedMs: Math.round(take.startedMs), durationMs,
        });
      }
      take.chunks = [];
      take.finish();
    };
    recorder.ondataavailable = (e) => {
      if (take.discarded || !e.data || e.data.size === 0) return;
      take.chunks.push(e.data);
      take.bytes += e.data.size;
      this.checkLimits(take);
    };
    recorder.onstop = () => {
      // Se il registratore si ferma da solo (dispositivo perso) è un'interruzione.
      if (this.take === take && this.state === "recording") void this.interrupt("RECORDER_ERROR");
      deliver();
    };
    recorder.onerror = () => void this.interrupt("RECORDER_ERROR");
    for (const track of stream.getTracks()) {
      track.onended = () => void this.interrupt("TRACK_ENDED");
      track.onmute = () => {
        this.clearMute();
        this.muteTimer = this.deps.setTimeout(() => void this.interrupt("MUTED"), MUTE_GRACE_MS);
      };
      track.onunmute = () => this.clearMute();
    }
    this.take = take;
    try {
      recorder.start(TIMESLICE_MS);
    } catch (err) {
      this.take = null;
      stopTracks(stream);
      throw err;
    }
    this.ticker = this.deps.setInterval(() => this.checkLimits(take), TICK_MS);
    this.set("recording");
  }

  private checkLimits(take: Take): void {
    if (this.take !== take || this.state !== "recording") return;
    const seconds = (this.deps.now() - take.startedAt) / 1000;
    const { maxSegmentSeconds, maxSegmentBytes } = this.limits;
    if (seconds >= maxSegmentSeconds || take.bytes >= maxSegmentBytes * 0.98) {
      void this.pause().then(() => this.events.onLimit?.());
    } else if (!take.warned && (seconds >= maxSegmentSeconds - WARN_SECONDS_BEFORE
      || take.bytes >= maxSegmentBytes * WARN_BYTES_RATIO)) {
      take.warned = true;
      this.events.onLimitSoon?.();
    }
  }

  private close(): Promise<void> {
    const take = this.take;
    this.clearMute();
    if (this.ticker !== null) {
      this.deps.clearInterval(this.ticker);
      this.ticker = null;
    }
    if (!take) return this.pending;
    this.take = null;
    take.stoppedAt = this.deps.now();
    this.activeMs += take.stoppedAt - take.startedAt;
    if (take.recorder.state !== "inactive") {
      try {
        take.recorder.stop();
      } catch {
        take.recorder.onstop?.();
      }
    }
    // Le tracce si fermano subito: la spia del microfono si spegne senza aspettare l'ultimo pezzo.
    stopTracks(take.stream);
    // Alcuni browser non chiamano onstop se il dispositivo è sparito: non si aspetta per sempre.
    const guard = this.deps.setTimeout(() => take.recorder.onstop?.(), STOP_TIMEOUT_MS);
    const all = Promise.all([this.pending, take.done.then(() => this.deps.clearTimeout(guard))]).then(() => undefined);
    this.pending = all;
    return all;
  }

  private clearMute(): void {
    if (this.muteTimer !== null) this.deps.clearTimeout(this.muteTimer);
    this.muteTimer = null;
  }

  private set(state: RecorderState, why?: Interruption): void {
    this.state = state;
    this.events.onState(state, why);
  }

  private detach(): void {
    this.deps.document.removeEventListener("visibilitychange", this.onVisibility);
    this.deps.window.removeEventListener("pagehide", this.onPageHide);
  }

  private readonly onVisibility = (): void => {
    if (this.deps.document.visibilityState === "hidden") void this.interrupt("HIDDEN");
  };
  private readonly onPageHide = (): void => void this.interrupt("PAGE_CLOSED");
}

function stopTracks(stream: StreamLike): void {
  for (const t of stream.getTracks()) {
    t.onended = t.onmute = t.onunmute = null;
    t.stop();
  }
}
