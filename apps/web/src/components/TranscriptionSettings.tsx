import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import { AuthError, confirmPassword } from "../api/auth";
import type { OralSttView, SttProviderId } from "../api/types";

const URL = "/v1/household/oral-stt";
const SHOWN = new Set(["STT_KEY_REJECTED", "STT_MODEL", "STT_UNAVAILABLE", "STT_CREDIT", "STT_LIMIT", "VERSION_MISMATCH"]);

function problemText(err: unknown): string {
  if (err instanceof AuthError && err.kind === "credentials") return "La password non è corretta.";
  if (err instanceof AuthError) return "Non riesco a verificare la password. Riprova quando c'è la rete.";
  if (err instanceof ApiError) {
    const { code, title } = err.problem;
    if (SHOWN.has(String(code)) || title?.includes("chiave")) return `${title}.`;
    if (code === "VALIDATION_FAILED") return "Controlla la chiave e il nome del modello.";
  }
  return "Non riesco a salvare la scelta. Riprova.";
}

const longDate = (iso: string) =>
  new Intl.DateTimeFormat("it-IT", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Rome" })
    .format(new Date(iso));

/**
 * CR-004 O9: il modello esterno che trasforma la voce in testo. Vale per la famiglia e lo cambia l'adulto con la sua
 * password. La chiave si scrive e parte: il campo si svuota subito e il server non la rimanda mai indietro. Se la
 * funzione è spenta o manca la migrazione il server risponde 404 e qui non compare niente.
 */
export function TranscriptionSettings() {
  const [view, setView] = useState<OralSttView | null>(null);
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [provider, setProvider] = useState<SttProviderId>("OPENROUTER");
  const [model, setModel] = useState("");
  const [key, setKey] = useState("");
  const [accept, setAccept] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const title = useRef<HTMLHeadingElement>(null);

  function show(v: OralSttView) {
    setView(v);
    const chosen = v.provider ?? "OPENROUTER";
    setProvider(chosen);
    setModel(v.model ?? v.providers.find((p) => p.id === chosen)?.defaultModel ?? "");
  }

  useEffect(() => {
    let live = true;
    void api<OralSttView>(URL).then((v) => live && show(v)).catch((err) => {
      if (live && !(err instanceof ApiError && err.status === 404)) {
        setMsg({ ok: false, text: "Non riesco a leggere come si trascrive la voce." });
      }
    });
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (!focus) return;
    if (focus === "title") title.current?.focus();
    else document.getElementById(focus)?.focus();
    setFocus(null);
  }, [focus]);

  if (view === null) return msg ? <p className="error" role="status">{msg.text}</p> : null;

  const info = view.providers.find((p) => p.id === provider)!;
  const label = (id: SttProviderId) => view.providers.find((p) => p.id === id)?.label ?? id;
  const sameProvider = view.configured && provider === view.provider && !view.needsKey;
  const form = !view.configured || editing || view.needsKey;

  function close() {
    setKey("");
    setPassword("");
    setAccept(false);
    setEditing(false);
    setRemoving(false);
  }

  function pick(next: SttProviderId) {
    setProvider(next);
    setAccept(false); // il consenso è per il fornitore scritto accanto
    setModel(next === view!.provider ? view!.model! : view!.providers.find((p) => p.id === next)!.defaultModel);
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (busy || !accept || !password || !model.trim() || (!key.trim() && !sameProvider)) return;
    const body = { provider, model: model.trim(), acceptSend: true, ...(key.trim() ? { key: key.trim() } : {}) };
    const typed = password;
    setBusy(true);
    setMsg(null);
    setKey(""); // la chiave non resta nella pagina, comunque vada
    setPassword("");
    try {
      await confirmPassword(typed);
      show(await api<OralSttView>(URL, { method: "PUT", body }));
      close();
      setMsg({ ok: true, text: "Chiave salvata e provata." });
      setFocus("title");
    } catch (err) {
      setMsg({ ok: false, text: problemText(err) });
    } finally {
      setBusy(false);
    }
  }

  async function remove(e: React.FormEvent) {
    e.preventDefault();
    if (busy || !password) return;
    const typed = password;
    setBusy(true);
    setMsg(null);
    setPassword("");
    try {
      await confirmPassword(typed);
      show(await api<OralSttView>(URL, { method: "DELETE" }));
      close();
      setMsg({ ok: true, text: "Chiave tolta." });
      setFocus("title");
    } catch (err) {
      setMsg({ ok: false, text: problemText(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card stt-settings" aria-labelledby="stt-title" data-testid="stt-settings">
      <h2 id="stt-title" ref={title} tabIndex={-1}>Trascrizione della voce</h2>
      <p>In «Ripeti con Passo» la voce può diventare testo con un modello di un altro servizio, usando la tua chiave.
        Vale per tutta la famiglia e la decide un adulto.</p>
      {view.testProvider && <p className="badge oral-replay">Fornitore di prova</p>}
      {view.realVoiceBlocked && <p className="notice" data-testid="stt-blocked">Per le famiglie vere la trascrizione
        della voce è ancora spenta su questo servizio. Puoi preparare la chiave, ma per ora la voce non parte.</p>}
      {view.needsKey && <p className="notice" data-testid="stt-needs-key">La chiave salvata non si legge più: va
        scritta di nuovo. Fino ad allora la trascrizione è spenta.</p>}

      {view.configured && !editing && (
        <>
          <dl className="oral-facts" data-testid="stt-current">
            <dt>Fornitore</dt><dd>{label(view.provider!)}</dd>
            <dt>Modello</dt><dd>{view.model}</dd>
            <dt>Chiave</dt><dd>finisce con {view.keyLast4}</dd>
            <dt>Salvata il</dt><dd>{longDate(view.updatedAt!)}</dd>
          </dl>
          {!removing && (
            <div className="actions">
              {!view.needsKey && <button type="button" id="stt-change" className="secondary" onClick={() => {
                setMsg(null);
                setEditing(true);
                setFocus("stt-provider");
              }}>Cambia</button>}
              <button type="button" id="stt-remove" className="link-button danger-text" onClick={() => {
                setMsg(null);
                close();
                setRemoving(true);
                setFocus("stt-remove-password");
              }}>Togli la chiave</button>
            </div>
          )}
          {removing && (
            <form className="notice" aria-labelledby="stt-remove-title" onSubmit={(e) => void remove(e)}>
              <p id="stt-remove-title"><strong>Togliere la chiave?</strong> La voce non partirà più verso{" "}
                {label(view.provider!)}.</p>
              <div className="field">
                <label htmlFor="stt-remove-password">Password dell'adulto per togliere la chiave</label>
                <input id="stt-remove-password" type="password" autoComplete="current-password" value={password}
                  onChange={(e) => setPassword(e.target.value)} />
              </div>
              <div className="actions">
                <button type="submit" className="danger" disabled={busy || !password}>Sì, togli la chiave</button>
                <button type="button" className="secondary" onClick={() => {
                  close();
                  setFocus("stt-remove");
                }}>Annulla</button>
              </div>
            </form>
          )}
        </>
      )}

      {form && !removing && (
        <form onSubmit={(e) => void save(e)} data-testid="stt-form">
          <div className="field">
            <label htmlFor="stt-provider">Fornitore</label>
            <select id="stt-provider" value={provider} onChange={(e) => pick(e.target.value as SttProviderId)}>
              {view.providers.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="stt-model">Modello</label>
            <input id="stt-model" list="stt-models" value={model} maxLength={120} autoComplete="off"
              autoCapitalize="none" spellCheck={false} aria-describedby="stt-model-hint"
              onChange={(e) => setModel(e.target.value)} />
            <datalist id="stt-models">{info.models.map((m) => <option key={m} value={m} />)}</datalist>
            <p className="hint" id="stt-model-hint">Proposti: {info.models.join(", ")}.</p>
          </div>
          <div className="field">
            <label htmlFor="stt-key">Chiave di {info.label}</label>
            <input id="stt-key" type="password" autoComplete="off" value={key} maxLength={400}
              aria-describedby="stt-key-hint" onChange={(e) => setKey(e.target.value)} />
            <p className="hint" id="stt-key-hint">{sameProvider ? "Lascia vuoto per tenere quella salvata."
              : "Dopo il salvataggio non si può più rileggere."}</p>
          </div>
          <p className="hint">{provider === "OPENROUTER"
            ? "Con OpenRouter si usano solo modelli che dichiarano di non conservare la voce."
            : `Per quanto ${info.label} conserva la voce valgono le sue condizioni.`}</p>
          <p className="hint">Il costo è sulla tua chiave: metti un limite di spesa dal fornitore.</p>
          <label className="check">
            <input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
            <span>Accetto che la voce registrata parta verso {info.label} per diventare testo</span>
          </label>
          <div className="field">
            <label htmlFor="stt-password">Password dell'adulto per la trascrizione</label>
            <input id="stt-password" type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </div>
          <div className="actions">
            <button type="submit" className="primary"
              disabled={busy || !accept || !password || !model.trim() || (!key.trim() && !sameProvider)}>
              {busy ? "Provo la chiave…" : "Salva e prova"}</button>
            {editing && <button type="button" className="secondary" onClick={() => {
              close();
              show(view);
              setFocus("stt-change");
            }}>Annulla</button>}
          </div>
        </form>
      )}
      {msg && <p className={msg.ok ? "notice" : "error"} role="status">{msg.text}</p>}
    </section>
  );
}
