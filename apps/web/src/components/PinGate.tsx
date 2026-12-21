import { type ReactNode, useId, useState } from "react";
import { unlock, usePinOpen } from "../lib/pinLock";

/**
 * Fase 7a · note private e domande dietro il PIN dello studente (architettura v0.2 §3.12). Senza PIN impostato
 * mostra subito il contenuto. Il PIN lo verifica il core; aperto per 10 minuti.
 */
export function PinGate({ profileId, hasPin, what, children }: {
  profileId: string;
  hasPin: boolean;
  what: string;
  children: ReactNode;
}) {
  const open = usePinOpen(profileId, hasPin);
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const id = useId();
  if (open) return <>{children}</>;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    const problem = await unlock(profileId, pin);
    setBusy(false);
    setPin("");
    setError(problem);
  }

  return (
    <form className="pin-gate" onSubmit={(e) => void submit(e)} data-testid="pin-gate">
      <p><strong>{what}</strong> sono protette dal PIN dello studente.</p>
      <div className="field">
        <label htmlFor={`${id}-pin`}>PIN</label>
        <input id={`${id}-pin`} type="password" inputMode="numeric" autoComplete="off" pattern="[0-9]{4,6}"
          maxLength={6} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
          aria-describedby={error ? `${id}-err` : undefined} aria-invalid={error ? true : undefined} />
      </div>
      {error && <p className="error" id={`${id}-err`} role="alert">{error}</p>}
      <button type="submit" className="secondary small" disabled={busy || pin.length < 4}>Apri</button>
    </form>
  );
}
