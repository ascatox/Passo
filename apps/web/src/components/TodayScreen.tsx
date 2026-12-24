import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type {
  Agenda, AvailabilityView, Commitment, Features, PlanBlock, PlanCandidate, PlanDay, PlanItemInput, PlanPreview, PlanView, SessionView,
  TrainingOffer,
} from "../api/types";
import { newKey } from "../lib/ids";
import { dueSentence, KIND_LABEL, longDate, prepSentence } from "../lib/italian";
import {
  blockTitle, carryText, changeText, durationLabel, hhmm, issueText, itemOrder, minutesLabel, move, nowHHMM, reasonText, span,
  STATE_LABEL, summary, taskStatus, todayIso,
} from "../lib/plan";
import {
  clearPlanDraft, defaultChoice, droppedText, loadPlanDraft, type PlanChoice, planDraftKey, restore, savePlanDraft,
  toDraft,
} from "../lib/planDraft";
import { Announcer } from "./Announcer";
import type { OralEntry } from "./oral/OralPanel";
import type { StartContext } from "./StudyScreen";
import { TrainingCard } from "./TrainingCard";

const DAY_KEY = "passo.today.day";
const LATER_KEY = "passo.today.later"; // I5: piani per cui lo studente ha scelto «Decido più tardi»

type Choice = PlanChoice;
interface PinRow { key: number; label: string; start: string; end: string }

let pinKey = 0;

const ERRORS: Record<string, string> = {
  NO_AVAILABILITY: "Per questo giorno non c'è tempo disponibile. Aggiungilo nel Profilo.",
  PINNED_OVERLAP: "Due blocchi fissati si sovrappongono.",
  PLAN_STALE: "Il piano è cambiato dopo la proposta. Chiedi una nuova proposta.",
  PLAN_ALREADY_DECIDED: "Questa proposta è già stata decisa o sostituita.",
  NO_ACTIVE_PLAN: "Prima accetta un piano per questo giorno.",
  VALIDATION_FAILED: "Controlla i valori: durate a passi di 5 minuti, orari dei fissati validi.",
  VERSION_MISMATCH: "Il piano è cambiato in un'altra scheda. Ho ricaricato la pagina.",
};

function errorText(err: unknown): string {
  if (err instanceof ApiError) return ERRORS[err.problem.code] ?? "Operazione non riuscita. Riprova.";
  return "Non riesco a raggiungere Passo. Riprova tra poco.";
}

function BlockList({ plan, testId, children }: {
  plan: PlanView;
  testId: string;
  children?: (b: PlanBlock) => React.ReactNode;
}) {
  return (
    <ol className="plan-blocks" data-testid={testId}>
      {plan.blocks.map((b) => {
        const reason = reasonText(b);
        return (
          <li key={b.seq} className={`plan-block ${b.type.toLowerCase()} ${b.state.toLowerCase()}`}
            data-testid="plan-block">
            <span className="plan-dot" aria-hidden="true" />
            <span className="plan-time">{span(b)}</span>
            <span className="plan-what">
              <strong>{blockTitle(b)}</strong> · {minutesLabel(b.minutes)}
              {(b.type === "WORK" || b.type === "BREAK") && b.state !== "PENDING" && (
                <span className="plan-state"> · {STATE_LABEL[b.state]}
                  {b.state === "DONE" && b.actualEnd && b.actualEnd !== b.end && ` alle ${hhmm(b.actualEnd)}`}</span>
              )}
              {reason && <span className="hint plan-reason">{reason}</span>}
            </span>
            {children?.(b)}
          </li>
        );
      })}
    </ol>
  );
}

function Residual({ plan }: { plan: PlanView }) {
  const carried = new Set(plan.carry.map((c) => c.commitmentId));
  const issues = plan.issues.map((i) => issueText(i, carried)).filter((t): t is string => !!t);
  if (plan.carry.length === 0 && issues.length === 0) return null;
  return (
    <div className="plan-residual">
      {plan.carry.length > 0 && <>
        <h3>Lavoro residuo</h3>
        <ul data-testid="carry">{plan.carry.map((c) => <li key={c.commitmentId}>{carryText(c)}</li>)}</ul>
      </>}
      {issues.length > 0 && <>
        <h3>Da sapere</h3>
        <ul data-testid="issues">{issues.map((t) => <li key={t}>{t}</li>)}</ul>
      </>}
    </div>
  );
}

/** CR-004: «Ripeti» ha senso per studio, verifiche e interrogazioni, o se c'è già un materiale collegato. */
function repeatEntry(plan: PlanView, block: PlanBlock, commitments: Map<string, Commitment>): OralEntry | null {
  const c = block.commitmentId ? commitments.get(block.commitmentId) : undefined;
  if (!c || !c.subject || block.type !== "WORK") return null;
  if (!(c.kind === "EXAM" || c.kind === "STUDY" || c.variant === "ORAL" || c.sourceId)) return null;
  return { planId: plan.id, blockSeq: block.seq, subject: c.subject, topic: c.topic || c.title || null,
    label: block.label ?? c.title };
}

const sessionName = (s: SessionView) => s.training?.skill.title ?? s.blockLabel ?? "Un esercizio";
const list = (xs: string[]) => [...new Set(xs)].join(", ");

/** In cima a Oggi: una sola cosa da fare adesso (RF06) e quanto della giornata è già fatto. */
function TodayOverview({ plan, studyBlock, resume, otherSession, busy, when, later, from, onStart, onResumeOther,
  onRecover, onLater, onRepeat }: {
  /** CR-004: azione secondaria del blocco, mai al posto di «Inizia». */
  onRepeat: (() => void) | null;
  from: string;
  plan: PlanView;
  studyBlock: PlanBlock | null;
  resume: boolean;
  otherSession: SessionView | null;
  busy: boolean;
  when: string;
  later: boolean;
  onStart: (b: PlanBlock) => void;
  onResumeOther: () => void;
  onRecover: () => void;
  onLater: () => void;
}) {
  const t = taskStatus(plan);
  const share = t.total === 0 ? 0 : t.done.length / t.total;
  const C = 2 * Math.PI * 15;
  let card: React.ReactNode;
  if (studyBlock) {
    card = (
      <section className="now-card" aria-labelledby="now-title">
        <p className="now-kicker" id="now-title">{resume ? "Stavi facendo" : "Ora tocca a"}</p>
        <div className="now-what">
          <span className="subject-badge" aria-hidden="true">{(studyBlock.label ?? "A").charAt(0)}</span>
          <div>
            <h2 className="now-subject">{studyBlock.label ?? "Attività"}</h2>
            <p className="now-when">{minutesLabel(studyBlock.minutes)} · {span(studyBlock)}</p>
          </div>
        </div>
        <button type="button" className="now-start" disabled={busy} onClick={() => onStart(studyBlock)}>
          {resume ? "Riprendi" : "Inizia"}<span className="sr-only"> {studyBlock.label}</span>
        </button>
        {onRepeat && (
          <button type="button" className="link-button on-hero now-repeat" disabled={busy} onClick={onRepeat}>
            Ripeti<span className="sr-only"> ad alta voce: {studyBlock.label}</span>
          </button>
        )}
      </section>
    );
  } else if (otherSession) {
    card = (
      <section className="now-card" aria-labelledby="now-title" data-testid="other-session">
        <p className="now-kicker" id="now-title">{otherSession.training ? "Stavi facendo un allenamento" : "Hai un'attività aperta"}</p>
        <h2 className="now-subject">{sessionName(otherSession)}</h2>
        <p className="now-when">{otherSession.training ? "Riprendilo da dove eri, oppure chiudilo da lì. I compiti sono nel piano qui sotto."
          : "È di un altro piano: riprendila da dove eri rimasto."}</p>
        <button type="button" className="now-start" disabled={busy} onClick={onResumeOther}>Riprendi</button>
      </section>
    );
  } else if (t.skipped.length > 0 && !later) {
    card = (
      <section className="now-card calm" aria-labelledby="recover-title" data-testid="recover">
        <p className="now-kicker">{when}</p>
        <h2 className="now-subject" id="recover-title" tabIndex={-1}>Ti resta {list(t.skipped)}</h2>
        <p className="hint">Hai saltato questo compito. Ripianifica e prima di confermare vedi cosa si sposta.</p>
        <div className="plan-card-actions">
          <button type="button" className="primary start-cta" disabled={busy || !from} onClick={onRecover}>
            Ripianifica dalle {from}
          </button>
          <button type="button" className="link-button" onClick={onLater}>Decido più tardi</button>
        </div>
      </section>
    );
  } else {
    const allDone = t.total > 0 && t.done.length === t.total;
    card = (
      <section className="now-card calm" aria-labelledby="now-title" data-testid="now-calm">
        <p className="now-kicker">{when}</p>
        <h2 className="now-subject" id="now-title" tabIndex={-1}>
          {allDone ? "Hai finito tutto." : t.skipped.length > 0 ? `In sospeso: ${list(t.skipped)}.` : "Niente da iniziare adesso."}
        </h2>
        {t.skipped.length > 0 && (
          <button type="button" className="link-button" disabled={busy || !from} onClick={onRecover}>
            Ripianifica dalle {from}
          </button>
        )}
      </section>
    );
  }
  return (
    <div className="overview">
      {card}
      {t.total > 0 && (
        <section className="progress-card" aria-labelledby="progress-title" data-testid="progress">
          <h2 id="progress-title">Come va</h2>
          <div className="progress-body">
            <svg className="ring" viewBox="0 0 36 36" aria-hidden="true" focusable="false">
              <circle cx="18" cy="18" r="15" className="ring-track" />
              {share > 0 && <circle cx="18" cy="18" r="15" className="ring-fill" strokeDasharray={`${share * C} ${C}`}
                transform="rotate(-90 18 18)" />}
            </svg>
            <div>
              <p className="progress-count">{t.done.length} di {t.total}</p>
              <p className="hint">{t.total === 1 ? "compito fatto." : "compiti fatti."}</p>
              {t.open.length > 0 && <p className="hint">Da fare: {list(t.open)}.</p>}
              {t.skipped.length > 0 && <p className="hint">Saltati: {list(t.skipped)}.</p>}
              {t.postponed.length > 0 && <p className="hint">Rinviati: {list(t.postponed)}.</p>}
            </div>
          </div>
        </section>
      )}
    </div>
  );
}

/** Piano UX I2: senza piano, Oggi dice in quale delle tre situazioni si è e offre una sola azione. */
function StartCard({ data, drafts, openSession, busy, onAdd, onAgenda, onResume }: {
  data: PlanDay;
  drafts: number;
  openSession: SessionView | null;
  busy: boolean;
  onAdd: (opener: HTMLElement) => void;
  onAgenda: () => void;
  onResume: () => void;
}) {
  if (openSession) {
    return (
      <section className="now-card" aria-labelledby="start-title" data-testid="today-state" data-state="session">
        <p className="now-kicker">Stavi facendo</p>
        <h2 className="now-subject" id="start-title">{sessionName(openSession)}</h2>
        <button type="button" className="now-start" disabled={busy} onClick={onResume}>Riprendi</button>
      </section>
    );
  }
  if (data.candidates.length > 0) return null; // compiti confermati: c'è il piano pronto (PlanCard, I3)
  if (drafts > 0) {
    return (
      <section className="now-card calm" aria-labelledby="start-title" data-testid="today-state" data-state="drafts">
        <p className="now-kicker">Per oggi</p>
        <h2 className="now-subject" id="start-title">
          {drafts === 1 ? "1 bozza aspetta che la controlli." : `${drafts} bozze aspettano che le controlli.`}
        </h2>
        <p className="hint">Finché non le confermi non entrano nel piano.</p>
        <button type="button" className="primary start-cta" onClick={onAgenda}>Controlla le bozze ({drafts})</button>
      </section>
    );
  }
  return (
    <section className="now-card calm" aria-labelledby="start-title" data-testid="today-state" data-state="empty">
      <p className="now-kicker">Per iniziare</p>
      <h2 className="now-subject" id="start-title">Ancora nessun compito.</h2>
      <p className="hint">Scrivi cosa devi fare per scuola, anche più materie insieme: Passo prepara le attività.</p>
      <button type="button" className="primary start-cta" aria-haspopup="dialog" data-testid="start-add"
        onClick={(e) => onAdd(e.currentTarget)}>Aggiungi i compiti</button>
    </section>
  );
}

/** Piano UX I3: il piano pronto da accettare, senza modulo. «Modifica» apre le scelte dettagliate (I1). */
function PlanCard({ preview, problem, busy, setupOpen, onAccept, onEdit, onSetup, children }: {
  preview: PlanPreview | null;
  problem: string | null;
  busy: boolean;
  setupOpen: boolean;
  onAccept: (p: PlanPreview) => void;
  onEdit: () => void;
  onSetup: () => void;
  children?: React.ReactNode;
}) {
  if (problem === "NO_AVAILABILITY") {
    return (
      <section className="now-card calm" aria-labelledby="plan-card-title" data-testid="today-state" data-state="no-time">
        <p className="now-kicker">Il tuo piano</p>
        <h2 className="now-subject" id="plan-card-title" tabIndex={-1}>Per oggi non hai ancora indicato tempo per studiare.</h2>
        {setupOpen ? children : (
          <div className="plan-card-actions">
            <button type="button" className="primary start-cta" onClick={onSetup}>Imposta il tempo di oggi</button>
            <button type="button" className="link-button" onClick={onEdit}>Modifica</button>
          </div>
        )}
      </section>
    );
  }
  if (problem) {
    return (
      <section className="now-card calm" aria-labelledby="plan-card-title" data-testid="today-state" data-state="plan-error">
        <p className="now-kicker">Il tuo piano</p>
        <h2 className="now-subject" id="plan-card-title">{problem}</h2>
        <button type="button" className="link-button" onClick={onEdit}>Modifica</button>
      </section>
    );
  }
  if (!preview) {
    return <p className="hint" role="status" data-testid="plan-card-loading">Preparo il piano…</p>;
  }
  const s = summary(preview.blocks);
  return (
    <section className="now-card" aria-labelledby="plan-card-title" data-testid="today-state" data-state="plan">
      <p className="now-kicker">Il tuo piano per oggi</p>
      {s.first ? (
        <>
          <div className="now-what">
            <span className="subject-badge" aria-hidden="true">{(s.first.label ?? "A").charAt(0)}</span>
            <div>
              <h2 className="now-subject" id="plan-card-title" tabIndex={-1}>Si parte con {s.first.label ?? "un'attività"}</h2>
              <p className="now-when" data-testid="plan-summary">
                {s.tasks === 1 ? "1 compito" : `${s.tasks} compiti`} · {durationLabel(s.minutes)} con le pause · dalle {s.start}
                {" "}alle <strong>{s.end}</strong>
              </p>
            </div>
          </div>
        </>
      ) : (
        <h2 className="now-subject" id="plan-card-title">Oggi non c'è spazio per i compiti scelti.</h2>
      )}
      {preview.carry.length > 0 && (
        <div className="plan-left-out" data-testid="plan-left-out">
          <p><strong>Resta fuori oggi:</strong> {preview.carry.map((c) => `${c.label} (${minutesLabel(c.minutes)})`).join(", ")}.</p>
          <p>Con «Modifica» scegli cosa togliere o accorciare.</p>
        </div>
      )}
      <div className="plan-card-actions">
        {s.first && (
          <button type="button" className="now-start" disabled={busy} onClick={() => onAccept(preview)}>Accetta il piano</button>
        )}
        <button type="button" className="link-button on-hero" onClick={onEdit}>Modifica</button>
      </div>
      <p className="plan-card-note">Niente parte finché non lo accetti.</p>
    </section>
  );
}

/** Oggi (B12, RF04–RF06): proposta, riordino, conferma esplicita, «Ho finito» e ripianificazione. */
export function TodayScreen({ userId, profileId, alias, onStudy, onRepeat, onAdd, onAgenda }: {
  onRepeat?: (entry: OralEntry) => void;
  userId: string;
  onAgenda: () => void;
  profileId: string;
  alias?: string;
  onStudy: (ctx: StartContext | null) => void;
  onAdd: (opener: HTMLElement) => void;
}) {
  const [day, setDay] = useState(() => sessionStorage.getItem(DAY_KEY) ?? todayIso());
  const [data, setData] = useState<PlanDay | null>(null);
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [pinned, setPinned] = useState<PinRow[]>([]);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [doneSeq, setDoneSeq] = useState<number | null>(null);
  const [doneAt, setDoneAt] = useState("");
  const [replanAt, setReplanAt] = useState(() => nowHHMM());
  const [openSession, setOpenSession] = useState<SessionView | null>(null);
  const [drafts, setDrafts] = useState(0);
  const [commitments, setCommitments] = useState(() => new Map<string, Commitment>());
  const [oralOn, setOralOn] = useState(false); // CR-004: solo se il server dice che la funzione c'è
  const [training, setTraining] = useState<TrainingOffer | null>(null); // CR-003 I10
  const [later, setLater] = useState<string[]>(() => {
    try { return JSON.parse(sessionStorage.getItem(LATER_KEY) ?? "[]") as string[]; } catch { return []; }
  });
  const [preview, setPreview] = useState<PlanPreview | null>(null);
  const [previewProblem, setPreviewProblem] = useState<string | null>(null);
  const [setupOpen, setSetupOpen] = useState(false);
  const [setupStart, setSetupStart] = useState("15:00");
  const [setupEnd, setSetupEnd] = useState("17:00");
  const acceptKey = useRef<{ hash: string; propose: string; accept: string } | null>(null);
  const [failed, setFailed] = useState(false);
  // I1: scelte del piano in preparazione conservate per utente, profilo e giorno (lib/planDraft.ts).
  const [dirty, setDirty] = useState(false);
  const [restored, setRestored] = useState<string | null>(null);
  const restoredFor = useRef<string | null>(null);
  const draftKey = planDraftKey(userId, profileId, day);
  const focusNext = useRef<string | null>(null);
  const currentDay = useRef(day);
  currentDay.current = day;

  const load = useCallback(async () => {
    try {
      // In parallelo: una richiesta in più in fila lascerebbe i pulsanti disattivati più a lungo dopo ogni azione.
      const [d, open, agenda, offer] = await Promise.all([
        api<PlanDay>(`/v1/profiles/${profileId}/plans/${day}`),
        api<SessionView[]>(`/v1/profiles/${profileId}/sessions?open=true`).catch(() => [] as SessionView[]),
        api<Agenda>("/v1/agenda").catch(() => null),
        // Facoltativo: se manca o non risponde, Oggi resta quello di sempre.
        day === todayIso() ? api<TrainingOffer>(`/v1/profiles/${profileId}/training/${day}?now=${nowHHMM()}`).catch(() => null)
          : null,
      ]);
      if (d.day !== currentDay.current) return; // risposta di un giorno già cambiato: arriva tardi, si ignora
      setData(d);
      setFailed(false);
      setOpenSession(open[0] ?? null);
      setTraining(offer);
      if (agenda) {
        setDrafts(agenda.toClarify.length + agenda.toConfirm.length);
        setCommitments(new Map((agenda.items ?? []).map((i) => [i.commitment.id, i.commitment])));
      }
      const known = new Map<string, PlanItemInput>(
        [...(d.active?.items ?? []), ...(d.proposal?.items ?? [])].map((i) => [i.commitmentId, i]));
      const fallback = (c: PlanCandidate) => defaultChoice(c, known.get(c.commitmentId));
      const key = planDraftKey(userId, profileId, d.day);
      if (restoredFor.current !== key) {
        // Prima lettura del giorno: si riprendono le scelte salvate ancora valide (stesso impegno, stessa versione).
        restoredFor.current = key;
        const r = restore(loadPlanDraft(key), d.candidates, fallback);
        setChoices(r.choices);
        if (r.found) {
          setPinned(r.pinned.map((p) => ({ ...p, key: ++pinKey })));
          setEditing(r.editing);
          setDirty(true);
          setRestored([d.candidates.length > 0 || r.pinned.length > 0 ? "Ho ripreso le scelte che stavi preparando." : "",
            droppedText(r.dropped)].filter(Boolean).join(" ") || null);
        }
      } else {
        setChoices((prev) => Object.fromEntries(d.candidates.map((c) => [c.commitmentId, prev[c.commitmentId] ?? fallback(c)])));
      }
    } catch (err) {
      if (day === currentDay.current) {
        setMessage(errorText(err));
        setFailed(true);
      }
    }
  }, [userId, profileId, day]);

  useEffect(() => {
    api<Features>("/v1/features").then((f) => setOralOn(!!f.oral)).catch(() => setOralOn(false));
  }, []);

  useEffect(() => {
    setData(null);
    setChoices({});
    setPinned([]);
    setEditing(false);
    setDirty(false);
    setRestored(null);
    restoredFor.current = null;
    void load();
  }, [load]);

  // Ogni scelta dello studente si salva subito: cambiare schermata non la perde.
  useEffect(() => {
    if (!dirty || !data || data.day !== day || restoredFor.current !== draftKey) return;
    savePlanDraft(draftKey, toDraft(choices, data.candidates,
      pinned.map(({ label, start, end }) => ({ label, start, end })), editing));
  }, [dirty, data, day, draftKey, choices, pinned, editing]);

  function forget() {
    clearPlanDraft(draftKey);
    setDirty(false);
    setRestored(null);
  }

  function startOver() {
    if (!data) return;
    forget();
    const known = new Map<string, PlanItemInput>((data.active?.items ?? []).map((i) => [i.commitmentId, i]));
    setChoices(Object.fromEntries(data.candidates.map((c) => [c.commitmentId, defaultChoice(c, known.get(c.commitmentId))])));
    setPinned([]);
    setAnnounce("Scelte annullate: il piano riparte dai valori proposti.");
    focusNext.current = "form-title";
  }

  // Focus dopo un'azione: sull'elemento indicato appena esiste ed è attivo, e solo ad azione finita. Se il focus
  // arrivasse prima, chi usa la tastiera (o un test) premerebbe pulsanti ancora disattivati e il tasto andrebbe perso.
  useEffect(() => {
    if (!focusNext.current || busy) return;
    const el = document.getElementById(focusNext.current) as (HTMLElement & { disabled?: boolean }) | null;
    if (el && !el.disabled) {
      focusNext.current = null;
      el.focus();
    }
  });

  async function act(fn: () => Promise<string>, focus?: string) {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      const said = await fn();
      setAnnounce(said);
      if (focus) focusNext.current = focus;
      await load();
    } catch (err) {
      setMessage(errorText(err));
      await load();
    } finally {
      setBusy(false);
    }
  }

  function editPins(fn: (rs: PinRow[]) => PinRow[]) {
    setDirty(true);
    setPinned(fn);
  }

  function chooseDay(v: string) {
    if (!v) return;
    sessionStorage.setItem(DAY_KEY, v);
    setDay(v);
  }

  const base = `/v1/profiles/${profileId}/plans/${day}`;

  // I3: richiesta del piano dalle scelte correnti (valori proposti o quelle riprese da I1).
  const requestBody = (() => {
    if (!data) return null;
    const items = data.candidates.filter((c) => choices[c.commitmentId]?.include)
      .map((c) => ({ commitmentId: c.commitmentId, minutes: choices[c.commitmentId].minutes,
        splittable: choices[c.commitmentId].splittable }));
    const pins = pinned.filter((p) => p.label.trim() && p.start && p.end)
      .map((p) => ({ label: p.label.trim(), start: p.start, end: p.end }));
    return items.length > 0 ? JSON.stringify({ items, pinned: pins, order: "AUTO" }) : null;
  })();
  const compact = !!data && !data.active && !data.proposal && data.candidates.length > 0 && !editing;

  // Anteprima senza scritture: si può ricalcolare a ogni apertura senza creare proposte.
  useEffect(() => {
    if (!compact) return;
    if (!requestBody) {
      setPreview(null);
      setPreviewProblem("Nessun compito scelto per oggi.");
      return;
    }
    let live = true;
    setPreview(null);
    setPreviewProblem(null);
    api<PlanPreview>(`${base}/preview`, { method: "POST", body: JSON.parse(requestBody) })
      .then((p) => { if (live && p.day === currentDay.current) setPreview(p); })
      .catch((err) => {
        if (!live) return;
        if (err instanceof ApiError && err.problem.code === "NO_AVAILABILITY") setPreviewProblem("NO_AVAILABILITY");
        else setPreviewProblem(errorText(err));
      });
    return () => { live = false; };
    // data: dopo ogni ricaricamento (per esempio il tempo di oggi appena salvato) l'anteprima si ricalcola.
  }, [compact, requestBody, base, data]);

  const acceptPreview = (p: PlanPreview) => act(async () => {
    // Chiavi stabili per la stessa anteprima: un doppio tocco o un nuovo tentativo dopo un errore non duplicano nulla.
    if (acceptKey.current?.hash !== p.inputsHash) acceptKey.current = { hash: p.inputsHash, propose: newKey(), accept: newKey() };
    const keys = acceptKey.current;
    const proposal = await api<PlanView>(`${base}/proposals`, {
      method: "POST", idempotencyKey: keys.propose, body: { items: p.items, pinned: p.pinned, order: p.order },
    });
    if (proposal.inputsHash !== p.inputsHash) {
      return "Nel frattempo qualcosa è cambiato: controlla la proposta prima di accettarla.";
    }
    await api<PlanView>(`/v1/plans/${proposal.id}/accept`, { method: "POST", idempotencyKey: keys.accept });
    acceptKey.current = null;
    forget();
    return "Piano accettato.";
  }, "active-title");

  const saveTodayTime = () => act(async () => {
    const av = await api<AvailabilityView>(`/v1/profiles/${profileId}/availability`);
    await api<AvailabilityView>(`/v1/profiles/${profileId}/availability`, {
      method: "PUT", ifMatch: av.version,
      body: { slots: [...av.slots, { weekday: null, onDate: day, start: setupStart, end: setupEnd, kind: "AVAILABLE" }] },
    });
    setSetupOpen(false);
    return `Tempo di oggi salvato: dalle ${setupStart} alle ${setupEnd}.`;
  }, "plan-card-title");

  const propose = (items: PlanItemInput[], pins: { label: string; start: string; end: string }[],
    order: "AUTO" | "AS_GIVEN", said: string, focus?: string) => act(async () => {
    await api<PlanView>(`${base}/proposals`, { method: "POST", idempotencyKey: newKey(), body: { items, pinned: pins, order } });
    // Senza piano attivo, dopo un rifiuto si torna alle scelte dettagliate da cui è partita la proposta.
    if (data?.active) setEditing(false);
    return said;
  }, focus);

  function submitForm(e: React.FormEvent) {
    e.preventDefault();
    if (!data) return;
    const items = data.candidates.filter((c) => choices[c.commitmentId]?.include)
      .map((c) => ({ commitmentId: c.commitmentId, minutes: choices[c.commitmentId].minutes,
        splittable: choices[c.commitmentId].splittable }));
    if (items.length === 0) {
      setMessage("Scegli almeno un'attività da pianificare.");
      return;
    }
    const pins = pinned.filter((p) => p.label.trim() || p.start || p.end)
      .map((p) => ({ label: p.label.trim(), start: p.start, end: p.end }));
    void propose(items, pins, "AUTO", "Proposta pronta. Controllala: niente cambia finché non la accetti.",
      "proposal-title");
  }

  function reorder(plan: PlanView, ids: string[], index: number, delta: -1 | 1) {
    const next = move(ids, index, delta);
    const byId = new Map(plan.items.map((i) => [i.commitmentId, i]));
    const label = labelOf(ids[index]);
    const dir = delta < 0 ? "su" : "giu";
    const canStay = delta < 0 ? index + delta > 0 : index + delta < ids.length - 1;
    void propose(next.map((id) => byId.get(id)!), plan.pinned, "AS_GIVEN",
      `${label} spostata ${delta < 0 ? "prima" : "dopo"}. Nuova proposta pronta.`,
      canStay ? `move-${dir}-${ids[index]}` : `move-${dir === "su" ? "giu" : "su"}-${ids[index]}`);
  }

  const labelOf = (id: string) => data?.candidates.find((c) => c.commitmentId === id)?.subject
    ?? data?.proposal?.blocks.find((b) => b.commitmentId === id)?.label ?? "Attività";

  const accept = (p: PlanView) => act(async () => {
    await api<PlanView>(`/v1/plans/${p.id}/accept`, { method: "POST", idempotencyKey: newKey() });
    forget(); // piano accettato: la bozza ha fatto il suo lavoro
    return p.kind === "REPLAN" ? "Modifiche accettate. Il piano è aggiornato." : "Piano accettato.";
  }, "active-title");

  const reject = (p: PlanView) => act(async () => {
    await api<PlanView>(`/v1/plans/${p.id}/reject`, { method: "POST", idempotencyKey: newKey() });
    return data?.active ? "Proposta rifiutata: resta il piano di prima." : "Proposta rifiutata.";
  }, "page-title");

  const markDone = (plan: PlanView, b: PlanBlock) => act(async () => {
    await api<PlanView>(`/v1/plans/${plan.id}/blocks/${b.seq}`, {
      method: "PATCH", ifMatch: plan.version, body: { state: "DONE", actualEnd: doneAt },
    });
    setDoneSeq(null);
    return `${b.label} fatta alle ${doneAt}.`;
  }, "replan-at");

  // I5: il lavoro saltato torna nel piano solo come proposta, con «cosa cambia», dall'ora indicata.
  const recover = () => act(async () => {
    await api<PlanView>(`${base}/replan`, {
      method: "POST", idempotencyKey: newKey(), body: { now: replanAt, recoverSkipped: true },
    });
    return "Ecco cosa cambia per recuperare. Niente cambia finché non accetti.";
  }, "proposal-title");

  const skip = (plan: PlanView, b: PlanBlock) => act(async () => {
    await api<PlanView>(`/v1/plans/${plan.id}/blocks/${b.seq}`, { method: "PATCH", ifMatch: plan.version,
      body: { state: "SKIPPED" } });
    return `${b.label} saltata.`;
  }, "recover-title");

  const replan = () => act(async () => {
    await api<PlanView>(`${base}/replan`, { method: "POST", idempotencyKey: newKey(), body: { now: replanAt } });
    return "Ecco cosa cambia. Niente cambia finché non accetti.";
  }, "proposal-title");

  const active = data?.active ?? null;
  const proposal = data?.proposal ?? null;
  // I5: per un giorno diverso da oggi i titoli dicono la data scelta.
  const isToday = day === todayIso();
  const forDay = isToday ? "Per oggi" : `Per ${longDate(day)}`;
  // Una sola azione primaria (RF06): Riprendi la sessione aperta del piano, altrimenti Inizia il primo blocco da fare.
  const resumeHere = !!openSession && !!active && openSession.planId === active.id;
  const studySeq = !active || (openSession && !resumeHere) ? null : resumeHere ? openSession!.blockSeq
    : active.blocks.find((b) => b.type === "WORK" && (b.state === "PENDING" || b.state === "IN_PROGRESS"))?.seq ?? null;
  const studyBlock = studySeq === null ? null : active?.blocks.find((b) => b.seq === studySeq) ?? null;
  // Senza compiti confermati non c'è un modulo vuoto da compilare: c'è la scheda della situazione (I2).
  // I3: senza piano attivo il modulo si apre solo con «Modifica»; il piano pronto è nella scheda in alto.
  const showForm = !!data && !proposal && editing && (data.candidates.length > 0 || pinned.length > 0);
  const orderIds = proposal && proposal.kind === "DAY"
    ? itemOrder(proposal.blocks, proposal.items.map((i) => i.commitmentId)) : [];

  /** L'azione «Ripeti» di un blocco, se la funzione c'è e il blocco è di oggi. Il piano non cambia. */
  const repeatOf = (b: PlanBlock | null): (() => void) | null => {
    const entry = oralOn && onRepeat && active && isToday && b ? repeatEntry(active, b, commitments) : null;
    return entry ? () => onRepeat!(entry) : null;
  };

  return (
    <main className="today" aria-labelledby="page-title">
      <div className="page-head">
        <div>
          {alias && <p className="kicker">Ciao, {alias}</p>}
          <h1 id="page-title" tabIndex={-1}>Oggi</h1>
          <p className="subtitle">{longDate(day)}</p>
        </div>
        <div className="page-tools">
          <button type="button" className="primary add-button" aria-haspopup="dialog" data-testid="today-add"
            onClick={(e) => onAdd(e.currentTarget)}>+ Aggiungi</button>
          <div className="field inline day-picker">
            <label htmlFor="plan-day">Giorno</label>
            <input id="plan-day" type="date" value={day} onChange={(e) => chooseDay(e.target.value)} />
          </div>
        </div>
      </div>
      <Announcer message={announce} />
      {message && <p className="notice" role="alert">{message}</p>}

      {!data && !failed && <p className="hint" role="status" data-testid="today-loading">Carico la giornata…</p>}
      {!data && failed && (
        <button type="button" className="secondary" data-testid="today-retry" onClick={() => { setMessage(null); void load(); }}>
          Riprova
        </button>
      )}
      {compact && (
        <PlanCard preview={preview} problem={previewProblem} busy={busy} setupOpen={setupOpen}
          onAccept={(p) => void acceptPreview(p)} onSetup={() => { setSetupOpen(true); focusNext.current = "setup-start"; }}
          onEdit={() => { setEditing(true); setDirty(true); focusNext.current = "form-title"; }}>
          <div className="setup-today">
            <div className="field inline">
              <label htmlFor="setup-start">Dalle</label>
              <input id="setup-start" type="time" step={300} value={setupStart} onChange={(e) => setSetupStart(e.target.value)} />
              <label htmlFor="setup-end">Alle</label>
              <input id="setup-end" type="time" step={300} value={setupEnd} onChange={(e) => setSetupEnd(e.target.value)} />
            </div>
            <div className="actions">
              <button type="button" className="primary" disabled={busy || !setupStart || !setupEnd || setupStart >= setupEnd}
                onClick={() => void saveTodayTime()}>Salva e torna al piano</button>
              <button type="button" className="link-button" onClick={() => setSetupOpen(false)}>Annulla</button>
            </div>
            <p className="hint">Vale solo per questo giorno. Le fasce fisse si cambiano nel Profilo.</p>
          </div>
        </PlanCard>
      )}
      {data && !active && !proposal && (
        <StartCard data={data} drafts={drafts} openSession={openSession} busy={busy} onAdd={onAdd} onAgenda={onAgenda}
          onResume={() => onStudy(null)} />
      )}

      {active && !proposal && <TodayOverview plan={active} studyBlock={studyBlock} resume={resumeHere} busy={busy}
        otherSession={openSession && !resumeHere ? openSession : null} when={forDay} later={later.includes(active.id)} from={replanAt}
        onResumeOther={() => onStudy(null)} onRepeat={repeatOf(studyBlock)} onRecover={() => void recover()}
        onLater={() => {
          const next = [...later, active.id];
          setLater(next);
          sessionStorage.setItem(LATER_KEY, JSON.stringify(next));
          setAnnounce("Va bene: il compito resta in sospeso. Puoi ripianificare quando vuoi.");
        }}
        onStart={(b) => onStudy(resumeHere ? null : { planId: active.id, blockSeq: b.seq, label: b.label ?? "Attività",
          localTime: nowHHMM() })} />}

      {data && isToday && !proposal && !openSession && training && (
        <TrainingCard profileId={profileId} offer={training} onOffer={setTraining} onAnnounce={setAnnounce}
          onStarted={() => onStudy(null)} />
      )}

      {data && (
        <section aria-labelledby="avail-title">
          <h2 id="avail-title">Tempo disponibile</h2>
          {data.availability.length === 0
            ? <p data-testid="availability">Nessuna disponibilità per questo giorno. Aggiungila nel Profilo.</p>
            : <p data-testid="availability">
                {data.availability.map(span).join(", ")}
                {data.unavailable.length > 0 && <> · non disponibile {data.unavailable.map(span).join(", ")}</>}
                <span className="hint"> · blocchi da {data.blockMinutes}, pause da {data.breakMinutes} minuti</span>
              </p>}
        </section>
      )}

      {proposal && (
        <section className="card proposal" aria-labelledby="proposal-title" data-testid="proposal">
          <h2 id="proposal-title" tabIndex={-1}>
            {active ? "Proposta: cosa cambia" : "Proposta di piano"}
          </h2>
          <p className="hint">Il piano {active ? "attuale resta valido" : "non è attivo"} finché non scegli.</p>
          {active && proposal.changes.length > 0 && (
            <ul className="plan-changes" data-testid="changes">
              {proposal.changes.map((c, i) => <li key={i}>{changeText(c)}</li>)}
            </ul>
          )}
          {active && proposal.changes.length === 0 && <p>Nessun cambiamento rispetto al piano attuale.</p>}
          <BlockList plan={proposal} testId="proposal-blocks" />
          <Residual plan={proposal} />
          {orderIds.length > 1 && (
            <div className="plan-order">
              <h3 id="order-title">Ordine delle attività</h3>
              <ol aria-labelledby="order-title" data-testid="order">
                {orderIds.map((id, i) => (
                  <li key={id}>
                    <span>{labelOf(id)}</span>
                    <button type="button" className="secondary small" id={`move-su-${id}`} disabled={busy || i === 0}
                      aria-label={`Su: sposta ${labelOf(id)} prima`} onClick={() => reorder(proposal, orderIds, i, -1)}>
                      Su
                    </button>
                    <button type="button" className="secondary small" id={`move-giu-${id}`}
                      disabled={busy || i === orderIds.length - 1} aria-label={`Giù: sposta ${labelOf(id)} dopo`}
                      onClick={() => reorder(proposal, orderIds, i, 1)}>
                      Giù
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          )}
          <div className="actions">
            <button type="button" className="primary" disabled={busy} onClick={() => void accept(proposal)}>
              {active ? "Accetta le modifiche" : "Accetta il piano"}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void reject(proposal)}>
              Rifiuta
            </button>
          </div>
        </section>
      )}

      {active && (
        <section aria-labelledby="active-title" data-testid="active">
          <h2 id="active-title" tabIndex={-1}>{isToday ? "Piano di oggi" : `Piano di ${longDate(day)}`}</h2>
          <BlockList plan={active} testId="active-blocks">
            {(b) => b.type === "WORK" && (b.state === "PENDING" || b.state === "IN_PROGRESS") && !proposal ? (
              <>
              {
              doneSeq === b.seq ? (
                <div className="field inline">
                  <label htmlFor={`done-at-${b.seq}`}>Finito alle</label>
                  <input id={`done-at-${b.seq}`} type="time" step={300} value={doneAt}
                    onChange={(e) => setDoneAt(e.target.value)} />
                  <button type="button" className="primary" disabled={busy || !doneAt}
                    onClick={() => void markDone(active, b)}>Conferma<span className="sr-only"> {b.label}</span></button>
                  <button type="button" className="link-button" onClick={() => setDoneSeq(null)}>Annulla</button>
                </div>
              ) : (
                <button type="button" className="secondary small" disabled={busy} onClick={() => {
                  setDoneSeq(b.seq);
                  setDoneAt(hhmm(b.end));
                  focusNext.current = `done-at-${b.seq}`;
                }}>Ho finito<span className="sr-only"> {b.label}</span></button>
              )}
              {doneSeq !== b.seq && b.state === "PENDING" && (
                <button type="button" className="link-button" disabled={busy} onClick={() => void skip(active, b)}>
                  Salta<span className="sr-only"> {b.label}</span>
                </button>
              )}
              {doneSeq !== b.seq && b.seq !== studyBlock?.seq && repeatOf(b) && (
                <button type="button" className="link-button" disabled={busy} onClick={repeatOf(b)!}>
                  Ripeti<span className="sr-only"> ad alta voce: {b.label}</span>
                </button>
              )}
              </>
            ) : null}
          </BlockList>
          <Residual plan={active} />
          {!proposal && (
            <div className="replan">
              <h3>In ritardo o in anticipo?</h3>
              <div className="field inline">
                <label htmlFor="replan-at">Ripianifica dalle</label>
                <input id="replan-at" type="time" step={300} value={replanAt}
                  onChange={(e) => setReplanAt(e.target.value)} />
                <button type="button" className="primary" disabled={busy || !replanAt} onClick={() => void replan()}>
                  Mostra cosa cambia
                </button>
              </div>
              {!editing && (
                <button type="button" className="link-button" onClick={() => { setEditing(true); setDirty(true); }}>
                  Rifai il piano del giorno
                </button>
              )}
            </div>
          )}
        </section>
      )}

      {showForm && data && (
        <form className="card" aria-labelledby="form-title" onSubmit={submitForm} data-testid="plan-form">
          <h2 id="form-title" tabIndex={-1}>{active ? "Nuovo piano del giorno" : "Prepara il piano"}</h2>
          {restored && <p className="hint plan-restored" data-testid="plan-restored">{restored}</p>}
          {data.candidates.length === 0 ? (
            <p>Nessuna attività da pianificare. Conferma prima qualcosa in Agenda.</p>
          ) : (
            <fieldset>
              <legend>Attività da fare</legend>
              <ul className="plan-candidates">
                {data.candidates.map((c: PlanCandidate) => {
                  const ch = choices[c.commitmentId];
                  if (!ch) return null;
                  const id = c.commitmentId;
                  const set = (patch: Partial<Choice>) => {
                    setDirty(true);
                    setChoices((s) => ({ ...s, [id]: { ...s[id], ...patch } }));
                  };
                  return (
                    <li key={id} className="plan-candidate" data-testid="candidate">
                      <label className="check">
                        <input type="checkbox" checked={ch.include} onChange={(e) => set({ include: e.target.checked })} />
                        <span><strong>{KIND_LABEL[c.kind]} · {c.subject}</strong> · {c.title}</span>
                      </label>
                      <p className="hint">
                        {c.deadline ? `Entro ${longDate(c.deadline)}` : "Nessuna scadenza"}
                        {c.kind === "EXAM" && ` · verifica: ${dueSentence(c.due)}`}
                        {prepSentence(c.preparationDaysLeft) && ` · ${prepSentence(c.preparationDaysLeft)}`}
                      </p>
                      <div className="field inline">
                        <label htmlFor={`min-${id}`}>Minuti<span className="sr-only"> per {c.subject}</span></label>
                        <input id={`min-${id}`} type="number" min={5} max={600} step={5} value={ch.minutes}
                          disabled={!ch.include} onChange={(e) => set({ minutes: Number(e.target.value) })} />
                        <label className="check">
                          <input type="checkbox" checked={ch.splittable} disabled={!ch.include}
                            onChange={(e) => set({ splittable: e.target.checked })} />
                          Si può dividere<span className="sr-only"> ({c.subject})</span>
                        </label>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </fieldset>
          )}
          <fieldset>
            <legend>Blocchi fissati (lezioni, sport, appuntamenti)</legend>
            {pinned.length === 0 && <p className="hint">Nessuno. Il planner non li sposta mai.</p>}
            {pinned.map((p, i) => (
              <div key={p.key} className="slot" data-testid="pinned-row">
                <div className="field">
                  <label htmlFor={`pin-label-${p.key}`}>Che cosa<span className="sr-only"> (fissato {i + 1})</span></label>
                  <input id={`pin-label-${p.key}`} value={p.label} maxLength={40}
                    onChange={(e) => editPins((rs) => rs.map((r) => r.key === p.key ? { ...r, label: e.target.value } : r))} />
                </div>
                <div className="field">
                  <label htmlFor={`pin-start-${p.key}`}>Dalle<span className="sr-only"> (fissato {i + 1})</span></label>
                  <input id={`pin-start-${p.key}`} type="time" step={300} value={p.start}
                    onChange={(e) => editPins((rs) => rs.map((r) => r.key === p.key ? { ...r, start: e.target.value } : r))} />
                </div>
                <div className="field">
                  <label htmlFor={`pin-end-${p.key}`}>Alle<span className="sr-only"> (fissato {i + 1})</span></label>
                  <input id={`pin-end-${p.key}`} type="time" step={300} value={p.end}
                    onChange={(e) => editPins((rs) => rs.map((r) => r.key === p.key ? { ...r, end: e.target.value } : r))} />
                </div>
                <button type="button" className="link-button"
                  onClick={() => editPins((rs) => rs.filter((r) => r.key !== p.key))}>
                  Rimuovi<span className="sr-only"> il fissato {i + 1}</span>
                </button>
              </div>
            ))}
            <button type="button" className="secondary small"
              onClick={() => {
                const key = ++pinKey;
                editPins((rs) => [...rs, { key, label: "", start: "", end: "" }]);
                focusNext.current = `pin-label-${key}`;
              }}>Aggiungi un blocco fissato</button>
          </fieldset>
          <div className="actions">
            <button type="submit" className="primary" disabled={busy || data.availability.length === 0}>
              Proponi il piano
            </button>
            {dirty && (
              <button type="button" className="link-button" data-testid="plan-start-over" onClick={startOver}>
                Ricomincia
              </button>
            )}
            {active && <button type="button" className="link-button" onClick={() => { setEditing(false); forget(); }}>Annulla</button>}
            {!active && (
              <button type="button" className="link-button" data-testid="plan-back" onClick={() => {
                setEditing(false);
                focusNext.current = "plan-card-title";
              }}>Torna al piano pronto</button>
            )}
          </div>
        </form>
      )}
    </main>
  );
}
