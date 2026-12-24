import type { OralSessionView } from "../../api/types";
import { ADD_MATERIAL, hasMaterial, pageList, type Selection } from "../../lib/oral/model";

/** Prima di parlare: che cosa si confronterà. La scaletta resta chiusa. */
export function ReadyMaterial({ selection, busy, onChange, onPoints }: {
  selection: Selection;
  busy: boolean;
  onChange: () => void;
  onPoints: () => void;
}) {
  const has = hasMaterial(selection);
  return (
    <section className="oral-material" aria-labelledby="oral-material-title" data-testid="oral-chosen">
      <h4 id="oral-material-title">Con che cosa confronti</h4>
      {has ? (
        <ul>
          {selection.sources.map((s) => <li key={s.sourceId}><strong>{s.label}</strong> · {pageList(s.pages)}</li>)}
          {selection.pastedText && <li><strong>Appunti incollati</strong></li>}
        </ul>
      ) : <p>Senza materiale puoi solo riascoltarti. {ADD_MATERIAL}.</p>}
      <div className="actions">
        <button type="button" className="secondary small" disabled={busy} onClick={onChange}>
          {has ? "Cambia materiale o pagine" : "Scegli il materiale"}</button>
        {has && <button type="button" className="secondary small" disabled={busy} onClick={onPoints}>
          Controlla i punti attesi</button>}
      </div>
    </section>
  );
}

/** Dopo il testo confermato: il perimetro del confronto e, dalla O3, il confronto. */
export function DonePoints({ view, busy, onMaterial, onPoints, compare }: {
  view: OralSessionView;
  busy: boolean;
  onMaterial: () => void;
  onPoints: () => void;
  /** CR-004 O3: assente senza la migrazione 0021. */
  compare?: { onRun: () => void; onSee: () => void };
}) {
  const blocked = view.compareBlocked;
  const missing = blocked === "NO_SOURCE" || blocked === "NO_TEXT";
  const done = !!view.comparison && !view.comparison.outdated;
  return (
    <section className="oral-material" aria-labelledby="oral-points-title" data-testid="oral-points">
      <h4 id="oral-points-title">Confronto con il materiale</h4>
      <p role="status">{missing ? ADD_MATERIAL
        : blocked === "GRID_STALE" ? "Il materiale o i punti sono cambiati: conferma di nuovo il perimetro."
          : blocked === "GRID_NOT_CONFIRMED" ? "Controlla i punti attesi e confermali."
            : !compare ? "Punti confermati. Il confronto arriva con un prossimo aggiornamento."
              : done ? "Il confronto è pronto." : "Punti confermati. Puoi confrontare quello che hai detto."}</p>
      <div className="actions">
        {compare && !blocked && (done
          ? <button type="button" className="primary" disabled={busy} onClick={compare.onSee}>{view.review ? "Vedi com'è andata" : "Vedi il confronto"}</button>
          : <button type="button" className="primary" disabled={busy} onClick={compare.onRun}>
              Confronta con il materiale</button>)}
        {missing
          ? <button type="button" className="secondary small" disabled={busy} onClick={onMaterial}>Aggiungi il materiale</button>
          : <button type="button" className="secondary small" disabled={busy} onClick={onPoints}>Controlla i punti attesi</button>}
      </div>
    </section>
  );
}
