import { useState } from "react";
import type { OralResult, OralSessionView } from "../../api/types";
import { STATUS_WORD } from "../../lib/oral/review";

/** «Chiudi per oggi»: si conservano solo gli esiti scelti, senza frasi, salvo scelta esplicita. */
export function OralClose({ view, keepDays, busy, onKeep, onNothing, onBack }: {
  view: OralSessionView;
  keepDays: number;
  busy: boolean;
  onKeep: (keepText: boolean, concepts: string[]) => void;
  onNothing: () => void;
  onBack: () => void;
}) {
  // Un punto per riga, con l'ultimo esito.
  const latest = new Map<string, OralResult>();
  for (const r of view.comparison?.results ?? []) if (r.followUp || !latest.has(r.conceptId)) latest.set(r.conceptId, r);
  const [off, setOff] = useState<string[]>([]);
  const [keepText, setKeepText] = useState(false);
  const chosen = [...latest.keys()].filter((id) => !off.includes(id));
  return (
    <form className="card" data-testid="oral-close" onSubmit={(e) => {
      e.preventDefault();
      onKeep(keepText, chosen);
    }}>
      <h3 id="oral-step-title" tabIndex={-1}>Cosa vuoi conservare?</h3>
      <p>Il piano non cambia e non si programma niente.</p>
      <fieldset className="oral-keep-list">
        <legend>Esiti da conservare</legend>
        {[...latest.values()].map((r) => (
          <label key={r.conceptId} className="check">
            <input type="checkbox" checked={!off.includes(r.conceptId)}
              onChange={(e) => setOff((o) => e.target.checked ? o.filter((x) => x !== r.conceptId) : [...o, r.conceptId])} />
            <span>{r.title}: {STATUS_WORD[r.status].toLowerCase()}{r.contested ? " (contestata)" : ""}</span>
          </label>
        ))}
      </fieldset>
      <label className="check oral-keep">
        <input type="checkbox" checked={keepText} onChange={(e) => setKeepText(e.target.checked)} />
        <span>Conserva anche le frasi per {keepDays} giorni</span>
      </label>
      <p className="hint">Degli esiti restano titolo, pagina e data. Senza le frasi non si possono riesaminare.</p>
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>Salva e chiudi</button>
        <button type="button" className="secondary" disabled={busy} onClick={onNothing}>Non conservare niente</button>
        <button type="button" className="link-button" onClick={onBack}>Annulla</button>
      </div>
    </form>
  );
}
