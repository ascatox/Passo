import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { DeletionImpact, DocumentsConsentView, MaterialItem, PageLink, SourceView } from "../api/types";
import { shrink } from "../lib/attachments";
import { expiryLabel, needsShrink } from "../lib/documents";
import { newKey } from "../lib/ids";
import { Announcer } from "./Announcer";

/** Messaggi per i controlli del caricamento (B15). Mai il contenuto del file. */
const UPLOAD_ERRORS: Record<string, string> = {
  NOT_IN_SYNTHETIC_CATALOG: "Questo file non è tra i materiali di prova.",
  CONSENT_REQUIRED: "Questo file non è tra i materiali di prova. Per caricare documenti veri serve il consenso di un "
    + "adulto: Profilo, «Documenti veri».",
  UNSUPPORTED_TYPE: "Tipo di file non ammesso o diverso da quello dichiarato. Sono ammessi PNG, JPEG e PDF.",
  TOO_LARGE: "Il file supera 10 MB.",
  SIZE_MISMATCH: "La dimensione del file non corrisponde: caricalo di nuovo.",
  HASH_MISMATCH: "Il file arrivato non è quello dichiarato: l'ho eliminato. Caricalo di nuovo.",
  UNREADABLE: "Il file è danneggiato o illeggibile: l'ho eliminato.",
  TOO_MANY_PAGES: "Il PDF ha più di 20 pagine.",
};

async function sha256(data: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function pagesLabel(s: SourceView): string {
  const printed = s.pages.map((p) => p.printedNumber).filter((n): n is number => n !== null);
  const range = printed.length ? ` · pagine stampate ${printed[0]}${printed.length > 1 ? `–${printed[printed.length - 1]}` : ""}` : "";
  const text = s.pages.length && s.pages.every((p) => p.textOrigin === "NONE")
    ? " · immagine senza testo: non si può cercare" : "";
  return `${s.pageCount === 1 ? "1 pagina" : `${s.pageCount} pagine`}${range}${text}`;
}

/** Materiali (B15, B19, RF09, RF11): caricamento verificato, pagine, eliminazione con impatto. */
export function SourcesScreen({ synthetic = true }: { synthetic?: boolean }) {
  const [sources, setSources] = useState<SourceView[] | null>(null);
  const [materials, setMaterials] = useState<MaterialItem[]>([]);
  const [documents, setDocuments] = useState<DocumentsConsentView | null>(null);
  const realOn = documents?.status === "ON";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [impact, setImpact] = useState<DeletionImpact | null>(null);
  const [viewer, setViewer] = useState<{ source: SourceView; link: PageLink } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      // In parallelo: l'elenco delle fonti non aspetta catalogo e stato dei documenti veri.
      const [all, mats, docs] = await Promise.all([api<SourceView[]>("/v1/sources"), api<MaterialItem[]>("/v1/materials"),
        api<DocumentsConsentView>("/v1/household/documents").catch(() => null)]);
      setSources(all);
      setMaterials(mats);
      setDocuments(docs);
    } catch {
      setError("Non riesco a leggere i materiali. Riprova quando c'è la rete.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (impact) document.getElementById("impact-title")?.focus();
  }, [impact]);

  async function upload(file: File) {
    setBusy(true);
    setError(null);
    try {
      // Documenti veri (Fase 7b): le foto si riducono e perdono EXIF e posizione già nel browser.
      const photo = realOn && needsShrink(file) ? await shrink(file, 2000) : null;
      const data = photo ? await photo.arrayBuffer() : await file.arrayBuffer();
      const mime = photo ? "image/jpeg" : file.type || "application/octet-stream";
      const label = (file.name || "Documento").replace(/\.[a-z0-9]+$/i, "").slice(0, 80) || "Documento";
      const ticket = await api<{ source: SourceView; uploadUrl: string | null }>("/v1/sources/uploads", {
        method: "POST", idempotencyKey: newKey(),
        body: { mime, size: data.byteLength, sha256: await sha256(data), label },
      });
      let source = ticket.source;
      if (ticket.uploadUrl) {
        const put = await fetch(ticket.uploadUrl, { method: "PUT", body: data });
        if (!put.ok) throw new ApiError(await put.json());
        source = await api<SourceView>(`/v1/sources/${source.id}/complete`, { method: "POST" });
      }
      setAnnounce(`Materiale caricato e verificato: ${source.label}.`);
      await load();
    } catch (err) {
      const code = err instanceof ApiError ? err.problem.code : null;
      setError(code && UPLOAD_ERRORS[code] ? UPLOAD_ERRORS[code] : "Caricamento non riuscito. Riprova.");
      await load();
    } finally {
      setBusy(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function askDelete(s: SourceView) {
    setError(null);
    try {
      setImpact(await api<DeletionImpact>(`/v1/sources/${s.id}?dryRun=true`, { method: "DELETE" }));
    } catch {
      setError("Non riesco a calcolare cosa verrebbe eliminato. Riprova.");
    }
  }

  async function confirmDelete() {
    if (!impact) return;
    try {
      await api<void>(`/v1/sources/${impact.sourceId}`, { method: "DELETE" });
    } catch {
      setError("Eliminazione non riuscita. Riprova.");
      return;
    }
    setAnnounce(`Eliminato: ${impact.label}.`);
    setImpact(null);
    setViewer(null);
    await load();
    document.getElementById("page-title")?.focus();
  }

  async function openPage(s: SourceView, page: number) {
    try {
      setViewer({ source: s, link: await api<PageLink>(`/v1/sources/${s.id}/pages/${page}/url`) });
      requestAnimationFrame(() => document.getElementById("viewer-title")?.focus());
    } catch {
      setError("Pagina non disponibile.");
    }
  }

  const visible = sources?.filter((s) => s.status !== "PENDING_UPLOAD") ?? [];
  return (
    <main className="sources" aria-labelledby="page-title">
      <h1 id="page-title" tabIndex={-1}>Materiali</h1>
      <Announcer message={announce} />
      <p className="hint">Le pagine che carichi qui servono agli indizi «dal tuo materiale» in Studio. Le scegli tu, per
        ogni esercizio. Puoi eliminarle quando vuoi: spariscono anche indizi e note che le citano.</p>
      {documents && (realOn ? (
        <p className="hint" data-testid="documents-state">Documenti veri accesi: foto e PDF della scuola si conservano
          per {documents.retentionDays} giorni, poi si cancellano da soli.</p>
      ) : (
        <p className="hint" data-testid="documents-state">Documenti veri spenti: si caricano solo i materiali di prova.
          Un adulto li può accendere in Profilo, «Documenti veri».</p>
      ))}
      {error && <p className="notice" role="alert">{error}</p>}

      <section className="card" aria-labelledby="upload-title">
        <h2 id="upload-title">Carica un materiale</h2>
        <div className="field">
          <label htmlFor="source-file">{realOn ? "Foto, PNG o PDF (fino a 10 MB e 20 pagine)"
            : "File PNG, JPEG o PDF (fino a 10 MB e 20 pagine)"}</label>
          <input id="source-file" ref={fileInput} type="file"
            accept={realOn ? "image/*,application/pdf" : "image/png,image/jpeg,application/pdf"}
            disabled={busy} onChange={(e) => e.target.files?.[0] && void upload(e.target.files[0])} />
        </div>
        {busy && <p role="status">Verifico il file…</p>}
        {synthetic && <details className="materials">
          <summary>Materiali di prova (sintetici)</summary>
          <p className="hint">{realOn ? "Per provare senza dati veri: scaricali e poi caricali qui sopra."
            : "Senza documenti veri si accettano solo questi file: scaricali e poi caricali qui sopra."}</p>
          <ul>
            {materials.map((m) => (
              <li key={m.materialId}><a href={m.fileUrl} download>{m.label}</a>
                <span className="hint"> · {m.subject ?? "—"} · {m.pages === 1 ? "1 pagina" : `${m.pages} pagine`}</span></li>
            ))}
          </ul>
        </details>}
        {!synthetic && !realOn && documents && (
          <p className="hint" data-testid="real-upload-off">Per caricare foto e PDF accendi «Documenti veri» in Profilo.</p>
        )}
      </section>

      {impact && (
        <section className="card danger" aria-labelledby="impact-title" data-testid="impact">
          <h2 id="impact-title" tabIndex={-1}>Eliminare «{impact.label}»?</h2>
          <p>Spariscono:</p>
          <ul>
            <li>{impact.pages === 1 ? "1 pagina" : `${impact.pages} pagine`} e {impact.excerpts} estratti per la ricerca</li>
            {impact.hintsRemoved > 0 && <li>{impact.hintsRemoved === 1 ? "1 indizio" : `${impact.hintsRemoved} indizi`} che la citano</li>}
            {impact.notesRemoved > 0 && <li>{impact.notesRemoved === 1 ? "1 nota salvata" : `${impact.notesRemoved} note salvate`} da un indizio</li>}
            {impact.summariesRemoved > 0 && <li>{impact.summariesRemoved === 1 ? "1 riepilogo" : `${impact.summariesRemoved} riepiloghi`} che contengono quelle note</li>}
            {impact.draftsRemoved > 0 && <li>{impact.draftsRemoved === 1 ? "1 bozza" : `${impact.draftsRemoved} bozze`} non confermate</li>}
            {impact.importsCancelled > 0 && <li>{impact.importsCancelled === 1 ? "1 import in corso" : `${impact.importsCancelled} import in corso`}</li>}
            {!!impact.oralQuotesRemoved && <li>{impact.oralQuotesRemoved === 1 ? "1 passo citato" : `${impact.oralQuotesRemoved} passi citati`} in «Ripeti con Passo»</li>}
          </ul>
          {impact.commitmentsKept > 0 && <p>Restano {impact.commitmentsKept === 1 ? "1 impegno già confermato" : `${impact.commitmentsKept} impegni già confermati`},
            con la nota «fonte eliminata».</p>}
          {impact.sessionsUnlinked > 0 && <p>Non sarà più tra i materiali di {impact.sessionsUnlinked === 1 ? "1 sessione" : `${impact.sessionsUnlinked} sessioni`}.</p>}
          <p className="hint">Non si può annullare. In un servizio ospitato potrebbero restare copie di sicurezza per qualche
            giorno; in questa prova locale non ce ne sono.</p>
          <div className="actions">
            <button type="button" className="primary" onClick={() => void confirmDelete()}>Elimina definitivamente</button>
            <button type="button" className="secondary" onClick={() => setImpact(null)}>Annulla</button>
          </div>
        </section>
      )}

      <section aria-labelledby="list-title">
        <h2 id="list-title">I tuoi materiali</h2>
        {sources === null ? <p>Carico…</p> : visible.length === 0 ? <p>Nessun materiale caricato.</p> : (
          <ul className="source-list">
            {visible.map((s) => (
              <li key={s.id} className="card source" data-testid="source">
                <h3>{s.label}</h3>
                {s.status === "REJECTED" ? (
                  <p className="notice">Rifiutato: {UPLOAD_ERRORS[s.rejectCode ?? ""] ?? "controllo non superato"}</p>
                ) : (
                  <>
                    <p className="hint">{s.subject ? `${s.subject} · ` : ""}{pagesLabel(s)}
                      {s.origin === "CATALOG" && " · dall'import"}
                      {s.real && ` · documento vero, ${expiryLabel(s.expiresAt)}`}</p>
                    <div className="actions">
                      {s.pages.map((p) => (
                        <button key={p.pageNumber} type="button" className="secondary small"
                          onClick={() => void openPage(s, p.pageNumber)}>
                          {p.printedNumber ? `Apri p. ${p.printedNumber}` : `Apri pagina ${p.pageNumber}`}
                        </button>
                      ))}
                    </div>
                  </>
                )}
                <button type="button" className="link-button" aria-label={`Elimina ${s.label}`}
                  onClick={() => void askDelete(s)}>Elimina</button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {viewer && <PageViewer source={viewer.source.label} link={viewer.link} onClose={() => setViewer(null)} />}
    </main>
  );
}

/** Pagina di una fonte: posizione nel file e numero stampato distinti (RF09). URL firmato, valido 60 s. */
export function PageViewer({ source, link, quote, onClose }: {
  source: string;
  link: PageLink;
  quote?: string;
  onClose: () => void;
}) {
  const where = `pagina ${link.pageNumber} del file${link.printedNumber ? `, pagina stampata ${link.printedNumber}` : ""}`;
  const parts = quote && link.text ? splitQuote(link.text, quote) : null;
  return (
    <section className="card viewer" aria-labelledby="viewer-title" data-testid="viewer">
      <h2 id="viewer-title" tabIndex={-1}>{source}</h2>
      <p className="hint">{where}</p>
      {link.mime.startsWith("image/") ? (
        <img src={link.url} alt={`Immagine della ${where}`} className="page-image" />
      ) : link.text ? (
        <p className="page-text" data-testid="page-text">
          {parts ? <>{parts[0]}<mark>{parts[1]}</mark>{parts[2]}</> : link.text}
        </p>
      ) : <p>Questa pagina non ha testo leggibile.</p>}
      <div className="actions">
        {link.mime === "application/pdf" && <a className="secondary button-link" href={link.url} target="_blank"
          rel="noreferrer">Apri il file alla {where.split(",")[0]}</a>}
        <button type="button" className="secondary" onClick={onClose}>Chiudi la pagina</button>
      </div>
    </section>
  );
}

function splitQuote(text: string, quote: string): [string, string, string] | null {
  const flat = text.replace(/\s+/g, " ");
  const q = quote.replace(/\s+/g, " ").trim();
  const i = flat.indexOf(q);
  return i < 0 ? null : [flat.slice(0, i), q, flat.slice(i + q.length)];
}
