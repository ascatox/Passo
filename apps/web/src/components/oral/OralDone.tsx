import { type ReactNode, useState } from "react";
import type { OralSessionView } from "../../api/types";
import { turnText } from "../../lib/oral/model";

/** Testo confermato: nuova risposta, ricominciare o chiudere. La conservazione è una scelta, spenta all'inizio. */
export function OralDone({ view, keepDays, busy, points, comparing, onEdit, onCorrect, onEnd, onMap }: {
  view: OralSessionView;
  /** CR-004 O2: i punti attesi, da controllare dopo aver parlato. */
  points?: ReactNode;
  /** CR-004 O3: c'è il confronto da fare o da vedere, ed è l'azione principale. */
  comparing?: boolean;
  keepDays: number;
  busy: boolean;
  onEdit: (turnId: string) => void;
  onCorrect: () => void;
  onMap?: () => void;
  onEnd: (keepText: boolean, again: boolean) => void;
}) {
  const [keep, setKeep] = useState(false);
  const turns = view.turns.filter((t) => t.role === "STUDENT").sort((a, b) => a.ord - b.ord);
  return (
    <div className="card" data-testid="oral-done">
      <h3 id="oral-step-title" tabIndex={-1}>Testo confermato</h3>
      <p>L'audio è stato eliminato da questa pagina. Nessun voto: hai solo messo per iscritto quello che hai detto.</p>
      <ol className="oral-turns">
        {turns.map((t, i) => (
          <li key={t.id} data-testid="oral-turn">
            <p className="hint">{t.conceptId ? `Domanda: ${t.question ?? "su un punto"}`
              : t.questionTurnId ? `Domanda: ${view.turns.find((x) => x.id === t.questionTurnId)?.question ?? ""}`
              : t.correctsTurnId ? "Correzione della risposta" : `Risposta ${i + 1}`}
              {t.state !== "CONFIRMED" && " · da confermare"}</p>
            <p className="oral-text">{turnText(t)}</p>
            <button type="button" className="link-button" onClick={() => onEdit(t.id)}
              aria-label={`Correggi il testo della risposta ${i + 1}`}>Correggi il testo</button>
          </li>
        ))}
      </ol>
      <button type="button" className="secondary" onClick={onCorrect}>Voglio correggere la mia risposta</button>
      {points}
      {onMap && <p><button type="button" className="secondary" onClick={onMap}>Vedi la mappa</button></p>}
      <label className="check oral-keep">
        <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
        <span>Conserva il testo per {keepDays} giorni</span>
      </label>
      <p className="hint">Se non lo scegli, il testo si elimina quando ricominci o chiudi.</p>
      <div className="actions">
        <button type="button" className={comparing ? "secondary" : "primary"} disabled={busy}
          onClick={() => onEnd(keep, false)}>Chiudi</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => onEnd(keep, true)}>Ricomincia</button>
      </div>
    </div>
  );
}
