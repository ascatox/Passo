import { useState } from "react";
import { api } from "../../api/client";
import type { OralComparison, OralResult, OralSourceQuote, PageLink } from "../../api/types";
import { ENGINE_NOTE, helpText, reasonText, STATUS_WORD } from "../../lib/oral/review";
import { PageViewer } from "../SourcesScreen";

const PASTED = "pasted";

export const pageName = (q: Pick<OralSourceQuote, "sourceId" | "label" | "pageNumber" | "printedNumber">): string =>
  (q.sourceId === PASTED ? "Appunti incollati"
    : `${q.label ?? "Fonte non più disponibile"}, pagina ${q.printedNumber ?? q.pageNumber}`);

/** «Apri la pagina»: la pagina citata, con la frase evidenziata. */
export function usePage() {
  const [page, setPage] = useState<{ label: string; link: PageLink; quote: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  async function open(q: OralSourceQuote) {
    setProblem(null);
    try {
      const link = await api<PageLink>(`/v1/sources/${q.sourceId}/pages/${q.pageNumber}/url`);
      setPage({ label: q.label ?? "Fonte", link, quote: q.quote });
      requestAnimationFrame(() => document.getElementById("viewer-title")?.focus());
    } catch {
      setProblem("Non riesco ad aprire la pagina. Riprova.");
    }
  }
  const viewer = (
    <>
      {problem && <p className="issue" role="alert">{problem}</p>}
      {page && <PageViewer source={page.label} link={page.link} quote={page.quote} onClose={() => setPage(null)} />}
    </>
  );
  return { open, viewer };
}

/** CR-004 O4: che cosa si può fare su un punto (assente senza la migrazione o a prova chiusa). */
export interface PointActions {
  onContest: (result: OralResult, contested: boolean, note: string | null) => void;
  onRectify: (result: OralResult) => void;
  onRepeat: (result: OralResult) => void;
}

function Contest({ result, busy, actions }: { result: OralResult; busy: boolean; actions: PointActions }) {
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  if (result.contested) {
    return (
      <div className="notice" data-testid="oral-result-contested">
        <p>Contestata: non conta nel riscontro.{result.contestNote ? ` «${result.contestNote}»` : ""}</p>
        <div className="actions">
          {result.turnId && <button type="button" className="secondary small" disabled={busy}
            onClick={() => actions.onRectify(result)}>Correggi il testo</button>}
          <button type="button" className="link-button" disabled={busy}
            aria-label={`Togli la contestazione: ${result.title}`}
            onClick={() => actions.onContest(result, false, null)}>Togli la contestazione</button>
        </div>
      </div>
    );
  }
  if (!asking) {
    return <button type="button" className="link-button" aria-label={`Contesta questa osservazione: ${result.title}`}
      onClick={() => setAsking(true)}>Contesta questa osservazione</button>;
  }
  return (
    <div>
      <div className="field">
        <label htmlFor={`oral-note-${result.id}`}>Perché? (facoltativo)</label>
        <input id={`oral-note-${result.id}`} value={note} maxLength={500} autoFocus
          onChange={(e) => setNote(e.target.value)} />
      </div>
      <div className="actions">
        <button type="button" className="secondary small" disabled={busy}
          onClick={() => actions.onContest(result, true, note.trim() || null)}>Conferma la contestazione</button>
        <button type="button" className="link-button" onClick={() => setAsking(false)}>Annulla</button>
      </div>
    </div>
  );
}

function Point({ result, when, busy, actions, onOpen }: {
  result: OralResult;
  when: string | null;
  busy: boolean;
  actions?: PointActions;
  onOpen: (q: OralSourceQuote) => void;
}) {
  return (
    <li className="oral-result" data-testid="oral-result" data-status={result.status} data-concept={result.conceptId}>
      <h4>{result.title} <span className="badge oral-status">{STATUS_WORD[result.status]}</span></h4>
      {when && <p className="hint">{when}</p>}
      <p>{reasonText(result)}</p>
      {helpText(result.autonomy) && <p className="hint">{helpText(result.autonomy)}</p>}
      {result.status === "PARTIAL" && result.missing.length > 0 && (
        <p>Da aggiungere: {result.missing.join(", ")}.</p>
      )}
      <div className="oral-pair">
        {result.studentQuotes.length > 0 && (
          <div>
            <p className="oral-pair-label">Tu hai detto</p>
            {result.studentQuotes.map((q, i) => <blockquote key={i}>{q}</blockquote>)}
          </div>
        )}
        {result.sourceQuotes.length > 0 && (
          <div>
            <p className="oral-pair-label">La pagina dice</p>
            {result.sourceQuotes.map((q, i) => (
              <div key={i}>
                <blockquote>{q.quote}</blockquote>
                <p className="hint">{pageName(q)}</p>
                {q.sourceId !== PASTED && (
                  <button type="button" className="secondary small" onClick={() => onOpen(q)}
                    aria-label={`Apri la pagina ${q.printedNumber ?? q.pageNumber} per «${result.title}»`}>
                    Apri la pagina</button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
      {actions && (
        <div className="actions">
          {!result.followUp && result.reason !== "SOURCE_CONFLICT" && (
            <button type="button" className="secondary small" disabled={busy}
              aria-label={`Ripeti solo questo punto: ${result.title}`}
              onClick={() => actions.onRepeat(result)}>Ripeti solo questo punto</button>
          )}
          <Contest result={result} busy={busy} actions={actions} />
        </div>
      )}
    </li>
  );
}

/** Il confronto punto per punto: esito a parole e le due frasi affiancate. */
export function OralResults({ comparison, busy, actions, backLabel = "Torna al testo", onChoose, onAgain, onBack }: {
  comparison: OralComparison;
  busy: boolean;
  actions?: PointActions;
  backLabel?: string;
  onChoose: (conceptId: string) => void;
  onAgain: () => void;
  onBack: () => void;
}) {
  const { open, viewer } = usePage();
  const repeated = new Set(comparison.results.filter((r) => r.followUp).map((r) => r.conceptId));
  return (
    <div className="card" data-testid="oral-results">
      <h3 id="oral-step-title" tabIndex={-1}>Il confronto</h3>
      <p className="hint" data-testid="oral-engine">{ENGINE_NOTE[comparison.mode]}</p>
      {comparison.outdated && (
        <div className="notice" role="status">
          <p>Hai aggiunto o cambiato una risposta.</p>
          <button type="button" className="secondary small" disabled={busy} onClick={onAgain}>Confronta di nuovo</button>
        </div>
      )}
      {comparison.conflicts.map((c) => (
        <fieldset key={c.options.map((o) => o.conceptId).join("|")} className="oral-conflict" data-testid="oral-source-conflict">
          <legend>Le fonti non dicono la stessa cosa. Quale usi?</legend>
          <div className="oral-pair">
            {c.options.map((o) => (
              <div key={o.conceptId}>
                <blockquote>{o.quote}</blockquote>
                <p className="hint">{pageName(o)}</p>
                <button type="button" className="secondary small" disabled={busy || c.chosen === o.conceptId}
                  aria-pressed={c.chosen === o.conceptId} onClick={() => onChoose(o.conceptId)}
                  aria-label={`Uso questa: ${pageName(o)}`}>{c.chosen === o.conceptId ? "In uso" : "Uso questa"}</button>
              </div>
            ))}
          </div>
        </fieldset>
      ))}
      <ul className="oral-results">
        {comparison.results.map((r) => (
          <Point key={r.id} result={r} busy={busy} actions={actions} onOpen={(q) => void open(q)}
            when={repeated.has(r.conceptId) ? (r.followUp ? "Dopo" : "Prima volta") : null} />
        ))}
      </ul>
      {viewer}
      <div className="actions">
        <button type="button" className="secondary" onClick={onBack}>{backLabel}</button>
      </div>
    </div>
  );
}
