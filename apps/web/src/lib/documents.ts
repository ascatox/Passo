/**
 * Fase 7b (decisione D6): documenti veri con consenso dell'adulto.
 *
 * La nota informativa ha una versione: il core accetta il consenso solo per quella in vigore. Se il server ne ha una
 * più nuova di quella scritta qui, l'app chiede di aggiornarsi invece di mostrare un testo vecchio.
 */

export const NOTICE_VERSION = "2026-12-26.1";

export const NOTICE: { title: string; text: string }[] = [
  { title: "Che cosa", text: "Foto del diario, pagine del libro e PDF della scuola che carichi in «Materiali» o alleghi in «Aggiungi»." },
  { title: "Prima di partire", text: "Le foto vengono ridotte e perdono i dati nascosti: posizione, data dello scatto, modello del dispositivo." },
  { title: "A chi vanno", text: "Per leggerle Passo le manda al modello Claude di Anthropic attraverso OpenRouter, solo su server che non conservano i dati (Zero Data Retention). Non servono ad addestrare modelli." },
  { title: "Dove restano e per quanto", text: "I documenti caricati in «Materiali» restano nell'archivio di Passo (Neon, Francoforte, Germania) per 30 giorni, poi si cancellano da soli insieme a indizi e note che li citano. Da quel momento Passo non può più aprirli; una copia tecnica può restare per qualche tempo nei sistemi di Neon. Gli allegati di «Aggiungi» non si conservano: resta solo quello che confermi in agenda." },
  { title: "Puoi cambiare idea", text: "Spegnendo l'interruttore i documenti veri si cancellano subito. «Elimina tutti i miei dati» cancella anche agenda, piani, sessioni e note." },
  { title: "Chi decide", text: "Un adulto della famiglia, con la sua password. Passo registra chi ha acconsentito, quando e a quale versione di questa nota." },
];

/** «si cancella da solo il 21 gennaio»: data in italiano, fuso di Roma. */
export function expiryLabel(expiresAt: string | null | undefined): string {
  if (!expiresAt) return "";
  const d = new Date(expiresAt);
  const day = new Intl.DateTimeFormat("it-IT", { day: "numeric", month: "long", timeZone: "Europe/Rome" }).format(d);
  return `si cancella da solo il ${day}`;
}

/** Foto da ridurre e ripulire nel browser prima del caricamento. I PNG (schermate, materiali di prova) partono come
 * sono: il server toglie comunque i loro blocchi di testo e di posizione. */
export function needsShrink(file: Pick<File, "type" | "name">): boolean {
  const lower = (file.name || "").toLowerCase();
  if (file.type === "application/pdf" || lower.endsWith(".pdf")) return false;
  if (file.type === "image/png" || lower.endsWith(".png")) return false;
  return file.type.startsWith("image/") || /\.(heic|heif|jpe?g|webp)$/.test(lower);
}

export const ERASE_WORD = "ELIMINA";
