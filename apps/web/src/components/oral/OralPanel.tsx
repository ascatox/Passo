import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import type {
  Commitment, OralConfig, OralHint, OralMemoryView, OralSessionView, OralShare,
} from "../../api/types";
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
import { browserVoiceDeps, readAloud, Voice } from "../../lib/oral/voice";
import { isUnlocked } from "../../lib/pinLock";
import { Announcer } from "../Announcer";
import { PinGate } from "../PinGate";
import { type HintActions, HintBox, ModeChooser, OralQuestion } from "./OralAsk";
import { DonePoints, ReadyMaterial } from "./OralCompare";
import { OralDone } from "./OralDone";
import { OralGrid } from "./OralGrid";
import { type MapKind, OralMap } from "./OralMap";
import { MemoryHome, MemoryNotes, QuickDone } from "./OralMemory";
import { OralMaterialStep, suggestion } from "./OralMaterial";
import { OralClose } from "./OralClose";
import { OralFeedback } from "./OralFeedback";
import { OralPast } from "./OralPast";
import { OralResults, type PointActions } from "./OralResults";
import { OralRecord } from "./OralRecord";
import { OralReview } from "./OralReview";
import { type Draft, OralManual, OralReady, OralStart, remoteLine } from "./OralSetup";
import { SpeakControls, useVoice, VoiceContext } from "./OralVoice";

type Step = "home" | "ready" | "record" | "manual" | "turn" | "done" | "material" | "grid" | "results" | "feedback" | "question" | "close" | "past" | "map" | "locked" | "quickdone";

/** Ingresso da Oggi: il blocco del piano, con materia e argomento già scelti. */
export interface OralEntry extends BlockRef { subject: string; topic: string | null; label: string }

const POLL_MS = 1000;
const codeOf = (err: unknown): string => (err instanceof ApiError ? String(err.problem.code) : "");

/**
 * «Ripeti con Passo»: ascolto libero, aiuto su richiesta e interrogazione (CR-004 O1-O5). L'audio resta nello stato di questo componente e parte solo con
 * «Ho finito»; testo e correzioni non vanno mai nella memoria permanente del dispositivo.
 */
export function OralPanel({ profileId, hasPin = false, start: entry = null, onClose }: {
  profileId: string;
  /** CR-004 O8: con il PIN, le prove salvate e le risposte si aprono solo dopo averlo scritto. */
  hasPin?: boolean;
  start?: OralEntry | null;
  onClose: () => void;
}) {
  const [config, setConfig] = useState<OralConfig | null>(null);
  const [open, setOpen] = useState<OralSessionView[]>([]);
  const [done, setDone] = useState<OralSessionView[]>([]);
  const [past, setPast] = useState<OralSessionView | null>(null);
  const [mapFrom, setMapFrom] = useState<{ kind: MapKind; back: Step }>({ kind: "review", back: "feedback" });
  const [mapAllowed, setMapAllowed] = useState(false); // CR-004 O7: preferenza del profilo
  const [memory, setMemory] = useState<OralMemoryView | null>(null); // CR-004 O8
  const [shares, setShares] = useState<OralShare[]>([]);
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
  const retry = useRef<Record<string, string>>({}); // CR-004 O5: stesso requestId finché una richiesta non riesce
  const entered = useRef(false);

  const turn = currentTurn(view, draft?.turnId ?? null);

  // CR-004 O6: la voce del tutor. Mai insieme al microfono.
  const voice = useMemo(() => new Voice(browserVoiceDeps()), []);
  const voiceState = useVoice(voice);
  const micRequest = useRef(0); // «Pausa» o «Scarta» mentre la voce si spegne: il microfono non si apre
  useEffect(() => voice.attach(), [voice]);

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
    micRequest.current++;
    voice.setMic(false);
    recorder.current?.discard();
    recorder.current = null;
    localsRef.current.forEach((s) => URL.revokeObjectURL(s.url));
    localsRef.current = [];
    setLocals([]);
    setUploads({});
    setRecState("idle");
    setWhy(null);
    setLimit(null);
  }, [voice]);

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

  const loadMemory = useCallback(() => Promise.all([oralApi.memory(profileId), oralApi.shares(profileId)])
    .then(([m, s]) => {
      if (!alive.current) return;
      setMemory(m);
      setShares(s);
    }).catch(() => undefined), [profileId]);

  const loadHome = useCallback(async () => {
    try {
      const [c, o] = await Promise.all([oralApi.config(), oralApi.open(profileId)]);
      if (!alive.current) return;
      setConfig(c);
      setOpen(o);
      if (c.mapTool) {
        void oralApi.settings(profileId).then((s) => alive.current && setMapAllowed(s.mapAllowed))
          .catch(() => undefined);
      }
      if (c.memory) void loadMemory();
      if (c.review) {
        const all = await oralApi.all(profileId);
        if (!alive.current) return;
        setDone(all.filter((v) => v.state === "COMPLETED" && (v.textKept || (v.outcomes?.length ?? 0) > 0)));
      }
    } catch {
      setMessage("Non riesco a preparare «Ripeti con Passo». Controlla la rete e riprova.");
      return;
    }
    const all = await api<Commitment[]>("/v1/commitments").catch(() => []);
    if (alive.current) setSubjects([...new Set(all.map((c) => c.subject).filter(Boolean))].sort().slice(0, 8));
  }, [profileId, loadMemory]);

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
    covered: () => {
      voice.stop();
      void recorder.current?.interrupt("OTHER_SCREEN");
    },
  }), [unsaved, voice]);

  useEffect(() => {
    if (!unsaved) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unsaved]);

  // Focus sul titolo quando cambia la schermata (anche pausa e interruzione).
  const screen = step === "record" ? `${step}-${recState === "requesting" ? "" : recState}`
    : step === "question" ? `${step}-${draft?.questionTurnId ?? draft?.conceptId}` : step;
  const firstScreen = useRef(true);
  useEffect(() => {
    if (firstScreen.current) {
      firstScreen.current = false;
      document.getElementById("oral-title")?.focus();
      return;
    }
    document.getElementById("oral-step-title")?.focus();
  }, [screen]);
  // Cambio schermata: la voce si ferma. Sulla domanda nuova legge da sola solo se l'hai scelto.
  useEffect(() => () => voice.stop(), [screen, voice]);
  const askedId = draft?.questionTurnId ?? draft?.conceptId ?? "";
  const canSpeak = voiceState.available === "yes";
  useEffect(() => {
    if (step === "question" && canSpeak && draft?.question && readAloud()) voice.speak(askedId, draft.question);
  }, [step, askedId, canSpeak]); // eslint-disable-line react-hooks/exhaustive-deps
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
      const created = oralApi.create({ id: d.sessionId, profileId, subject: d.subject, topic: d.topic,
        mode: d.mode ?? "LISTEN" }, d.block);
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
      await oralApi.addTurn(d.sessionId, d.turnId, d.correctsTurnId, d.conceptId ?? null, d.questionTurnId ?? null);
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
        voice.setMic(s === "recording" || s === "requesting");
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
    // Prima la voce tace (fine della lettura più un margine), poi si apre il microfono.
    const mine = micRequest.current;
    const speaking = voice.busy;
    voice.setMic(true);
    if (speaking) await voice.hush();
    if (mine !== micRequest.current || !alive.current) return;
    const failed = await recorder.current.start();
    if (!failed) return;
    voice.setMic(false);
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
    micRequest.current++;
    setBusy(true);
    await rec.finish();
    voice.setMic(false);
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

  function pause() {
    if (recorder.current?.state !== "recording" && recorder.current?.state !== "requesting") {
      micRequest.current++; // non ancora aperto: non si apre più
      voice.setMic(false);
      setRecState("paused");
      return;
    }
    void recorder.current.pause();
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
      setAnnounce("Testo confermato.");
      // La risposta a una domanda si confronta subito, da sola: la prima risposta non cambia.
      if (draftRef.current?.conceptId) await compare(undefined, t.id);
      else if (draftRef.current?.mode === "ASK" && viewRef.current?.compareReady) await compare();
      else setStep("done");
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
    // Scartare la risposta a una domanda non butta la prova.
    if (d?.conceptId) {
      releaseAudio();
      setEdits({});
      setManual("");
      const saved = currentTurn(viewRef.current, d.turnId);
      if (saved) await oralApi.removeTurn(saved.id).then(keepView).catch(() =>
        setMessage("Non ho potuto eliminare la risposta sul server: riprova."));
      keepDraft({ ...d, conceptId: null, question: null, questionTurnId: null });
      await refresh().catch(() => undefined);
      setStep(d.mode === "QUICK" ? "quickdone" : "feedback");
      setAnnounce("Risposta scartata.");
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

  async function end(keepText: boolean, again: boolean, keepResults: string[] = []) {
    const id = draftRef.current?.sessionId;
    if (!id) return;
    setBusy(true);
    try {
      await oralApi.finish(id, keepText, keepResults);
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

  /** «Non conservare niente», o «Elimina» di una prova conclusa. */
  async function forget(id: string, leave: boolean) {
    setBusy(true);
    try {
      await oralApi.remove(id);
      if (leave) return onClose();
      reset();
      setPast(null);
      setAnnounce("Eliminata. Non resta niente di questa prova.");
      await loadHome();
    } catch (err) {
      fail(err, "Non sono riuscito a eliminarla. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  /** Stessa richiesta, stesso ID: se la risposta si perde, il secondo invio non crea niente di nuovo. */
  async function once<T>(key: string, run: (requestId: string) => Promise<T>): Promise<T> {
    const id = (retry.current[key] ??= newKey());
    const out = await run(id);
    delete retry.current[key];
    return out;
  }

  /** La domanda in attesa diventa la schermata. */
  function showQuestion(v: OralSessionView): boolean {
    const q = v.quiz?.question;
    if (!q) return false;
    const answer = v.turns.find((t) => t.questionTurnId === q.turnId);
    keepDraft({ ...draftRef.current!, turnId: answer?.id ?? newKey(), correctsTurnId: null, conceptId: q.conceptId,
      question: q.text, questionTurnId: q.turnId });
    setEdits({});
    setManual("");
    reopenConfig();
    setStep(answer && answer.state !== "CONFIRMED" ? "turn" : "question");
    return true;
  }

  /** CR-004 O5: la prossima domanda, o quella sul punto scelto. */
  async function askNext(conceptId: string | null = null) {
    setBusy(true);
    setMessage(null);
    try {
      await ensureSession();
      const id = draftRef.current!.sessionId;
      const v = await once(`next:${id}:${conceptId}:${viewRef.current?.revision}`,
        (requestId) => oralApi.next(id, requestId, conceptId));
      keepView(v);
      if (showQuestion(v)) return;
      keepDraft({ ...draftRef.current!, conceptId: null, question: null, questionTurnId: null });
      if (v.mode === "QUICK") return setStep("quickdone");
      setMessage(v.quiz?.moveOn ?? "Per ora non ho altre domande.");
      setStep(v.review ? "feedback" : "done");
    } catch (err) {
      await refresh().catch(() => undefined);
      setStep(viewRef.current?.mode === "QUICK" ? "quickdone"
        : !viewRef.current?.turns.length ? "ready" : viewRef.current.review ? "feedback" : "done");
      fail(err, err instanceof ApiError && err.problem.title !== codeOf(err) ? err.problem.title
        : "Non riesco a preparare la domanda. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  /** «Salta» o «Non adesso»: nessun errore, e la domanda non torna subito. */
  async function skip() {
    const d = draftRef.current!;
    if (!d.questionTurnId || !d.conceptId) {
      // La domanda di partenza non si salta: si torna alla preparazione.
      const open = !d.conceptId && !!d.questionTurnId;
      keepDraft({ ...d, conceptId: null, question: null, questionTurnId: null });
      setStep(open ? "ready" : "feedback");
      return;
    }
    setBusy(true);
    try {
      keepView(await oralApi.skip(d.questionTurnId));
      keepDraft({ ...draftRef.current!, conceptId: null, question: null, questionTurnId: null });
      setAnnounce("Domanda saltata. Non è un errore.");
      if (d.mode === "ASK" || d.mode === "QUICK") await askNext();
      else setStep("feedback");
    } catch (err) {
      fail(err, "Non sono riuscito a saltarla. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  const hintActions: HintActions = {
    onAsk: (conceptId) => {
      setBusy(true);
      setMessage(null);
      void (async () => {
        // La risposta libera deve esistere sul server prima di chiedere un indizio.
        const turnId = draftRef.current!.questionTurnId ?? (await ensureTurn()).id;
        const have = viewRef.current?.hints?.filter((h) => h.conceptId === conceptId).length ?? 0;
        keepView(await once(`hint:${turnId}:${conceptId}:${have}`,
          (requestId) => oralApi.hint(turnId, requestId, conceptId)));
      })().catch((err) => fail(err, "Non sono riuscito a darti l'indizio. Riprova.")).finally(() => setBusy(false));
    },
    onOpened: (hint: OralHint) => void oralApi.putHint(hint.turnId, hint.id, { opened: true }).then(keepView)
      .catch(() => undefined),
    onUsed: (hint, used) => void oralApi.putHint(hint.turnId, hint.id, { used }).then(keepView)
      .catch((err) => fail(err, "Non sono riuscito a salvare. Riprova.")),
  };

  /** «Prova una domanda» e «Ripeti solo questo punto»: un turno nuovo su quel punto. */
  function ask(conceptId: string, question: string) {
    if (config?.modes.includes("ASK")) return void askNext(conceptId);
    keepDraft({ ...draftRef.current!, turnId: newKey(), correctsTurnId: null, conceptId, question });
    setEdits({});
    setManual("");
    setMessage(null);
    reopenConfig();
    setStep("question");
  }

  const pointActions: PointActions = {
    onContest: (result, contested, note) => {
      setBusy(true);
      void oralApi.contest(viewRef.current!.id, result.id, contested, note).then((v) => {
        keepView(v);
        setAnnounce(contested ? "Osservazione contestata." : "Contestazione tolta.");
      }).catch((err) => fail(err, "Non sono riuscito a salvare. Riprova.")).finally(() => setBusy(false));
    },
    onRectify: (result) => {
      const t = viewRef.current!.turns.find((x) => x.id === result.turnId);
      if (!t) return;
      keepDraft({ ...draftRef.current!, turnId: t.id, correctsTurnId: null, conceptId: t.conceptId ?? null,
        question: t.question ?? null, questionTurnId: t.questionTurnId ?? null });
      setStep("turn");
    },
    onRepeat: (result) => ask(result.conceptId, viewRef.current?.review?.next?.conceptId === result.conceptId
      ? viewRef.current.review.next.questionText : `Racconta con parole tue: ${result.title}.`),
  };

  function choose(subject: string, topic: string | null, block: BlockRef | null = null) {
    const sessionId = newKey();
    retry.current = {};
    keepDraft({ sessionId, turnId: newKey(), subject, topic, correctsTurnId: null, block, selection: NO_MATERIAL,
      mode: "LISTEN" });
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
  async function compare(choice?: string, point?: string) {
    const v = viewRef.current!;
    setBusy(true);
    setMessage(null);
    setAnnounce("Confronto in corso.");
    // Le scelte già fatte restano; per il conflitto toccato vale quella nuova.
    const choices = choice ? [choice, ...(v.comparison?.conflicts ?? [])
      .filter((c) => !c.options.some((o) => o.conceptId === choice)).flatMap((c) => c.chosen ?? [])] : undefined;
    try {
      const latest = viewRef.current!;
      const answered = latest.turns.find((t) => t.id === point);
      const next = await oralApi.compare(latest.id, { requestId: newKey(), gridRevision: latest.grid!.revision,
        turns: answered ? [{ turnId: answered.id, revision: answered.revision }] : confirmedTurns(latest), choices });
      keepView(next);
      if (draftRef.current) keepDraft({ ...draftRef.current, conceptId: null, question: null, questionTurnId: null });
      const settled = !next.comparison?.conflicts.some((c) => !c.chosen);
      if (settled && (draftRef.current?.mode === "ASK" || draftRef.current?.mode === "QUICK") && next.quiz) {
        await askNext();
        return;
      }
      setStep(next.review && settled ? "feedback" : "results");
      setAnnounce(next.review ? "Riscontro pronto." : "Confronto pronto.");
    } catch (err) {
      await refresh().catch(() => undefined);
      if (!point) setStep("done");
      fail(err, err instanceof ApiError && err.problem.title !== codeOf(err) ? err.problem.title
        : "Il confronto adesso non riesce. Riprova tra poco.");
    } finally {
      setBusy(false);
    }
  }

  /** CR-004 O7: la mappa dopo la prova. Con una domanda in attesa, prima si smette l'interrogazione. */
  async function openMap(back: Step) {
    const pending = viewRef.current?.quiz?.question;
    if (pending?.canSkip && mode === "ASK") {
      setBusy(true);
      try {
        keepView(await oralApi.skip(pending.turnId));
      } catch (err) {
        fail(err, "Non riesco ad aprire la mappa. Riprova.");
        return;
      } finally {
        setBusy(false);
      }
    }
    setMapFrom({ kind: "review", back });
    setStep("map");
  }

  /** CR-004 O7: prima di ripetere, come strumento consentito. Resta scritto sulla prova. */
  async function openTool() {
    setBusy(true);
    setMessage(null);
    try {
      keepView(await oralApi.useMap(draftRef.current!.sessionId));
      setMapFrom({ kind: "tool", back: "ready" });
      setStep("map");
    } catch (err) {
      fail(err, err instanceof ApiError && err.problem.title !== codeOf(err) ? err.problem.title
        : "Non riesco ad aprire la mappa. Riprova.");
    } finally {
      setBusy(false);
    }
  }

  /** CR-004 O8: «Ripasso veloce». Una prova nuova sui punti da rivedere, poi subito la prima domanda. */
  async function startQuick() {
    const sessionId = newKey();
    retry.current = {};
    keepDraft({ sessionId, turnId: newKey(), subject: memory?.quickSubject ?? "", topic: null, correctsTurnId: null,
      block: null, selection: null, mode: "QUICK" });
    setBusy(true);
    setMessage(null);
    reopenConfig();
    try {
      const created = oralApi.quick(sessionId, profileId);
      creating.current = created;
      keepView(await created);
      await askNext();
    } catch (err) {
      reset();
      fail(err, err instanceof ApiError && err.problem.title !== codeOf(err) ? err.problem.title
        : "Non riesco a preparare il ripasso. Riprova.");
      await loadHome();
    } finally {
      setBusy(false);
    }
  }

  /** Riprende una prova salvata sul server: solo testo, l'audio di prima non esiste più. */
  function resume(v: OralSessionView) {
    const t = lastStudentTurn(v);
    const pending = t && t.state !== "CONFIRMED" ? t : null;
    retry.current = {};
    keepDraft({ mode: v.mode, questionTurnId: pending?.questionTurnId ?? null, sessionId: v.id, turnId: t?.id ?? newKey(), subject: v.subject, topic: v.topic, correctsTurnId: null,
      block: v.planId && v.blockSeq ? { planId: v.planId, blockSeq: v.blockSeq } : null, selection: null,
      conceptId: pending?.conceptId ?? null, question: pending?.question
        ?? v.turns.find((x) => x.id === pending?.questionTurnId)?.question ?? null });
    keepView(v);
    if (!pending && (v.mode === "ASK" || v.mode === "QUICK") && showQuestion(v)) return;
    if (!pending && v.mode === "QUICK") {
      // Rimasto a metà: si va avanti dalla domanda successiva.
      if (v.grid?.state === "CONFIRMED") return void askNext();
      return void oralApi.quick(v.id, profileId).then((ready) => { keepView(ready); return askNext(); })
        .catch((err) => fail(err, "Non riesco a riprendere il ripasso. Riprova."));
    }
    setStep(!t ? "ready" : pending ? "turn" : v.review ? "feedback" : "done");
  }

  function correctAnswer() {
    const last = lastStudentTurn({ ...viewRef.current!, turns: viewRef.current!.turns.filter((t) => !t.conceptId) })!;
    keepDraft({ ...draftRef.current!, turnId: newKey(), correctsTurnId: last.id, conceptId: null, question: null,
      questionTurnId: null });
    reopenConfig();
    setStep("ready");
  }

  function requestClose() {
    if (!unsaved) return onClose();
    void recorder.current?.pause();
    setLeaving({ proceed: onClose });
  }

  const about = draft ? `${draft.subject}${draft.topic ? ` · ${draft.topic}` : ""}` : null;
  const mode = view && view.id === draft?.sessionId ? view.mode : draft?.mode ?? "LISTEN";
  const modes = config?.modes ?? [];
  // Indizi: sulla domanda di un punto, oppure sulla risposta libera in «Aiutami a ripetere». Mai in «Ascoltami».
  const onQuestion = !!draft?.questionTurnId && !!draft.conceptId;
  const coaching = mode === "COACH" && !draft?.conceptId && !draft?.correctsTurnId && turn?.state !== "CONFIRMED";
  const help = draft && (onQuestion || coaching) ? (
    <HintBox key={draft.turnId} hints={view?.hints ?? []} points={view?.hintPoints ?? []}
      conceptId={onQuestion ? draft.conceptId! : null} turnId={onQuestion ? draft.questionTurnId! : turn?.id ?? null}
      busy={busy} actions={hintActions} />
  ) : null;

  // Mai durante l'interrogazione, e solo dopo una risposta confrontata (se il confronto c'è).
  const canMap = !!config?.materials && view?.grid?.state === "CONFIRMED" && (!!view.comparison || !config.compare);
  const asking = mode === "ASK" && !!view?.quiz?.question;
  const mapTool = config?.mapTool && mapAllowed && mode === "COACH" && !draft?.correctsTurnId
    && !(view && lastStudentTurn(view));

  return (
    <VoiceContext.Provider value={voice}>
    <section className="oral" aria-labelledby="oral-title" data-testid="oral">
      <Announcer message={announce} />
      <div className="oral-head">
        <h2 id="oral-title" tabIndex={-1}>Ripeti con Passo</h2>
        <button type="button" className="link-button" onClick={requestClose}>Torna a Studio</button>
      </div>
      {about && <p className="hint" data-testid="oral-about">{about}{entry && draft?.block && ` · blocco «${entry.label}» del piano`}</p>}
      {draft?.question && (step === "record" || step === "manual" || step === "turn") && (
        <div className="oral-asked" data-testid="oral-asked">
          <p>Domanda: {draft.question}</p>
          <SpeakControls id={askedId} text={draft.question} what="la domanda" />
        </div>
      )}
      {help && (step === "manual" || step === "turn") && <div className="card">{help}</div>}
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

      {config?.memory && step === "home" && (
        <MemoryHome memory={memory} shares={shares} busy={busy} onQuick={() => void startQuick()}
          onChange={() => void loadMemory()} />
      )}
      {config && step === "home" && (
        <OralStart subjects={subjects} open={open} done={done} compare={config.compare} onPast={(v) => {
          setPast(v);
          setStep("past");
        }} onChoose={choose} onResume={(v) => {
          if (!hasPin || isUnlocked(profileId) || !v.turns.length) return resume(v);
          setPast(v);
          setStep("locked");
        }} onRemove={(v) => {
          void oralApi.discard(v.id).catch(() => setMessage("Non sono riuscito a eliminarla. Riprova.")).then(loadHome);
        }} />
      )}
      {config && step === "ready" && (
        <OralReady config={config} correcting={!!draft?.correctsTurnId}
          onStart={mode === "ASK" && !draft?.correctsTurnId ? () => void askNext() : start}
          asking={mode === "ASK" && !draft?.correctsTurnId}
          modes={modes.length > 1 && !draft?.correctsTurnId ? <ModeChooser modes={modes} mode={mode}
            locked={!!view} onMode={(m) => keepDraft({ ...draft!, mode: m })} /> : undefined}
          material={config.materials && draft && !draft.correctsTurnId ? <ReadyMaterial busy={busy}
            selection={draft.selection ?? (view ? selectionOf(view) : NO_MATERIAL)}
            onChange={() => chooseMaterial("ready")} onPoints={() => void openPoints("ready")} /> : undefined}
          tool={mapTool ? (
            <div data-testid="oral-map-tool">
              {view?.grid?.state === "CONFIRMED"
                ? <button type="button" className="secondary" disabled={busy} onClick={() => void openTool()}>
                  Guarda la mappa prima di iniziare</button>
                : <p className="hint">Per guardare la mappa prima di iniziare, controlla e conferma i punti.</p>}
            </div>
          ) : undefined}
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
          onPause={pause} onResume={() => void record()} onFinish={() => void finish()}
          onDiscard={() => void discard()} help={help} />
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
          actions={config?.review && view.state === "OPEN" ? pointActions : undefined}
          backLabel={view.review ? "Torna al riscontro" : undefined}
          onAgain={() => void compare()} onBack={() => setStep(view.review ? "feedback" : "done")} />
      )}
      {step === "feedback" && view?.review && view.comparison && (
        <OralFeedback review={view.review} mode={view.comparison.mode} busy={busy} onQuestion={ask}
          onClose={() => setStep("close")} onCompare={() => setStep("results")} onText={() => setStep("done")}
          pending={!!view.quiz?.question} onPending={() => void showQuestion(view)}
          onMap={canMap ? () => void openMap("feedback") : undefined}
          mapLabel={asking ? "Smetti le domande e vedi la mappa" : "Vedi la mappa"} />
      )}
      {step === "feedback" && view && !view.review && (
        <div className="card">
          <h3 id="oral-step-title" tabIndex={-1}>Il confronto va rifatto</h3>
          <p>Il testo o i punti sono cambiati.</p>
          <div className="actions">
            <button type="button" className="primary" disabled={busy} onClick={() => void compare()}>
              Confronta di nuovo</button>
            <button type="button" className="secondary" onClick={() => setStep("done")}>Vedi il testo</button>
          </div>
        </div>
      )}
      {step === "question" && draft?.question && (
        <OralQuestion speakId={askedId} question={draft.question} busy={busy} onSpeak={start}
          why={view?.quiz?.question?.why} moveOn={view?.quiz?.moveOn} help={help}
          voiceTo={config?.stt === "REMOTE" ? remoteLine(config) : null}
          onWrite={() => { setProblem("CHOSEN"); setStep("manual"); }}
          skipLabel={draft.conceptId && (mode === "ASK" || mode === "QUICK") ? "Salta" : draft.conceptId ? "Non adesso" : "Indietro"}
          onSkip={() => void skip()}
          onStop={mode === "QUICK" ? () => setStep("quickdone") : view?.review ? () => setStep("feedback") : undefined} />
      )}
      {config && step === "close" && view && (
        <OralClose view={view} keepDays={config.keepDays} busy={busy} onBack={() => setStep("feedback")}
          onKeep={(keepText, concepts) => void end(keepText, false, concepts)}
          onNothing={() => void forget(view.id, true)} />
      )}
      {step === "past" && past && (
        <PinGate profileId={profileId} hasPin={hasPin} what="Le prove salvate">
          <OralPast view={past} busy={busy} onBack={() => { setPast(null); setStep("home"); void loadHome(); }}
            memory={config?.memory ? { toReview: !!memory?.points.some((p) => p.sessionId === past.id) } : undefined}
            onRemove={() => void forget(past.id, false)} />
        </PinGate>
      )}
      {step === "locked" && past && (
        <div className="card">
          <h3 id="oral-step-title" tabIndex={-1}>Prova a metà</h3>
          <PinGate profileId={profileId} hasPin={hasPin} what="Le tue risposte">
            <button type="button" className="primary" onClick={() => { setPast(null); resume(past); }}>
              Continua la prova</button>
          </PinGate>
          <button type="button" className="link-button" onClick={() => { setPast(null); setStep("home"); }}>
            Torna indietro</button>
        </div>
      )}
      {step === "quickdone" && view && (
        <QuickDone view={view} busy={busy} onSave={(concepts) => void end(false, true, concepts)}
          onNothing={() => void forget(view.id, false)} />
      )}
      {step === "question" && <MemoryNotes notes={view?.memoryNotes} />}
      {step === "feedback" && <MemoryNotes notes={view?.memoryNotes} />}
      {step === "map" && view && (
        <OralMap view={view} kind={mapFrom.kind} onBack={() => setStep(mapFrom.back)}
          onRepeat={mapFrom.kind === "review" && config?.review && view.state === "OPEN" ? (id, title) =>
            ask(id, view.review?.next?.conceptId === id ? view.review.next.questionText
              : `Racconta con parole tue: ${title}.`) : undefined} />
      )}
      {config && step === "done" && view && (
        <OralDone view={view} onMap={canMap && !asking ? () => void openMap("done") : undefined} keepDays={config.keepDays} busy={busy}
          comparing={config.compare && (view.compareReady || !!view.comparison)}
          points={config.materials && view.grid ? <DonePoints view={view} busy={busy}
            compare={config.compare ? { onRun: () => void compare(),
              onSee: () => setStep(view.review ? "feedback" : "results") } : undefined}
            onMaterial={() => { gridFrom.current = "done"; chooseMaterial("grid"); }}
            onPoints={() => void openPoints("done")} /> : undefined}
          onEdit={(turnId) => {
            const t = view.turns.find((x) => x.id === turnId);
            keepDraft({ ...draftRef.current!, turnId, conceptId: t?.conceptId ?? null, question: t?.question ?? null });
            setStep("turn");
          }}
          onCorrect={correctAnswer} onEnd={(keep, again) => {
            // Con un riscontro, chiudendo si sceglie che cosa conservare.
            if (config.review && view.comparison && !again) setStep("close");
            else void end(keep, again);
          }} />
      )}
    </section>
    </VoiceContext.Provider>
  );
}
