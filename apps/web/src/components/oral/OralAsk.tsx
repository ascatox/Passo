import { useEffect, useState } from "react";
import type { OralHint, OralHintPoint, OralMode, OralQuizQuestion } from "../../api/types";
import { SpeakControls, VoiceChoice } from "./OralVoice";

export const MODE: Record<OralMode, { name: string; about: string }> = {
  LISTEN: { name: "Ascoltami", about: "Resto in silenzio finché non premi «Ho finito». Nessun indizio." },
  COACH: { name: "Aiutami a ripetere", about: "Intervengo solo se mi chiedi un indizio." },
  ASK: { name: "Interrogami", about: "Ti faccio una domanda alla volta." },
  QUICK: { name: "Ripasso veloce", about: "Poche domande sui punti da rivedere." },
};

/** Come lavorare insieme. Si sceglie prima di cominciare. */
export function ModeChooser({ modes, mode, locked, onMode }: {
  modes: OralMode[];
  mode: OralMode;
  locked: boolean;
  onMode: (m: OralMode) => void;
}) {
  if (locked) return <p className="hint" data-testid="oral-mode">Modalità: {MODE[mode].name}. {MODE[mode].about}</p>;
  return (
    <fieldset className="choice-group oral-modes" data-testid="oral-mode">
      <legend>Come vuoi ripetere?</legend>
      {modes.map((m) => (
        <label key={m} className="check">
          <input type="radio" name="oral-mode" checked={mode === m} onChange={() => onMode(m)} />
          <span><strong>{MODE[m].name}</strong> · {MODE[m].about}</span>
        </label>
      ))}
    </fieldset>
  );
}

export interface HintActions {
  onAsk: (conceptId: string) => void;
  onOpened: (hint: OralHint) => void;
  onUsed: (hint: OralHint, used: "YES" | "NO") => void;
}

function Hint({ hint, current, busy, actions }: { hint: OralHint; current: boolean; busy: boolean; actions: HintActions }) {
  // L'indizio è «aperto» quando compare qui: è diverso dall'averlo chiesto e dal dire che è servito.
  useEffect(() => {
    if (current && !hint.opened) actions.onOpened(hint);
  }, [hint.id, hint.opened, current]); // eslint-disable-line react-hooks/exhaustive-deps
  // La scelta si vede subito; vale comunque quella salvata, quando arriva.
  const [picked, setPicked] = useState(hint.used);
  useEffect(() => setPicked(hint.used), [hint.used]);
  return (
    <li className="oral-hint" data-testid="oral-hint" data-level={hint.level}>
      <p><strong>Indizio {hint.level}.</strong> {hint.text}</p>
      <SpeakControls id={hint.id} text={hint.text} what="l'indizio" />
      {current && (
        <fieldset className="oral-used">
          <legend>Ti è servito?</legend>
          {(["YES", "NO"] as const).map((v) => (
            <label key={v} className="check">
              <input type="radio" name={`used-${hint.id}`} checked={picked === v} disabled={busy}
                onChange={() => { setPicked(v); actions.onUsed(hint, v); }} />
              <span>{v === "YES" ? "Sì, l'ho usato" : "No"}</span>
            </label>
          ))}
        </fieldset>
      )}
    </li>
  );
}

/**
 * «Mi serve un indizio». Uno alla volta, solo su richiesta. Con `conceptId` è il punto della domanda; senza (in «Aiutami
 * a ripetere») lo studente sceglie il punto da un elenco che non dice le risposte.
 */
export function HintBox({ hints, points, conceptId, turnId, busy, actions }: {
  hints: OralHint[];
  points: OralHintPoint[];
  conceptId: string | null;
  /** Il turno su cui si segnano gli indizi adesso; null se non è ancora nato. */
  turnId: string | null;
  busy: boolean;
  actions: HintActions;
}) {
  const [picked, setPicked] = useState("");
  const concept = conceptId ?? picked;
  const point = points.find((p) => p.conceptId === concept);
  const shown = hints.filter((h) => (conceptId ? h.conceptId === conceptId : h.turnId === turnId))
    .sort((a, b) => a.conceptId.localeCompare(b.conceptId) || a.level - b.level);
  const got = hints.filter((h) => h.conceptId === concept).length;
  const more = !!point && got < point.levels;
  if (!conceptId && !points.length) {
    return <p className="hint" data-testid="oral-no-hints">Per gli indizi scegli il materiale e conferma i punti prima di
      iniziare.</p>;
  }
  return (
    <section className="oral-hints" aria-label="Indizi" data-testid="oral-hints">
      {shown.length > 0 && (
        <ul aria-live="polite">
          {shown.map((h) => <Hint key={h.id} hint={h} current={h.turnId === turnId} busy={busy} actions={actions} />)}
        </ul>
      )}
      {!conceptId && (
        <fieldset className="choice-group">
          <legend>Su quale punto ti serve un aiuto?</legend>
          {points.map((p) => (
            <label key={p.conceptId} className="check">
              <input type="radio" name="oral-hint-point" checked={picked === p.conceptId}
                onChange={() => setPicked(p.conceptId)} />
              <span>{p.label}</span>
            </label>
          ))}
        </fieldset>
      )}
      {more && got === 2 && <p className="hint">Il prossimo indizio dice la soluzione.</p>}
      {(!point || more) && point?.levels !== 0 && (
        <button type="button" className="secondary" disabled={busy || !concept} onClick={() => actions.onAsk(concept)}>
          {got ? "Un altro indizio" : "Mi serve un indizio"}</button>
      )}
      {point && !more && <p className="hint">Non ci sono altri indizi per questo punto.</p>}
    </section>
  );
}

/** La domanda del tutor: sempre scritta, una alla volta. */
export function OralQuestion({ speakId, question, why, moveOn, voiceTo, busy, help, onSpeak, onWrite, skipLabel, onSkip, onStop }: {
  speakId: string;
  question: string;
  why?: OralQuizQuestion["why"];
  moveOn?: string | null;
  /** CR-004 O9: dove va la voce, se la trascrive un modello esterno. */
  voiceTo?: string | null;
  busy: boolean;
  help?: React.ReactNode;
  onSpeak: () => void;
  onWrite: () => void;
  skipLabel: string;
  onSkip: () => void;
  onStop?: () => void;
}) {
  return (
    <div className="card" data-testid="oral-question">
      <p className="hint">Una domanda alla volta</p>
      {moveOn && <p className="notice" role="status" data-testid="oral-move-on">{moveOn}</p>}
      <h3 id="oral-step-title" tabIndex={-1}>{question}</h3>
      <SpeakControls id={speakId} text={question} what="la domanda" />
      {why && <p className="hint" data-testid="oral-why">{why}</p>}
      <p>Il microfono è spento. Puoi pensarci quanto vuoi.</p>
      {voiceTo && <p className="hint" data-testid="oral-voice-to">{voiceTo}</p>}
      <div className="actions">
        <button type="button" className="primary" disabled={busy} onClick={onSpeak}>Rispondi a voce</button>
        <button type="button" className="secondary" disabled={busy} onClick={onWrite}>Scrivo la risposta</button>
        <button type="button" className="link-button" disabled={busy} onClick={onSkip}>{skipLabel}</button>
        {onStop && <button type="button" className="link-button" disabled={busy} onClick={onStop}>Basta così</button>}
      </div>
      <VoiceChoice />
      {help}
    </div>
  );
}
