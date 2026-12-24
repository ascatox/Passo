import { useState } from "react";
import { api } from "../../api/client";
import type { OralComparison, OralResult, OralSourceQuote, PageLink } from "../../api/types";
import { ENGINE_NOTE, reasonText, STATUS_WORD } from "../../lib/oral/review";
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

function Point({ result, onOpen }: { result: OralResult; onOpen: (q: OralSourceQuote) => void }) {
  return (
    <li className="oral-result" data-testid="oral-result" data-status={result.status} data-concept={result.conceptId}>
      <h4>{result.title} <span className="badge oral-status">{STATUS_WORD[result.status]}</span></h4>
      <p>{reasonText(result)}</p>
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
    </li>
  );
}

/** Il confronto punto per punto: esito a parole e le due frasi affiancate. */
export function OralResults({ comparison, busy, onChoose, onAgain, onBack }: {
  comparison: OralComparison;
  busy: boolean;
  onChoose: (conceptId: string) => void;
  onAgain: () => void;
  onBack: () => void;
}) {
  const { open, viewer } = usePage();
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
        {comparison.results.map((r) => <Point key={r.id} result={r} onOpen={(q) => void open(q)} />)}
      </ul>
      {viewer}
      <div className="actions">
        <button type="button" className="secondary" onClick={onBack}>Torna al testo</button>
      </div>
    </div>
  );
}
