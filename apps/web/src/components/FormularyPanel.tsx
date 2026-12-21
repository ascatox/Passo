import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Citation, FormularyEntry, FormularyView, MissingItem, PageLink } from "../api/types";
import { newKey } from "../lib/ids";
import { PageViewer } from "./SourcesScreen";

const STATUS: Record<FormularyEntry["status"], string> = {
  PROPOSED: "Da controllare", APPROVED: "Approvata", REJECTED: "Scartata",
};

function where(c: Citation): string {
  return `${c.sourceLabel}, ${c.printedNumber ? `pagina stampata ${c.printedNumber} · ` : ""}pagina ${c.pageNumber} del file`;
}

/**
 * Formulario in bozza (B20, RF14, T06): solo dalle pagine scelte per questa sessione. Ogni formula ha la frase e la
 * pagina da cui viene; lo studente la approva, la corregge o la scarta. Serve la rete.
 */
export function FormularyPanel({ sessionId, hasSources, offline, missingText, onSources }: {
  sessionId: string;
  hasSources: boolean;
  offline: boolean;
  missingText: (m: MissingItem) => string;
  onSources: () => void;
}) {
  const [view, setView] = useState<FormularyView | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "asking" | "error">("idle");
  const [opened, setOpened] = useState(false);
  const [page, setPage] = useState<{ label: string; link: PageLink; quote: string } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);

  useEffect(() => {
    if (!opened || offline || view) return;
    setState("loading");
    api<FormularyView>(`/v1/sessions/${sessionId}/formulary`)
      .then((v) => {
        setView((cur) => cur ?? v); // una richiesta partita nel frattempo vince
        setState((s) => (s === "loading" ? "idle" : s));
      })
      .catch((err) => setState((s) => (s !== "loading" ? s
        : err instanceof ApiError && err.status === 404 ? "idle" : "error")));
  }, [opened, offline, sessionId, view]);

  async function prepare() {
    setState("asking");
    try {
      setView(await api<FormularyView>(`/v1/sessions/${sessionId}/formulary`, {
        method: "POST", body: { requestId: newKey() },
      }));
      setState("idle");
      requestAnimationFrame(() => document.getElementById("formulary-result")?.focus());
    } catch {
      setState("error");
    }
  }

  function replace(e: FormularyEntry) {
    setView((v) => v && { ...v, entries: v.entries.map((x) => (x.id === e.id ? e : x)) });
  }

  async function update(e: FormularyEntry, body: Record<string, unknown>) {
    try {
      replace(await api<FormularyEntry>(`/v1/formulary/entries/${e.id}`, { method: "PATCH", body, ifMatch: e.version }));
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.problem.code === "VERSION_MISMATCH") {
        setView(await api<FormularyView>(`/v1/sessions/${sessionId}/formulary`));
      }
      setState("error");
      return false;
    }
  }

  async function open(c: Citation) {
    try {
      const link = await api<PageLink>(`/v1/sources/${c.sourceId}/pages/${c.pageNumber}/url`);
      setPage({ label: c.sourceLabel, link, quote: c.quote });
      requestAnimationFrame(() => document.getElementById("viewer-title")?.focus());
    } catch {
      setPage(null);
    }
  }

  return (
    <details className="notes formulary" onToggle={(e) => setOpened((e.target as HTMLDetailsElement).open)}
      data-testid="formulary">
      <summary>Formulario dal tuo materiale</summary>
      <p className="hint">Raccolgo le formule scritte nelle pagine che hai scelto, con la frase da cui vengono. È una
        bozza: controlla ogni formula, correggila o scartala.</p>
      {offline && <p className="hint">Il formulario si prepara quando torna la rete.</p>}
      {!hasSources && !offline && (
        <p>Per questo esercizio non hai scelto materiali. <button type="button" className="link-button"
          onClick={onSources}>Vai a Materiali</button></p>
      )}
      {state === "error" && <p className="error" role="alert">Non riesco a preparare il formulario ora. Riprova tra
        poco.</p>}
      {hasSources && !offline && (
        <button type="button" className="secondary small" disabled={state === "asking"}
          onClick={() => void prepare()}>
          {state === "asking" ? "Preparo il formulario…" : view ? "Prepara di nuovo" : "Prepara il formulario"}
        </button>
      )}
      {view && (
        <div id="formulary-result" tabIndex={-1} data-testid="formulary-result">
          {view.status === "NO_SOURCE" && (
            <>
              <p><strong>Nelle pagine scelte non ho trovato formule per questo esercizio, quindi non ne invento.</strong></p>
              <ul>{view.missing.map((m, i) => <li key={i}>{missingText(m)}</li>)}</ul>
            </>
          )}
          {view.status === "UNAVAILABLE" && <p>Il servizio ora non risponde. Le formule della Scheda Passo restano
            negli aiuti.</p>}
          {view.status === "INVALID" && <p>La risposta non era affidabile e l'ho scartata.</p>}
          {view.status === "SOURCE_DELETED" && <p>Il materiale è stato eliminato mentre preparavo il formulario.</p>}
          {view.status === "READY" && view.entries.length === 0 && (
            <p>Non ho trovato formule che potessi collegare a una frase delle tue pagine.</p>
          )}
          {view.status === "READY" && view.dropped > 0 && (
            <p className="hint">{view.dropped === 1 ? "1 formula proposta non corrispondeva" :
              `${view.dropped} formule proposte non corrispondevano`} al testo delle tue pagine: l'ho tolta.</p>
          )}
          <ul className="formulary-entries">
            {view.entries.map((e) => (
              <li key={e.id} className={`card formula-entry ${e.status.toLowerCase()}`} data-testid="formula-entry">
                {editing === e.id ? (
                  <EntryEditor entry={e} onCancel={() => setEditing(null)} onSave={async (body) => {
                    if (await update(e, body)) setEditing(null);
                  }} />
                ) : (
                  <>
                    <p className="formula"><strong>{e.formula}</strong> <span className="badge">{STATUS[e.status]}</span>
                      {e.edited && <span className="hint"> · corretta da te</span>}</p>
                    <p>{e.name}</p>
                    {e.symbols.length > 0 && (
                      <ul className="symbols">
                        {e.symbols.map((s) => (
                          <li key={s.symbol}><strong>{s.symbol}</strong>: {s.meaning}{s.unit && ` (${s.unit})`}</li>
                        ))}
                      </ul>
                    )}
                    <p className="hint"><q>{e.citation.quote}</q> · {where(e.citation)}</p>
                    <div className="actions">
                      <button type="button" className="secondary small" onClick={() => void open(e.citation)}>
                        Apri la pagina</button>
                      {e.status !== "APPROVED" && <button type="button" className="primary small"
                        onClick={() => void update(e, { status: "APPROVED" })}>Approva</button>}
                      <button type="button" className="secondary small" onClick={() => setEditing(e.id)}>Correggi</button>
                      {e.status !== "REJECTED" && <button type="button" className="secondary small"
                        onClick={() => void update(e, { status: "REJECTED" })}>Scarta</button>}
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {page && <PageViewer source={page.label} link={page.link} quote={page.quote} onClose={() => setPage(null)} />}
    </details>
  );
}

function EntryEditor({ entry, onSave, onCancel }: {
  entry: FormularyEntry;
  onSave: (body: Record<string, unknown>) => Promise<void>;
  onCancel: () => void;
}) {
  const [name, setName] = useState(entry.name);
  const [formula, setFormula] = useState(entry.formula);
  const [symbols, setSymbols] = useState(entry.symbols);
  const id = `fe-${entry.id}`;
  return (
    <form onSubmit={(ev) => {
      ev.preventDefault();
      if (!name.trim() || !formula.trim()) return;
      void onSave({ name: name.trim(), formula: formula.trim(),
        symbols: symbols.filter((s) => s.symbol.trim() && s.meaning.trim()) });
    }}>
      <div className="field">
        <label htmlFor={`${id}-formula`}>Formula</label>
        <input id={`${id}-formula`} value={formula} maxLength={120} onChange={(e) => setFormula(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor={`${id}-name`}>Nome</label>
        <input id={`${id}-name`} value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
      </div>
      {symbols.map((s, i) => (
        <fieldset key={i} className="row">
          <legend>Simbolo {i + 1}</legend>
          <div className="field">
            <label htmlFor={`${id}-s${i}`}>Simbolo</label>
            <input id={`${id}-s${i}`} value={s.symbol} maxLength={12}
              onChange={(e) => setSymbols(symbols.map((x, j) => (j === i ? { ...x, symbol: e.target.value } : x)))} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-m${i}`}>Significato</label>
            <input id={`${id}-m${i}`} value={s.meaning} maxLength={80}
              onChange={(e) => setSymbols(symbols.map((x, j) => (j === i ? { ...x, meaning: e.target.value } : x)))} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-u${i}`}>Unità</label>
            <input id={`${id}-u${i}`} value={s.unit} maxLength={20}
              onChange={(e) => setSymbols(symbols.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))} />
          </div>
        </fieldset>
      ))}
      <p className="hint">Una formula corretta torna «da controllare»: approvala quando va bene.</p>
      <div className="actions">
        <button type="submit" className="primary small">Salva la correzione</button>
        <button type="button" className="secondary small" onClick={onCancel}>Annulla</button>
      </div>
    </form>
  );
}
