import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { Commitment, OralConfig, OralSessionView } from "../../api/types";
import { newKey } from "../../lib/ids";
import { oralApi } from "../../lib/oral/api";
import { setLeaveGuard } from "../../lib/oral/guard";
import { confirmedTurns } from "../../lib/oral/review";
import {
  type BlockRef, changes, currentTurn, type Edits, lastStudentTurn, type LocalSegment, NO_MATERIAL, recordedSegments,
  rows, type Selection, selectionOf, transcribing, type UploadState,
} from "../../lib/oral/model";
import {
  browserDeps, type Interruption, Recorder, type RecorderState, type StartProblem,
} from "../../lib/oral/recorder";
import { Announcer } from "../Announcer";
import { DonePoints, ReadyMaterial } from "./OralCompare";
import { OralDone } from "./OralDone";
import { OralGrid } from "./OralGrid";
import { OralMaterialStep, suggestion } from "./OralMaterial";
import { OralResults } from "./OralResults";
import { OralRecord } from "./OralRecord";
import { OralReview } from "./OralReview";
import { type Draft, OralManual, OralReady, OralStart } from "./OralSetup";

type Step = "home" | "ready" | "record" | "manual" | "turn" | "done" | "material" | "grid" | "results";

/** Ingresso da Oggi: il blocco del piano, con materia e argomento già scelti. */
export interface OralEntry extends BlockRef { subject: string; topic: string | null; label: string }

const POLL_MS = 1000;
const codeOf = (err: unknown): string => (err instanceof ApiError ? String(err.problem.code) : "");

/**
 * «Ripeti con Passo», ascolto libero (CR-004 O1). L'audio resta nello stato di questo componente e parte solo con
 * «Ho finito»; testo e correzioni non vanno mai nella memoria permanente del dispositivo.
 */
export function OralPanel({ profileId, start: entry = null, onClose }: {
  profileId: string;
  start?: OralEntry | null;
  onClose: () => void;
}) {
  const [config, setConfig] = useState<OralConfig | null>(null);
  const [open, setOpen] = useState<OralSessionView[]>([]);
  const [subjects, setSubjects] = useState<string[]>([]);
  const [step, setStep] = useState<Step>("home");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [view, setView] = useState<OralSessionView | null>(null);
  const [locals, setLocals] = useState<LocalSegment[]>([]);
  const [uploads, setUploads] = useState<Record<string, UploadState>>({});
  const [recState, setRecState] = useState<RecorderState>("idle");
  const [why, setWhy] = useState<Interruption | null>(null);
  const [limit, setLimit] = useState<"soon" | "reached" | null>(null);
  const [problem, setProblem] = useState<StartProblem | "CHOSEN" | null>(null);
  const [edits, setEdits] = useState<Edits>({});
  const [manual, setManual] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [leaving, setLeaving] = useState<{ proceed: () => void } | null>(null);

  // Riferimenti per il lavoro asincrono: ciò che è stato scartato non deve tornare con una risposta in ritardo.
  const recorder = useRef<Recorder | null>(null);
  const localsRef = useRef<LocalSegment[]>([]);
  const draftRef = useRef<Draft | null>(null);
  const viewRef = useRef<OralSessionView | null>(null);
  const alive = useRef(true);
  const creating = useRef<Promise<unknown> | null>(null); // la prova esiste (o sta nascendo) sul server
  const returnTo = useRef<Step>("ready"); // da dove si sono aperti materiale e punti
  const gridFrom = useRef<Step>("ready");
  const entered = useRef(false);

  const turn = currentTurn(view, draft?.turnId ?? null);

  const keepDraft = useCallback((d: Draft | null) => {
    draftRef.current = d;
    setDraft(d);
  }, []);
  const keepView = useCallback((v: OralSessionView | null) => {
    // Vale solo per la prova ancora aperta in questa schermata.
    if (!alive.current || (v && v.id !== draftRef.current?.sessionId)) return;
    viewRef.current = v;
    setView(v);
  }, []);

  /** Spegne il microfono e butta l'audio. */
  const releaseAudio = useCallback(() => {
    recorder.current?.discard();
    recorder.current = null;
    localsRef.current.forEach((s) => URL.revokeObjectURL(s.url));
    localsRef.current = [];
    setLocals([]);
    setUploads({});
    setRecState("idle");
    setWhy(null);
    setLimit(null);
  }, []);

  const reset = useCallback(() => {
    releaseAudio();
    keepDraft(null);
    viewRef.current = null;
    creating.current = null;
    setView(null);
    setEdits({});
    setManual("");
    setConflict(false);
    setProblem(null);
    setMessage(null);
    setStep("home");
  }, [releaseAudio, keepDraft]);

  const loadHome = useCallback(async () => {
    try {
      const [c, o] = await Promise.all([oralApi.config(), oralApi.open(profileId)]);
      if (!alive.current) return;
      setConfig(c);
      setOpen(o);
    } catch {
      setMessage("Non riesco a preparare «Ripeti con Passo». Controlla la rete e riprova.");
      return;
    }
    const all = await api<Commitment[]>("/v1/commitments").catch(() => []);
    if (alive.current) setSubjects([...new Set(all.map((c) => c.subject).filter(Boolean))].sort().slice(0, 8));
  }, [profileId]);

  useEffect(() => {
    alive.current = true;
    void loadHome();
    return () => {
      alive.current = false;
      recorder.current?.discard();
      localsRef.current.forEach((s) => URL.revokeObjectURL(s.url));
      localsRef.current = [];
    };
  }, [loadHome]);

  // Lavoro non confermato che vive solo in questa pagina.
  const unsaved = recState === "recording" || recState === "requesting" || locals.length > 0 || !!manual.trim()
    || Object.keys(edits).length > 0;

  useEffect(() => setLeaveGuard({
    ask(proceed) {
      if (!unsaved) return true;
      void recorder.current?.pause();
      setLeaving({ proceed });
      return false;
    },
    covered: () => void recorder.current?.interrupt("OTHER_SCREEN"),
  }), [unsaved]);

  useEffect(() => {
    if (!unsaved) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  // Focus sul titolo quando cambia la schermata (anche pausa e interruzione).
  const screen = step === "record" ? `${step}-${recState === "requesting" ? "" : recState}` : step;
  const firstScreen = useRef(true);
  useEffect(() => {
    if (firstScreen.current) {
      firstScreen.current = false;
      document.getElementById("oral-title")?.focus();
      return;
    }
    document.getElementById("oral-step-title")?.focus();
  }, [screen]);
  useEffect(() => {
    if (leaving) document.getElementById("oral-stay")?.focus();
  }, [leaving]);

  const refresh = useCallback(async () => {
    const id = draftRef.current?.sessionId;
    if (!id) return null;
    const v = await oralApi.get(id);
    keepView(v);
    return v;
  }, [keepView]);

  // La trascrizione arriva più tardi: si rilegge finché c'è qualcosa in corso.
  const waiting = transcribing(turn);
  useEffect(() => {
    if (!waiting) return;
    const t = window.setInterval(() => void refresh().catch(() => undefined), POLL_MS);
    return () => window.clearInterval(t);
  }, [waiting, refresh]);
  const wasWaiting = useRef(false);
  useEffect(() => {
    if (wasWaiting.current && !waiting) setAnnounce("Trascrizione finita. Rileggi il testo.");
    wasWaiting.current = waiting;
  }, [waiting]);

  /** La prova sul server, con il materiale scelto. Gli id vengono da qui: ripetere non duplica. */
  const ensureSession = useCallback(async () => {
    const d = draftRef.current!;
    if (viewRef.current?.id !== d.sessionId) {
      const created = oralApi.create({ id: d.sessionId, profileId, subject: d.subject, topic: d.topic }, d.block);
      creating.current = created;
      await created;
      keepView(await oralApi.get(d.sessionId));
    }
    const chosen = draftRef.current?.selection;
    if (chosen && chosen !== NO_MATERIAL) {
      keepView(await oralApi.putMaterials(d.sessionId, viewRef.current!.revision, chosen));
      if (draftRef.current?.sessionId === d.sessionId) keepDraft({ ...draftRef.current, selection: null });
    }
  }, [profileId, keepView, keepDraft]);

  /** Crea sul server il turno, se non c'è già. */
  const ensureTurn = useCallback(async () => {
    const known = currentTurn(viewRef.current, draftRef.current!.turnId);
    if (known) return known;
    try {
      await ensureSession();
    } catch (err) {
      // Un materiale che non si salva non deve fermare la risposta: si sceglie di nuovo dopo.
      if (!(err instanceof ApiError) || viewRef.current?.id !== draftRef.current!.sessionId) throw err;
      setMessage("Non sono riuscito a salvare il materiale scelto: sceglilo di nuovo dopo aver confermato.");
      keepDraft({ ...draftRef.current!, selection: null });
    }
    const d = draftRef.current!;
    let v = await oralApi.get(d.sessionId);
    if (!currentTurn(v, d.turnId)) {
      await oralApi.addTurn(d.sessionId, d.turnId, d.correctsTurnId);
      v = await oralApi.get(d.sessionId);
    }
    keepView(v);
    return currentTurn(v, d.turnId)!;
  }, [ensureSession, keepView, keepDraft]);

  const fail = useCallback((err: unknown, fallback: string) => {
    if (codeOf(err) === "ORAL_DISCARDED" || codeOf(err) === "ORAL_EXPIRED") {
      reset();
      setMessage("Questa prova non c'è più. Puoi iniziarne un'altra.");
    } else if (codeOf(err) === "ORAL_TURN_OPEN") {
      setMessage("C'è già una risposta aperta in questa prova. Riprendila dall'elenco delle prove a metà.");
    } else if (err instanceof ApiError) setMessage(fallback);
    else setMessage("Serve la rete. La registrazione resta in questa pagina: riprova quando torna.");
  }, [reset]);

  /** «Ho finito» e «Riprova»: manda i segmenti mancanti o falliti e chiude il turno. */
  const send = useCallback(async (only?: string) => {
    setBusy(true);
    setMessage(null);
    try {
      const c = await oralApi.config();
      setConfig(c);
      if (c.stt === "OFF") return;
      let t = await ensureTurn();
      const todo = localsRef.current.filter((s) => {
        const state = t.segments.find((x) => x.id === s.id)?.state;
        return (!only || s.id === only) && (!state || state === "FAILED");
      });
      if (todo.length) setAnnounce("Sto trascrivendo.");
      const mine = draftRef.current?.sessionId;
      for (const s of todo) {
        if (draftRef.current?.sessionId !== mine) return; // scartata nel frattempo: non parte altro
        setUploads((u) => ({ ...u, [s.id]: "uploading" }));
        try {
          keepView(await oralApi.putSegment(t.id, s));
          setUploads((u) => ({ ...u, [s.id]: "sent" }));
        } catch (err) {
          setUploads((u) => ({ ...u, [s.id]: "failed" }));
          if (!(err instanceof ApiError)) throw err;
          if (codeOf(err) === "STT_UNAVAILABLE") setConfig(await oralApi.config());
        }
      }
      const v = await refresh();
      t = currentTurn(v, t.id)!;
      const all = localsRef.current.every((s) => t.segments.some((x) => x.id === s.id));
      if (t.state === "OPEN" && all && t.segments.length > 0) {
        await oralApi.close(t.id, recordedSegments(localsRef.current, t));
        await refresh();
      }
    } catch (err) {
      if (!draftRef.current) return; // scartata nel frattempo
      fail(err, "Non sono riuscito a trascrivere. La registrazione resta qui: riprova.");
    } finally {
      setBusy(false);
    }
  }, [ensureTurn, keepView, refresh, fail]);

  async function record() {
    setProblem(null);
    setMessage(null);
    setLimit(null);
    recorder.current ??= new Recorder(browserDeps(), {
      maxSegmentSeconds: config!.maxSegmentSeconds, maxSegmentBytes: config!.maxSegmentBytes,
    }, {
      onState: (s, reason) => {
        if (s === "closed") return; // «Ho finito»: la schermata passa subito alla trascrizione
        setRecState(s);
        setWhy(reason ?? null);
        setAnnounce(s === "recording" ? "Registro." : s === "paused" ? "In pausa. Microfono spento."
          : s === "interrupted" ? "Interrotto. Microfono spento." : "");
      },
      onSegment: (segment) => {
        const local = { ...segment, id: newKey(), url: URL.createObjectURL(segment.blob) };
        localsRef.current = [...localsRef.current, local];
        setLocals(localsRef.current);
      },
      onLimitSoon: () => {
        setLimit("soon");
        setAnnounce("Tra poco metto in pausa: questa parte è quasi al limite.");
      },
      onLimit: () => setLimit("reached"),
    });
    const failed = await recorder.current.start();
    if (!failed) return;
    if (localsRef.current.length) {
      setMessage("Il microfono non risponde. Ciò che hai già registrato resta qui: premi «Ho finito».");
    } else {
      releaseAudio();
      setProblem(failed);
      setStep("manual");
    }
  }

  /** «Inizia a ripetere»: dal gesto, prima il microfono. Se non si apre si passa al testo a mano. */
  function start() {
    setStep("record");
    setRecState("requesting");
    void record();
  }

  async function finish() {
    const rec = recorder.current;
    if (!rec) return;
    setBusy(true);
    await rec.finish();
    recorder.current = null;
    setRecState("idle");
    if (!localsRef.current.length) {
      setBusy(false);
      setProblem("CHOSEN");
      setStep("manual");
      return;
    }
    setStep("turn");
    await send();
  }

  const reopenConfig = () => void oralApi.config().then(setConfig).catch(() => undefined);

  /** Salva correzioni e testo a mano. Restituisce il turno aggiornato, o null se c'è un conflitto. */
  const persist = useCallback(async () => {
    let t = await ensureTurn();
    if (t.state === "OPEN") {
      await oralApi.close(t.id, recordedSegments(localsRef.current, t));
      t = currentTurn(await refresh(), t.id)!;
    }
    const list = changes(t, edits);
    if (list.length || manual.trim()) {
      try {
        await oralApi.putText(t.id, t.revision, list, manual.trim() || null);
      } catch (err) {
        if (err instanceof ApiError && err.status === 412) {
          await refresh();
          setConflict(true);
          return null;
        }
        throw err;
      }
      t = currentTurn(await refresh(), t.id)!;
    }
    setEdits({});
    setManual("");
    setConflict(false);
    return t;
  }, [ensureTurn, refresh, edits, manual]);

  async function save() {
    setBusy(true);
    setMessage(null);
    try {
      if (await persist()) setAnnounce("Correzioni salvate.");
    } catch (err) {
      fail(err, "Non sono riuscito a salvare. La correzione è ancora qui: riprova.");
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    setMessage(null);
    try {
      const t = await persist();
      if (!t) return;
      await oralApi.confirm(t.id, t.revision);
      const seconds = Math.round(localsRef.current.reduce((a, s) => a + s.durationMs, 0) / 1000);
      if (seconds) await oralApi.active(draftRef.current!.sessionId, seconds).catch(() => undefined);
      await refresh();
      releaseAudio(); // confermato: l'audio non serve più
      setStep("done");
      setAnnounce("Testo confermato.");
    } catch (err) {
      fail(err, "Non posso ancora confermare: controlla che il testo ci sia e che la trascrizione sia finita.");
      await refresh().catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }

  /** «Scarta»: microfono spento, audio e testo eliminati, anche sul server. */
  async function discard() {
    const d = draftRef.current;
    // Una correzione non ancora salvata si butta da sola: la risposta già confermata resta.
    if (d?.correctsTurnId && !currentTurn(viewRef.current, d.turnId)) {
      releaseAudio();
      setManual("");
      keepDraft({ ...d, turnId: d.correctsTurnId, correctsTurnId: null });
      setStep("done");
      setAnnounce("Correzione scartata.");
      return;
    }
    const known = viewRef.current?.id;
    const pending = creating.current;
    const target = known ?? (pending ? d?.sessionId : undefined);
    reset();
    setAnnounce("Scartata. Non resta niente di questa prova.");
    if (target) {
      await pending?.catch(() => undefined); // se sta ancora nascendo, prima nasce e poi si elimina
      await oralApi.discard(target).catch((err) => {
        if (!(err instanceof ApiError && (err.status === 404 || err.status === 410))) {
          setMessage("Non ho potuto eliminare il testo sul server: riprova dall'elenco, o sparisce entro 24 ore.");
        }
      });
    }
    await loadHome();
  }

  async function end(keepText: boolean, again: boolean) {
    const id = draftRef.current?.sessionId;
    if (!id) return;
    setBusy(true);
    try {
      await oralApi.finish(id, keepText);
      const said = keepText ? "Il testo è conservato per 30 giorni." : "Il testo è stato eliminato.";
      if (!again) return onClose();
      reset();
      setAnnounce(said);
      await loadHome();
    } catch (err) {
      fail(err, "Non sono riuscito a chiudere. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  function choose(subject: string, topic: string | null, block: BlockRef | null = null) {
    const sessionId = newKey();
    keepDraft({ sessionId, turnId: newKey(), subject, topic, correctsTurnId: null, block, selection: NO_MATERIAL });
    setMessage(null);
    reopenConfig();
    setStep("ready");
    if (!config?.materials) return;
    // Un legame affidabile si propone da solo; tutto il resto lo sceglie lo studente.
    void oralApi.materials(profileId, subject, block).then((found) => {
      const ready = suggestion(found);
      const d = draftRef.current;
      if (alive.current && ready && d?.sessionId === sessionId && d.selection === NO_MATERIAL) {
        keepDraft({ ...d, selection: ready });
      }
    }).catch(() => undefined);
  }

  // Da Oggi: materia e argomento sono già scelti.
  useEffect(() => {
    if (!config || !entry || entered.current) return;
    entered.current = true;
    choose(entry.subject, entry.topic, { planId: entry.planId, blockSeq: entry.blockSeq });
  }, [config, entry]); // eslint-disable-line react-hooks/exhaustive-deps

  function chooseMaterial(from: Step) {
    returnTo.current = from;
    setMessage(null);
    setStep("material");
  }

  async function picked(selection: Selection) {
    const d = draftRef.current!;
    keepDraft({ ...d, selection });
    // Se la prova è già sul server si salva subito; altrimenti parte insieme alla prima risposta.
    if (viewRef.current?.id === d.sessionId) {
      setBusy(true);
      try {
        await ensureSession();
      } catch (err) {
        fail(err, "Non sono riuscito a salvare il materiale. Riprova.");
        setBusy(false);
        return;
      }
      setBusy(false);
    }
    setStep(returnTo.current);
  }

  async function openPoints(from: Step) {
    gridFrom.current = from;
    setBusy(true);
    setMessage(null);
    try {
      await ensureSession();
      keepView(await oralApi.get(draftRef.current!.sessionId));
      setStep("grid");
    } catch (err) {
      fail(err, "Non riesco ad aprire i punti. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  /** CR-004 O3: confronta il testo confermato con i punti confermati. `choice`: la fonte da usare. */
  async function compare(choice?: string) {
    const v = viewRef.current!;
    setBusy(true);
    setMessage(null);
    setAnnounce("Confronto in corso.");
    // Le scelte già fatte restano; per il conflitto toccato vale quella nuova.
    const choices = choice ? [choice, ...(v.comparison?.conflicts ?? [])
      .filter((c) => !c.options.some((o) => o.conceptId === choice)).flatMap((c) => c.chosen ?? [])] : undefined;
    try {
      keepView(await oralApi.compare(v.id, { requestId: newKey(), gridRevision: v.grid!.revision,
        turns: confirmedTurns(v), choices }));
      setStep("results");
      setAnnounce("Confronto pronto.");
    } catch (err) {
      await refresh().catch(() => undefined);
      setStep("done");
      fail(err, err instanceof ApiError && err.problem.title !== codeOf(err) ? err.problem.title
        : "Il confronto adesso non riesce. Riprova tra poco.");
    } finally {
      setBusy(false);
    }
  }

  /** Riprende una prova salvata sul server: solo testo, l'audio di prima non esiste più. */
  function resume(v: OralSessionView) {
    const t = lastStudentTurn(v);
    keepDraft({ sessionId: v.id, turnId: t?.id ?? newKey(), subject: v.subject, topic: v.topic, correctsTurnId: null,
      block: v.planId && v.blockSeq ? { planId: v.planId, blockSeq: v.blockSeq } : null, selection: null });
    keepView(v);
    setStep(!t ? "ready" : t.state === "CONFIRMED" ? "done" : "turn");
  }

  function correctAnswer() {
    const last = lastStudentTurn(viewRef.current!)!;
    keepDraft({ ...draftRef.current!, turnId: newKey(), correctsTurnId: last.id });
    reopenConfig();
    setStep("ready");
  }

  function requestClose() {
    if (!unsaved) return onClose();
    void recorder.current?.pause();
    setLeaving({ proceed: onClose });
  }

  const about = draft ? `${draft.subject}${draft.topic ? ` · ${draft.topic}` : ""}` : null;

  return (
    <section className="oral" aria-labelledby="oral-title" data-testid="oral">
      <Announcer message={announce} />
      <div className="oral-head">
        <h2 id="oral-title" tabIndex={-1}>Ripeti con Passo</h2>
        <button type="button" className="link-button" onClick={requestClose}>Torna a Studio</button>
      </div>
      {about && <p className="hint" data-testid="oral-about">{about}{entry && draft?.block && ` · blocco «${entry.label}» del piano`}</p>}
      {config?.stt === "REPLAY" && <p className="badge oral-replay" data-testid="oral-replay">Trascrizione di prova</p>}
      {message && <p className="notice" role="alert">{message}</p>}

      {leaving && (
        <div className="card oral-leave" role="alertdialog" aria-labelledby="oral-leave-title"
          aria-describedby="oral-leave-text" data-testid="oral-leave">
          <h3 id="oral-leave-title">Vuoi uscire?</h3>
          <p id="oral-leave-text">Il microfono è spento. Se esci, la registrazione e il testo non confermati in questa
            pagina vanno persi.{view && " Il testo già salvato resta per 24 ore e lo ritrovi qui."}</p>
          <div className="actions">
            <button type="button" className="primary" id="oral-stay" onClick={() => setLeaving(null)}>Resta</button>
            <button type="button" className="secondary" onClick={() => {
              const { proceed } = leaving;
              setLeaving(null);
              releaseAudio();
              setEdits({});
              setManual("");
              proceed();
            }}>Esci dalla prova</button>
          </div>
        </div>
      )}

      {!config && !message && <p role="status">Preparo…</p>}
      {!config && message && <button type="button" className="secondary" onClick={() => {
        setMessage(null);
        void loadHome();
      }}>Riprova</button>}

      {config && step === "home" && (
        <OralStart subjects={subjects} open={open} compare={config.compare} onChoose={choose} onResume={resume} onRemove={(v) => {
          void oralApi.discard(v.id).catch(() => setMessage("Non sono riuscito a eliminarla. Riprova.")).then(loadHome);
        }} />
      )}
      {config && step === "ready" && (
        <OralReady config={config} correcting={!!draft?.correctsTurnId} onStart={start}
          material={config.materials && draft && !draft.correctsTurnId ? <ReadyMaterial busy={busy}
            selection={draft.selection ?? (view ? selectionOf(view) : NO_MATERIAL)}
            onChange={() => chooseMaterial("ready")} onPoints={() => void openPoints("ready")} /> : undefined}
          onWrite={() => { setProblem("CHOSEN"); setStep("manual"); }}
          onBack={() => {
            // Una prova senza risposte (solo materiale) non ha nulla da mostrare come «confermato».
            if (!view || !lastStudentTurn(view)) return reset();
            keepDraft({ ...draft!, turnId: draft!.correctsTurnId ?? draft!.turnId, correctsTurnId: null });
            setStep("done");
          }} />
      )}
      {step === "record" && (
        <OralRecord state={recState} why={why} limit={limit} segments={locals} busy={busy} recorder={recorder}
          onPause={() => void recorder.current?.pause()} onResume={() => void record()} onFinish={() => void finish()}
          onDiscard={() => void discard()} />
      )}
      {step === "manual" && (
        <OralManual problem={problem ?? "CHOSEN"} text={manual} busy={busy} onText={setManual}
          onSave={() => { setStep("turn"); void save(); }} onDiscard={() => void discard()}
          onRetry={problem === "CHOSEN" || problem === "INSECURE" || problem === "UNSUPPORTED" ? undefined : start} />
      )}
      {config && step === "turn" && (
        <OralReview config={config} turn={turn} rows={rows(locals, turn)} uploads={uploads} edits={edits}
          manual={manual} busy={busy} conflict={conflict}
          onEdit={(id, patch) => setEdits((e) => ({ ...e, [id]: { ...e[id], ...patch } }))} onManual={setManual}
          onSave={() => void save()} onDropEdits={() => { setEdits({}); setManual(""); setConflict(false); }}
          onConfirm={() => void confirm()} onRetry={(id) => void send(id)} onDiscard={() => void discard()} />
      )}
      {step === "material" && draft && (
        <OralMaterialStep profileId={profileId} subject={draft.subject} block={draft.block} busy={busy} auto={false}
          current={draft.selection ?? (view ? selectionOf(view) : NO_MATERIAL)} onPick={(s) => void picked(s)}
          onBack={() => setStep(returnTo.current === "grid" && !view?.grid ? "done" : returnTo.current)} />
      )}
      {step === "grid" && view?.grid && (
        <OralGrid view={view} compare={config?.compare} onView={keepView} onAnnounce={setAnnounce} onMaterial={() => chooseMaterial("grid")}
          onBack={() => setStep(gridFrom.current)} />
      )}
      {step === "results" && view?.comparison && (
        <OralResults comparison={view.comparison} busy={busy} onChoose={(c) => void compare(c)}
          onAgain={() => void compare()} onBack={() => setStep("done")} />
      )}
      {config && step === "done" && view && (
        <OralDone view={view} keepDays={config.keepDays} busy={busy}
          comparing={config.compare && (view.compareReady || !!view.comparison)}
          points={config.materials && view.grid ? <DonePoints view={view} busy={busy}
            compare={config.compare ? { onRun: () => void compare(), onSee: () => setStep("results") } : undefined}
            onMaterial={() => { gridFrom.current = "done"; chooseMaterial("grid"); }}
            onPoints={() => void openPoints("done")} /> : undefined}
          onEdit={(turnId) => { keepDraft({ ...draftRef.current!, turnId }); setStep("turn"); }}
          onCorrect={correctAnswer} onEnd={(keep, again) => void end(keep, again)} />
      )}
    </section>
  );
}
