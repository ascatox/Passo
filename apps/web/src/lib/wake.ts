// B25 (Fase 7a). Lo staging gratuito di Render si addormenta dopo 15 minuti senza visite: al risveglio la
// pagina arriva subito (nginx parte per primo), ma il core impiega fino a un minuto. In quel tempo l'API risponde
// 502/503/504 o la rete fallisce: invece dell'errore si mostra «Passo si sta svegliando» e si aspetta /readyz.

/** Risposte che indicano un servizio che si sta avviando, non un errore dell'utente o dei dati. */
export function isWaking(status: number | undefined): boolean {
  return status === undefined || status === 502 || status === 503 || status === 504;
}

export interface WaitOptions {
  probe?: () => Promise<number>;
  intervalMs?: number;
  timeoutMs?: number;
  signal?: AbortSignal;
  now?: () => number;
  sleep?: (ms: number) => Promise<void>;
}

async function defaultProbe(): Promise<number> {
  try {
    const res = await fetch("/readyz", { cache: "no-store" });
    return res.status;
  } catch {
    return 0;
  }
}

/** Interroga /readyz finché risponde 200 (true) o finché scade il tempo (false). */
export async function waitUntilReady(opts: WaitOptions = {}): Promise<boolean> {
  const probe = opts.probe ?? defaultProbe;
  const now = opts.now ?? Date.now;
  const sleep = opts.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const deadline = now() + (opts.timeoutMs ?? 180_000);
  for (;;) {
    if (opts.signal?.aborted) return false;
    if ((await probe()) === 200) return true;
    if (now() >= deadline) return false;
    await sleep(opts.intervalMs ?? 3000);
  }
}
