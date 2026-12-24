/**
 * Uscita da Studio mentre c'è una prova a metà. La schermata orale si registra qui; la navigazione chiede il permesso.
 * Se la risposta è no, la schermata mostra la domanda e, se si conferma l'uscita, chiama `proceed`.
 */
export interface LeaveGuard {
  /** true: si può uscire subito. */
  ask(proceed: () => void): boolean;
  /** Un pannello copre la schermata: il microfono si spegne. */
  covered(): void;
}

let current: LeaveGuard | null = null;

export function setLeaveGuard(guard: LeaveGuard): () => void {
  current = guard;
  return () => {
    if (current === guard) current = null;
  };
}

export const mayLeave = (proceed: () => void): boolean => current?.ask(proceed) ?? true;
export const screenCovered = (): void => current?.covered();
