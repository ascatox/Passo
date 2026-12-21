// Salvataggio automatico di una bozza (S1-07): una sola PATCH in volo per bozza,
// modifiche successive accodate e fuse, versione aggiornata dalla risposta.
// Un 412 è quindi possibile solo per una modifica esterna (un'altra scheda).

export type Patch = Record<string, unknown>;

export interface SaverDeps<T extends { version: number }> {
  send: (patch: Patch, version: number) => Promise<T>;
  onSaved: (value: T) => void;
  onConflict: (error: unknown) => void;
  onError: (error: unknown) => void;
  debounceMs?: number;
  retryMs?: number;
}

export class DraftSaver<T extends { version: number }> {
  private pending: Patch = {};
  private sending: Patch = {};
  private inFlight: Promise<void> | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private waiters: (() => void)[] = [];
  public requests = 0;

  constructor(
    private version: number,
    private readonly deps: SaverDeps<T>,
  ) {}

  get currentVersion(): number {
    return this.version;
  }

  /** Allinea la versione dopo un'operazione esterna al salvataggio (conferma, rinvio). */
  setVersion(v: number): void {
    this.version = v;
  }

  /** Modifiche non ancora confermate dal server: quella in volo più quelle in coda (Fase 7a). */
  unsaved(): Patch {
    return { ...this.sending, ...this.pending };
  }

  hasPending(): boolean {
    return Object.keys(this.pending).length > 0 || this.inFlight !== null || this.timer !== null;
  }

  schedule(patch: Patch): void {
    Object.assign(this.pending, patch);
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.pump();
    }, this.deps.debounceMs ?? 400);
  }

  /** Invia subito quanto in coda e attende che non resti nulla da salvare. */
  async flush(): Promise<void> {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    void this.pump();
    if (!this.hasPending()) return;
    await new Promise<void>((resolve) => this.waiters.push(resolve));
  }

  private async pump(): Promise<void> {
    if (this.inFlight || Object.keys(this.pending).length === 0) {
      this.settle();
      return;
    }
    const patch = this.pending;
    this.pending = {};
    this.sending = patch;
    let failed = false;
    this.inFlight = (async () => {
      try {
        this.requests += 1;
        const saved = await this.deps.send(patch, this.version);
        this.version = saved.version;
        this.deps.onSaved(saved);
      } catch (err) {
        const status = (err as { status?: number }).status;
        if (status === 412) this.deps.onConflict(err);
        else {
          // Nessuna perdita: le modifiche non salvate tornano in coda per il prossimo tentativo.
          this.pending = { ...patch, ...this.pending };
          failed = true;
          this.deps.onError(err);
        }
      }
    })();
    await this.inFlight;
    this.inFlight = null;
    this.sending = {};
    if (failed) {
      // Nuovo tentativo più tardi; chi attende flush() viene liberato per non bloccare l'interfaccia.
      if (!this.timer) {
        this.timer = setTimeout(() => {
          this.timer = null;
          void this.pump();
        }, this.deps.retryMs ?? 2000);
      }
      this.release();
      return;
    }
    if (Object.keys(this.pending).length > 0 && !this.timer) await this.pump();
    else this.settle();
  }

  private release(): void {
    const w = this.waiters;
    this.waiters = [];
    w.forEach((r) => r());
  }

  private settle(): void {
    if (!this.hasPending()) this.release();
  }
}
