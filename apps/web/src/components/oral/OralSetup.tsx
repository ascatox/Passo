import { type ReactNode, useState } from "react";
import type { OralConfig, OralMode, OralSessionView } from "../../api/types";
import type { BlockRef, Selection } from "../../lib/oral/model";
import { day } from "./OralPast";
import type { StartProblem } from "../../lib/oral/recorder";

/** CR-004 O9: dove va la voce quando la famiglia ha scelto un modello esterno. */
export const remoteLine = (config: OralConfig): string =>
  `La voce va a ${config.destination} per diventare testo. Passo non la conserva.`;
export const TURN_ON = "Un adulto può accenderla in Profilo › Trascrizione della voce.";

/** La prova che si sta preparando: gli id nascono sul dispositivo. */
export interface Draft {
  sessionId: string;
  turnId: string;
  subject: string;
  topic: string | null;
  correctsTurnId: string | null;
  /** Blocco del piano da cui si è partiti, se c'è. */
  block: BlockRef | null;
  /** Materiale scelto qui e non ancora salvato; null quando vale quello del server. */
  selection: Selection | null;
  /** CR-004 O4: risposta a una domanda su un solo punto. */
  conceptId?: string | null;
  question?: string | null;
  /** CR-004 O5: modalità scelta e domanda del tutor a cui si risponde. */
  mode?: OralMode;
  questionTurnId?: string | null;
}

export function OralStart({ subjects, open, done = [], compare, onChoose, onResume, onRemove, onPast }: {
  /** CR-004 O4: prove concluse di cui si è scelto di conservare qualcosa. */
  done?: OralSessionView[];
  onPast?: (v: OralSessionView) => void;
  subjects: string[];
  compare?: boolean;
  open: OralSessionView[];
  onChoose: (subject: string, topic: string | null) => void;
  onResume: (v: OralSessionView) => void;
  onRemove: (v: OralSessionView) => void;
}) {
  const [picked, setPicked] = useState("");
  const [other, setOther] = useState("");
  const [topic, setTopic] = useState("");
  const subject = (picked || other).trim();
  return (
    <>
      {open.length > 0 && (
        <section className="card" aria-labelledby="oral-open-title" data-testid="oral-open">
          <h3 id="oral-open-title">Prove a metà</h3>
          <p className="hint">Si riprende solo il testo salvato. L'audio di prima non c'è più.</p>
          <ul className="oral-open">
            {open.map((v) => (
              <li key={v.id}>
                <span><strong>{v.subject}</strong>{v.topic ? ` · ${v.topic}` : ""}</span>
                <span className="oral-open-actions">
                  <button type="button" className="secondary small" onClick={() => onResume(v)}
                    aria-label={`Riprendi: ${v.subject}${v.topic ? `, ${v.topic}` : ""}`}>Riprendi</button>
                  <button type="button" className="link-button danger-text" onClick={() => onRemove(v)}
                    aria-label={`Elimina: ${v.subject}${v.topic ? `, ${v.topic}` : ""}`}>Elimina</button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {done.length > 0 && (
        <details className="card oral-done-list" data-testid="oral-past-list">
          <summary>Prove concluse</summary>
          <ul className="oral-open">
            {done.map((v) => (
              <li key={v.id}>
                <span><strong>{v.subject}</strong>{v.topic ? ` · ${v.topic}` : ""} · {day(v.createdAt)}</span>
                <button type="button" className="secondary small" onClick={() => onPast?.(v)}
                  aria-label={`Apri la prova: ${v.subject}, ${day(v.createdAt)}`}>Apri</button>
              </li>
            ))}
          </ul>
        </details>
      )}
      <form className="card" aria-labelledby="oral-step-title" onSubmit={(e) => {
        e.preventDefault();
        if (subject) onChoose(subject, topic.trim() || null);
      }}>
        <h3 id="oral-step-title" tabIndex={-1}>Cosa vuoi ripetere?</h3>
        <p>Racconti con parole tue, poi rileggi e correggi il testo. {compare
          ? "Se scegli le pagine, poi Passo lo confronta con il materiale."
          : "In questa versione Passo non lo confronta con il libro."}</p>
        {subjects.length > 0 && (
          <fieldset className="choice-group">
            <legend>Materie che hai in agenda</legend>
            <div className="chips">
              {subjects.map((s) => (
                <label key={s} className={`chip ${picked === s ? "chosen" : ""}`}>
                  <input type="radio" name="oral-subject" checked={picked === s}
                    onChange={() => { setPicked(s); setOther(""); }} />
                  {s}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        <div className="field">
          <label htmlFor="oral-other">{subjects.length ? "Oppure un'altra materia" : "Materia"}</label>
          <input id="oral-other" value={other} maxLength={80} autoComplete="off"
            onChange={(e) => { setOther(e.target.value); setPicked(""); }} />
        </div>
        <div className="field">
          <label htmlFor="oral-topic">Argomento (facoltativo)</label>
          <input id="oral-topic" value={topic} maxLength={120} autoComplete="off" onChange={(e) => setTopic(e.target.value)} />
        </div>
        <button type="submit" className="primary" disabled={!subject}>Avanti</button>
      </form>
    </>
  );
}

/** Stato «Pronto»: cosa succede all'audio e al testo, prima di accendere il microfono. */
export function OralReady({ config, correcting, material, modes, asking, onStart, onWrite, onBack, tool }: {
  config: OralConfig;
  correcting: boolean;
  /** CR-004 O2: che cosa si confronterà. Assente senza la migrazione. */
  material?: ReactNode;
  /** CR-004 O5: scelta della modalità. */
  modes?: ReactNode;
  asking?: boolean;
  /** CR-004 O7: la mappa come strumento consentito, prima di iniziare. */
  tool?: ReactNode;
  onStart: () => void;
  onWrite: () => void;
  onBack: () => void;
}) {
  const off = config.stt === "OFF";
  return (
    <div className="card" data-testid="oral-ready">
      <h3 id="oral-step-title" tabIndex={-1}>{correcting ? "Pronto a correggere la risposta" : "Pronto?"}</h3>
      <p>Il microfono è spento. Si accende quando premi «Inizia a ripetere». Puoi fermarti a pensare quanto vuoi: finisce
        solo quando premi «Ho finito».</p>
      {modes}
      {material}
      {tool}
      <dl className="oral-facts">
        <dt>Dove si trascrive</dt>
        <dd data-testid="oral-destination">{config.stt === "REMOTE" ? <>{remoteLine(config)} Parte solo quando premi
          «Ho finito».</>
          : !off ? <>Su {config.destination ?? "questo computer"}. L'audio parte solo
          quando premi «Ho finito» e non viene conservato.</>
          : config.realVoiceBlocked ? "Per le famiglie vere la trascrizione della voce è ancora spenta. Puoi riascoltarti e scrivere il testo: l'audio non viene inviato."
            : "La trascrizione ora non è disponibile. Puoi riascoltarti e scrivere il testo: l'audio non viene inviato."}
          {off && !config.realVoiceBlocked && config.remoteSettings && <p data-testid="oral-turn-on">{TURN_ON}</p>}</dd>
        <dt>Cosa resta</dt>
        <dd>Il testo, per {config.retentionHours} ore. Lo conservi per {config.keepDays} giorni solo se lo scegli alla
          fine, e puoi scartarlo quando vuoi.</dd>
        <dt>Attenzione</dt>
        <dd>Se chiudi la pagina prima di confermare, la registrazione va persa.</dd>
      </dl>
      <div className="actions">
        <button type="button" className="primary" onClick={onStart}>
          {asking ? "Inizia l'interrogazione" : "Inizia a ripetere"}</button>
        {!asking && <button type="button" className="secondary" onClick={onWrite}>Scrivo il testo a mano</button>}
        <button type="button" className="link-button" onClick={onBack}>Indietro</button>
      </div>
    </div>
  );
}

const PROBLEM: Record<StartProblem | "CHOSEN", string> = {
  DENIED: "Il microfono non è permesso. Puoi scrivere il testo, oppure consentirlo nelle impostazioni del browser e riprovare.",
  NO_DEVICE: "Non trovo un microfono funzionante. Puoi scrivere il testo, oppure collegarlo e riprovare.",
  INSECURE: "Questo indirizzo non è sicuro e il browser non apre il microfono. Puoi scrivere il testo.",
  UNSUPPORTED: "Questo browser non riesce a registrare. Puoi scrivere il testo.",
  FAILED: "Il microfono non si è aperto. Puoi scrivere il testo o riprovare.",
  CHOSEN: "Scrivi con parole tue quello che diresti.",
};

export function OralManual({ problem, text, busy, onText, onSave, onRetry, onDiscard }: {
  problem: StartProblem | "CHOSEN";
  text: string;
  busy: boolean;
  onText: (v: string) => void;
  onSave: () => void;
  onRetry?: () => void;
  onDiscard: () => void;
}) {
  return (
    <form className="card" data-testid="oral-manual" onSubmit={(e) => {
      e.preventDefault();
      if (text.trim()) onSave();
    }}>
      <h3 id="oral-step-title" tabIndex={-1}>Scrivi la tua risposta</h3>
      <p className="notice" role="status">{PROBLEM[problem]}</p>
      <div className="field">
        <label htmlFor="oral-manual-text">Il tuo testo</label>
        <textarea id="oral-manual-text" rows={6} maxLength={8000} value={text} onChange={(e) => onText(e.target.value)} />
      </div>
      <div className="actions">
        <button type="submit" className="primary" disabled={busy || !text.trim()}>Rileggi e conferma</button>
        {onRetry && <button type="button" className="secondary" onClick={onRetry}>Riprova con il microfono</button>}
        <button type="button" className="link-button danger-text" onClick={onDiscard}>Scarta</button>
      </div>
    </form>
  );
}
