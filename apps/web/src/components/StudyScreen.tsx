import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type {
  Exercise, ExerciseSummary, Features, HelpKind, HelpResponse, MissingItem, NoteKind, PageLink, SessionEventIn, SessionView,
  SourceView, SummaryAudience, SummaryItem, SummaryView, TrainingView,
} from "../api/types";
import { newKey } from "../lib/ids";
import { nowHHMM } from "../lib/plan";
import { offlineStore } from "../lib/offline";
import { HELP_LABEL, HELP_ORDER, fold, type LocalSession } from "../lib/study";
import { FINAL, ofPhase, TOGETHER } from "../lib/training";
import { flush, newer, record, sessionKey } from "../lib/studySync";
import { usePinOpen } from "../lib/pinLock";
import { Announcer } from "./Announcer";
import { AttemptCard } from "./AttemptCard";
import { FormularyPanel } from "./FormularyPanel";
import { LearningPanel } from "./LearningPanel";
import { type OralEntry, OralPanel } from "./oral/OralPanel";
import { leadsToNext } from "./NextStep";
import { PinGate } from "./PinGate";
import { PhaseBody, TrainingEnd, TrainingTimer } from "./TrainingSession";
import { pagesLabel, PageViewer } from "./SourcesScreen";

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

const own = (n: { sourceIds?: string[] }) => !n.sourceIds?.length;

function noteId(session: LocalSession, kind: NoteKind): string {
  // Una nota privata e una domanda per sessione, modificabili: stesso id a ogni salvataggio. Le note salvate da
  // un indizio con fonte sono a parte (spariscono se la fonte viene eliminata).
  return session.notes.find((n) => n.kind === kind && own(n))?.id ?? newKey();
}

/** Indizio con fonte (B16): stato condiviso tra il passaggio e il pannello dell'aiuto. */
export interface AiState {
  help: HelpResponse | null;
  busy: boolean;
  offline: boolean;
  ask: (stepId: string) => Promise<void>;
  load: (stepId: string) => Promise<void>;
  onSources: () => void;
}

/** Studio (B13, B14, RF07, RF08): un passaggio alla volta, aiuti senza sequenza, pausa e ripresa anche offline. */
export function StudyScreen({ userId, profileId, hasPin = false, start, repeat = null, onRepeatUsed, onStartUsed, onToday,
  onSources }: {
  userId: string;
  profileId: string;
  hasPin?: boolean;
  start: StartContext | null;
  onStartUsed: () => void;
  onToday: () => void;
  onSources: () => void;
  /** CR-004: «Ripeti» da Oggi, legato al blocco del piano. */
  repeat?: OralEntry | null;
  onRepeatUsed?: () => void;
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
  const [aiHelp, setAiHelp] = useState<HelpResponse | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [ready, setReady] = useState<SourceView[] | null>(null);
  const [checked, setChecked] = useState(false); // sessione aperta già cercata (cache e, se c'è rete, server)
  const [guided, setGuided] = useState(false); // I4: elenco degli esercizi guidati al posto del libro
  const [learning, setLearning] = useState(false); // CR-003 I7: «Cosa sto imparando» al posto del lavoro
  const autoStarted = useRef(false);
  const [oralOn, setOralOn] = useState(false); // CR-004: solo se il server dice che la funzione c'è
  const [oral, setOral] = useState(false); // «Ripeti con Passo» al posto del lavoro
  const backToEntry = useRef(false);
  const [oralEntry, setOralEntry] = useState<OralEntry | null>(null);

  const steps = useMemo(() => exercise?.steps.map((s) => s.id) ?? [], [exercise]);
  const local: LocalSession | null = useMemo(() => session && exercise ? fold(steps, session, pending) : null,
    [session, exercise, pending, steps]);

  // Letture della coda in volo: vale solo l'ultima iniziata. Una lettura partita prima di un'azione (per esempio
  // dall'apertura, ancora in corso quando si preme Riprendi) e finita dopo riportava indietro lo stato per un
  // istante: il passaggio spariva e il focus andava perso (B13 «Scegli la formula», intermittente).
  const pendingRead = useRef(0);
  const refreshPending = useCallback(async (sid: string) => {
    const mine = ++pendingRead.current;
    const queued = (await store.queued(userId, sid)).map((q) => q.event);
    if (mine === pendingRead.current) setPending(queued);
  }, [store, userId]);

  const adopt = useCallback(async (incoming: SessionView | null) => {
    // Una risposta arrivata tardi non riporta indietro la stessa sessione: vale quella con più eventi.
    const cached = incoming ? await store.get<SessionView>(sessionKey(userId)) : null;
    const s = incoming && cached && cached.id === incoming.id && !newer(incoming, cached) ? cached : incoming;
    setSession(s);
    if (!s) {
      setExercise(null);
      setPending([]);
      await store.del(sessionKey(userId));
      return;
    }
    await store.set(sessionKey(userId), s);
    // I4: il percorso sul libro arriva con la sessione e si salva come un esercizio, così si riapre anche offline.
    if (s.book) await store.set(exKey(s.exerciseId), s.book);
    // I10: l'allenamento porta con sé i suoi testi e non occupa il posto dell'esercizio del catalogo.
    setExercise(s.training?.exercise ?? (await store.get<Exercise>(exKey(s.exerciseId))) ?? null);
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
        const ex = cached.training?.exercise ?? await store.get<Exercise>(exKey(cached.exerciseId));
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
      setChecked(true);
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

  // Focus dopo un'azione. Se subito dopo l'elemento viene sostituito (per esempio una risposta del server che arriva
  // mentre si preme Riprendi), il focus finirebbe sul body: per un attimo lo si rimette sullo stesso elemento
  // (B13 «Scegli la formula», intermittente in CI).
  const focusHold = useRef<{ id: string; until: number } | null>(null);
  useEffect(() => {
    if (focusNext.current) {
      const el = document.getElementById(focusNext.current);
      if (el) {
        focusHold.current = { id: focusNext.current, until: Date.now() + 1500 };
        focusNext.current = null;
        el.focus();
      }
      return;
    }
    const hold = focusHold.current;
    if (!hold) return;
    if (Date.now() > hold.until) {
      focusHold.current = null;
      return;
    }
    const lost = !document.activeElement || document.activeElement === document.body;
    if (lost) document.getElementById(hold.id)?.focus();
  });

  // Materiali della famiglia pronti, per sceglierli nella sessione (RF14). Mai in cache sul dispositivo.
  useEffect(() => {
    if (!session || session.state === "COMPLETED" || offline) return;
    api<SourceView[]>("/v1/sources").then((all) => setReady(all.filter((x) => x.status === "READY")))
      .catch(() => setReady(null));
  }, [session?.id, session?.state, offline]); // eslint-disable-line react-hooks/exhaustive-deps

  async function chooseSources(ids: string[]) {
    if (!session) return;
    try {
      const v = await api<SessionView>(`/v1/sessions/${session.id}/sources`, { method: "PUT", body: { sourceIds: ids } });
      await adopt(v);
      setAnnounce(ids.length ? `Materiali scelti: ${ids.length}.` : "Nessun materiale scelto.");
    } catch {
      setMessage("Non riesco a salvare la scelta dei materiali. Riprova con la rete.");
    }
  }

  const askAi = useCallback(async (stepId: string) => {
    if (!session) return;
    setAiBusy(true);
    setChooser(false);
    try {
      const r = await api<HelpResponse>(`/v1/sessions/${session.id}/help`, {
        method: "POST", body: { requestId: newKey(), stepId },
      });
      setAiHelp(r); // solo in memoria: il testo dell'indizio non va nella cache del dispositivo (B19)
      await act({ type: "HELP_OPENED", stepId, kind: "AI_HINT" }, r.ai.status === "OK"
        ? "Indizio dal tuo materiale aperto." : "Nessun indizio dal tuo materiale. C'è la Scheda Passo.", "help-title");
    } catch (err) {
      if (isNetwork(err)) setOffline(true);
      setMessage("L'indizio dal tuo materiale richiede la rete. Gli aiuti della Scheda Passo restano disponibili.");
    } finally {
      setAiBusy(false);
    }
  }, [session, act]);

  const loadAi = useCallback(async (stepId: string) => {
    if (!session) return;
    const ref = [...session.aiHelps].reverse().find((a) => a.stepId === stepId);
    if (!ref) return;
    try {
      setAiHelp(await api<HelpResponse>(`/v1/sessions/${session.id}/help/${ref.requestId}`));
    } catch (err) {
      if (isNetwork(err)) setOffline(true);
    }
  }, [session]);

  const ai: AiState = { help: aiHelp, busy: aiBusy, offline, ask: askAi, load: loadAi, onSources };

  // Blocco del piano a cui legare la sessione: da «Inizia» in Oggi, oppure dal percorso sul libro appena aperto.
  const planCtx = start ? { planId: start.planId, blockSeq: start.blockSeq, localTime: start.localTime }
    : session?.book && session.planId && session.blockSeq != null
      ? { planId: session.planId, blockSeq: session.blockSeq, localTime: nowHHMM() } : null;
  const planLabel = start?.label ?? (session?.book ? session.blockLabel : null);

  /** ex nullo: percorso sul libro dal blocco del piano (I4). Altrimenti l'esercizio guidato scelto. fromGoal:
   *  esercizio dell'obiettivo (I7), fuori dal piano: non fa avanzare nessun compito. */
  async function begin(ex: ExerciseSummary | null, fromGoal = false) {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const body = { profileId, ...(ex ? { exerciseId: ex.id } : {}), ...((!fromGoal && planCtx) || {}) };
      const s = await api<SessionView>("/v1/sessions", { method: "POST", idempotencyKey: newKey(), body });
      if (ex && !(await store.get<Exercise>(exKey(ex.id)))) {
        await store.set(exKey(ex.id), await api<Exercise>(`/v1/study/exercises/${ex.id}`));
      }
      onStartUsed();
      setGuided(false);
      setLearning(false);
      await adopt(s);
      setAnnounce(`Iniziato: ${ex?.title ?? s.book?.title ?? "attività"}. Passaggio 1.`);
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

  // I4: «Inizia» in Oggi apre subito il lavoro del blocco (il libro), senza passare dall'elenco degli esercizi.
  useEffect(() => {
    if (!start || !checked || session || autoStarted.current) return;
    autoStarted.current = true;
    void begin(null);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  async function another() {
    await adopt(null);
    focusNext.current = "page-title";
  }

  useEffect(() => {
    if (offline) return;
    api<Features>("/v1/features").then((f) => setOralOn(!!f.oral)).catch(() => setOralOn(false));
  }, [offline]);

  function openOral() {
    // Chi ripete ad alta voce non sta facendo l'esercizio: la sessione aperta va in pausa, e resta lì.
    if (local?.state === "ACTIVE") void act({ type: "PAUSE", reason: "USER" }, "Esercizio in pausa.");
    setOral(true);
  }

  // Da Oggi si arriva direttamente alla prova, con il blocco già scelto.
  useEffect(() => {
    if (!repeat || !oralOn || !checked) return;
    setOralEntry(repeat);
    onRepeatUsed?.();
    openOral();
  }, [repeat, oralOn, checked]); // eslint-disable-line react-hooks/exhaustive-deps

  function closeOral() {
    setOralEntry(null);
    setOral(false);
    backToEntry.current = true;
  }

  // Il fuoco torna al pulsante quando il pulsante c'è davvero: prima React deve averlo ridisegnato.
  useEffect(() => {
    if (oral || !backToEntry.current) return;
    const button = document.getElementById("oral-entry");
    if (!button) return;
    backToEntry.current = false;
    button.focus();
  });

  // Senza una sessione aperta sta in alto, dove si trova; con una sessione aperta in fondo, per non coprirla.
  const entry = oralOn && checked && !learning && (
    <section className="card oral-entry" aria-labelledby="oral-entry-title">
      <div>
        <h2 id="oral-entry-title">Ripeti con Passo</h2>
        <p className="hint">Racconta un argomento ad alta voce, poi rileggi il testo.
          {local?.state === "ACTIVE" && " L'esercizio aperto va in pausa."}</p>
      </div>
      <button type="button" className="secondary" id="oral-entry" onClick={openOral}>Apri «Ripeti con Passo»</button>
    </section>
  );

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

      {oral && <OralPanel profileId={profileId} hasPin={hasPin} start={oralEntry} onClose={closeOral} />}

      {/* Nascosto e non smontato mentre si ripete: il lavoro aperto resta com'è. */}
      <div hidden={oral}>
      <LearningPanel profileId={profileId} open={learning} ready={checked && !busy}
        current={local && local.state !== "COMPLETED" && exercise ? { exerciseId: exercise.id, title: exercise.title } : null}
        onOpen={setLearning} onAnnounce={setAnnounce} onStart={(ex) => void begin(ex, true)} />

      {/* Nascosto e non smontato: una nota o una domanda a metà non si perde guardando le competenze. */}
      <div hidden={learning}>
      {!session && !start && entry}
      {start && !session && !message && <p className="hint" role="status">Apro il lavoro del blocco «{start.label}»…</p>}
      {((!session && !start) || guided || (!session && !!message)) && (
        <section aria-labelledby="choose-title">
          <h2 id="choose-title" tabIndex={-1}>{guided ? "Scegli un esercizio guidato" : "Scegli un esercizio"}</h2>
          {planLabel && <p className="hint" data-testid="from-plan">Per il blocco «{planLabel}» del piano di oggi.</p>}
          {guided && (
            <button type="button" className="link-button" onClick={() => { setGuided(false); focusNext.current = "step-title"; }}>
              Torna al libro
            </button>
          )}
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

      {session && exercise && local && !guided && (
        <>
          <header className="study-head">
            <h2 id="study-title">{exercise.title}</h2>
            <p className="hint">{exercise.subject}{session.blockLabel ? ` · blocco «${session.blockLabel}» del piano` : ""}
              {!exercise.reviewed && " · contenuto curato da Passo, in attesa di revisione del tutor"}</p>
            {session.book && session.events === 0 && pendingCount === 0 && local.state === "ACTIVE" && (
              <button type="button" className="link-button" data-testid="guided-instead" onClick={() => {
                setGuided(true);
                focusNext.current = "choose-title";
              }}>Preferisci un esercizio guidato di Passo?</button>
            )}
          </header>
          {!session.training && (
            <details className="statement" open={local.state !== "COMPLETED"}>
              <summary>Consegna</summary>
              <p data-testid="statement">{exercise.statement}</p>
            </details>
          )}
          {session.training && local.state === "ACTIVE" && (
            <TrainingTimer key={session.id} local={local} minutes={session.training.minutes}
              onClose={() => void act({ type: "FINISH" }, "Allenamento chiuso.", "summary-title")}
              onPause={() => void act({ type: "PAUSE", reason: "USER" }, "In pausa.", "resume")} />
          )}

          {local.state !== "COMPLETED" && (
            <SessionSources session={session} ready={ready} offline={offline} onChoose={(ids) => void chooseSources(ids)}
              onSources={onSources} />
          )}

          {local.state === "ACTIVE" && (
            <ActiveStep exercise={exercise} local={local} chooser={chooser} setChooser={setChooser} act={act} ai={ai}
              pin={{ profileId, hasPin }} onBook={!!session.book} training={session.training ?? undefined} offline={offline} />
          )}

          {local.state === "PAUSED" && (
            <section className="card paused" aria-labelledby="paused-title" data-testid="paused">
              <h3 id="paused-title" tabIndex={-1}>In pausa</h3>
              <p>Prenditi il tempo che ti serve: la pausa non conta come studio e non toglie nulla.</p>
              {local.currentStepId && (
                <p data-testid="resume-point">Riprenderai da: {session.training ? "fase" : "passaggio"} {local.stepsDone.length + 1} di {steps.length} ·{" "}
                  {exercise.steps.find((s) => s.id === local.currentStepId)?.title}
                  {local.visibleHelp && <>, con l'aiuto «{HELP_LABEL[local.visibleHelp.kind]}» aperto</>}.</p>
              )}
              <div className="actions">
                <button type="button" className="primary" id="resume"
                  onClick={() => void act({ type: "RESUME" }, "Ripreso. Sei sullo stesso passaggio.", "step-title")}>
                  Riprendi
                </button>
                <button type="button" className="secondary"
                  onClick={() => void act({ type: "FINISH" }, session.training ? "Allenamento chiuso." : "Esercizio concluso.", "summary-title")}>
                  {session.training ? "Chiudi per oggi" : "Ho finito l'esercizio"}
                </button>
              </div>
            </section>
          )}

          {local.state !== "COMPLETED" && !session.book && (
            <FormularyPanel sessionId={session.id} hasSources={session.sourceIds.length > 0} offline={offline}
              missingText={missingText} onSources={onSources} />
          )}

          {local.state !== "COMPLETED" && (
            <PinGate profileId={profileId} hasPin={hasPin} what="Note private e domande">
              <Notes local={local} act={act} />
            </PinGate>
          )}

          {local.state === "COMPLETED" && (
            <Summary session={session} pendingCount={pendingCount} offline={offline} local={local} exercise={exercise}
              onAnother={() => void another()} onToday={session.planId || session.training ? onToday : undefined} act={act}
              onNext={() => {
                setLearning(true);
                focusNext.current = "learning-title";
              }}
              pin={{ profileId, hasPin }} />
          )}
        </>
      )}
      </div>

      {!!session && entry}
      </div>
    </main>
  );
}

type Act = (e: Omit<SessionEventIn, "eventId" | "seq" | "at">, said?: string, focus?: string) => Promise<void>;

function SessionSources({ session, ready, offline, onChoose, onSources }: {
  session: SessionView;
  ready: SourceView[] | null;
  offline: boolean;
  onChoose: (ids: string[]) => void;
  onSources: () => void;
}) {
  const chosen = new Set(session.sourceIds);
  return (
    <details className="session-sources" data-testid="session-sources">
      <summary>Il tuo materiale per questo esercizio ({chosen.size === 0 ? "nessuno scelto"
        : chosen.size === 1 ? "1 scelto" : `${chosen.size} scelti`})</summary>
      <p className="hint">Gli indizi «dal tuo materiale» cercano solo qui. Scegli tu le pagine giuste.</p>
      {offline ? <p>Per scegliere i materiali serve la rete.</p> : ready === null ? <p>Carico…</p> : ready.length === 0 ? (
        <p>Non hai ancora caricato materiali. <button type="button" className="link-button" onClick={onSources}>
          Vai a Materiali</button></p>
      ) : (
        <fieldset>
          <legend>Materiali</legend>
          {ready.map((x) => (
            <label key={x.id} className="check">
              <input type="checkbox" checked={chosen.has(x.id)} onChange={(e) => onChoose(e.target.checked
                ? [...session.sourceIds, x.id] : session.sourceIds.filter((i) => i !== x.id))} />
              <span>{x.label} <span className="hint">· {pagesLabel(x)}</span></span>
            </label>
          ))}
        </fieldset>
      )}
    </details>
  );
}

/** Etichette dell'allenamento: il pulsante dice cosa viene dopo. */
const PHASE_NEXT = ["Facciamolo insieme", "Adesso prova tu", "Ho finito"];

function ActiveStep({ exercise, local, chooser, setChooser, act, ai, pin, onBook = false, training, offline }: {
  training?: TrainingView; // I10: tre fasi, con la risposta dentro la fase
  offline: boolean;
  pin: { profileId: string; hasPin: boolean };
  onBook?: boolean; // I4: percorso sul libro, niente aiuti curati né indizi dal catalogo
  exercise: Exercise;
  local: LocalSession;
  chooser: boolean;
  setChooser: (v: boolean) => void;
  act: Act;
  ai: AiState;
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
      <ol className="stepper" aria-hidden="true">
        {exercise.steps.map((st, i) => (
          <li key={st.id} className={i < index ? "done" : i === index ? "current" : undefined}>{st.title}</li>
        ))}
      </ol>
      <p className="hint step-count">{training ? "Fase" : "Passaggio"} {index + 1} di {exercise.steps.length}
        {training && <> · circa {training.phases[index]?.minutes} minuti</>}</p>
      <h3 id="step-title" tabIndex={-1}>{step.title}</h3>
      <p className="step-prompt">{step.prompt}</p>
      {training && <PhaseBody training={training} stepId={step.id} />}
      {training && step.id !== exercise.steps[0].id && (
        <AttemptCard key={step.id} local={ofPhase(local, step.id)} stepId={step.id} guided={step.id === TOGETHER}
          onBook={false} offline={offline} act={act} />
      )}
      <div className="actions">
        <button type="button" className="primary" onClick={() => {
          setChooser(false);
          const last = index === exercise.steps.length - 1;
          void act({ type: "STEP_DONE", stepId: step.id },
            last ? "Ultimo passaggio fatto. Esercizio concluso." : training ? exercise.steps[index + 1].title
              : `Passaggio ${index + 2}.`,
            last ? "summary-title" : "step-title");
        }}>{training ? PHASE_NEXT[index] : onBook ? "Fatto" : "Ho finito questo passaggio"}</button>
        <button type="button" className="secondary" aria-expanded={chooser} aria-controls="help-chooser"
          onClick={() => setChooser(!chooser)}>{training ? "Mi serve un aiuto" : onBook ? "Mi serve aiuto" : "Mi sono bloccato"}</button>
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
            {!onBook && !training && (
              <button type="button" className="secondary small" disabled={ai.busy || ai.offline}
                onClick={() => void ai.ask(step.id)}>
                {HELP_LABEL.AI_HINT}{ai.offline && <span className="hint"> (serve la rete)</span>}
              </button>
            )}
          </div>
          {!onBook && !training && <p className="hint">«{HELP_LABEL.AI_HINT}» cerca nelle pagine che hai scelto e cita da dove prende
            l'indizio. Se non trova nulla te lo dice, senza inventare.</p>}
        </div>
      )}

      {visible && visible.stepId === step.id && (
        <section className="help-panel" aria-labelledby="help-title" data-testid="help">
          <h4 id="help-title" tabIndex={-1}>{HELP_LABEL[visible.kind]}
            {visible.kind === "AI_HINT" ? <span className="badge">Dal tuo materiale</span>
              : visible.kind !== "HUMAN" && <span className="badge">Scheda Passo</span>}</h4>
          {visible.kind === "AI_HINT" ? (
            <AiHelpPanel stepId={step.id} ai={ai} act={act} local={local}
              onCurated={() => openHelp("HINT")} onHuman={() => openHelp("HUMAN")} />
          ) : visible.kind === "HUMAN" ? (
            <>
              <p>Chiedi a un adulto di casa o al tutor: è sempre possibile, anche senza rete. Se vuoi, scrivi qui la
                domanda. Resta nelle tue note e decidi tu a chi mostrarla nel riepilogo.</p>
              <PinGate profileId={pin.profileId} hasPin={pin.hasPin} what="Le tue domande">
                <div className="field">
                  <label htmlFor="question">La tua domanda</label>
                  <textarea id="question" rows={3} maxLength={1000} value={question}
                    onChange={(e) => setQuestion(e.target.value)} />
                </div>
                <button type="button" className="secondary small" onClick={() => void act({
                  type: "NOTE_SAVED", noteId: noteId(local, "QUESTION"), noteKind: "QUESTION", body: question,
                }, question.trim() ? "Domanda salvata." : "Domanda tolta.")}>Salva la domanda</button>
              </PinGate>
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
          onClick={() => void act({ type: "FINISH" }, training ? "Allenamento chiuso." : "Esercizio concluso.", "summary-title")}>
          {training ? "Chiudi per oggi" : "Ho finito l'esercizio"}
        </button>
      </div>
    </section>
  );
}

function Notes({ local, act }: { local: LocalSession; act: Act }) {
  const saved = local.notes.find((n) => n.kind === "PRIVATE" && own(n))?.body ?? "";
  const [text, setText] = useState(saved);
  // La copia sul server può cambiare (nota cancellata con il PIN dimenticato, Fase 7a): si riallinea il campo.
  useEffect(() => setText(saved), [saved]);
  const derived = local.notes.filter((n) => !own(n));
  return (
    <>
    {derived.length > 0 && (
      <section className="card notes-derived" aria-labelledby="derived-title" data-testid="derived-notes">
        <h3 id="derived-title">Salvati dagli indizi</h3>
        <p className="hint">Citano il tuo materiale: se elimini quel materiale, spariscono anche questi.</p>
        <ul>
          {derived.map((n) => (
            <li key={n.id}>{n.body} <button type="button" className="link-button" onClick={() => void act(
              { type: "NOTE_DELETED", noteId: n.id }, "Tolto dalle note.")}>Togli</button></li>
          ))}
        </ul>
      </section>
    )}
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
    </>
  );
}

const MISSING: Record<MissingItem["reason"], string> = {
  NO_SOURCE_SELECTED: "Per questo esercizio non hai scelto materiali.",
  TEXT_NOT_AVAILABLE: "Il materiale scelto è un'immagine senza testo: non riesco a leggerlo.",
  NO_RELEVANT_EXCERPT: "Nel materiale scelto non c'è niente su questo passaggio.",
  PAGES_NOT_UPLOADED: "Mancano delle pagine citate nel compito.",
};

function missingText(m: MissingItem): string {
  if (m.reason === "PAGES_NOT_UPLOADED" && m.printedPages) {
    const { from, to } = m.printedPages;
    return from === to ? `Manca la pagina ${from} del libro.` : `Mancano le pagine ${from}–${to} del libro.`;
  }
  return MISSING[m.reason];
}

/** Indizio con fonte (B16, RF15): citazione apribile; se manca l'evidenza lo dice e offre le alternative. */
function AiHelpPanel({ stepId, ai, act, local, onCurated, onHuman }: {
  stepId: string;
  ai: AiState;
  act: Act;
  local: LocalSession;
  onCurated: () => void;
  onHuman: () => void;
}) {
  const help = ai.help && ai.help.stepId === stepId ? ai.help : null;
  const [page, setPage] = useState<{ label: string; link: PageLink; quote: string } | null>(null);
  const [saved, setSaved] = useState(false);
  const { load } = ai;
  useEffect(() => {
    if (!help && !ai.offline) void load(stepId);
  }, [help, ai.offline, load, stepId]);

  if (!help) {
    return <p>{ai.offline ? "L'indizio dal tuo materiale si riapre quando torna la rete. Intanto c'è la Scheda Passo."
      : "Carico l'indizio…"}</p>;
  }
  const a = help.ai;
  async function open(c: HelpResponse["ai"]["citations"][number]) {
    try {
      const link = await api<PageLink>(`/v1/sources/${c.sourceId}/pages/${c.pageNumber}/url`);
      setPage({ label: c.sourceLabel, link, quote: c.quote });
      requestAnimationFrame(() => document.getElementById("viewer-title")?.focus());
    } catch {
      setPage(null);
    }
  }
  const where = (c: HelpResponse["ai"]["citations"][number]) =>
    `${c.sourceLabel}, ${c.printedNumber ? `pagina stampata ${c.printedNumber} · ` : ""}pagina ${c.pageNumber} del file`;
  return (
    <>
      {a.status === "OK" && a.text && (
        <>
          <p data-testid="ai-text">{a.text}</p>
          <ul className="citations" aria-label="Da dove viene l'indizio">
            {a.citations.map((c) => (
              <li key={`${c.sourceId}-${c.pageNumber}-${c.quote}`} data-testid="citation">
                <q>{c.quote}</q> <span className="hint">· {where(c)}</span>{" "}
                <button type="button" className="secondary small" onClick={() => void open(c)}>Apri la pagina</button>
              </li>
            ))}
          </ul>
          <button type="button" className="secondary small" disabled={saved} onClick={() => {
            const c = a.citations[0];
            setSaved(true);
            void act({
              type: "NOTE_SAVED", noteId: newKey(), noteKind: "PRIVATE", sourceIds: [...new Set(a.citations.map((x) => x.sourceId))],
              body: `Indizio: ${a.text} Fonte: «${c.quote}» (${where(c)}).`.slice(0, 1000),
            }, "Indizio salvato nelle note.");
          }}>{saved || local.notes.some((n) => !own(n) && n.body.includes(a.text ?? "-")) ? "Salvato nelle note"
            : "Salva nelle note"}</button>
        </>
      )}
      {a.status === "NO_SOURCE" && (
        <div data-testid="ai-refusal">
          <p><strong>Non ho trovato nel tuo materiale niente su questo passaggio, quindi non ti propongo un indizio
            inventato.</strong></p>
          <ul>{a.missing.map((m, i) => <li key={i}>{missingText(m)}</li>)}</ul>
        </div>
      )}
      {a.status === "UNAVAILABLE" && <p data-testid="ai-refusal">Il servizio degli indizi ora non risponde. Il tuo lavoro è
        salvato.</p>}
      {a.status === "INVALID" && <p data-testid="ai-refusal">La risposta non era affidabile (citazione non verificabile o
        soluzione del problema) e l'ho scartata.</p>}
      {a.status === "SOURCE_DELETED" && <p data-testid="ai-refusal">Il materiale è stato eliminato mentre preparavo
        l'indizio.</p>}
      {a.status === "OK" && a.missing.some((m) => m.reason === "PAGES_NOT_UPLOADED") && (
        <p className="hint">{a.missing.map(missingText).join(" ")}</p>
      )}
      {a.status !== "OK" && (
        <div className="curated-fallback" data-testid="curated-fallback">
          <p><span className="badge">{help.curated.label}</span></p>
          <p>{help.curated.text}</p>
        </div>
      )}
      <div className="actions">
        {help.actions.includes("UPLOAD_PAGE") && <button type="button" className="secondary small"
          onClick={ai.onSources}>Carica una pagina</button>}
        {help.actions.includes("RETRY") && <button type="button" className="secondary small" disabled={ai.busy}
          onClick={() => void ai.ask(stepId)}>Riprova</button>}
        {a.status === "OK" && <button type="button" className="secondary small" onClick={onCurated}>Scheda Passo</button>}
        <button type="button" className="secondary small" onClick={onHuman}>Chiedi a una persona</button>
      </div>
      {page && <PageViewer source={page.label} link={page.link} quote={page.quote} onClose={() => setPage(null)} />}
    </>
  );
}

const AUDIENCE: Record<SummaryAudience, string> = { FAMILY: "Famiglia", TUTOR: "Tutor" };

/** Riepilogo selettivo (B17, RF10): lo studente sceglie le voci; anteprima sul dispositivo, nessun invio. */
const PRIVATE_KINDS = new Set(["PRIVATE_NOTE", "QUESTION"]);

function Summary({ session, local, exercise, pendingCount, offline, onAnother, onToday, onNext, act, pin }: {
  pin: { profileId: string; hasPin: boolean };
  session: SessionView;
  local: LocalSession;
  exercise: Exercise;
  pendingCount: number;
  offline: boolean;
  onAnother: () => void;
  onToday?: () => void;
  onNext: () => void;
  act: Act;
}) {
  const [audience, setAudience] = useState<SummaryAudience>("FAMILY");
  const [allItems, setItems] = useState<SummaryItem[] | null>(null);
  // Fase 7a: con il PIN chiuso note private e domande non compaiono e non si possono scegliere.
  const notesOpen = usePinOpen(pin.profileId, pin.hasPin);
  const items = allItems && (notesOpen ? allItems : allItems.filter((i) => !PRIVATE_KINDS.has(i.kind)));
  const hiddenCount = (allItems?.length ?? 0) - (items?.length ?? 0);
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
    void loadItems().then((its) => its && setChosen(new Set(its.filter((i) => i.defaultFor.includes(audience)
      && (notesOpen || !PRIVATE_KINDS.has(i.kind))).map((i) => i.id))));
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
  const training = session.training;
  const [sharing, setSharing] = useState(false); // I10: il riepilogo per altri solo se lo si chiede
  const full = !training || sharing;
  const final = training ? ofPhase(local, FINAL) : local;
  return (
    <section className="card summary" aria-labelledby="summary-title" data-testid="summary">
      <h3 id="summary-title" tabIndex={-1}>{training ? "Per oggi basta così" : "Riepilogo"}</h3>
      {training && <TrainingEnd profileId={pin.profileId} training={training} local={local} saved={ready}
        activeSeconds={local.activeSeconds ?? 0} version={session.events} />}
      {full && <p>Hai segnato {doneSteps === 1 ? "1 passaggio" : `${doneSteps} passaggi`} su {exercise.steps.length}. Scegli tu cosa
        mostrare: niente viene inviato.</p>}
      {/* Senza la migrazione 0016 il server rifiuterebbe il tentativo e la coda resterebbe ferma: non si chiede. */}
      {session.attempts && (!training || !!final.attempts?.length) && (
        <AttemptCard key={session.id} local={final} stepId={training ? FINAL : undefined} onBook={!!session.book}
          offline={offline} act={act} />
      )}
      {full && !ready && <p className="hint">{offline ? "Il riepilogo si prepara quando torna la rete."
        : "Sto salvando le ultime modifiche…"}</p>}
      {full && !local.notes.some((n) => n.kind === "QUESTION") && (
        <div className="field">
          <label htmlFor="final-question">Una domanda per il tutor (facoltativa)</label>
          <textarea id="final-question" rows={2} maxLength={1000} value={question}
            onChange={(e) => setQuestion(e.target.value)} />
          <button type="button" className="secondary small" disabled={!question.trim()} onClick={() => void act({
            type: "NOTE_SAVED", noteId: newKey(), noteKind: "QUESTION", body: question,
          }, "Domanda salvata.")}>Aggiungi la domanda</button>
        </div>
      )}
      {full && error && <p className="notice" role="alert">{error}</p>}
      {full && items && ready && (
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
          {hiddenCount > 0 && (
            <PinGate profileId={pin.profileId} hasPin={pin.hasPin} what="Note private e domande">{null}</PinGate>
          )}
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
        {training && onToday && <button type="button" className="primary" onClick={onToday}>Torna a Oggi</button>}
        {training && !sharing && <button type="button" className="secondary" onClick={() => setSharing(true)}>
          Prepara un riepilogo</button>}
        {!training && ready && leadsToNext(exercise, session) && (
          <button type="button" className="secondary" onClick={onNext}>Vedi il prossimo passo</button>
        )}
        <button type="button" className="secondary" onClick={onAnother}>Prova un altro esercizio</button>
        {!training && onToday && <button type="button" className="secondary" onClick={onToday}>Torna a Oggi</button>}
      </div>
      {!training && <p className="hint">Al prossimo esercizio prova prima da solo: tutti gli aiuti restano disponibili.</p>}
    </section>
  );
}
