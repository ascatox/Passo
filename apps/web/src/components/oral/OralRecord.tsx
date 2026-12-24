import { type ReactNode, type RefObject, useEffect, useState } from "react";
import { clock, type LocalSegment } from "../../lib/oral/model";
import type { Interruption, Recorder, RecorderState } from "../../lib/oral/recorder";

const WHY: Record<Interruption, string> = {
  HIDDEN: "La pagina è passata in secondo piano o lo schermo si è bloccato.",
  PAGE_CLOSED: "La pagina è stata chiusa.",
  TRACK_ENDED: "Il microfono si è scollegato o non è più permesso.",
  MUTED: "Il microfono è rimasto muto, forse per una chiamata o un'altra app.",
  RECORDER_ERROR: "La registrazione si è fermata per un errore.",
  OTHER_SCREEN: "Hai aperto un'altra schermata.",
};

/** In ascolto, in pausa, interrotto. «Pausa» e «Ho finito» sono sempre visibili mentre si registra. */
export function OralRecord({ state, why, limit, segments, busy, recorder, onPause, onResume, onFinish, onDiscard, help }: {
  state: RecorderState;
  why: Interruption | null;
  limit: "soon" | "reached" | null;
  segments: LocalSegment[];
  busy: boolean;
  recorder: RefObject<Recorder | null>;
  onPause: () => void;
  onResume: () => void;
  onFinish: () => void;
  onDiscard: () => void;
  /** CR-004 O5: indizi su richiesta. */
  help?: ReactNode;
}) {
  const recording = state === "recording" || state === "requesting";
  const [timer, setTimer] = useState(false);
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!timer) return;
    const tick = () => setSeconds(recorder.current?.activeSeconds ?? 0);
    tick();
    const t = window.setInterval(tick, 500);
    return () => window.clearInterval(t);
  }, [timer, recorder, state]);
  const saved = segments.reduce((a, s) => a + s.durationMs, 0);
  const title = state === "requesting" ? "Apro il microfono…" : state === "recording" ? "Ti sto ascoltando"
    : state === "interrupted" ? "Interrotto" : "In pausa";
  return (
    <div className={`card oral-record ${recording ? "live" : state}`} data-testid="oral-record" data-state={state}>
      <div className="oral-indicator">
        <span className="oral-sign" aria-hidden="true" />
        <h3 id="oral-step-title" tabIndex={-1}>{title}</h3>
      </div>
      {state === "recording" && <p>Parla con calma. Il silenzio non chiude niente.</p>}
      {state === "requesting" && <p>Se il browser lo chiede, consenti il microfono.</p>}
      {state === "paused" && <p>Il microfono è spento: ciò che dici adesso non viene registrato.</p>}
      {state === "interrupted" && (
        <p data-testid="oral-interrupted">{why ? WHY[why] : "Il microfono si è fermato."} Il microfono è spento e riparte
          solo se premi «Riprendi».</p>
      )}
      {!recording && (
        <p data-testid="oral-available">{segments.length ? `In questa pagina hai ${clock(saved)} di registrazione.`
          : "Non c'è ancora niente di registrato."}</p>
      )}
      {limit === "soon" && <p className="issue" role="status">Tra poco metto in pausa: questa parte è quasi al limite.</p>}
      {limit === "reached" && <p className="issue" role="status">Questa parte era arrivata al limite e l'ho messa in pausa.
        Con «Riprendi» ne inizia un'altra.</p>}
      <div className="actions">
        {recording ? (
          <button type="button" className="secondary" onClick={onPause}>Pausa</button>
        ) : (
          <button type="button" className="secondary" onClick={onResume}>Riprendi</button>
        )}
        <button type="button" className="primary" disabled={busy || state === "requesting"} onClick={onFinish}>Ho finito</button>
        {!recording && <button type="button" className="link-button danger-text" onClick={onDiscard}>Scarta</button>}
      </div>
      {help}
      <button type="button" className="link-button" aria-expanded={timer} onClick={() => setTimer(!timer)}>
        {timer ? "Nascondi il tempo" : "Mostra il tempo"}
      </button>
      {timer && <p className="hint" data-testid="oral-time">Registrati {clock(seconds * 1000)}, senza contare le pause.</p>}
    </div>
  );
}
