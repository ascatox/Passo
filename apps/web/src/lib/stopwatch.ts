// Cronometro invisibile della prova (S1-14): tempo totale e tempo attivo,
// escludendo gli intervalli a schermo nascosto (visibilitychange). Sopravvive al ricaricamento.

export interface StopwatchState {
  startedAt: number;
  hiddenMs: number;
  hiddenSince: number | null;
}

export class Stopwatch {
  constructor(
    public state: StopwatchState,
    private readonly now: () => number = () => Date.now(),
  ) {}

  static start(now: () => number = () => Date.now()): Stopwatch {
    return new Stopwatch({ startedAt: now(), hiddenMs: 0, hiddenSince: null }, now);
  }

  hide(): void {
    if (this.state.hiddenSince === null) this.state = { ...this.state, hiddenSince: this.now() };
  }

  show(): void {
    if (this.state.hiddenSince !== null) {
      this.state = {
        ...this.state,
        hiddenMs: this.state.hiddenMs + (this.now() - this.state.hiddenSince),
        hiddenSince: null,
      };
    }
  }

  read(): { wallMs: number; activeMs: number } {
    const now = this.now();
    const wallMs = Math.max(0, now - this.state.startedAt);
    const hidden = this.state.hiddenMs + (this.state.hiddenSince !== null ? now - this.state.hiddenSince : 0);
    return { wallMs, activeMs: Math.max(0, wallMs - hidden) };
  }
}
