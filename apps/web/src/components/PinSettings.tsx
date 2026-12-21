import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { PinResetResult, StudentProfile } from "../api/types";
import { lockAll, markUnlocked } from "../lib/pinLock";

const PIN_RE = /^[0-9]{4,6}$/;

/**
 * Fase 7a · PIN del dispositivo condiviso (architettura v0.2 §3.12). Lo imposta lo studente; serve per aprire
 * note private e domande. Chi lo dimentica può toglierlo solo cancellando quelle note.
 */
export function PinSettings({ profile, onSaved }: { profile: StudentProfile; onSaved: (p: StudentProfile) => void }) {
  const hasPin = !!profile.hasPin;
  const [current, setCurrent] = useState("");
  const [pin, setPin] = useState("");
  const [again, setAgain] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [forgot, setForgot] = useState(false);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    onSaved(await api<StudentProfile>(`/v1/profiles/${profile.id}`));
  }

  function failure(err: unknown): string {
    if (err instanceof ApiError && err.problem.code === "PIN_WRONG") return "Il PIN attuale non è corretto.";
    if (err instanceof ApiError && err.problem.code === "PIN_LOCKED") {
      return `Troppi tentativi. Riprova tra ${err.problem.retryAfterMinutes ?? 15} minuti.`;
    }
    return "Non riesco a salvare il PIN. Riprova.";
  }

  async function save(remove: boolean) {
    if (busy) return;
    if (!remove && (!PIN_RE.test(pin) || pin !== again)) {
      setMsg({ ok: false, text: !PIN_RE.test(pin) ? "Il PIN ha da 4 a 6 cifre." : "I due PIN non coincidono." });
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      await api(`/v1/profiles/${profile.id}/pin`, {
        method: "PUT", body: { pin: remove ? null : pin, currentPin: hasPin ? current : null },
      });
      if (!remove) markUnlocked(profile.id, Date.now() + 10 * 60_000); // chi l'ha appena scelto lo conosce
      setCurrent("");
      setPin("");
      setAgain("");
      await refresh();
      setMsg({ ok: true, text: remove ? "PIN tolto: note private e domande sono aperte."
        : "PIN salvato. Note private e domande si aprono con questo PIN." });
    } catch (err) {
      setMsg({ ok: false, text: failure(err) });
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    if (busy) return;
    setBusy(true);
    try {
      const r = await api<PinResetResult>(`/v1/profiles/${profile.id}/pin/reset`, {
        method: "POST", body: { deletePrivateNotes: true },
      });
      lockAll();
      setForgot(false);
      await refresh();
      setMsg({ ok: true, text: r.deletedNotes === 1 ? "PIN tolto e 1 nota cancellata."
        : `PIN tolto e ${r.deletedNotes} note cancellate.` });
    } catch {
      setMsg({ ok: false, text: "Non riesco a togliere il PIN. Riprova." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="pin-title">
      <h2 id="pin-title">PIN per le note private</h2>
      <p className="hint">Se l'iPad è condiviso, il PIN tiene per te le note private e le domande. Restano aperte per
        10 minuti dopo averlo inserito.</p>
      <p>{hasPin ? "Il PIN è attivo." : "Nessun PIN: chi usa questo account vede note private e domande."}</p>
      {hasPin && (
        <div className="field">
          <label htmlFor="pin-current">PIN attuale</label>
          <input id="pin-current" type="password" inputMode="numeric" autoComplete="off" maxLength={6}
            value={current} onChange={(e) => setCurrent(e.target.value.replace(/\D/g, ""))} />
        </div>
      )}
      <div className="row">
        <div className="field">
          <label htmlFor="pin-new">{hasPin ? "Nuovo PIN" : "PIN"} (da 4 a 6 cifre)</label>
          <input id="pin-new" type="password" inputMode="numeric" autoComplete="new-password" maxLength={6}
            value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
        </div>
        <div className="field">
          <label htmlFor="pin-again">Ripeti il PIN</label>
          <input id="pin-again" type="password" inputMode="numeric" autoComplete="new-password" maxLength={6}
            value={again} onChange={(e) => setAgain(e.target.value.replace(/\D/g, ""))} />
        </div>
      </div>
      <div className="actions">
        <button type="button" className="primary" disabled={busy} onClick={() => void save(false)}>
          {hasPin ? "Cambia il PIN" : "Imposta il PIN"}</button>
        {hasPin && (
          <button type="button" className="secondary" disabled={busy || current.length < 4}
            onClick={() => void save(true)}>Togli il PIN</button>
        )}
      </div>
      {hasPin && !forgot && (
        <button type="button" className="link-button" onClick={() => setForgot(true)}>Ho dimenticato il PIN</button>
      )}
      {hasPin && forgot && (
        <div className="notice" role="group" aria-labelledby="forgot-title">
          <p id="forgot-title"><strong>Togliere il PIN senza conoscerlo cancella tutte le note private e le domande
            di questo profilo.</strong> Non si possono recuperare. I riepiloghi già mostrati non cambiano.</p>
          <div className="actions">
            <button type="button" className="danger" disabled={busy} onClick={() => void reset()}>
              Cancella le note e togli il PIN</button>
            <button type="button" className="secondary" onClick={() => setForgot(false)}>Annulla</button>
          </div>
        </div>
      )}
      {msg && <p className={msg.ok ? "notice" : "error"} role="status">{msg.text}</p>}
    </section>
  );
}
