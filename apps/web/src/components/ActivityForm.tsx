import { useEffect, useId, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Commitment } from "../api/types";
import {
  ACTIVITY_TYPES, type ActivityDraft, draftOf, EMPTY_DRAFT, type FieldErrors, hasDetails, quickDates, SUBJECTS,
  toFields,
} from "../lib/activity";
import { newKey } from "../lib/ids";
import { longDate } from "../lib/italian";

function loadStored(key: string | undefined): ActivityDraft | null {
  if (!key) return null;
  try {
    const raw = sessionStorage.getItem(key);
    return raw ? { ...EMPTY_DRAFT, ...JSON.parse(raw) } : null;
  } catch {
    return null;
  }
}

/**
 * Inserimento manuale (CR-002 I3.2): materia, tipo, descrizione e quando; il resto in «Altri dettagli».
 * Funziona senza AI: salva direttamente in agenda (POST) o modifica un'attività esistente (PUT con la versione letta).
 * Con storageKey i valori restano nel dispositivo se si chiude il pannello a metà (IMP15).
 */
export function ActivityForm({ editing, initial, storageKey, onSaved, onCancel, cancelLabel = "Annulla" }: {
  editing?: Commitment;
  initial?: ActivityDraft;
  storageKey?: string;
  onSaved: (c: Commitment, created: boolean) => void;
  onCancel: () => void;
  cancelLabel?: string;
}) {
  const [d, setD] = useState<ActivityDraft>(() =>
    loadStored(storageKey) ?? initial ?? (editing ? draftOf(editing) : EMPTY_DRAFT));
  const [more, setMore] = useState(() => hasDetails(d));
  const [errors, setErrors] = useState<FieldErrors>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const focusDup = useRef(false);
  const [duplicate, setDuplicate] = useState(false);
  const dupRef = useRef<HTMLDivElement>(null);
  const key = useRef(newKey()); // stessa chiave per i tentativi dello stesso salvataggio: mai un doppione
  const id = useId();
  const subjectRef = useRef<HTMLInputElement>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const dueRef = useRef<HTMLDivElement>(null);
  const quick = quickDates();

  useEffect(() => {
    if (storageKey) sessionStorage.setItem(storageKey, JSON.stringify(d));
  }, [storageKey, d]);

  useEffect(() => {
    subjectRef.current?.focus();
  }, []);

  const set = (patch: Partial<ActivityDraft>) => {
    setD((x) => ({ ...x, ...patch }));
    // L'errore di un campo sparisce appena lo si corregge.
    const touched: (keyof FieldErrors)[] = [];
    if ("subject" in patch) touched.push("subject");
    if ("title" in patch) touched.push("title");
    if ("dueMode" in patch || "date" in patch) touched.push("due");
    if ("pagesFrom" in patch || "pagesTo" in patch) touched.push("pages");
    if ("minutes" in patch) touched.push("minutes");
    if (touched.length) setErrors((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !touched.includes(k as keyof FieldErrors))));
    key.current = newKey(); // valori cambiati: un nuovo salvataggio
    setDuplicate(false);
  };

  // Un pulsante disabilitato non prende il focus: si sposta su «Aggiungi comunque» solo a salvataggio finito.
  useEffect(() => {
    if (!focusDup.current || busy || !duplicate) return;
    focusDup.current = false;
    dupRef.current?.querySelector<HTMLElement>("button")?.focus();
  }, [busy, duplicate]);

  async function save(allowDuplicate = false) {
    if (busy) return;
    const { fields, errors: errs } = toFields(d);
    setErrors(errs);
    setFailure(null);
    if (!fields) {
      if (errs.subject) subjectRef.current?.focus();
      else if (errs.title) titleRef.current?.focus();
      else if (errs.due) dueRef.current?.querySelector<HTMLElement>("button, input")?.focus();
      else setMore(true);
      return;
    }
    setBusy(true);
    try {
      const c = editing
        ? await api<Commitment>(`/v1/commitments/${editing.id}`, { method: "PUT", ifMatch: editing.version, body: fields })
        : await api<Commitment>("/v1/commitments", {
          method: "POST", idempotencyKey: key.current, body: allowDuplicate ? { ...fields, allowDuplicate: true } : fields,
        });
      if (storageKey) sessionStorage.removeItem(storageKey);
      onSaved(c, !editing);
    } catch (err) {
      if (err instanceof ApiError && err.problem.code === "ACTIVITY_DUPLICATE") {
        // Stessa attività già in agenda (CR-002 I3.5): decide lo studente, niente doppioni in silenzio.
        key.current = newKey();
        setDuplicate(true);
        focusDup.current = true; // il focus arriva quando il pulsante è di nuovo attivo (vedi effetto sotto)
      } else if (err instanceof ApiError && err.status === 412) {
        setFailure("L'attività è stata cambiata in un'altra scheda. Chiudi e riapri per vedere la versione attuale.");
      } else if (err instanceof ApiError && err.status === 404) {
        setFailure("Questa attività non c'è più in agenda.");
      } else if (err instanceof ApiError && err.status === 422) {
        setFailure("Qualche valore non va bene: controlla i campi.");
      } else {
        setFailure("Salvataggio non riuscito. I dati sono ancora qui: riprova.");
      }
    } finally {
      setBusy(false);
    }
  }

  const type = ACTIVITY_TYPES.find((t) => t.id === d.typeId) ?? ACTIVITY_TYPES[0];
  const whenLabel = type.kind === "EXAM" ? "Quando è la prova?" : "Per quando?";
  const err = (name: keyof FieldErrors) => errors[name]
    ? <p className="error" id={`${id}-${name}-err`}>{errors[name]}</p> : null;
  const described = (name: keyof FieldErrors) => (errors[name] ? `${id}-${name}-err` : undefined);
  const pickedQuick = d.dueMode === "DATE" ? quick.find((q) => q.date === d.date) : undefined;

  return (
    <form className="activity-form" data-testid="activity-form" noValidate
      onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <div className="field">
        <label htmlFor={`${id}-subject`}>Materia</label>
        <input id={`${id}-subject`} ref={subjectRef} value={d.subject} maxLength={80} list={`${id}-subjects`}
          autoComplete="off" aria-invalid={!!errors.subject} aria-describedby={described("subject")}
          onChange={(e) => set({ subject: e.target.value })} />
        <datalist id={`${id}-subjects`}>{SUBJECTS.map((s) => <option key={s} value={s} />)}</datalist>
        {err("subject")}
      </div>

      <fieldset className="field choice-group">
        <legend>Tipo di attività</legend>
        <div className="chips">
          {ACTIVITY_TYPES.map((t) => (
            <label key={t.id} className={`chip${d.typeId === t.id ? " chosen" : ""}`}>
              <input type="radio" name={`${id}-type`} value={t.id} checked={d.typeId === t.id}
                onChange={() => set({ typeId: t.id })} />
              {t.label}
            </label>
          ))}
        </div>
      </fieldset>

      <div className="field">
        <label htmlFor={`${id}-title`}>Cosa devi fare?</label>
        <input id={`${id}-title`} ref={titleRef} value={d.title} maxLength={200}
          placeholder={type.kind === "EXAM" ? "Per esempio: principi della dinamica" : "Per esempio: esercizi 31 e 32"}
          aria-invalid={!!errors.title} aria-describedby={described("title")}
          onChange={(e) => set({ title: e.target.value })} />
        {err("title")}
      </div>

      <fieldset className="field choice-group" aria-describedby={described("due")}>
        <legend>{whenLabel}</legend>
        <div className="chips" ref={dueRef}>
          {quick.map((q) => (
            <button key={q.id} type="button" className={`chip${pickedQuick?.id === q.id ? " chosen" : ""}`}
              aria-pressed={pickedQuick?.id === q.id} onClick={() => set({ dueMode: "DATE", date: q.date })}>
              {q.label}
            </button>
          ))}
          <button type="button" className={`chip${d.dueMode === "DATE" && !pickedQuick ? " chosen" : ""}`}
            aria-pressed={d.dueMode === "DATE" && !pickedQuick}
            onClick={() => set({ dueMode: "DATE", date: pickedQuick ? "" : d.date })}>Scegli data</button>
          <button type="button" className={`chip${d.dueMode === "UNKNOWN" ? " chosen" : ""}`}
            aria-pressed={d.dueMode === "UNKNOWN"} onClick={() => set({ dueMode: "UNKNOWN", date: "" })}>
            Data da comunicare
          </button>
          <button type="button" className={`chip${d.dueMode === "NONE" ? " chosen" : ""}`}
            aria-pressed={d.dueMode === "NONE"} onClick={() => set({ dueMode: "NONE", date: "" })}>
            Senza scadenza
          </button>
        </div>
        {d.dueMode === "DATE" && !pickedQuick && (
          <div className="field inline">
            <label htmlFor={`${id}-date`}>Giorno</label>
            <input id={`${id}-date`} type="date" value={d.date} onChange={(e) => set({ date: e.target.value })} />
          </div>
        )}
        {d.dueMode === "DATE" && d.date && <p className="hint" data-testid="activity-when">{longDate(d.date)}</p>}
        {d.dueMode === "UNKNOWN" && <p className="hint">Resta in agenda; entra nel piano quando conosci la data.</p>}
        {err("due")}
      </fieldset>

      <button type="button" className="link-button" aria-expanded={more} aria-controls={`${id}-more`}
        onClick={() => setMore((m) => !m)}>{more ? "Meno dettagli" : "Altri dettagli"}</button>
      {more && (
        <div id={`${id}-more`} className="activity-more">
          <div className="row">
            <div className="field">
              <label htmlFor={`${id}-pf`}>Dalla pagina</label>
              <input id={`${id}-pf`} inputMode="numeric" value={d.pagesFrom} aria-invalid={!!errors.pages}
                aria-describedby={described("pages")} onChange={(e) => set({ pagesFrom: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor={`${id}-pt`}>Alla pagina</label>
              <input id={`${id}-pt`} inputMode="numeric" value={d.pagesTo} aria-invalid={!!errors.pages}
                onChange={(e) => set({ pagesTo: e.target.value })} />
            </div>
          </div>
          {err("pages")}
          <div className="field">
            <label htmlFor={`${id}-ex`}>Numeri degli esercizi</label>
            <input id={`${id}-ex`} value={d.exercises} placeholder="31, 32" onChange={(e) => set({ exercises: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-topic`}>Argomento</label>
            <input id={`${id}-topic`} value={d.topic} maxLength={200} onChange={(e) => set({ topic: e.target.value })} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-min`}>Quanto tempo pensi che serva? (minuti)</label>
            <input id={`${id}-min`} inputMode="numeric" value={d.minutes} aria-invalid={!!errors.minutes}
              aria-describedby={described("minutes")} onChange={(e) => set({ minutes: e.target.value })} />
            {err("minutes")}
          </div>
          <div className="field">
            <label htmlFor={`${id}-notes`}>Note</label>
            <textarea id={`${id}-notes`} rows={2} value={d.notes} maxLength={1000}
              onChange={(e) => set({ notes: e.target.value })} />
          </div>
        </div>
      )}

      {failure && <p className="error" role="alert">{failure}</p>}
      {duplicate && (
        <div className="issue" role="alert" ref={dupRef} data-testid="activity-duplicate">
          <p>C&apos;è già un&apos;attività uguale in agenda, con la stessa data. Vuoi aggiungerla una seconda volta?</p>
          <div className="actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => void save(true)}>Aggiungi comunque</button>
            <button type="button" className="secondary" onClick={() => {
              setDuplicate(false);
              if (storageKey) sessionStorage.removeItem(storageKey);
              onCancel();
            }}>Non serve</button>
          </div>
        </div>
      )}
      <div className="actions">
        <button type="submit" className="primary" disabled={busy} data-testid="activity-save">
          {busy ? "Salvo…" : editing ? "Salva modifiche" : "Aggiungi all'agenda"}
        </button>
        <button type="button" className="secondary" onClick={() => {
          if (storageKey) sessionStorage.removeItem(storageKey);
          onCancel();
        }}>{cancelLabel}</button>
      </div>
    </form>
  );
}
