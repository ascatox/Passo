/**
 * Allegati del pannello «Aggiungi» (CR-002 I3.4): foto del diario o della lavagna, screenshot del registro, PDF.
 *
 * Le immagini si ridisegnano nel browser in JPEG di al massimo 1600 px sul lato lungo: così le foto HEIC dell'iPad
 * diventano un formato che il server accetta, il peso scende sotto il limite e i metadati della foto (posizione GPS,
 * dispositivo) non partono. I PDF si inviano così come sono, entro 5 MB. Nulla viene conservato sul server.
 */

export const MAX_ATTACHMENTS = 6;
export const MAX_BYTES = 5 * 1024 * 1024;
const MAX_SIDE = 1600;

export type AttachmentKind = "IMAGE" | "PDF";

export interface Attachment {
  id: string;
  name: string;
  kind: AttachmentKind;
  mime: "image/jpeg" | "image/png" | "application/pdf";
  dataB64: string;
  previewUrl: string | null;
}

export type Rejection = { name: string; reason: string };

/** Che cosa si può allegare: immagini (anche HEIC dall'iPad) e PDF. Il server ricontrolla dal contenuto. */
export function classify(file: Pick<File, "type" | "name" | "size">): AttachmentKind | Rejection {
  const name = file.name || "file";
  const lower = name.toLowerCase();
  const pdf = file.type === "application/pdf" || lower.endsWith(".pdf");
  const image = file.type.startsWith("image/") || /\.(heic|heif|jpe?g|png|webp|gif)$/.test(lower);
  if (!pdf && !image) return { name, reason: "non è una foto né un PDF" };
  if (pdf && file.size > MAX_BYTES) return { name, reason: "è più grande di 5 MB" };
  if (image && file.size > 40 * 1024 * 1024) return { name, reason: "è troppo grande" };
  return pdf ? "PDF" : "IMAGE";
}

/** Quanti dei file scelti si possono ancora aggiungere. */
export function room(current: number, incoming: number): number {
  return Math.max(0, Math.min(incoming, MAX_ATTACHMENTS - current));
}

/** «2 foto e 1 PDF»: per il riepilogo dei messaggi e l'annuncio a lettore di schermo. */
export function attachmentSummary(kinds: AttachmentKind[]): string {
  const images = kinds.filter((k) => k === "IMAGE").length;
  const pdfs = kinds.length - images;
  const parts = [];
  if (images) parts.push(images === 1 ? "1 immagine" : `${images} immagini`);
  if (pdfs) parts.push(pdfs === 1 ? "1 PDF" : `${pdfs} PDF`);
  return parts.join(" e ");
}

/** Perché un allegato non è stato letto, in parole semplici. */
export function attachmentProblem(code: string | null | undefined): string {
  switch (code) {
    case "TOO_LARGE": return "è troppo grande";
    case "TOO_MANY_PAGES": return "ha più di 10 pagine";
    case "UNSUPPORTED_TYPE": return "non è una foto né un PDF valido";
    default: return "non si legge";
  }
}

function toBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("decode")); };
    img.src = url;
  });
}

export async function shrink(file: File, maxSide = MAX_SIDE): Promise<Blob> {
  const img = await loadImage(file); // Safari decodifica anche HEIC
  const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
  const w = Math.max(1, Math.round(img.naturalWidth * scale));
  const h = Math.max(1, Math.round(img.naturalHeight * scale));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("canvas");
  ctx.fillStyle = "#fff"; // gli screenshot con trasparenza restano leggibili
  ctx.fillRect(0, 0, w, h);
  ctx.drawImage(img, 0, 0, w, h);
  const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", 0.85));
  if (!blob) throw new Error("encode");
  return blob;
}

let seq = 0;

/** Prepara un file per l'invio. Un file che non si apre torna come rifiuto, senza fermare gli altri. */
export async function prepare(file: File): Promise<Attachment | Rejection> {
  const kind = classify(file);
  if (typeof kind !== "string") return kind;
  const name = file.name || (kind === "PDF" ? "documento.pdf" : "immagine");
  try {
    if (kind === "PDF") {
      return { id: `att-${++seq}`, name, kind, mime: "application/pdf", dataB64: toBase64(await file.arrayBuffer()), previewUrl: null };
    }
    const blob = await shrink(file);
    if (blob.size > MAX_BYTES) return { name, reason: "è troppo grande anche dopo averla ridotta" };
    return {
      id: `att-${++seq}`, name, kind, mime: "image/jpeg", dataB64: toBase64(await blob.arrayBuffer()),
      previewUrl: URL.createObjectURL(blob),
    };
  } catch {
    return { name, reason: "non si apre" };
  }
}

export function isRejection(x: Attachment | Rejection): x is Rejection {
  return "reason" in x;
}

/** Dettatura del browser, dove c'è (Safari su iPad, Chrome). */
export interface Dictation { start(): void; stop(): void; onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null; onend: (() => void) | null; onerror: ((e: { error?: string }) => void) | null; lang: string; continuous: boolean; interimResults: boolean }

export function dictationSupported(): (new () => Dictation) | null {
  const w = window as unknown as { SpeechRecognition?: new () => Dictation; webkitSpeechRecognition?: new () => Dictation };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}
