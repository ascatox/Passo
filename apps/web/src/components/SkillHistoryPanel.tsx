import { useState } from "react";
import { api } from "../api/client";
import type { SessionView, Skill, SkillHistory } from "../api/types";
import { autonomyText, OUTCOME_LABEL } from "../lib/attempt";
import { PastAttempt } from "./PastAttempt";

const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("it-IT", { day: "numeric", month: "long" });

/** Storico di un'abilità (CR-003 I8): i tentativi e quanti sono, senza percentuali né giudizi. Si legge all'apertura. */
export function SkillHistoryPanel({ profileId, skill, onChanged }: {
  profileId: string;
  skill: Skill;
  onChanged: () => void;
}) {
  const [data, setData] = useState<SkillHistory | null>(null);
  const [failed, setFailed] = useState(false);
  /** Prova riaperta per correggere la risposta o dire com'è andata: le proposte si ricalcolano. */
  const [review, setReview] = useState<SessionView | null>(null);

  async function load() {
    setFailed(false);
    try {
      setData(await api<SkillHistory>(`/v1/profiles/${profileId}/learning/skills/${skill.id}`));
    } catch {
      setFailed(true);
    }
  }

  async function open(sessionId: string) {
    setFailed(false);
    try {
      setReview(await api<SessionView>(`/v1/sessions/${sessionId}`));
    } catch {
      setFailed(true);
    }
  }

  const c = data?.counts;
  return (
    <details className="skill-history" onToggle={(e) => {
      if (e.currentTarget.open) void load();
    }}>
      <summary>Le mie prove</summary>
      {failed && <p role="alert">Non riesco a leggere le prove. <button type="button" className="link-button"
        onClick={() => void load()}>Riprova</button></p>}
      {!data && !failed && <p role="status">Carico…</p>}
      {c && data && (
        <>
          <p data-testid="skill-counts">
            {c.assessed > 0 && <>Giuste: {c.correct} su {c.assessed}. Giuste da solo o con il formulario:{" "}
              {c.correctAlone + c.correctWithTools} su {c.autonomyKnown}.{" "}</>}
            {c.autonomyUnknown > 0 && <>Senza indicazione sugli aiuti: {c.autonomyUnknown}. </>}
            {c.notAssessed > 0 && <>Da sistemare: {c.notAssessed}.</>}
          </p>
          <ul>
            {data.attempts.map(({ sessionId, attempt: a, counted, challenge }, i) => (
              <li key={a.id}>
                <strong>{day(a.localDate)}</strong> · «{a.answer}» · {OUTCOME_LABEL[a.outcome]}
                {a.outcome !== "NOT_ASSESSED" && <> · come: {autonomyText(a)}</>}
                {a.outcome !== "NOT_ASSESSED" && challenge && <> · sfida, contata a parte</>}
                {a.outcome !== "NOT_ASSESSED" && !challenge && !counted && <> · nuovo tentativo, non contato</>}
                {data.attempts.findIndex((x) => x.sessionId === sessionId) === i && (review?.id === sessionId
                  ? <PastAttempt session={review} onSession={setReview} onChanged={() => {
                    void load();
                    onChanged();
                  }} />
                  : <> <button type="button" className="link-button" aria-label={`Rivedi la risposta «${a.answer}»`}
                    onClick={() => void open(sessionId)}>Rivedi</button></>)}
              </li>
            ))}
          </ul>
        </>
      )}
    </details>
  );
}
