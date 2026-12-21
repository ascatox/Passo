// Fase 7a, difetto trovato in 6a con C5: una modifica in coda dietro un salvataggio in volo si perdeva se la
// pagina veniva chiusa o ricaricata in quel momento (il browser invia la richiesta keepalive già partita, non
// quella in coda). Alla chiusura le modifiche non ancora confermate dal server restano nella memoria della
// scheda (sessionStorage, come la sessione di accesso) e alla riapertura della bozza vengono reinviate.
// Si cancellano appena il server le conferma e all'uscita dall'account.
import type { Patch } from "./autosave";

const PREFIX = "passo.draftStash.";

export interface StashStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
  key(index: number): string | null;
  readonly length: number;
}

function storage(s?: StashStorage): StashStorage {
  return s ?? sessionStorage;
}

export function stashDraft(draftId: string, patch: Patch, s?: StashStorage): void {
  try {
    if (Object.keys(patch).length === 0) storage(s).removeItem(PREFIX + draftId);
    else storage(s).setItem(PREFIX + draftId, JSON.stringify(patch));
  } catch {
    // Memoria piena o non disponibile: resta il comportamento precedente (richiesta keepalive).
  }
}

export function stashedDraft(draftId: string, s?: StashStorage): Patch | null {
  try {
    const raw = storage(s).getItem(PREFIX + draftId);
    return raw ? (JSON.parse(raw) as Patch) : null;
  } catch {
    return null;
  }
}

export function clearDraft(draftId: string, s?: StashStorage): void {
  try {
    storage(s).removeItem(PREFIX + draftId);
  } catch {
    /* niente da fare */
  }
}

/** All'uscita dall'account: nessuna modifica di bozza resta sul dispositivo. */
export function clearAllDrafts(s?: StashStorage): void {
  try {
    const st = storage(s);
    const keys: string[] = [];
    for (let i = 0; i < st.length; i++) {
      const k = st.key(i);
      if (k?.startsWith(PREFIX)) keys.push(k);
    }
    keys.forEach((k) => st.removeItem(k));
  } catch {
    /* niente da fare */
  }
}
