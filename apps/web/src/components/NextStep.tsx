import { useState } from "react";
import { api } from "../api/client";
import type { Exercise, ExerciseSummary, LearningView, SessionView, Skill } from "../api/types";
import { ACTION_TITLE, dayText } from "../lib/attempt";
import { PastAttempt } from "./PastAttempt";

/**
 * «Il prossimo passo» (CR-003 I9): una proposta sola, con il motivo. Si può sempre rimandare: il giorno è un
 * suggerimento. La prova iniziale ha due domande brevi e si può saltare.
 */
export function NextStep({ profileId, skill, blocked, onStart, onChanged, onView }: {
  profileId: string;
  skill: Skill;
  /** C'è già un lavoro aperto, o non si sa ancora: non se ne avvia un altro. */
  blocked: boolean;
  onStart: (exercise: ExerciseSummary) => void;
  onChanged: () => void;
  onView: (v: LearningView) => void;
}) {
  const d = skill.decision!;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answering, setAnswering] = useState<SessionView | null>(null);
  const titleId = `next-${skill.id}`;
  const day = dayText(d.proposedOn);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch {
      setError("Non ci sono riuscito. Controlla la rete e riprova.");
    } finally {
      setBusy(false);
    }
  }

  const check = (active: boolean) => api<LearningView>(
    `/v1/profiles/${profileId}/learning/skills/${skill.id}/check`, { method: "PUT", body: { active } });

  function start() {
    const ex = d.exercise!;
    if (d.check && !d.check.started) {
      void run(async () => {
        await check(true);
        onStart(ex);
      });
    } else onStart(ex);
  }

  const startLabel = d.check ? (d.check.started ? `Vai alla domanda ${d.check.question}` : "Inizia la prova")
    : d.action === "CHALLENGE" ? "Prova la sfida"
      : d.action === "CLARIFY" || d.action === "ASK_HOW" ? "Fai una breve verifica" : "Inizia";
  const asks = d.sessionId !== null;
  return (
    <section className="next-step" aria-labelledby={titleId} data-testid={`next-${skill.id}`}>
      <h4 id={titleId} tabIndex={-1}>Il prossimo passo: {ACTION_TITLE[d.action].toLowerCase()}</h4>
      <p data-testid="next-reason">{d.reason}</p>
      {d.check?.started && <p className="hint">Domanda {d.check.question} di {d.check.total}.</p>}
      {d.explanation && <p className="explanation" data-testid="next-explanation">{d.explanation}</p>}
      {error && <p className="notice" role="alert">{error}</p>}
      {asks && (answering
        ? <PastAttempt session={answering} onSession={setAnswering} onChanged={onChanged} />
        : (
          <button type="button" className="secondary" disabled={busy} onClick={() => void run(async () => {
            setAnswering(await api<SessionView>(`/v1/sessions/${d.sessionId}`));
          })}>{d.action === "CLARIFY" ? "Sistema la risposta" : "Rispondi"}</button>
        ))}
      {d.prerequisite && (
        <div className="prerequisite">
          <p>Prima può servire una domanda su: {d.prerequisite.skill.title.toLowerCase()}.</p>
          <button type="button" className="secondary" disabled={blocked || busy}
            onClick={() => onStart(d.prerequisite!.exercise)}>Fai la domanda</button>
        </div>
      )}
      {d.exercise && (
        <>
          <p className="hint">«{d.exercise.title}»{day !== "oggi" && <>. Te lo propongo per {day}, ma puoi farlo quando vuoi</>}.</p>
          <div className="actions">
            {!blocked && (
              <button type="button" className={asks || d.prerequisite ? "secondary" : "primary"} disabled={busy} onClick={start}
                aria-label={d.check ? undefined : `${startLabel}: ${d.exercise.title}`}>{startLabel}</button>
            )}
            {d.check && (
              <button type="button" className="link-button" disabled={busy}
                onClick={() => void run(async () => onView(await check(false)))}>
                {d.check.started ? "Basta così" : "Salta la prova"}</button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

/** Dalla fine di un esercizio alla proposta: solo se l'esercizio allena un'abilità. */
export const leadsToNext = (ex: Exercise, session: SessionView) => !!ex.skillId && !!session.attempts?.length;
