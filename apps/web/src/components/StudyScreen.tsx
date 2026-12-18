import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type {
  Exercise, ExerciseSummary, HelpKind, NoteKind, SessionEventIn, SessionView, SummaryAudience, SummaryItem,
  SummaryView,
} from "../api/types";
import { newKey } from "../lib/ids";
import { offlineStore } from "../lib/offline";
import { HELP_LABEL, HELP_ORDER, fold, type LocalSession } from "../lib/study";
import { flush, record, sessionKey } from "../lib/studySync";
import { Announcer } from "./Announcer";

const HEARTBEAT_MS = 30_000;
const LIST_KEY = "exercises";
const exKey = (id: string) => `exercise:${id}`;

/** Blocco del piano da cui si arriva con «Inizia» in Oggi. */
export interface StartContext { planId: string; blockSeq: number; label: string; localTime: string }

/** Contenuti curati in cache: tutti gli esercizi, così lo studio non dipende dalla rete (B14). */
export async function prefetchContent(): Promise<ExerciseSummary[]> {
  const store = offlineStore();
  const list = await api<ExerciseSummary[]>("/v1/study/exercises");
  await store.set(LIST_KEY, list);
  await Promise.all(list.map(async (e) => store.set(exKey(e.id), await api<Exercise>(`/v1/study/exercises/${e.id}`))));
  return list;
}

const isNetwork = (err: unknown) => !(err instanceof ApiError);

function noteId(session: LocalSession, kind: NoteKind): string {
  // Una nota privata e una domanda per sessione, modificabili: stesso id a ogni salvataggio.
  return session.notes.find((n) => n.kind === kind)?.id ?? newKey();
}

/** Studio (B13, B14, RF07, RF08): un passaggio alla volta, aiuti senza sequenza, pausa e ripresa anche offline. */
export function StudyScreen({ userId, profileId, start, onStartUsed, onToday }: {
  userId: string;
  profileId: string;
  start: StartContext | null;
  onStartUsed: () => void;
  onToday: () => void;
}) {
  const store = offlineStore();
  const [list, setList] = useState<ExerciseSummary[] | null>(null);
  const [session, setSession] = useState<SessionView | null>(null);
  const [exercise, setExercise] = useState<Exercise | null>(null);
  const [pending, setPending] = useState<SessionEventIn[]>([]);
  const [offline, setOffline] = useState(!navigator.onLine);
  const [message, setMessage] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [chooser, setChooser] = useState(false);
  const [busy, setBusy] = useState(false);
  const focusNext = useRef<string | null>(null);
  const loaded = useRef(false);

  const steps = useMemo(() => exercise?.steps.map((s) => s.id) ?? [], [exercise]);
  const local: LocalSession | null = useMemo(() => session && exercise ? fold(steps, session, pending) : null,
    [session, exercise, pending, steps]);

  const refreshPending = useCallback(async (sid: string) => {
    setPending((await store.queued(userId, sid)).map((q) => q.event));
  }, [store, userId]);

  const adopt = useCallback(async (incoming: SessionView | null) => {
    // Una risposta arrivata tardi non riporta indietro la stessa sessione: vale quella con più eventi.
    const cached = incoming ? await store.get<SessionView>(sessionKey(userId)) : null;
    const s = incoming && cached && cached.id === incoming.id && cached.events > incoming.events ? cached : incoming;
    setSession(s);
    if (!s) {
      setExercise(null);
      setPending([]);
      await store.del(sessionKey(userId));
      return;
    }
    await store.set(sessionKey(userId), s);
    setExercise((await store.get<Exercise>(exKey(s.exerciseId))) ?? null);
    await refreshPending(s.id);
  }, [store, userId, refreshPending]);

  const sync = useCallback(async (keepalive = false) => {
    const r = await flush(userId, { keepalive });
    setOffline(r.offline);
    const cached = await store.get<SessionView>(sessionKey(userId)); // flush l'ha già aggiornata se più recente
    if (cached) {
      setSession((cur) => (cur && cur.id === cached.id ? cached : cur));
      await refreshPending(cached.id);
    }
    return r;
  }, [store, userId, refreshPending]);

  /** Registra un'azione: subito sul dispositivo, poi verso il server se c'è rete. */
  const act = useCallback(async (e: Omit<SessionEventIn, "eventId" | "seq" | "at">, said?: string, focus?: string) => {
    if (!session) return;
    await record(userId, session.id, e);
    await refreshPending(session.id);
    if (said) setAnnounce(said);
    if (focus) focusNext.current = focus;
    void sync(e.type === "PAUSE");
  }, [session, userId, refreshPending, sync]);

  // Apertura: prima la cache (anche senza rete), poi il server.
  useEffect(() => {
    if (loaded.current) return;
    loaded.current = true;
    void (async () => {
      setList((await store.get<ExerciseSummary[]>(LIST_KEY)) ?? null);
      const cached = await store.get<SessionView>(sessionKey(userId));
      if (cached) {
        await adopt(cached);
        const ex = await store.get<Exercise>(exKey(cached.exerciseId));
        const queued = (await store.queued(userId, cached.id)).map((q) => q.event);
        const now = ex ? fold(ex.steps.map((s) => s.id), cached, queued) : null;
        if (now?.state === "ACTIVE") {
          // Riapertura dopo una chiusura senza pausa: il server chiude il tempo all'ultimo segnale (RN02).
          await record(userId, cached.id, { type: "PAUSE", reason: "RECOVERED" });
          await refreshPending(cached.id);
        }
      }
      try {
        setList(await prefetchContent());
        const open = await api<SessionView[]>(`/v1/profiles/${profileId}/sessions?open=true`);
        if (open[0]) await adopt(open[0]);
        else if (cached && cached.state !== "COMPLETED") {
          const fresh = await api<SessionView>(`/v1/sessions/${cached.id}`).catch(() => null);
          await adopt(fresh);
        }
        await sync();
      } catch (err) {
        if (isNetwork(err)) setOffline(true);
        else setMessage("Non riesco a leggere la sessione. Riprova.");
      }
    })();
  }, [store, userId, profileId, adopt, refreshPending, sync]);

  // Rete che torna: si svuota la coda.
  useEffect(() => {
    const on = () => void sync();
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, [sync]);

  // Schermo chiuso o app in secondo piano: pausa subito (RN02). Segnale ogni 30 s mentre si studia.
  const active = local?.state === "ACTIVE";
  useEffect(() => {
    if (!active) return;
    const hidden = () => {
      if (document.visibilityState === "hidden") void act({ type: "PAUSE", reason: "HIDDEN" });
    };
    document.addEventListener("visibilitychange", hidden);
    const beat = window.setInterval(() => {
      if (document.visibilityState === "visible") void act({ type: "HEARTBEAT" });
    }, HEARTBEAT_MS);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      window.clearInterval(beat);
    };
  }, [active, act]);

  useEffect(() => {
    if (!focusNext.current) return;
    const el = document.getElementById(focusNext.current);
    if (el) {
      focusNext.current = null;
      el.focus();
    }
  });

  async function begin(ex: ExerciseSummary) {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const body = { profileId, exerciseId: ex.id, ...(start
        ? { planId: start.planId, blockSeq: start.blockSeq, localTime: start.localTime } : {}) };
      const s = await api<SessionView>("/v1/sessions", { method: "POST", idempotencyKey: newKey(), body });
      if (!(await store.get<Exercise>(exKey(ex.id)))) {
        await store.set(exKey(ex.id), await api<Exercise>(`/v1/study/exercises/${ex.id}`));
      }
      onStartUsed();
      await adopt(s);
      setAnnounce(`Iniziato: ${ex.title}. Passaggio 1.`);
      focusNext.current = "step-title";
    } catch (err) {
      if (isNetwork(err)) {
        setOffline(true);
        setMessage("Per iniziare un esercizio serve la rete. Una sessione già iniziata si riprende anche offline.");
      } else if (err instanceof ApiError && err.problem.code === "SESSION_OPEN") {
        setMessage("C'è già una sessione aperta: riprendila o concludila.");
      } else setMessage("Non sono riuscito a iniziare. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  async function another() {
    await adopt(null);
    focusNext.current = "page-title";
  }

  const pendingCount = pending.length;

  return (
    <main className="study" aria-labelledby="page-title">
      <h1 id="page-title" tabIndex={-1}>Studio</h1>
      <Announcer message={announce} />
      {offline && (
        <p className="notice offline" role="status" data-testid="offline">
          Sei offline. Puoi continuare: le modifiche restano sul dispositivo e partono quando torna la rete.
          {pendingCount > 0 && <> ({pendingCount === 1 ? "1 modifica in attesa" : `${pendingCount} modifiche in attesa`})</>}
        </p>
      )}
      {message && <p className="notice" role="alert">{message}</p>}

      {!session && (
        <section aria-labelledby="choose-title">
          <h2 id="choose-title">Scegli un esercizio</h2>
          {start && <p className="hint" data-testid="from-plan">Per il blocco «{start.label}» del piano di oggi.</p>}
          {!list && <p>{offline ? "Senza rete e senza esercizi salvati: riapri Studio quando torna la rete." : "Carico…"}</p>}
          <ul className="exercise-list">
            {list?.map((e) => (
              <li key={e.id} className="card exercise">
                <h3>{e.title}</h3>
                <p className="hint">{e.subject} · {e.topic} · {e.steps} passaggi</p>
                <button type="button" className="primary" disabled={busy} aria-label={`Inizia: ${e.title}`}
                  onClick={() => void begin(e)}>Inizia</button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {session && !exercise && <p>Contenuti dell'esercizio non disponibili su questo dispositivo. Riapri con la rete.</p>}

      {session && exercise && local && (
        <>
          <header className="study-head">
            <h2 id="study-title">{exercise.title}</h2>
            <p className="hint">{exercise.subject}{session.blockLabel ? ` · blocco «${session.blockLabel}» del piano` : ""}
              {!exercise.reviewed && " · contenuto curato da Passo, in attesa di revisione del tutor"}</p>
          </header>
          <details className="statement" open={local.state !== "COMPLETED"}>
            <summary>Consegna</summary>
            <p data-testid="statement">{exercise.statement}</p>
          </details>

          {local.state === "ACTIVE" && (
            <ActiveStep exercise={exercise} local={local} chooser={chooser} setChooser={setChooser} act={act} />
          )}

          {local.state === "PAUSED" && (
            <section className="card paused" aria-labelledby="paused-title" data-testid="paused">
              <h3 id="paused-title" tabIndex={-1}>In pausa</h3>
              <p>Prenditi il tempo che ti serve: la pausa non conta come studio e non toglie nulla.</p>
              {local.currentStepId && (
                <p data-testid="resume-point">Riprenderai da: passaggio {local.stepsDone.length + 1} di {steps.length} ·{" "}
                  {exercise.steps.find((s) => s.id === local.currentStepId)?.title}
                  {local.visibleHelp && <>, con l'aiuto «{HELP_LABEL[local.visibleHelp.kind]}» aperto</>}.</p>
              )}
              <div className="actions">
                <button type="button" className="primary" id="resume"
                  onClick={() => void act({ type: "RESUME" }, "Ripreso. Sei sullo stesso passaggio.", "step-title")}>
                  Riprendi
                </button>
                <button type="button" className="secondary"
                  onClick={() => void act({ type: "FINISH" }, "Esercizio concluso.", "summary-title")}>
                  Ho finito l'esercizio
                </button>
              </div>
            </section>
          )}

          {local.state !== "COMPLETED" && <Notes local={local} act={act} />}

          {local.state === "COMPLETED" && (
            <Summary session={session} pendingCount={pendingCount} offline={offline} local={local} exercise={exercise}
              onAnother={() => void another()} onToday={session.planId ? onToday : undefined} act={act} />
          )}
        </>
      )}
    </main>
  );
}

type Act = (e: Omit<SessionEventIn, "eventId" | "seq" | "at">, said?: string, focus?: string) => Promise<void>;

function ActiveStep({ exercise, local, chooser, setChooser, act }: {
  exercise: Exercise;
  local: LocalSession;
  chooser: boolean;
  setChooser: (v: boolean) => void;
  act: Act;
}) {
  const index = exercise.steps.findIndex((s) => s.id === local.currentStepId);
  const step = exercise.steps[index];
  const [question, setQuestion] = useState(() => local.notes.find((n) => n.kind === "QUESTION")?.body ?? "");
  if (!step) return null;
  const visible = local.visibleHelp;
  const kinds = HELP_ORDER.filter((k) => k === "HUMAN" || step.helps[k]);
  const seen = (k: HelpKind) => local.openedHelps.some((h) => h.stepId === step.id && h.kind === k);

  function openHelp(k: HelpKind) {
    setChooser(false);
    void act({ type: "HELP_OPENED", stepId: step.id, kind: k }, `${HELP_LABEL[k]} aperto.`, "help-title");
  }

  return (
    <section className="card step" aria-labelledby="step-title" data-testid="step">
      <p className="hint step-count">Passaggio {index + 1} di {exercise.steps.length}</p>
      <h3 id="step-title" tabIndex={-1}>{step.title}</h3>
      <p className="step-prompt">{step.prompt}</p>
      <div className="actions">
        <button type="button" className="primary" onClick={() => {
          setChooser(false);
          const last = index === exercise.steps.length - 1;
          void act({ type: "STEP_DONE", stepId: step.id },
            last ? "Ultimo passaggio fatto. Esercizio concluso." : `Passaggio ${index + 2}.`,
            last ? "summary-title" : "step-title");
        }}>Ho finito questo passaggio</button>
        <button type="button" className="secondary" aria-expanded={chooser} aria-controls="help-chooser"
          onClick={() => setChooser(!chooser)}>Mi sono bloccato</button>
        <button type="button" className="secondary" onClick={() => {
          setChooser(false);
          void act({ type: "PAUSE", reason: "USER" }, "In pausa.", "resume");
        }}>Pausa</button>
      </div>

      {chooser && (
        <div id="help-chooser" className="help-chooser" role="group" aria-labelledby="chooser-title">
          <p id="chooser-title"><strong>Che aiuto vuoi?</strong> Scegli tu, in qualsiasi ordine. Nessuno è obbligatorio.</p>
          <div className="actions">
            {kinds.map((k) => (
              <button key={k} type="button" className="secondary small" onClick={() => openHelp(k)}>
                {HELP_LABEL[k]}{seen(k) && <span className="hint"> (già visto)</span>}
              </button>
            ))}
          </div>
        </div>
      )}

      {visible && visible.stepId === step.id && (
        <section className="help-panel" aria-labelledby="help-title" data-testid="help">
          <h4 id="help-title" tabIndex={-1}>{HELP_LABEL[visible.kind]}
            {visible.kind !== "HUMAN" && <span className="badge">Scheda Passo</span>}</h4>
          {visible.kind === "HUMAN" ? (
            <>
              <p>Chiedi a un adulto di casa o al tutor: è sempre possibile, anche senza rete. Se vuoi, scrivi qui la
                domanda. Resta nelle tue note e decidi tu a chi mostrarla nel riepilogo.</p>
              <div className="field">
                <label htmlFor="question">La tua domanda</label>
                <textarea id="question" rows={3} maxLength={1000} value={question}
                  onChange={(e) => setQuestion(e.target.value)} />
              </div>
              <button type="button" className="secondary small" onClick={() => void act({
                type: "NOTE_SAVED", noteId: noteId(local, "QUESTION"), noteKind: "QUESTION", body: question,
              }, question.trim() ? "Domanda salvata." : "Domanda tolta.")}>Salva la domanda</button>
            </>
          ) : (
            <p data-testid="help-text">{step.helps[visible.kind]}</p>
          )}
          <button type="button" className="link-button" onClick={() => void act(
            { type: "HELP_CLOSED", stepId: step.id, kind: visible.kind }, "Aiuto chiuso.", "step-title")}>
            Chiudi l'aiuto
          </button>
        </section>
      )}

      <div className="actions end">
        <button type="button" className="link-button"
          onClick={() => void act({ type: "FINISH" }, "Esercizio concluso.", "summary-title")}>
          Ho finito l'esercizio
        </button>
      </div>
    </section>
  );
}

function Notes({ local, act }: { local: LocalSession; act: Act }) {
  const saved = local.notes.find((n) => n.kind === "PRIVATE")?.body ?? "";
  const [text, setText] = useState(saved);
  return (
    <details className="notes">
      <summary>Nota privata (solo per te)</summary>
      <div className="field">
        <label htmlFor="private-note">Nota privata</label>
        <textarea id="private-note" rows={3} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
        <p className="hint">Non entra in nessun riepilogo, a meno che tu non la scelga.</p>
      </div>
      <button type="button" className="secondary small" onClick={() => void act({
        type: "NOTE_SAVED", noteId: noteId(local, "PRIVATE"), noteKind: "PRIVATE", body: text,
      }, text.trim() ? "Nota salvata." : "Nota tolta.")}>Salva la nota</button>
    </details>
  );
}

const AUDIENCE: Record<SummaryAudience, string> = { FAMILY: "Famiglia", TUTOR: "Tutor" };

/** Riepilogo selettivo (B17, RF10): lo studente sceglie le voci; anteprima sul dispositivo, nessun invio. */
function Summary({ session, local, exercise, pendingCount, offline, onAnother, onToday, act }: {
  session: SessionView;
  local: LocalSession;
  exercise: Exercise;
  pendingCount: number;
  offline: boolean;
  onAnother: () => void;
  onToday?: () => void;
  act: Act;
}) {
  const [audience, setAudience] = useState<SummaryAudience>("FAMILY");
  const [items, setItems] = useState<SummaryItem[] | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [preview, setPreview] = useState<SummaryView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const ready = pendingCount === 0 && session.state === "COMPLETED";

  const loadItems = useCallback(async () => {
    try {
      const its = await api<SummaryItem[]>(`/v1/sessions/${session.id}/summary-items`);
      setItems(its);
      setError(null);
      return its;
    } catch {
      setError("Il riepilogo si prepara quando torna la rete.");
      return null;
    }
  }, [session.id]);

  useEffect(() => {
    if (!ready) return;
    void loadItems().then((its) => its && setChosen(new Set(its.filter((i) => i.defaultFor.includes(audience))
      .map((i) => i.id))));
    // La selezione iniziale cambia solo con il destinatario.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, session.lastEventAt, loadItems]);

  useEffect(() => {
    if (preview) document.getElementById("preview-title")?.focus();
  }, [preview]);

  function choose(a: SummaryAudience) {
    setAudience(a);
    setPreview(null);
    if (items) setChosen(new Set(items.filter((i) => i.defaultFor.includes(a)).map((i) => i.id)));
  }

  async function show() {
    try {
      const v = await api<SummaryView>(`/v1/sessions/${session.id}/summaries`, {
        method: "POST", idempotencyKey: newKey(), body: { audience, include: items!.filter((i) => chosen.has(i.id)).map((i) => i.id) },
      });
      setPreview(v);
    } catch {
      setError("Anteprima non disponibile senza rete. Riprova quando torna la connessione.");
    }
  }

  const doneSteps = local.stepsDone.length;
  return (
    <section className="card summary" aria-labelledby="summary-title" data-testid="summary">
      <h3 id="summary-title" tabIndex={-1}>Riepilogo</h3>
      <p>Hai segnato {doneSteps === 1 ? "1 passaggio" : `${doneSteps} passaggi`} su {exercise.steps.length}. Scegli tu cosa
        mostrare: niente viene inviato.</p>
      {!ready && <p className="hint">{offline ? "Il riepilogo si prepara quando torna la rete."
        : "Sto salvando le ultime modifiche…"}</p>}
      {!local.notes.some((n) => n.kind === "QUESTION") && (
        <div className="field">
          <label htmlFor="final-question">Una domanda per il tutor (facoltativa)</label>
          <textarea id="final-question" rows={2} maxLength={1000} value={question}
            onChange={(e) => setQuestion(e.target.value)} />
          <button type="button" className="secondary small" disabled={!question.trim()} onClick={() => void act({
            type: "NOTE_SAVED", noteId: newKey(), noteKind: "QUESTION", body: question,
          }, "Domanda salvata.")}>Aggiungi la domanda</button>
        </div>
      )}
      {error && <p className="notice" role="alert">{error}</p>}
      {items && ready && (
        <>
          <fieldset className="audience">
            <legend>Per chi è l'anteprima</legend>
            {(["FAMILY", "TUTOR"] as const).map((a) => (
              <label key={a} className="check">
                <input type="radio" name="audience" checked={audience === a} onChange={() => choose(a)} />
                {AUDIENCE[a]}
              </label>
            ))}
          </fieldset>
          <fieldset>
            <legend>Cosa mostrare</legend>
            <ul className="summary-items">
              {items.map((i) => (
                <li key={i.id}>
                  <label className="check">
                    <input type="checkbox" checked={chosen.has(i.id)} onChange={(e) => {
                      setPreview(null);
                      setChosen((c) => {
                        const n = new Set(c);
                        if (e.target.checked) n.add(i.id);
                        else n.delete(i.id);
                        return n;
                      });
                    }} />
                    <span><strong>{i.label}</strong>{i.kind === "PRIVATE_NOTE" && " (solo per te, se non la scegli)"}: {i.text}</span>
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>
          <button type="button" className="primary" onClick={() => void show()}>Mostra l'anteprima</button>
        </>
      )}
      {preview && (
        <section className="preview" aria-labelledby="preview-title" data-testid="preview">
          <h4 id="preview-title" tabIndex={-1}>Anteprima per {preview.audience === "FAMILY" ? "la famiglia" : "il tutor"}</h4>
          <p className="hint">Nessun invio: mostra questo schermo a chi vuoi.</p>
          <p><strong>{preview.title}</strong></p>
          {preview.items.length === 0 ? <p>Nessuna voce scelta.</p> : (
            <dl>
              {preview.items.map((i) => (
                <div key={i.id}><dt>{i.label}</dt><dd>{i.text}</dd></div>
              ))}
            </dl>
          )}
        </section>
      )}
      <div className="actions">
        <button type="button" className="secondary" onClick={onAnother}>Prova un altro esercizio</button>
        {onToday && <button type="button" className="secondary" onClick={onToday}>Torna a Oggi</button>}
      </div>
      <p className="hint">Al prossimo esercizio prova prima da solo: tutti gli aiuti restano disponibili.</p>
    </section>
  );
}
