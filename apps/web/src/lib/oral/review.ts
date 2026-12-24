/** Le parole del confronto (CR-004 O3). Mai numeri, voti o percentuali: solo frasi per lo studente. */
import type { Autonomy, OralComparison, OralResult, OralReviewItem, OralSessionView, OralStatus } from "../../api/types";

export const STATUS_WORD: Record<OralStatus, string> = {
  EXPOSED: "Spiegato",
  PARTIAL: "Da completare",
  CONTRAST: "Da controllare",
  NOT_MENTIONED: "Non ne hai parlato",
  TO_VERIFY: "Da verificare",
};

const REASON: Record<string, string> = {
  ALL_PRESENT: "Hai detto le cose principali.",
  MISSING_PARTS: "Manca una parte.",
  NAMES_ONLY: "Ho sentito i nomi, ma non che cosa è successo tra loro.",
  REVERSED_RELATION: "La pagina racconta le parti al contrario. Controlla.",
  NEGATED_RELATION: "La pagina afferma una cosa che hai negato. Controlla.",
  DIFFERENT_DATE: "La data non è quella della pagina. Controlla.",
  NOT_MENTIONED: "Non ne hai parlato. Non è un errore.",
  UNCLEAR_NAME: "Un nome non mi è chiaro: forse è stato capito male. Controlla il testo.",
  HEDGED: "Hai detto che non ne avevi la certezza.",
  AMBIGUOUS: "Non capisco bene il senso: preferisco non giudicare.",
  UNRESOLVED_TEXT: "C'è una parte del testo segnata come non chiara.",
  NO_VALID_QUOTE: "Non ho trovato con sicurezza la frase: non giudico.",
  NOT_COMPARABLE: "Di questo punto non riesco a ricavare che cosa confrontare.",
  SOURCE_CONFLICT: "Le tue fonti non dicono la stessa cosa: scegli quale usare.",
};

export function reasonText(r: Pick<OralResult, "reason" | "status" | "selfCorrected">): string {
  if (r.selfCorrected && r.status === "EXPOSED") return "Hai corretto tu la frase: conta la correzione.";
  return REASON[r.reason] ?? "Preferisco non giudicare.";
}

export const ENGINE_NOTE: Record<OralComparison["mode"], string> = {
  RULES: "Il confronto è fatto con regole semplici, può sbagliare.",
  LIVE: "Il confronto è fatto da un modello di intelligenza artificiale, può sbagliare.",
  REPLAY: "Confronto di prova: non è un risultato vero.",
};

/** I turni confermati dell'intera risposta: ciò che si manda al confronto. */
export function confirmedTurns(view: OralSessionView): { turnId: string; revision: number }[] {
  return view.turns.filter((t) => t.role === "STUDENT" && t.state === "CONFIRMED" && !t.conceptId)
    .sort((a, b) => a.ord - b.ord).map((t) => ({ turnId: t.id, revision: t.revision }));
}

/** Le frasi del riscontro breve, per un punto da riprendere. Non dicono la risposta. */
export const TODO_LINE: Record<OralStatus, string> = {
  EXPOSED: "spiegato",
  PARTIAL: "manca una parte.",
  CONTRAST: "la pagina dice una cosa diversa. Controlla.",
  NOT_MENTIONED: "non ne abbiamo ancora parlato.",
  TO_VERIFY: "non riesco a dirlo con certezza.",
};

/** «Prima volta» e «Dopo»: la risposta di dopo non cancella quella di prima. */
export function history(item: Pick<OralReviewItem, "first" | "after">): string | null {
  return item.after ? `Prima volta: ${STATUS_WORD[item.first].toLowerCase()}. Dopo: ${
    STATUS_WORD[item.after].toLowerCase()}.` : null;
}

/** CR-004 O5: con quale aiuto è arrivata la risposta. Da soli non si scrive niente. */
export function helpText(autonomy: Autonomy | null | undefined): string | null {
  if (autonomy === "ALLOWED_TOOLS") return "Con la mappa, che è tra i tuoi strumenti.";
  if (autonomy === "WITH_HINT") return "Con un indizio.";
  if (autonomy === "GUIDED") return "Dopo la soluzione: conta come esposizione guidata. Riprovalo un altro giorno con una domanda diversa.";
  if (autonomy === "UNKNOWN") return "Hai aperto un indizio: non so se l'hai usato.";
  return null;
}
