import { useRef, useState } from "react";
import type { OralConfig, OralSegmentView, OralTurnView } from "../../api/types";
import { fragments, type MarkKind } from "../../lib/oral/highlight";
import {
  changes, clock, confirmBlock, type Edits, hasTurnManual, type Row, startOf, textOf, transcribing, uncertainOf, unresolvedOf,
  type UploadState,
} from "../../lib/oral/model";
import { TURN_ON } from "./OralSetup";

const LABEL: Record<MarkKind, string> = { uncertain: "incerto", name: "nome", date: "data", negation: "negazione" };

/** Il testo con i punti da rileggere. L'etichetta è anche letta dalla voce, non solo mostrata con il colore. */
export function Marked({ text, uncertain }: { text: string; uncertain: { from: number; to: number }[] }) {
  return (
    <p className="oral-text" data-testid="oral-text">
      {fragments(text, uncertain).map((f) => (f.kinds.length === 0 ? <span key={f.from}>{f.text}</span> : (
        <mark key={f.from} className={f.kinds.join(" ")} data-kinds={f.kinds.join(" ")}>
          <span className="sr-only">[{f.kinds.map((k) => LABEL[k]).join(", ")}] </span>{f.text}
        </mark>
      )))}
    </p>
  );
}

/** CR-004 O9: perché il fornitore scelto dalla famiglia non ha trascritto, a parole semplici. */
const WHY: Record<string, string> = {
  STT_KEY_REJECTED: "La chiave della trascrizione non è più accettata. Un adulto può cambiarla in Profilo › "
    + "Trascrizione della voce. Intanto scrivi tu questa parte.",
  STT_CREDIT: "Sul servizio di trascrizione è finito il credito: serve un adulto. Intanto scrivi tu questa parte.",
  STT_LIMIT: "Il servizio di trascrizione ha ricevuto troppe richieste. Aspetta un minuto e riprova.",
  STT_MODEL: "Il modello scelto non c'è più, o non garantisce che la voce non venga conservata. Un adulto può "
    + "sceglierne un altro in Profilo › Trascrizione della voce.",
};

function SegmentRow({ row, number, upload, edits, busy, off, onEdit, onRetry }: {
  row: Row;
  number: number;
  upload?: UploadState;
  edits: Edits;
  busy: boolean;
  off: boolean;
  onEdit: (id: string, patch: { text?: string; unresolved?: boolean }) => void;
  onRetry: (id: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
  const s = row.server;
  const duration = row.local?.durationMs ?? s?.durationMs ?? 0;
  const failed = s?.state === "FAILED" || (!s && upload === "failed");
  const why = WHY[String(s?.errorCode)] ?? "Questa parte non è stata trascritta. Riprova, oppure scrivila tu.";
  const running = upload === "uploading" || s?.state === "PENDING" || s?.state === "RUNNING";
  const manual = s?.state === "MANUAL" && !row.local && !duration;
  const text = s ? textOf(s, edits) : "";
  const uncertain = s ? uncertainOf(s, edits) : [];

  function listen(seg: OralSegmentView, at: number) {
    const a = audio.current;
    if (!a) return;
    a.currentTime = startOf(seg, at) / 1000;
    void a.play().catch(() => undefined);
  }

  return (
    <li className="oral-segment" data-testid="oral-segment" data-state={s?.state ?? upload ?? "local"}>
      <div className="oral-audio">
        <h4>{manual ? "Testo scritto a mano" : `Parte ${number}`}
          {!manual && <span className="hint"> · {clock(duration)}</span>}</h4>
        {row.local ? <audio ref={audio} controls preload="metadata" src={row.local.url}
          aria-label={`Riascolta la parte ${number}`} />
          : !manual && <p className="hint">L'audio non c'è più: resta solo il testo.</p>}
      </div>
      <div className="oral-transcript">
        {running && <p role="status">Sto trascrivendo questa parte…</p>}
        {!s && !running && <p className="hint">{off ? "Non trascritta." : upload === "failed"
          ? "Non sono riuscito a inviarla." : "Non ancora trascritta."}</p>}
        {s?.state === "FAILED" && <p className="issue">{why}</p>}
        {(failed || (!s && !running && !off)) && row.local && (
          <button type="button" className="secondary small" disabled={busy} onClick={() => onRetry(row.id)}
            aria-label={`Riprova la trascrizione della parte ${number}`}>Riprova</button>
        )}
        {s && (s.state === "DONE" || s.state === "MANUAL") && (
          <>
            {text ? <Marked text={text} uncertain={uncertain} />
              : <p className="hint">In questa parte non ho sentito parole.</p>}
            {uncertain.length > 0 && (
              <ul className="oral-doubts" aria-label="Punti incerti">
                {uncertain.map((u) => (
                  <li key={u.from}>
                    <span>Incerto: «{text.slice(u.from, u.to)}»</span>
                    {row.local && <button type="button" className="secondary small" onClick={() => listen(s, u.from)}
                      aria-label={`Riascolta il punto «${text.slice(u.from, u.to)}»`}>Riascolta</button>}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
        {s && !running && (
          <>
            {editing || s.state === "FAILED" ? (
              <div className="field">
                <label htmlFor={`oral-seg-${row.id}`}>{s.state === "FAILED" ? `Scrivi tu la parte ${number}`
                  : `Testo della parte ${number}`}</label>
                <textarea id={`oral-seg-${row.id}`} rows={6} maxLength={8000} value={text} autoFocus={editing}
                  onChange={(e) => onEdit(row.id, { text: e.target.value })} />
              </div>
            ) : (
              <button type="button" className="secondary small" onClick={() => setEditing(true)}
                aria-label={`Il microfono ha capito male: correggi la parte ${number}`}>Il microfono ha capito male</button>
            )}
            <label className="check">
              <input type="checkbox" checked={unresolvedOf(s, edits)}
                onChange={(e) => onEdit(row.id, { unresolved: e.target.checked })} />
              <span>Non ho capito questo punto</span>
            </label>
            {unresolvedOf(s, edits) && <p className="hint">Questa parte resta fuori dai confronti futuri.</p>}
          </>
        )}
      </div>
    </li>
  );
}

const BLOCK = {
  TRANSCRIBING: "Aspetta che la trascrizione finisca.",
  FAILED_PARTS: "Riprova le parti non trascritte, oppure scrivile tu.",
  EMPTY: "Per confermare serve un testo.",
};

/** Trascrizione e revisione: riascolto accanto al testo, correzioni locali, «Conferma testo». */
export function OralReview({ config, turn, rows, uploads, edits, manual, busy, conflict, onEdit, onManual, onSave,
  onDropEdits, onConfirm, onRetry, onDiscard }: {
  config: OralConfig;
  turn: OralTurnView | null;
  rows: Row[];
  uploads: Record<string, UploadState>;
  edits: Edits;
  manual: string;
  busy: boolean;
  conflict: boolean;
  onEdit: (id: string, patch: { text?: string; unresolved?: boolean }) => void;
  onManual: (v: string) => void;
  onSave: () => void;
  onDropEdits: () => void;
  onConfirm: () => void;
  onRetry: (id?: string) => void;
  onDiscard: () => void;
}) {
  const off = config.stt === "OFF";
  const working = transcribing(turn) || rows.some((r) => uploads[r.id] === "uploading");
  const untranscribed = rows.some((r) => r.local && !r.server);
  const block = confirmBlock(turn, edits, manual)
    ?? (untranscribed && !manual.trim() && !hasTurnManual(turn) ? "FAILED_PARTS" as const : null);
  const dirty = (turn ? changes(turn, edits).length > 0 : false) || !!manual.trim();
  // Testo per tutto il turno: serve quando ci sono parti registrate che il server non ha trascritto.
  const needsManual = !working && (rows.length === 0 || (untranscribed && !hasTurnManual(turn)));
  return (
    <div className="card" data-testid="oral-review">
      <h3 id="oral-step-title" tabIndex={-1}>{working ? "Sto trascrivendo" : "Rileggi e correggi"}</h3>
      {off && untranscribed && !hasTurnManual(turn) && (
        <div className="notice" role="status" data-testid="oral-off">
          <p>La trascrizione ora non è disponibile. La registrazione resta qui e non è stata inviata a nessun altro:
            puoi riascoltarti, scrivere il testo o riprovare.</p>
          {config.remoteSettings && !config.realVoiceBlocked && <p>{TURN_ON}</p>}
          <button type="button" className="secondary small" disabled={busy} onClick={() => onRetry()}>
            Riprova la trascrizione</button>
        </div>
      )}
      <p className="hint">Il testo riporta quello che hai detto, anche se c'è un errore. Controlla nomi, date e «non»:
        sono evidenziati. {config.stt === "REMOTE" ? "Il modello non segnala i punti incerti: rileggi nomi e date."
          : "I punti di cui il motore non è sicuro hanno una riga ondulata."}</p>
      {conflict && (
        <div className="issue" role="alert" data-testid="oral-conflict">
          <p>Il testo è cambiato altrove. La tua modifica è ancora qui.</p>
          <div className="actions">
            <button type="button" className="secondary small" disabled={busy} onClick={onSave}>Riapplica la mia modifica</button>
            <button type="button" className="secondary small" onClick={onDropEdits}>Tieni il testo salvato</button>
          </div>
        </div>
      )}
      <ol className="oral-segments">
        {rows.map((r, i) => (
          <SegmentRow key={r.id} row={r} number={i + 1} upload={uploads[r.id]} edits={edits} busy={busy} off={off}
            onEdit={onEdit} onRetry={onRetry} />
        ))}
      </ol>
      {needsManual && (
        <div className="field">
          <label htmlFor="oral-turn-manual">{rows.some((r) => r.server?.text) ? "Oppure scrivi tu tutta la risposta"
            : "Scrivi quello che hai detto"}</label>
          <textarea id="oral-turn-manual" rows={5} maxLength={8000} value={manual} onChange={(e) => onManual(e.target.value)} />
        </div>
      )}
      {block && !working && <p className="hint" id="oral-block">{BLOCK[block]}</p>}
      <div className="actions">
        <button type="button" className="primary" disabled={busy || working || !!block}
          aria-describedby={block ? "oral-block" : undefined} onClick={onConfirm}>Conferma testo</button>
        {dirty && <button type="button" className="secondary" disabled={busy || working} onClick={onSave}>
          Salva le correzioni</button>}
        <button type="button" className="link-button danger-text" onClick={onDiscard}>Scarta</button>
      </div>
      <p className="hint">Vuoi cambiare quello che hai risposto, non il testo capito male? Conferma prima, poi scegli
        «Voglio correggere la mia risposta».</p>
    </div>
  );
}
