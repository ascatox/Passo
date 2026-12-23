import { useEffect, useId, useRef, useState } from "react";
import { ApiError, api } from "../api/client";
import type { HouseholdCreate, Me } from "../api/types";

/**
 * Primo accesso dell'adulto invitato (uscita dalla simulazione): crea la famiglia vera con un profilo studente.
 * Solo nome della famiglia e uno pseudonimo: niente nomi completi obbligatori, nessuna diagnosi (RF01), nessun
 * dato di esempio.
 */
export function HouseholdSetup({ onCreated }: { onCreated: (me: Me) => void }) {
  const id = useId();
  const [label, setLabel] = useState("");
  const [alias, setAlias] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const first = useRef<HTMLInputElement>(null);

  useEffect(() => { first.current?.focus(); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    const body: HouseholdCreate = { householdLabel: label.trim(), studentAlias: alias.trim() };
    if (!body.householdLabel || !body.studentAlias) {
      setError("Scrivi il nome della famiglia e come chiamare lo studente.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onCreated(await api<Me>("/v1/household", { method: "POST", body }));
    } catch (err) {
      if (err instanceof ApiError && err.problem.code === "HOUSEHOLD_EXISTS") {
        setError("Questo account ha già una famiglia. Ricarica la pagina per entrare.");
      } else if (err instanceof ApiError && err.status === 403) {
        setError("Questo account non è invitato a creare una famiglia.");
      } else {
        setError("Non sono riuscito a creare la famiglia. Riprova tra poco.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="import" aria-labelledby="page-title">
      <h1 id="page-title" tabIndex={-1}>Crea la tua famiglia</h1>
      <p>È il primo accesso con questo account. Dai un nome alla famiglia e scegli come chiamare lo studente: si
        parte senza esempi, con l&apos;agenda vuota.</p>
      <form onSubmit={submit} noValidate data-testid="household-setup">
        <div className="field">
          <label htmlFor={`${id}-label`}>Nome della famiglia</label>
          <input id={`${id}-label`} ref={first} value={label} maxLength={60} autoComplete="off"
            onChange={(e) => setLabel(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor={`${id}-alias`}>Come chiamiamo lo studente?</label>
          <input id={`${id}-alias`} value={alias} maxLength={40} autoComplete="off"
            aria-describedby={`${id}-alias-hint`} onChange={(e) => setAlias(e.target.value)} />
          <p className="hint" id={`${id}-alias-hint`}>Basta un nome o un soprannome. Si può cambiare dopo.</p>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" className="primary" disabled={busy}>{busy ? "Creo…" : "Crea la famiglia"}</button>
      </form>
    </main>
  );
}
