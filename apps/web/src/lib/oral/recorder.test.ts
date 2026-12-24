import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  type MediaRecorderCtor, pickMime, Recorder, type RecorderDeps, type RecorderEvents, type Segment, support, type TrackLike,
} from "./recorder";

class FakeTrack implements TrackLike {
  stopped = false;
  onended: (() => void) | null = null;
  onmute: (() => void) | null = null;
  onunmute: (() => void) | null = null;
  stop() { this.stopped = true; }
}

class FakeRecorder {
  static made: FakeRecorder[] = [];
  static isTypeSupported = (m: string) => m === "audio/mp4" || m === "audio/webm";
  state = "inactive";
  ondataavailable: ((e: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(_stream: unknown, readonly options?: { mimeType?: string }) { FakeRecorder.made.push(this); }
  get mimeType() { return this.options?.mimeType ?? ""; }
  start() { this.state = "recording"; }
  emit(bytes = 10) { this.ondataavailable?.({ data: new Blob([new Uint8Array(bytes)]) }); }
  stop() {
    this.state = "inactive";
    this.emit();
    queueMicrotask(() => this.onstop?.());
  }
}

function setup(over: Partial<RecorderDeps> = {}, limits = { maxSegmentSeconds: 600, maxSegmentBytes: 1_000_000 }) {
  const tracks: FakeTrack[] = [];
  const listeners: Record<string, () => void> = {};
  const doc = {
    visibilityState: "visible",
    addEventListener: (t: string, f: () => void) => { listeners[t] = f; },
    removeEventListener: (t: string) => { delete listeners[t]; },
  };
  const getUserMedia = vi.fn(async () => {
    const t = new FakeTrack();
    tracks.push(t);
    return { getTracks: () => [t] };
  });
  const deps: RecorderDeps = {
    getUserMedia, MediaRecorder: FakeRecorder as unknown as MediaRecorderCtor, canPlayType: () => "maybe", secure: true,
    document: doc, window: doc, now: () => Date.now(),
    setTimeout: (f, ms) => setTimeout(f, ms), clearTimeout: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
    setInterval: (f, ms) => setInterval(f, ms), clearInterval: (h) => clearInterval(h as ReturnType<typeof setInterval>),
    ...over,
  };
  const segments: Segment[] = [];
  const states: string[] = [];
  const events: RecorderEvents = {
    onSegment: (s) => segments.push(s),
    onState: (s, why) => states.push(why ? `${s}:${why}` : s),
    onLimitSoon: vi.fn(),
    onLimit: vi.fn(),
  };
  const rec = new Recorder(deps, limits, events);
  return { rec, tracks, listeners, doc, segments, states, events, getUserMedia };
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeRecorder.made = [];
});
afterEach(() => vi.useRealTimers());

describe("registratore di «Ripeti con Passo»", () => {
  it("sceglie il primo formato che si può registrare e riascoltare", () => {
    const R = FakeRecorder as unknown as MediaRecorderCtor;
    expect(pickMime({ MediaRecorder: R, canPlayType: () => "maybe" })).toBe("audio/mp4");
    expect(pickMime({ MediaRecorder: R, canPlayType: (m) => (m === "audio/webm" ? "probably" : "") })).toBe("audio/webm");
    expect(pickMime({ MediaRecorder: R, canPlayType: () => "" })).toBeNull();
  });

  it("senza contesto sicuro o senza microfono non prova nemmeno", () => {
    const { getUserMedia } = setup();
    const R = FakeRecorder as unknown as MediaRecorderCtor;
    const base = { MediaRecorder: R, canPlayType: () => "maybe" } as unknown as RecorderDeps;
    expect(support({ ...base, secure: false, getUserMedia })).toEqual({ ok: false, problem: "INSECURE" });
    expect(support({ ...base, secure: true, getUserMedia: null })).toEqual({ ok: false, problem: "UNSUPPORTED" });
  });

  it("non chiede il microfono finché non si chiama start", () => {
    const { getUserMedia } = setup();
    expect(getUserMedia).not.toHaveBeenCalled();
  });

  it("il permesso negato torna come problema e non lascia niente acceso", async () => {
    const denied = vi.fn(() => Promise.reject(Object.assign(new Error("no"), { name: "NotAllowedError" })));
    const { rec } = setup({ getUserMedia: denied });
    expect(await rec.start()).toBe("DENIED");
    expect(rec.state).toBe("idle");
  });

  it("la pausa chiude il segmento e ferma le tracce; i secondi non contano la pausa", async () => {
    const { rec, tracks, segments, getUserMedia } = setup();
    await rec.start();
    await vi.advanceTimersByTimeAsync(5000);
    await rec.pause();
    expect(tracks[0].stopped).toBe(true);
    expect(segments).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(rec.activeSeconds).toBe(5);
    await rec.start(); // nuovo gesto, nuovo microfono
    expect(getUserMedia).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(3000);
    await rec.finish();
    expect(tracks[1].stopped).toBe(true);
    expect(segments.map((s) => [s.ord, s.startedMs, s.durationMs])).toEqual([[0, 0, 5000], [1, 5000, 3000]]);
    expect(rec.activeSeconds).toBe(8);
  });

  it("il silenzio non chiude nulla", async () => {
    const { rec, segments } = setup();
    await rec.start();
    await vi.advanceTimersByTimeAsync(120_000);
    expect(rec.state).toBe("recording");
    expect(segments).toHaveLength(0);
  });

  it.each([
    ["HIDDEN", (s: ReturnType<typeof setup>) => { s.doc.visibilityState = "hidden"; s.listeners.visibilitychange(); }],
    ["PAGE_CLOSED", (s: ReturnType<typeof setup>) => s.listeners.pagehide()],
    ["TRACK_ENDED", (s: ReturnType<typeof setup>) => s.tracks[0].onended!()],
    ["RECORDER_ERROR", () => FakeRecorder.made[0].onerror!()],
  ])("interruzione %s: ferma tutto, tiene il pezzo e non riparte da solo", async (why, cause) => {
    const s = setup();
    await s.rec.start();
    await vi.advanceTimersByTimeAsync(2000);
    cause(s);
    await vi.advanceTimersByTimeAsync(10);
    expect(s.states.at(-1)).toBe(`interrupted:${why}`);
    expect(s.tracks[0].stopped).toBe(true);
    expect(s.segments).toHaveLength(1);
    s.doc.visibilityState = "visible";
    s.listeners.visibilitychange?.();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(s.getUserMedia).toHaveBeenCalledTimes(1);
  });

  it("un muto breve non interrompe, uno prolungato sì", async () => {
    const s = setup();
    await s.rec.start();
    s.tracks[0].onmute!();
    await vi.advanceTimersByTimeAsync(1000);
    s.tracks[0].onunmute!();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(s.rec.state).toBe("recording");
    s.tracks[0].onmute!();
    await vi.advanceTimersByTimeAsync(3000);
    expect(s.states.at(-1)).toBe("interrupted:MUTED");
  });

  it("al limite di durata avvisa prima e poi mette in pausa", async () => {
    const s = setup({}, { maxSegmentSeconds: 60, maxSegmentBytes: 1_000_000 });
    await s.rec.start();
    await vi.advanceTimersByTimeAsync(31_000);
    expect(s.events.onLimitSoon).toHaveBeenCalledTimes(1);
    expect(s.rec.state).toBe("recording");
    await vi.advanceTimersByTimeAsync(30_000);
    expect(s.rec.state).toBe("paused");
    expect(s.events.onLimit).toHaveBeenCalledTimes(1);
    expect(s.tracks[0].stopped).toBe(true);
    expect(s.segments).toHaveLength(1);
  });

  it("al limite di dimensione mette in pausa", async () => {
    const s = setup({}, { maxSegmentSeconds: 600, maxSegmentBytes: 1000 });
    await s.rec.start();
    FakeRecorder.made[0].emit(990);
    await vi.advanceTimersByTimeAsync(10);
    expect(s.rec.state).toBe("paused");
  });

  it("scartare ferma le tracce e non consegna niente", async () => {
    const s = setup();
    await s.rec.start();
    await vi.advanceTimersByTimeAsync(2000);
    s.rec.discard();
    await vi.advanceTimersByTimeAsync(10);
    expect(s.tracks[0].stopped).toBe(true);
    expect(s.segments).toHaveLength(0);
    expect(s.listeners.visibilitychange).toBeUndefined();
  });

  it("un permesso concesso dopo l'uscita non lascia il microfono acceso", async () => {
    const track = new FakeTrack();
    let grant!: () => void;
    const s = setup({ getUserMedia: () => new Promise((r) => { grant = () => r({ getTracks: () => [track] }); }) });
    const starting = s.rec.start();
    s.rec.discard();
    grant();
    await starting;
    expect(track.stopped).toBe(true);
    expect(FakeRecorder.made).toHaveLength(0);
  });
});
