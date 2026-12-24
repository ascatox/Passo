import type { OralComparison, OralReview, OralReviewItem } from "../../api/types";
import { ENGINE_NOTE, history, STATUS_WORD, TODO_LINE } from "../../lib/oral/review";

function Todo({ title, items }: { title: string; items: OralReviewItem[] }) {
  if (!items.length) return null;
  return (
    <section className="oral-block" data-testid="oral-block" aria-label={title}>
      <h4>{title}</h4>
      {items.map((p) => (
        <p key={p.conceptId} data-concept={p.conceptId}>
          <strong>{p.title}</strong>: {TODO_LINE[p.after ?? p.first]}
          {history(p) && <span className="hint"> {history(p)}</span>}
        </p>
      ))}
    </section>
  );
}

/** La schermata finale (CR-004 O4): si capisce senza aprire niente, con una sola azione principale. */
export function OralFeedback({ review, mode, busy, onQuestion, onClose, onCompare, onText }: {
  review: OralReview;
  mode: OralComparison["mode"];
  busy: boolean;
  onQuestion: (conceptId: string, question: string) => void;
  onClose: () => void;
  onCompare: () => void;
  onText: () => void;
}) {
  const partial = review.priorities.filter((p) => (p.after ?? p.first) === "PARTIAL");
  const check = review.priorities.filter((p) => (p.after ?? p.first) !== "PARTIAL");
  const next = review.next;
  return (
    <div className="card oral-feedback" data-testid="oral-feedback">
      <h3 id="oral-step-title" tabIndex={-1}>Com'è andata</h3>
      {review.good.length === 0 && <p>{review.headline}</p>}
      {review.good.length > 0 && (
        <section className="oral-block good" data-testid="oral-block" aria-label="Hai spiegato bene">
          <h4>Hai spiegato bene</h4>
          {review.good.map((p) => (
            <p key={p.conceptId} data-concept={p.conceptId}>
              <strong>{p.title}</strong>{history(p) && <span className="hint"> · {history(p)}</span>}
            </p>
          ))}
        </section>
      )}
      <Todo title="Da completare" items={partial} />
      <Todo title="Da verificare" items={check} />
      {review.contested.length > 0 && (
        <p className="hint" data-testid="oral-contested">Hai contestato: {review.contested.map((p) => p.title).join(", ")}.
          Non conta nel riscontro.</p>
      )}
      <div className="actions">
        {next && <button type="button" className="primary" disabled={busy}
          onClick={() => onQuestion(next.conceptId, next.questionText)}>Prova una domanda</button>}
        <button type="button" className={next ? "secondary" : "primary"} disabled={busy} onClick={onClose}>
          Chiudi per oggi</button>
        <button type="button" className="secondary" onClick={onCompare}>Vedi il confronto</button>
      </div>
      {review.others.length > 0 && (
        <details className="oral-others" data-testid="oral-others">
          <summary>Altri punti</summary>
          <ul>
            {review.others.map((p) => (
              <li key={p.conceptId} data-concept={p.conceptId}>{p.title}: {STATUS_WORD[p.after ?? p.first].toLowerCase()}</li>
            ))}
          </ul>
        </details>
      )}
      <p className="hint">{ENGINE_NOTE[mode]} <button type="button" className="link-button" onClick={onText}>
        Vedi il testo</button></p>
    </div>
  );
}

/** «Prova una domanda»: una sola domanda, che non contiene la risposta. */
export function OralQuestion({ question, busy, onSpeak, onWrite, onBack }: {
  question: string;
  busy: boolean;
  onSpeak: () => void;
  onWrite: () => void;
  onBack: () => void;
}) {
  return (
    <div className="card" data-testid="oral-question">
      <p className="hint">Una domanda su un solo punto</p>
      <h3 id="oral-step-title" tabIndex={-1}>{question}</h3>
      <p>Il microfono è spento. Puoi pensarci quanto vuoi.</p>
      <div className="actions">
        <button type="button" className="primary" disabled={busy} onClick={onSpeak}>Rispondi a voce</button>
        <button type="button" className="secondary" disabled={busy} onClick={onWrite}>Scrivo la risposta</button>
        <button type="button" className="link-button" onClick={onBack}>Non adesso</button>
      </div>
    </div>
  );
}
