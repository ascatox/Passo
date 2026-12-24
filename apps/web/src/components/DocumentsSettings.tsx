import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import { AuthError, confirmPassword } from "../api/auth";
import type { DocumentsConsentView, DocumentsRevokeResult, HouseholdEraseResult } from "../api/types";
import { ERASE_WORD, NOTICE, NOTICE_VERSION } from "../lib/documents";

function longDate(iso: string): string {
  return new Intl.DateTimeFormat("it-IT", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Rome" })
    .format(new Date(iso));
}

function passwordProblem(err: unknown): string {
  if (err instanceof AuthError && err.kind === "credentials") return "La password non è corretta.";
  if (err instanceof AuthError) return "Non riesco a verificare la password. Riprova quando c'è la rete.";
  if (err instanceof ApiError && err.problem.code === "NOTICE_OUTDATED") {
    return "La nota informativa è cambiata: ricarica la pagina e rileggila.";
  }
  return "Non riesco a salvare la scelta. Riprova.";
}

/**
 * Fase 7b (decisione D6): «Documenti veri». Spento di default; lo accende un adulto con la sua password dopo aver
 * letto la nota informativa. Spegnerlo cancella subito i documenti veri. In fondo, «Elimina tutti i miei dati».
 */
export function DocumentsSettings({ onErased }: { onErased?: () => void }) {
  const [view, setView] = useState<DocumentsConsentView | null>(null);
  const [send, setSend] = useState(false);
  const [store, setStore] = useState(false);
  const [password, setPassword] = useState("");
  const [askOff, setAskOff] = useState(false);
  const [eraseOpen, setEraseOpen] = useState(false);
  const [word, setWord] = useState("");
  const [erasePassword, setErasePassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    api<DocumentsConsentView>("/v1/household/documents").then(setView)
      .catch(() => setMsg({ ok: false, text: "Non riesco a leggere lo stato dei documenti veri." }));
  }, []);

  const outdated = view !== null && view.noticeVersion !== NOTICE_VERSION;

  async function turnOn() {
    if (busy || !send || !store || !password) return;
    setBusy(true);
    setMsg(null);
    try {
      await confirmPassword(password);
      setView(await api<DocumentsConsentView>("/v1/household/documents/consent", {
        method: "PUT", body: { noticeVersion: NOTICE_VERSION, acceptSend: true, acceptStore: true },
      }));
      setPassword("");
      setMsg({ ok: true, text: "Documenti veri accesi. Ora si possono caricare foto e PDF della scuola." });
    } catch (err) {
      setMsg({ ok: false, text: passwordProblem(err) });
    } finally {
      setBusy(false);
    }
  }

  async function turnOff() {
    if (busy) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<DocumentsRevokeResult>("/v1/household/documents/consent", { method: "DELETE" });
      setView(await api<DocumentsConsentView>("/v1/household/documents"));
      setAskOff(false);
      setSend(false);
      setStore(false);
      setMsg({ ok: true, text: r.sourcesDeleted === 1 ? "Documenti veri spenti. 1 documento cancellato."
        : `Documenti veri spenti. ${r.sourcesDeleted} documenti cancellati.` });
    } catch {
      setMsg({ ok: false, text: "Non riesco a spegnere. Riprova." });
    } finally {
      setBusy(false);
    }
  }

  async function erase() {
    if (busy || word.trim().toUpperCase() !== ERASE_WORD || !erasePassword) return;
    setBusy(true);
    setMsg(null);
    try {
      await confirmPassword(erasePassword);
      const r = await api<HouseholdEraseResult>("/v1/household/erase", { method: "POST", body: { confirm: ERASE_WORD } });
      setView(await api<DocumentsConsentView>("/v1/household/documents"));
      setEraseOpen(false);
      setWord("");
      setErasePassword("");
      setMsg({ ok: true, text: `Dati eliminati: ${r.rowsDeleted} elementi e ${r.sourcesDeleted} file.` });
      onErased?.();
    } catch (err) {
      setMsg({ ok: false, text: passwordProblem(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="documents-title" data-testid="documents">
      <h2 id="documents-title">Documenti veri</h2>
      {view === null ? <p>Carico…</p> : view.status === "ON" ? (
        <>
          <p><strong>Accesi</strong> dal {view.grantedAt ? longDate(view.grantedAt) : "—"}. Ogni documento si cancella da
            solo dopo {view.retentionDays} giorni.</p>
          <p className="hint">{view.realSources === 1 ? "1 documento vero conservato adesso."
            : `${view.realSources} documenti veri conservati adesso.`}
            {!view.aiLive && " La lettura automatica di foto e PDF è spenta su questo servizio."}</p>
          {!askOff ? (
            <button type="button" className="secondary" onClick={() => setAskOff(true)}>Spegni i documenti veri</button>
          ) : (
            <div className="notice" role="group" aria-labelledby="off-title">
              <p id="off-title"><strong>Spegnendo, i documenti veri si cancellano subito</strong>, con indizi e note che
                li citano. Gli impegni già in agenda restano.</p>
              <div className="actions">
                <button type="button" className="danger" disabled={busy} onClick={() => void turnOff()}>
                  Spegni e cancella</button>
                <button type="button" className="secondary" onClick={() => setAskOff(false)}>Annulla</button>
              </div>
            </div>
          )}
        </>
      ) : (
        <>
          <p>Spenti: si caricano solo i materiali di prova. Per usare Passo con i compiti veri serve il consenso di un
            adulto.</p>
          {outdated ? (
            <p className="error" role="alert">Questa versione dell'app è vecchia: ricarica la pagina per leggere la nota
              informativa aggiornata.</p>
          ) : (
            <details className="notice-text">
              <summary>Nota informativa per l'adulto (versione {NOTICE_VERSION})</summary>
              <dl>
                {NOTICE.map((n) => (
                  <div key={n.title}><dt>{n.title}</dt><dd>{n.text}</dd></div>
                ))}
              </dl>
              <div className="field check">
                <input id="doc-send" type="checkbox" checked={send} onChange={(e) => setSend(e.target.checked)} />
                <label htmlFor="doc-send">Accetto che foto e PDF partano verso il modello per essere letti</label>
              </div>
              <div className="field check">
                <input id="doc-store" type="checkbox" checked={store} onChange={(e) => setStore(e.target.checked)} />
                <label htmlFor="doc-store">Accetto che i documenti restino su Passo fino a {view.retentionDays} giorni</label>
              </div>
              <div className="field">
                <label htmlFor="doc-password">Password dell'adulto</label>
                <input id="doc-password" type="password" autoComplete="current-password" value={password}
                  onChange={(e) => setPassword(e.target.value)} />
              </div>
              <button type="button" className="primary" disabled={busy || !send || !store || !password}
                onClick={() => void turnOn()}>Accendi i documenti veri</button>
            </details>
          )}
        </>
      )}

      <h3>Elimina tutti i miei dati</h3>
      <p className="hint">Cancella agenda, piani, sessioni, note, appunti, materiali, prove e la chiave della trascrizione di
        questa famiglia. Restano l'account e le impostazioni dei profili.</p>
      {!eraseOpen ? (
        <button type="button" className="link-button" onClick={() => setEraseOpen(true)}>Elimina tutti i miei dati</button>
      ) : (
        <div className="notice" role="group" aria-labelledby="erase-title">
          <p id="erase-title"><strong>Non si può annullare.</strong> In un servizio ospitato possono restare copie di
            sicurezza per qualche giorno.</p>
          <div className="field">
            <label htmlFor="erase-word">Scrivi {ERASE_WORD} per confermare</label>
            <input id="erase-word" autoComplete="off" value={word} onChange={(e) => setWord(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="erase-password">Password dell'adulto per eliminare</label>
            <input id="erase-password" type="password" autoComplete="current-password" value={erasePassword}
              onChange={(e) => setErasePassword(e.target.value)} />
          </div>
          <div className="actions">
            <button type="button" className="danger" disabled={busy || word.trim().toUpperCase() !== ERASE_WORD || !erasePassword}
              onClick={() => void erase()}>Elimina definitivamente</button>
            <button type="button" className="secondary" onClick={() => setEraseOpen(false)}>Annulla</button>
          </div>
        </div>
      )}
      {msg && <p className={msg.ok ? "notice" : "error"} role="status">{msg.text}</p>}
    </section>
  );
}
