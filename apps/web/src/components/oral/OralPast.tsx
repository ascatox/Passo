import { useState } from "react";
import type { OralSessionView } from "../../api/types";
import { helpText, history, STATUS_WORD } from "../../lib/oral/review";
import { OralMap } from "./OralMap";
import { ReviewBooking, ShareBox } from "./OralMemory";

export const day = (iso: string): string =>
  new Date(iso).toLocaleDateString("it-IT", { day: "numeric", month: "long" });

/** Una prova conclusa: ciò che si è scelto di conservare, e «Elimina». */
export function OralPast({ view, memory, busy, onRemove, onBack }: {
  view: OralSessionView;
  /** CR-004 O8: la memoria è accesa; `toReview`: questa prova ha punti da rivedere. */
  memory?: { toReview: boolean };
  busy: boolean;
  onRemove: () => void;
  onBack: () => void;
}) {
  const [map, setMap] = useState(false);
  if (map) return <OralMap view={view} kind="past" onBack={() => setMap(false)} />;
  return (
    <div className="card" data-testid="oral-past">
      <h3 id="oral-step-title" tabIndex={-1}>Prova del {day(view.createdAt)}</h3>
      {!view.evidenceKept && (
        <p className="notice" data-testid="oral-no-evidence">Le frasi non sono state conservate: questi esiti non si
          possono riesaminare.</p>
      )}
      {!!view.tools?.length && <p className="hint">Hai usato la mappa, che è tra i tuoi strumenti.</p>}
      <ul className="oral-results">
        {(view.outcomes ?? []).map((o) => (
          <li key={o.conceptId} className="oral-result" data-testid="oral-outcome">
            <h4>{o.title} <span className="badge">{STATUS_WORD[o.after ?? o.first]}</span></h4>
            {history(o) && <p>{history(o)}</p>}
            {helpText(o.autonomy) && <p>{helpText(o.autonomy)}</p>}
            {o.contested && <p>Osservazione contestata.</p>}
            <p className="hint">{o.pages.map((p) => `${p.label ?? "Fonte non più disponibile"}, pagina ${
              p.printedNumber ?? p.pageNumber}${p.available || p.sourceId === "pasted" ? "" : " (non più disponibile)"}`)
              .join(" · ")}</p>
          </li>
        ))}
      </ul>
      {memory?.toReview && <ReviewBooking sessionId={view.id} label="Metti un ripasso in agenda" />}
      {memory && <ShareBox view={view} />}
      <div className="actions">
        <button type="button" className="secondary" onClick={onBack}>Torna indietro</button>
        {!!view.grid?.concepts.length && <button type="button" className="secondary" onClick={() => setMap(true)}>
          Vedi la mappa</button>}
        <button type="button" className="link-button danger-text" disabled={busy} onClick={onRemove}>
          Elimina questa prova</button>
      </div>
    </div>
  );
}
