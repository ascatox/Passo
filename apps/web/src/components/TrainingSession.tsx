import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { LearningView, SkillDecision, TrainingView } from "../api/types";
import { ACTION_TITLE, dayText } from "../lib/attempt";
import type { LocalSession } from "../lib/study";
import { elapsed, leftText, wentWell } from "../lib/training";

const TICK_MS = 5000;

/** Il contenuto di una fase (CR-003 I10): l'esempio svolto, oppure il problema con la domanda guida. */
export function PhaseBody({ training, stepId }: { training: TrainingView; stepId: string }) {
  const phase = training.phases.find((p) => p.stepId === stepId);
  if (!phase) return null;
  return (
    <div className="phase" data-testid="phase">
      <p className="phase-statement" data-testid="statement">{phase.statement}</p>
      {phase.worked.length > 0 && <ol className="worked">{phase.worked.map((w) => <li key={w}>{w}</li>)}</ol>}
      {phase.worked.length > 0 && training.explanation && (
        <p className="explanation"><strong>Un altro modo di vederlo.</strong> {training.explanation}</p>
      )}
      {phase.question && <p><strong>{phase.question}</strong></p>}
    </div>
  );
}

/**
 * Timer facoltativo, chiuso finché non lo si apre. Alla fine dei minuti previsti propone di fermarsi, salvare o
 * continuare: non interrompe nulla da solo.
 */
export function TrainingTimer({ local, minutes, onClose, onPause }: {
  local: LocalSession;
  minutes: number;
  onClose: () => void;
  onPause: () => void;
}) {
  const [now, setNow] = useState(Date.now);
  const [shown, setShown] = useState(false);
  const [goOn, setGoOn] = useState(false);
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), TICK_MS);
    return () => window.clearInterval(t);
  }, []);
  const spent = Math.floor(elapsed(local, now) / 60);
  return (
    <div className="training-timer">
      <button type="button" className="link-button" aria-expanded={shown} onClick={() => {
        setNow(Date.now());
        setShown(!shown);
      }}>{shown ? "Nascondi il tempo" : "Mostra il tempo"}</button>
      {shown && <span data-testid="training-time"> {spent} di {minutes} minuti</span>}
      <div role="status">
        {spent >= minutes && !goOn && (
          <div className="notice time-up" data-testid="time-up">
            <p>Sono passati {minutes} minuti. Puoi fermarti qui: va bene così.</p>
            <div className="actions">
              <button type="button" className="secondary small" onClick={onClose}>Chiudi per oggi</button>
              <button type="button" className="secondary small" onClick={onPause}>Salva e riprendi dopo</button>
              <button type="button" className="secondary small" onClick={() => setGoOn(true)}>Continuo ancora un po&apos;</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/** Fine dell'allenamento: una cosa riuscita e il passo successivo. Il passo lo sceglie il server, quindi serve la rete. */
export function TrainingEnd({ profileId, training, local, saved, activeSeconds, version }: {
  profileId: string;
  training: TrainingView;
  local: LocalSession;
  /** Tutto è arrivato al server. */
  saved: boolean;
  activeSeconds: number;
  /** Cambia a ogni risposta salvata: la proposta va riletta. */
  version: number;
}) {
  const [next, setNext] = useState<SkillDecision | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!saved) return;
    let live = true;
    api<LearningView>(`/v1/profiles/${profileId}/learning`).then((v) => {
      if (!live) return;
      setNext(v.skills.find((s) => s.id === training.skill.id)?.decision ?? null);
      setFailed(false);
    }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [saved, version, profileId, training.skill.id]);
  const left = leftText({ place: training.place, minutes: training.minutes, usedMinutes: Math.round(activeSeconds / 60) });
  return (
    <div className="training-end" data-testid="training-end">
      <p><strong>Una cosa riuscita.</strong> {wentWell(local)}</p>
      <p data-testid="training-next"><strong>Il passo successivo.</strong>{" "}
        {!saved || failed ? "Lo scelgo quando torna la rete. Quello che hai fatto è salvato su questo dispositivo."
          : next ? `${ACTION_TITLE[next.action]}, ${dayText(next.proposedOn)}. Se vuoi, te lo ripropongo in Oggi.` : "Lo sto scegliendo…"}</p>
      {left && <p className="hint">{left}</p>}
    </div>
  );
}
