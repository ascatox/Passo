import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CatalogItem, DraftKind, DraftView, ImportView, TrialMethod, TrialView } from "../api/types";
import { newKey } from "../lib/ids";
import { closingSentence, foundSentence } from "../lib/italian";
import { Stopwatch, type StopwatchState } from "../lib/stopwatch";
import { Announcer } from "./Announcer";
import { DocumentPane } from "./DocumentPane";
import { DraftCard } from "./DraftCard";

type Phase = "idle" | "processing" | "review" | "error" | "closed";

interface Session {
  caseId: string;
  method: TrialMethod;
  phase: Phase;
  trialId: string;
  importId: string | null;
  expandedId: string | null;
  stopwatch: StopwatchState;
  transcriptOpened: boolean;
  methodSwitched: boolean;
  preexisting: boolean;
}

const SESSION_KEY = "passo.session";
const POLL_STOP_MS = 90_000;

function loadSession(actor: string): Session | null {
  try {
    const raw = sessionStorage.getItem(`${SESSION_KEY}.${actor}`);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

function nextOrder(): number {
  const n = Number(localStorage.getItem("passo.trialOrder") ?? "0") + 1;
  localStorage.setItem("passo.trialOrder", String(n));
  return n;
}

function useNarrow(): boolean {
  const query = "(max-width: 959px)";
  const [narrow, setNarrow] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setNarrow(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return narrow;
}

export function ImportScreen({ actor }: { actor: string }) {
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [session, setSession] = useState<Session | null>(() => loadSession(actor));
  const [method, setMethod] = useState<TrialMethod>(session?.method ?? "ASSISTED");
  const [caseId, setCaseId] = useState<string>(session?.caseId ?? "");
  const [drafts, setDrafts] = useState<DraftView[]>([]);
  const [trial, setTrial] = useState<TrialView | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [focusToken, setFocusToken] = useState(0);
  const stopwatch = useRef<Stopwatch | null>(session ? new Stopwatch(session.stopwatch) : null);
  const narrow = useNarrow();

  const save = useCallback((s: Session | null) => {
    setSession(s);
    if (s) sessionStorage.setItem(`${SESSION_KEY}.${actor}`, JSON.stringify(s));
    else sessionStorage.removeItem(`${SESSION_KEY}.${actor}`);
  }, [actor]);

  const patchSession = useCallback((p: Partial<Session>) => {
    setSession((prev) => {
      if (!prev) return prev;
      const next = { ...prev, ...p, stopwatch: stopwatch.current?.state ?? prev.stopwatch };
      sessionStorage.setItem(`${SESSION_KEY}.${actor}`, JSON.stringify(next));
      return next;
    });
  }, [actor]);

  useEffect(() => {
    api<CatalogItem[]>("/v1/catalog").then((items) => {
      setCatalog(items);
      setCaseId((c) => c || items[0]?.caseId || "");
    }).catch(() => setMessage("Servizio non raggiungibile. Avvia lo stack con make up."));
  }, []);

  // Tempo attivo: esclude gli intervalli a schermo nascosto o bloccato.
  useEffect(() => {
    const on = () => {
      if (!stopwatch.current) return;
      if (document.visibilityState === "hidden") stopwatch.current.hide();
      else stopwatch.current.show();
      patchSession({});
    };
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, [patchSession]);

  // Ripristino dopo ricaricamento: nessuna perdita (C3).
  useEffect(() => {
    if (!session) return;
    (async () => {
      try {
        const t = await api<TrialView>(`/v1/trials/${session.trialId}`);
        setTrial(t);
        if (session.importId) {
          const v = await api<ImportView>(`/v1/imports/${session.importId}`);
          applyImport(v, session);
        }
        await refreshDrafts(session.trialId, session.importId);
      } catch {
        save(null);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function refreshDrafts(trialId: string, importId: string | null) {
    const byTrial = await api<DraftView[]>(`/v1/drafts?trialId=${trialId}`);
    let list = byTrial;
    if (importId) {
      const v = await api<ImportView>(`/v1/imports/${importId}`);
      const ids = new Set(byTrial.map((d) => d.id));
      list = [...v.drafts.filter((d) => !ids.has(d.id)), ...byTrial];
    }
    setDrafts(list);
  }

  function applyImport(v: ImportView, s: Session) {
    if (v.status === "READY") {
      setDrafts((prev) => mergeDrafts(prev, v.drafts));
      if (s.phase === "processing") {
        patchSession({ phase: "review", expandedId: s.expandedId ?? v.drafts[0]?.id ?? null });
        setFocusToken((t) => t + 1);
      }
    } else if (v.status === "FAILED" || v.overdue) {
      if (s.phase === "processing") patchSession({ phase: "error" });
    }
  }

  // Polling: 1 s, poi 2 s; stop dopo 90 s con accesso al manuale. La GET non ha effetti collaterali.
  useEffect(() => {
    if (!session || session.phase !== "processing" || !session.importId) return;
    let stopped = false;
    const started = Date.now();
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      if (stopped) return;
      const elapsed = Date.now() - started;
      if (elapsed > POLL_STOP_MS) {
        patchSession({ phase: "error" });
        return;
      }
      try {
        const v = await api<ImportView>(`/v1/imports/${session.importId}`);
        if (stopped) return;
        applyImport(v, session);
        if (v.status === "QUEUED" || v.status === "RUNNING") {
          if (!v.overdue) timer = setTimeout(tick, elapsed < 10_000 ? 1000 : 2000);
        }
      } catch {
        timer = setTimeout(tick, 2000);
      }
    };
    timer = setTimeout(tick, 600);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.phase, session?.importId]);

  const item = catalog.find((c) => c.caseId === (session?.caseId ?? caseId));

  async function openCase() {
    if (!item || busy) return;
    setBusy(true);
    setMessage(null);
    try {
      // Il tempo parte quando la fonte diventa visibile, prima dell'estrazione.
      stopwatch.current = Stopwatch.start();
      const t = await api<TrialView>("/v1/trials", {
        method: "POST", idempotencyKey: newKey(),
        body: { caseId: item.caseId, method, orderIndex: nextOrder() },
      });
      setTrial(t);
      const base: Session = {
        caseId: item.caseId, method, phase: "processing", trialId: t.id, importId: null, expandedId: null,
        stopwatch: stopwatch.current.state, transcriptOpened: false, methodSwitched: false, preexisting: false,
      };
      if (method === "MANUAL") {
        save({ ...base, phase: "review" });
        await addManualDraft(t.id);
        return;
      }
      const imp = await api<ImportView>("/v1/imports", {
        method: "POST", idempotencyKey: newKey(), body: { caseId: item.caseId, trialId: t.id },
      });
      const s = { ...base, importId: imp.id, preexisting: imp.preexisting };
      save(s);
      applyImport(imp, s);
    } catch (err) {
      setMessage(err instanceof ApiError ? "Non riesco ad aprire l'esempio." : "Connessione assente.");
    } finally {
      setBusy(false);
    }
  }

  async function addManualDraft(trialId: string) {
    const d = await api<DraftView>("/v1/drafts", { method: "POST", idempotencyKey: newKey(), body: { trialId } });
    setDrafts((prev) => [...prev, d]);
    patchSession({ expandedId: d.id });
    setFocusToken((t) => t + 1);
  }

  async function switchToManual() {
    if (!session || busy) return;
    setBusy(true);
    try {
      // S1-03: «Passa al manuale» annulla l'import, così un risultato tardivo non crea doppioni.
      if (session.importId && session.phase === "processing") {
        await api(`/v1/imports/${session.importId}`, { method: "DELETE" }).catch(() => undefined);
      }
      await api(`/v1/trials/${session.trialId}`, { method: "PATCH", body: { action: "switch_to_manual" } });
      patchSession({ phase: "review", methodSwitched: true, method: "MANUAL" });
      const existing = await api<DraftView[]>(`/v1/drafts?trialId=${session.trialId}`);
      setDrafts(existing);
      if (existing.length === 0) await addManualDraft(session.trialId);
    } finally {
      setBusy(false);
    }
  }

  async function finishTrial() {
    if (!session || !stopwatch.current || busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const { wallMs, activeMs } = stopwatch.current.read();
      const t = await api<TrialView>(`/v1/trials/${session.trialId}`, {
        method: "PATCH",
        body: {
          action: "close", durationActiveMs: Math.round(activeMs), durationWallMs: Math.round(wallMs),
          transcriptOpened: session.transcriptOpened, methodSwitched: session.methodSwitched,
        },
      });
      setTrial(t);
      patchSession({ phase: "closed" });
    } catch (err) {
      if (err instanceof ApiError && err.problem.code === "TRIAL_OPEN_ITEMS") {
        setMessage("Ci sono ancora consegne da decidere: conferma, scarta o lascia da chiarire.");
      } else setMessage("Non riesco a chiudere la prova. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  function newTrial() {
    stopwatch.current = null;
    setDrafts([]);
    setTrial(null);
    setMessage(null);
    save(null);
  }

  function onDraftUpdate(d: DraftView) {
    setDrafts((prev) => prev.map((x) => (x.id === d.id ? d : x)));
    if (d.status !== "TO_CONFIRM" || d.deferred) {
      // Dopo una decisione si apre la consegna successiva ancora da decidere, con il focus sull'intestazione.
      setDrafts((prev) => {
        const next = prev.find((x) => x.id !== d.id && x.status === "TO_CONFIRM" && !x.deferred);
        if (next) {
          patchSession({ expandedId: next.id });
          setFocusToken((t) => t + 1);
        }
        return prev;
      });
    }
  }

  const phase: Phase = session?.phase ?? "idle";
  const allDecided = drafts.length > 0 && drafts.every((d) => d.status !== "TO_CONFIRM" || d.deferred);
  const confirmedKinds = drafts.filter((d) => d.status === "CONFIRMED").map((d) => d.fields.kind)
    .filter(Boolean) as DraftKind[];

  const statusText = useMemo(() => {
    switch (phase) {
      case "idle": return "Scegli un esempio per cominciare.";
      case "processing": return "Sto leggendo la consegna.";
      case "error": return "Puoi continuare a mano. Le modifiche salvate restano disponibili.";
      case "closed": return trial ? closingSentence(trial.summary, confirmedKinds) : "";
      case "review":
        if (allDecided) return "Tutto deciso. Puoi terminare la prova.";
        return session?.method === "ASSISTED" && !session.methodSwitched
          ? foundSentence(drafts.length) : "Inserisci le consegne che leggi nel documento.";
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, drafts, trial, allDecided, session?.method, session?.methodSwitched]);

  return (
    <main className="import" aria-labelledby="page-title">
      <h1 id="page-title" tabIndex={-1}>Controlla cosa c’è da fare</h1>
      <Announcer message={statusText} />
      <p className="status-line" data-testid="status-line" data-phase={phase}>{statusText}</p>
      {message && <p className="notice" role="alert">{message}</p>}

      {phase === "idle" && (
        <form className="start" onSubmit={(e) => { e.preventDefault(); void openCase(); }}>
          <fieldset className="mode">
            <legend>Modalità</legend>
            <label className="radio">
              <input type="radio" name="method" value="MANUAL" checked={method === "MANUAL"}
                onChange={() => setMethod("MANUAL")} /> Manuale
            </label>
            <label className="radio">
              <input type="radio" name="method" value="ASSISTED" checked={method === "ASSISTED"}
                onChange={() => setMethod("ASSISTED")} /> Assistita
            </label>
          </fieldset>
          <div className="field">
            <label htmlFor="case">Esempio</label>
            <select id="case" value={caseId} onChange={(e) => setCaseId(e.target.value)}>
              {catalog.map((c) => <option key={c.caseId} value={c.caseId}>{c.label}</option>)}
            </select>
          </div>
          <button type="submit" className="primary" disabled={busy || !item}>Apri esempio</button>
        </form>
      )}

      {phase !== "idle" && item && session && (
        <div className={`workspace ${narrow ? "narrow" : "wide"}`}>
          <DocumentPane item={item} narrow={narrow}
            onTranscriptOpened={() => patchSession({ transcriptOpened: true })} />
          <section className="drafts-pane" aria-labelledby="drafts-title">
            <h2 id="drafts-title" className="pane-title">
              {session.method === "MANUAL" || session.methodSwitched ? "Inserimento manuale" : "Bozze da controllare"}
            </h2>
            {session.preexisting && (
              <p className="notice">Questo esempio era già stato importato: riapro lo stesso risultato. La prova
                è esclusa dalle misure.</p>
            )}
            {phase === "processing" && (
              <div className="actions">
                <button type="button" className="primary" onClick={switchToManual} disabled={busy}>
                  Passa al manuale
                </button>
              </div>
            )}
            {phase === "error" && (
              <div className="actions">
                <button type="button" className="primary" onClick={switchToManual} disabled={busy}>
                  Continua a mano
                </button>
              </div>
            )}
            {(phase === "review" || phase === "closed") && (
              <>
                <ol className="draft-list">
                  {drafts.map((d, i) => (
                    <DraftCard key={d.id} draft={d} index={i} expanded={session.expandedId === d.id}
                      onExpand={() => { patchSession({ expandedId: d.id }); setFocusToken((t) => t + 1); }}
                      onUpdate={onDraftUpdate} focusToken={focusToken} />
                  ))}
                </ol>
                {phase === "review" && (
                  <div className="actions end">
                    {(session.method === "MANUAL" || session.methodSwitched) && (
                      <button type="button" className="secondary" disabled={busy}
                        onClick={() => addManualDraft(session.trialId)}>Aggiungi una consegna</button>
                    )}
                    <button type="button" className={allDecided ? "primary" : "secondary"} disabled={busy}
                      onClick={finishTrial}>Termina prova</button>
                  </div>
                )}
                {phase === "closed" && (
                  <div className="actions end">
                    <button type="button" className="primary" onClick={newTrial}>Nuova prova</button>
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}

function mergeDrafts(prev: DraftView[], incoming: DraftView[]): DraftView[] {
  const byId = new Map(prev.map((d) => [d.id, d]));
  const merged = incoming.map((d) => {
    const old = byId.get(d.id);
    return old && old.version > d.version ? old : d;
  });
  const ids = new Set(incoming.map((d) => d.id));
  return [...merged, ...prev.filter((d) => !ids.has(d.id))];
}
