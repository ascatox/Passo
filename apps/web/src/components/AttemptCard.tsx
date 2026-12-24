import { type FormEvent, useRef, useState } from "react";
import type { AttemptIn, Autonomy, OpenedHelp, SessionEventIn } from "../api/types";
import { AUTONOMY_LABEL, autonomyText, deviceZone, ISSUE_TEXT, resend } from "../lib/attempt";
import { newKey } from "../lib/ids";
import { HELP_LABEL, type LocalAttempt, type LocalSession } from "../lib/study";

type Act = (e: Omit<SessionEventIn, "eventId" | "seq" | "at">, said?: string, focus?: string) => Promise<void>;

const SELF = [["CORRECT", "Mi è riuscito"], ["PARTIAL", "In parte"], ["WRONG", "Non mi è riuscito"]] as const;

/**
 * Tentativo a fine esercizio (CR-003 I8). Facoltativo. Con una soluzione curata Passo controlla numero e unità; sul
 * libro si può solo dire com'è andata. Passa dalla coda degli eventi, quindi funziona anche senza rete.
 */
export function AttemptCard({ local, onBook, offline, act, stepId, guided = false }: {
  /** Allenamento (I10): fase a cui si risponde. `local` contiene già solo le risposte di quella fase. */
  stepId?: string;
  /** Fatto insieme: non si chiede come ci è arrivato, si sa. */
  guided?: boolean;
  local: LocalSession;
  onBook: boolean;
  offline: boolean;
  act: Act;
}) {
  const attempts = local.attempts ?? [];
  const last = attempts[attempts.length - 1];
  const save = (attempt: AttemptIn, said: string, focus?: string) => act({ type: "ATTEMPT_SAVED", attempt: {
    ...attempt, ...(stepId ? { stepId } : {}), ...(guided ? { autonomy: "GUIDED" as const } : {}) } }, said, focus);
  return (
    <section className="attempt" aria-labelledby="attempt-title" data-testid="attempt">
      {onBook ? <SelfCheck last={last} save={save} />
        : <Answer key={last ? "saved" : "new"} last={last} count={attempts.length} local={local} offline={offline} save={save} guided={guided} />}
    </section>
  );
}

type Save = (attempt: AttemptIn, said: string, focus?: string) => Promise<void>;

function SelfCheck({ last, save }: { last?: LocalAttempt; save: Save }) {
  const id = useRef(newKey()); // lo stesso a ogni tocco: cambiare idea non aggiunge un tentativo
  return (
    <>
      <h4 id="attempt-title" tabIndex={-1}>Com&apos;è andata?</h4>
      <p className="hint">Facoltativo. Passo non ha la soluzione del libro: vale quello che dici tu.</p>
      <div className="actions">
        {SELF.map(([outcome, label]) => (
          <button key={outcome} type="button" className="secondary small" aria-pressed={last?.outcome === outcome}
            onClick={() => void save({ attemptId: last?.id ?? id.current, selfOutcome: outcome, timeZone: deviceZone() },
              `Salvato: ${label}.`)}>{label}</button>
        ))}
      </div>
    </>
  );
}

function Answer({ last, count, local, offline, save, guided }: {
  guided: boolean;
  last?: LocalAttempt;
  count: number;
  local: LocalSession;
  offline: boolean;
  save: Save;
}) {
  const fresh = useRef(newKey()); // id del prossimo tentativo: un doppio tocco lo rimanda uguale
  const [editing, setEditing] = useState<"new" | "fix" | null>(null);
  const [text, setText] = useState(last?.answer ?? "");
  const toFix = !!last?.issue;
  const mode = editing ?? (!last ? "new" : toFix ? "fix" : null);

  function submit(e: FormEvent) {
    e.preventDefault();
    const answer = text.trim();
    if (!answer) return;
    const said = offline ? "Risposta salvata sul dispositivo." : "Risposta salvata.";
    if (mode === "fix" && last) void save(resend(last, { answer }), said, "attempt-title");
    else void save({ attemptId: fresh.current, answer, timeZone: deviceZone() }, said, "attempt-title");
    setEditing(null);
  }

  return (
    <>
      <h4 id="attempt-title" tabIndex={-1}>La tua risposta{count > 1 && ` · tentativo ${count}`}</h4>
      {last && !mode && (
        <>
          <p className="attempt-answer" data-testid="attempt-answer">{last.answer}</p>
          <p role="status" data-testid="attempt-outcome">{last.pending
            ? offline ? "Salvata qui. La controllo quando torna la rete." : "La controllo…"
            : last.outcome === "CORRECT" ? "È giusta."
              : last.outcome === "PARTIAL" ? "Il numero torna, l'unità di misura no."
                : "Non torna ancora. Puoi riprovare o fermarti qui."}</p>
          <div className="actions">
            {!last.pending && last.outcome !== "CORRECT" && (
              <button type="button" className="secondary small" onClick={() => {
                fresh.current = newKey(); // solo qui nasce un tentativo nuovo
                setText("");
                setEditing("new");
              }}>Riprova</button>
            )}
            <button type="button" className="link-button" onClick={() => {
              setText(last.answer ?? "");
              setEditing("fix");
            }}>Ho scritto male</button>
          </div>
          {!guided && <Questions key={last.id} attempt={last} opened={local.openedHelps} save={save} />}
        </>
      )}
      {mode && (
        <form onSubmit={submit}>
          {toFix && !editing && last?.issue && <p className="notice" role="alert">{ISSUE_TEXT[last.issue]}</p>}
          <div className="field">
            <label htmlFor="attempt-input">{mode === "fix" ? "Correggi la risposta" : "Che risultato hai trovato?"}</label>
            <input id="attempt-input" type="text" maxLength={60} autoComplete="off" autoCapitalize="off" spellCheck={false}
              aria-describedby="attempt-hint" value={text} onChange={(e) => setText(e.target.value)} />
            <p className="hint" id="attempt-hint">Numero e unità di misura, per esempio «12 kg». Puoi anche saltare.</p>
          </div>
          <div className="actions">
            <button type="submit" className="secondary" disabled={!text.trim()}>Controlla</button>
            {editing && <button type="button" className="link-button" onClick={() => setEditing(null)}>Annulla</button>}
          </div>
        </form>
      )}
    </>
  );
}

/** Una domanda alla volta: prima l'errore ipotizzato, se c'è, poi come ci è arrivato. */
function Questions(props: { attempt: LocalAttempt; opened: OpenedHelp[]; save: Save }) {
  const { attempt, save } = props;
  const [skipped, setSkipped] = useState(false);
  if (!attempt.pending && attempt.errorText && attempt.errorConfirmed == null && !skipped) {
    const answer = (errorConfirmed: boolean) => void save(resend(attempt, { errorConfirmed }), "Salvato.", "attempt-title");
    return (
      <div role="group" aria-labelledby="error-title" className="how">
        <p id="error-title"><strong>Può essere andata così: {attempt.errorText}?</strong></p>
        <p className="hint">È solo un&apos;ipotesi. Se la confermi, la uso per proporti la spiegazione giusta.</p>
        <div className="actions">
          <button type="button" className="secondary small" onClick={() => answer(true)}>Sì, è andata così</button>
          <button type="button" className="secondary small" onClick={() => answer(false)}>No</button>
          <button type="button" className="link-button" onClick={() => setSkipped(true)}>Non lo so</button>
        </div>
      </div>
    );
  }
  return <How {...props} />;
}

/** «Come ci sei arrivato?»: si chiede solo se manca. Un aiuto aperto non decide nulla: lo dice lo studente. */
function How({ attempt, opened, save }: { attempt: LocalAttempt; opened: OpenedHelp[]; save: Save }) {
  const [asking, setAsking] = useState(attempt.autonomy === "UNKNOWN");
  const [helped, setHelped] = useState<"WITH_HINT" | "GUIDED" | null>(null);
  const [used, setUsed] = useState<OpenedHelp[]>([]);
  const [person, setPerson] = useState(false);
  // «Chiedi a una persona» aperto è già coperto da «Una persona».
  const choices = opened.filter((h, i) => h.kind !== "HUMAN" && opened.findIndex((x) => x.kind === h.kind) === i);

  function choose(autonomy: Autonomy, usedHelps: OpenedHelp[] = [], helpedByPerson = false) {
    void save(resend(attempt, { autonomy, usedHelps, helpedByPerson, tools: autonomy === "ALLOWED_TOOLS" ? ["FORMULARY"] : [] }),
      "Salvato.", "attempt-title");
    setAsking(false);
    setHelped(null);
  }

  if (!asking) {
    return (
      <p className="hint" data-testid="attempt-how">Come ci sei arrivato: {autonomyText(attempt)}.{" "}
        <button type="button" className="link-button" onClick={() => setAsking(true)}>
          {attempt.autonomy === "UNKNOWN" ? "Rispondi" : "Cambia"}</button></p>
    );
  }
  if (helped) {
    return (
      <div role="group" aria-labelledby="how-title" className="how">
        <p id="how-title"><strong>Che cosa ti ha aiutato?</strong></p>
        <div className="actions">
          {choices.map((h) => {
            const on = used.some((u) => u.kind === h.kind);
            return (
              <button key={h.kind} type="button" className="secondary small" aria-pressed={on}
                onClick={() => setUsed(on ? used.filter((u) => u.kind !== h.kind)
                  : [...used, ...opened.filter((o) => o.kind === h.kind)])}>{HELP_LABEL[h.kind]}</button>
            );
          })}
          <button type="button" className="secondary small" aria-pressed={person} onClick={() => setPerson(!person)}>
            Una persona</button>
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={() => choose(helped, used, person)}>Salva</button>
          <button type="button" className="link-button" onClick={() => setHelped(null)}>Indietro</button>
        </div>
      </div>
    );
  }
  return (
    <div role="group" aria-labelledby="how-title" className="how">
      <p id="how-title"><strong>Come ci sei arrivato?</strong></p>
      <p className="hint">Se qualcuno ti ha solo ricordato di iniziare, vale «Da solo».</p>
      <div className="actions">
        {(["ALONE", "ALLOWED_TOOLS", "WITH_HINT", "GUIDED"] as const).map((a) => (
          <button key={a} type="button" className="secondary small"
            onClick={() => (a === "WITH_HINT" || a === "GUIDED" ? setHelped(a) : choose(a))}>{AUTONOMY_LABEL[a]}</button>
        ))}
        <button type="button" className="link-button" onClick={() => setAsking(false)}>Salta</button>
      </div>
    </div>
  );
}
