import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { CaptureItem, CaptureView, Commitment, DraftKind, Due, Features } from "../api/types";
import { shortName } from "../lib/activity";
import {
  addedSentence, confirmLabel, deferredNote, detail, headline, isChange, isNew, pagesText, moveRange, outcomeText, reasonText, toClarify, whenLabel,
} from "../lib/capture";
import {
  attachmentProblem, attachmentSummary, dictationSupported, isRejection, MAX_ATTACHMENTS, prepare, room,
  type Attachment, type Dictation,
} from "../lib/attachments";
import { newKey } from "../lib/ids";
import { KIND_LABEL } from "../lib/italian";
import { ActivityForm } from "./ActivityForm";
import { Announcer } from "./Announcer";

/** Esempi sintetici, solo nell'ambiente demo (CR-002): le frasi che il replay conosce. */
const EXAMPLES = [
  "Domani ho matematica esercizi 315, 321 e 326 pagina 801, mercoledì verifica di fisica sulla dinamica e venerdì " +
    "interrogazione di storia su Augusto.",
  "Fisica. Martedì 15 dicembre verifica sui tre principi della dinamica. Ripassare le pagine 125–148. Per gli " +
    "esercizi 31 e 32 vi comunicherò la scadenza.",
  "La prof ha spostato la verifica di chimica a giovedì.",
];

const KEY = "passo.capture";
const CLOCK_KEY = "passo.captureClock"; // solo prova ed e2e: istante di riferimento per le date relative

interface Stored { captureId: string | null; text: string; mode?: "text" | "manual" }

function load(userId: string): Stored {
  try {
    return { captureId: null, text: "", ...JSON.parse(sessionStorage.getItem(`${KEY}.${userId}`) ?? "{}") };
  } catch {
    return { captureId: null, text: "" };
  }
}

let featuresCache: Promise<Features> | null = null;

/** Esempi e prove solo nella demo; se il server non risponde, nessun esempio. */
function features(): Promise<Features> {
  featuresCache ??= api<Features>("/v1/features").catch(() => {
    featuresCache = null;
    return { demo: false, capture: "OFF" as const };
  });
  return featuresCache;
}

function store(userId: string, s: Stored) {
  sessionStorage.setItem(`${KEY}.${userId}`, JSON.stringify(s));
}

/** Allegati in attesa di invio: restano se il pannello si chiude e si riapre (non in sessionStorage: troppo grandi). */
const pendingFiles = new Map<string, Attachment[]>();

const FOCUSABLE = "button:not([disabled]), [href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex='-1'])";

/**
 * «+ Aggiungi» (CR-001): un solo campo, un riepilogo compatto, una conferma. Si apre sopra la schermata corrente
 * (Oggi, Agenda, Studio, Materiali) senza smontarla: lo studio in corso resta com'era. Testo e proposta restano nel
 * dispositivo e sul server: chiudere e riaprire non perde nulla.
 */
export function CapturePanel({ userId, synthetic, onClose, onApplied, onDetailed, onAgenda, onToday }: {
  userId: string;
  /** Famiglia di prova: solo qui esempi e interpretazione simulata (replay). */
  synthetic: boolean;
  onClose: () => void;
  onApplied: () => void;
  onDetailed: () => void;
  onAgenda: () => void;
  onToday: () => void;
}) {
  const initial = useRef(load(userId));
  const [text, setText] = useState(initial.current.text);
  const [captureId, setCaptureId] = useState<string | null>(initial.current.captureId);
  const [view, setView] = useState<CaptureView | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [mode, setMode] = useState<"text" | "manual">(initial.current.mode ?? "text");
  const [added, setAdded] = useState<Commitment | null>(null);
  const [demo, setDemo] = useState(false);
  const [captureMode, setCaptureMode] = useState<Features["capture"] | null>(null);
  const [files, setFiles] = useState<Attachment[]>(() => pendingFiles.get(userId) ?? []);
  const [listening, setListening] = useState(false);
  const recognizer = useRef<Dictation | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const confirmKey = useRef<{ revision: number; key: string } | null>(null);
  const dialog = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);

  useEffect(() => store(userId, { captureId, text, mode }), [userId, captureId, text, mode]);
  useEffect(() => { pendingFiles.set(userId, files); }, [userId, files]);
  useEffect(() => () => recognizer.current?.stop(), []);

  const live = captureMode === "LIVE";
  const Speech = typeof window !== "undefined" ? dictationSupported() : null;

  async function addFiles(list: File[]) {
    if (!list.length) return;
    const n = room(files.length, list.length);
    const skipped = list.length - n;
    setAnnounce("Preparo gli allegati.");
    const results = await Promise.all(list.slice(0, n).map(prepare));
    const ok = results.filter((r): r is Attachment => !isRejection(r));
    const bad = results.filter(isRejection);
    setFiles((f) => [...f, ...ok].slice(0, MAX_ATTACHMENTS));
    const problems = bad.map((b) => `«${b.name}» ${b.reason}`);
    if (skipped) problems.push(`al massimo ${MAX_ATTACHMENTS} allegati per messaggio`);
    setError(problems.length ? `Non ho aggiunto: ${problems.join("; ")}.` : null);
    if (ok.length) setAnnounce(`Aggiunt${ok.length === 1 ? "o" : "i"} ${attachmentSummary(ok.map((a) => a.kind))}.`);
  }

  function removeFile(a: Attachment) {
    if (a.previewUrl) URL.revokeObjectURL(a.previewUrl);
    setFiles((f) => f.filter((x) => x.id !== a.id));
    setAnnounce(`Tolto «${a.name}».`);
    requestAnimationFrame(() => field.current?.focus());
  }

  function clearFiles() {
    files.forEach((a) => a.previewUrl && URL.revokeObjectURL(a.previewUrl));
    setFiles([]);
  }

  function dictate() {
    if (!Speech) return;
    if (listening) {
      recognizer.current?.stop();
      return;
    }
    const r = new Speech();
    r.lang = "it-IT";
    r.continuous = false;
    r.interimResults = false;
    r.onresult = (e) => {
      const said = Array.from(e.results).map((x) => x[0].transcript).join(" ").trim();
      if (said) setText((t) => (t.trim() ? `${t.trimEnd()} ${said}` : said));
    };
    r.onend = () => { setListening(false); setAnnounce("Dettatura finita."); field.current?.focus(); };
    r.onerror = (e) => {
      setListening(false);
      setError(e?.error === "not-allowed" || e?.error === "service-not-allowed"
        ? "Il microfono non è permesso: scrivi il testo, oppure consenti il microfono nelle impostazioni del browser."
        : "La dettatura non è disponibile ora: scrivi o usa il microfono della tastiera.");
    };
    recognizer.current = r;
    setListening(true);
    setAnnounce("Ti ascolto.");
    r.start();
  }

  useEffect(() => {
    let live = true;
    void features().then((f) => {
      if (!live) return;
      // In una famiglia vera niente esempi né replay: il replay capisce solo le frasi sintetiche.
      const mode = f.capture === "REPLAY" && !synthetic ? "OFF" : f.capture;
      setDemo(f.demo && synthetic);
      setCaptureMode(mode);
      // Senza interpretazione del testo il pannello apre direttamente l'inserimento manuale (CR-002).
      if (mode === "OFF" && !initial.current.captureId && !initial.current.text) setMode("manual");
    });
    return () => { live = false; };
  }, [synthetic]);

  function manual() {
    setMode("manual");
    setAdded(null);
    setError(null);
  }

  function backToText() {
    setMode("text");
    setAdded(null);
    requestAnimationFrame(() => field.current?.focus());
  }

  const show = useCallback((v: CaptureView, say?: string) => {
    setView(v);
    setCaptureId(v.id);
    setSelected(new Set(v.selectedIds));
    if (say) setAnnounce(say);
  }, []);

  // Ripresa dopo chiusura o ricarica.
  useEffect(() => {
    if (!captureId) return;
    api<CaptureView>(`/v1/captures/${captureId}`).then((v) => {
      if (v.state === "CANCELLED") {
        setCaptureId(null);
        return;
      }
      show(v);
    }).catch(() => setCaptureId(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    field.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "Tab" && dialog.current) {
        const els = Array.from(dialog.current.querySelectorAll<HTMLElement>(FOCUSABLE));
        if (!els.length) return;
        const first = els[0];
        const last = els[els.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function run(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      if (err instanceof ApiError && (err.problem.code === "CAPTURE_STALE" || err.problem.code === "CAPTURE_CLOSED")
        && captureId) {
        const v = await api<CaptureView>(`/v1/captures/${captureId}`).catch(() => null);
        if (v) show(v);
        setError(err.problem.code === "CAPTURE_STALE"
          ? "La proposta è cambiata in un'altra scheda: controlla e conferma di nuovo."
          : "Questa proposta è già chiusa.");
      } else if (err instanceof ApiError && err.problem.code === "CONSENT_REQUIRED") {
        // Fase 7b: foto e PDF veri partono verso il modello solo con il consenso dell'adulto.
        setError("Per leggere foto e PDF serve il consenso di un adulto: Profilo, «Documenti veri». Il testo si può "
          + "inviare anche senza allegati.");
      } else if (err instanceof ApiError && err.status === 404) {
        setCaptureId(null);
        setView(null);
        setError("Questa proposta non è più disponibile. Il testo è ancora qui: puoi inviarlo di nuovo.");
      } else {
        setError("Connessione non riuscita. Il testo è ancora qui: riprova tra poco.");
      }
    } finally {
      setBusy(false);
    }
  }

  const send = () => run(async () => {
    const t = text.trim();
    const sending = live ? files : [];
    if (!t && !sending.length) {
      setError(live ? "Scrivi prima cosa devi fare o allega una foto." : "Scrivi prima cosa devi fare.");
      field.current?.focus();
      return;
    }
    setAnnounce(sending.length ? "Sto leggendo il messaggio e gli allegati." : "Sto leggendo il messaggio.");
    const body: Record<string, unknown> = {};
    if (t) body.text = t;
    if (sending.length) body.attachments = sending.map((a) => ({ mime: a.mime, dataB64: a.dataB64 }));
    let v: CaptureView;
    if (view && view.state === "REVIEW") {
      v = await api<CaptureView>(`/v1/captures/${view.id}/messages`, {
        method: "POST", body: { revision: view.revision, ...body },
      });
    } else {
      const clock = sessionStorage.getItem(CLOCK_KEY);
      v = await api<CaptureView>("/v1/captures", { method: "POST", body: clock ? { ...body, referenceAt: clock } : body });
    }
    const last = v.messages[v.messages.length - 1];
    if (last?.status === "DONE") { // testo e allegati si svuotano solo se il messaggio è stato letto
      setText("");
      clearFiles();
    }
    show(v, last?.status === "DONE" ? headline(v) || "Proposta aggiornata." : "Non sono riuscito a leggere il messaggio.");
  });

  const retry = () => run(async () => {
    if (!view) return;
    if (last?.attachments.length) { // i file non restano sul server: si rimandano dal dispositivo
      await send();
      return;
    }
    const v = await api<CaptureView>(`/v1/captures/${view.id}/retry`, { method: "POST", body: { revision: view.revision } });
    if (v.messages[v.messages.length - 1]?.status === "DONE") setText("");
    show(v, headline(v));
  });

  const saveNote = () => run(async () => {
    let id = view?.id;
    if (!id) {
      const t = text.trim();
      if (!t) return;
      const clock = sessionStorage.getItem(CLOCK_KEY);
      id = (await api<CaptureView>("/v1/captures", { method: "POST", body: clock ? { text: t, referenceAt: clock } : { text: t } })).id;
    }
    const v = await api<CaptureView>(`/v1/captures/${id}/note`, { method: "POST" });
    setText("");
    show(v, "Salvato come appunto.");
  });

  const answer = (choice: string) => run(async () => {
    if (!view?.question) return;
    const v = await api<CaptureView>(`/v1/captures/${view.id}/answer`, {
      method: "POST", body: { revision: view.revision, questionId: view.question.id, choice },
    });
    show(v, v.question ? v.question.text : "Risposta registrata.");
  });

  const patch = (it: CaptureItem, body: Record<string, unknown>) => run(async () => {
    if (!view) return;
    const v = await api<CaptureView>(`/v1/captures/${view.id}/items/${it.id}`, {
      method: "PATCH", body: { revision: view.revision, ...body },
    });
    setEditing(null);
    show(v, "Riga corretta.");
  });

  const remove = (it: CaptureItem) => run(async () => {
    if (!view) return;
    const v = await api<CaptureView>(`/v1/captures/${view.id}/items/${it.id}/remove`, {
      method: "POST", body: { revision: view.revision },
    });
    setEditing(null);
    show(v, "Riga tolta dalla proposta.");
  });

  const confirm = () => run(async () => {
    if (!view) return;
    if (confirmKey.current?.revision !== view.revision) confirmKey.current = { revision: view.revision, key: newKey() };
    const v = await api<CaptureView>(`/v1/captures/${view.id}/confirm`, {
      method: "POST", idempotencyKey: confirmKey.current.key,
      body: { revision: view.revision, selectedIds: view.items.filter((i) => selected.has(i.id)).map((i) => i.id) },
    });
    show(v, v.outcome ? outcomeText(v.outcome) : "Fatto.");
    onApplied();
  });

  const cancel = () => run(async () => {
    if (view && view.state === "REVIEW") await api<CaptureView>(`/v1/captures/${view.id}/cancel`, { method: "POST" });
    reset();
    setAnnounce("Proposta annullata. L'agenda non è cambiata.");
  });

  function reset() {
    setView(null);
    setCaptureId(null);
    setSelected(new Set());
    setEditing(null);
    setError(null);
    confirmKey.current = null;
    requestAnimationFrame(() => field.current?.focus());
  }

  const toggle = (id: string) => setSelected((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    return n;
  });

  const last = view?.messages[view.messages.length - 1];
  const failed = last && (last.status === "FAILED" || last.status === "UNHANDLED") ? last : null;
  const review = view?.state === "REVIEW";
  const label = view && review ? confirmLabel(view, selected) : null;

  return (
    <div className="capture-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="capture-panel" role="dialog" aria-modal="true" aria-labelledby="capture-title" ref={dialog}
        data-testid="capture-panel">
        <div className="capture-head">
          <h2 id="capture-title">Aggiungi</h2>
          <button type="button" className="secondary small" onClick={onClose}>Chiudi</button>
        </div>
        <Announcer message={announce} />

        {mode === "manual" && added && (
          <div className="capture-done" data-testid="activity-added">
            <p className="capture-big" role="status">Ho aggiunto «{shortName(added)}» alla tua agenda.</p>
            <div className="actions">
              <button type="button" className="primary" onClick={() => { setAdded(null); onToday(); }}>Organizza il pomeriggio</button>
              <button type="button" className="secondary" onClick={() => { setAdded(null); onAgenda(); }}>Apri agenda</button>
              <button type="button" className="link-button" onClick={() => setAdded(null)}>Aggiungi altro</button>
            </div>
          </div>
        )}

        {mode === "manual" && !added && (
          <section aria-label="Inserisci manualmente" className="capture-manual">
            <p className="hint">Scrivi materia, tipo, cosa fare e quando. Il resto è facoltativo.</p>
            {captureMode === "OFF" && (
              <p className="hint" data-testid="capture-off">La lettura automatica del testo non è attiva: inserisci qui i compiti.</p>
            )}
            <ActivityForm storageKey={`passo.manual.${userId}`}
              cancelLabel={captureMode === "OFF" ? "Chiudi" : "Scrivi liberamente"}
              onCancel={captureMode === "OFF" ? onClose : backToText}
              onSaved={(c) => {
                setAdded(c);
                setAnnounce(`Ho aggiunto ${shortName(c)} alla tua agenda.`);
                onApplied();
              }} />
          </section>
        )}

        {mode === "text" && view?.state === "APPLIED" && view.outcome && (
          <div className="capture-done" data-testid="capture-outcome">
            <p className="capture-big" role="status">{addedSentence(view.outcome) ?? outcomeText(view.outcome)}</p>
            {addedSentence(view.outcome) && <p className="hint">{outcomeText(view.outcome)}</p>}
            <div className="actions">
              <button type="button" className="primary" onClick={() => { reset(); onToday(); }}>Organizza il pomeriggio</button>
              <button type="button" className="secondary" onClick={() => { reset(); onAgenda(); }}>Apri agenda</button>
              <button type="button" className="link-button" onClick={reset}>Aggiungi altro</button>
            </div>
          </div>
        )}

        {mode === "text" && view?.state === "NOTE" && (
          <div className="capture-done">
            <p className="capture-big" role="status">Salvato come appunto.</p>
            <p className="hint">Lo trovi in Agenda, sotto Appunti. Non entra nel piano di studio.</p>
            <div className="actions">
              <button type="button" className="secondary" onClick={reset}>Aggiungi altro</button>
            </div>
          </div>
        )}

        {mode === "text" && review && view && (
          <section aria-label="Riepilogo" className="capture-review">
            {view.items.length > 0 && <p className="capture-big" data-testid="capture-headline">{headline(view)}</p>}
            {view.question && (
              <div className="capture-question" role="group" aria-labelledby="capture-q" data-testid="capture-question">
                <p id="capture-q"><strong>{view.question.text}</strong></p>
                <div className="actions">
                  {view.question.choices.map((c) => (
                    <button key={c.id} type="button" className="secondary" disabled={busy} onClick={() => answer(c.id)}>
                      {c.label}{c.detail && <span className="choice-detail"> · {c.detail}</span>}
                    </button>
                  ))}
                  <button type="button" className="link-button" disabled={busy} onClick={() => answer("LATER")}>
                    Lo chiarisco dopo
                  </button>
                </div>
                {view.questionsLeft > 0 && <p className="hint">Poi {view.questionsLeft === 1 ? "un'altra domanda" : `altre ${view.questionsLeft} domande`}.</p>}
              </div>
            )}
            <Rows view={view} selected={selected} onToggle={toggle} editing={editing} onEdit={setEditing}
              onPatch={patch} onRemove={remove} busy={busy} />
            {view.notices.map((n) => <p key={n} className="notice">{n}</p>)}
            {failed && (
              <div className="issue" role="alert" data-testid="capture-failed">
                {failed.status === "UNHANDLED"
                  ? <p>{demo
                    ? "Nella demo capisco solo le frasi di esempio."
                    : "Non sono riuscito a capire il testo."} Il testo non è perso: puoi inserire l&apos;attività a mano o salvarlo come appunto.</p>
                  : failed.attachments.length > 0 && !failed.text && failed.attachments.every((a) => a.status === "REJECTED")
                    ? <p>Non riesco a leggere {failed.attachments.length === 1 ? "l'allegato" : "gli allegati"}: {attachmentProblem(failed.errorCode)}. Prova con una foto nitida o un PDF più corto.</p>
                    : <p>Non sono riuscito a leggere il messaggio{failed.errorCode === "TIMEOUT" ? " in tempo" : ""}. {failed.attachments.length ? "Testo e allegati non sono persi." : "Il testo non è perso."}</p>}
                <div className="actions">
                  {failed.status === "FAILED" && (!failed.attachments.length || files.length > 0) &&
                    <button type="button" className="secondary" disabled={busy} onClick={retry}>Riprova</button>}
                  <button type="button" className="secondary" onClick={manual}>Inserisci manualmente</button>
                  {failed.text && <button type="button" className="secondary" disabled={busy} onClick={saveNote}>Salva come appunto</button>}
                </div>
              </div>
            )}
            {view.messages.length > 0 && (
              <details className="capture-original">
                <summary>Testo originale</summary>
                <ol>{view.messages.map((m) => (
                  <li key={m.seq}>
                    {m.text}
                    {m.attachments.length > 0 && (
                      <span className="hint"> {m.text ? "· " : ""}Allegati: {attachmentSummary(m.attachments.map((a) => a.kind))}
                        {m.attachments.some((a) => a.status === "UNREADABLE" || a.status === "REJECTED") &&
                          ` (${m.attachments.map((a, i) => (a.status === "UNREADABLE" || a.status === "REJECTED")
                            ? `n. ${i + 1}: ${a.status === "REJECTED" ? attachmentProblem(a.errorCode) : "non si legge"}` : null)
                            .filter(Boolean).join(", ")})`}
                      </span>
                    )}
                  </li>
                ))}</ol>
              </details>
            )}
          </section>
        )}

        {mode === "text" && (!view || review) && (
          <div className="capture-input">
            <label htmlFor="capture-text" className="capture-label">
              {view?.items.length ? "Continua a scrivere o correggi" : "Cosa devi fare per scuola?"}
            </label>
            <textarea id="capture-text" ref={field} rows={view?.items.length ? 2 : 4} value={text}
              aria-describedby="capture-help" onChange={(e) => setText(e.target.value)}
              onPaste={(e) => {
                if (!live) return;
                const pasted = Array.from(e.clipboardData.files).filter((f) => f.type.startsWith("image/") || f.type === "application/pdf");
                if (pasted.length) { e.preventDefault(); void addFiles(pasted); }
              }}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void send(); } }} />
            <p id="capture-help" className="hint">
              {view?.items.length ? "Per esempio: «anzi, storia è giovedì»."
                : live ? "Scrivi, incolla dal registro o da WhatsApp, oppure allega una foto del diario o della lavagna."
                  : "Scrivi o incolla anche più materie insieme. Per dettare usa il microfono della tastiera."}
            </p>
            {files.length > 0 && (
              <ul className="capture-files" aria-label="Allegati" data-testid="capture-files">
                {files.map((a) => (
                  <li key={a.id}>
                    {a.previewUrl ? <img src={a.previewUrl} alt="" /> : <span className="capture-file-icon" aria-hidden="true">PDF</span>}
                    <span className="capture-file-name">{a.name}</span>
                    <button type="button" className="link-button" onClick={() => removeFile(a)} aria-label={`Rimuovi ${a.name}`}>Rimuovi</button>
                  </li>
                ))}
              </ul>
            )}
            {(live || (Speech && !demo)) && (
              <div className="capture-tools">
                {live && (
                  <>
                    <input ref={picker} type="file" accept="image/*,application/pdf" multiple hidden
                      data-testid="capture-file-input"
                      onChange={(e) => { const l = Array.from(e.target.files ?? []); e.target.value = ""; void addFiles(l); }} />
                    <button type="button" className="secondary small" disabled={busy || files.length >= MAX_ATTACHMENTS}
                      onClick={() => picker.current?.click()}>Allega foto o PDF</button>
                  </>
                )}
                {Speech && !demo && (
                  <button type="button" className="secondary small" aria-pressed={listening} onClick={dictate}>
                    {listening ? "Ferma dettatura" : "Detta"}
                  </button>
                )}
              </div>
            )}
            {live && (
              <p className="hint" data-testid="capture-external">
                {files.length
                  ? "Testo e allegati vengono inviati a un servizio AI esterno per capire i compiti e poi non vengono conservati. Fotografa solo la parte con i compiti."
                  : "Il testo viene inviato a un servizio AI esterno per capire i compiti. Scrivi solo ciò che serve per la scuola."}
              </p>
            )}
            {Speech && !demo && listening && <p className="hint" role="status">La dettatura usa il servizio vocale del browser.</p>}
            <div className="actions">
              {/* Elemento nuovo quando cambia ruolo: uno scambio di classe animato passa per colori senza contrasto
                  (axe in WebKit lo vedeva a metà transizione). */}
              <button key={label ? "more" : "send"} type="button" className={label ? "secondary" : "primary"} disabled={busy}
                onClick={send}>
                {busy ? "Un momento…" : view ? "Invia" : "Organizza i compiti"}
              </button>
              {!view && <button type="button" className="secondary" onClick={manual} data-testid="capture-manual">Inserisci manualmente</button>}
            </div>
            {!view && demo && (
              <details className="capture-examples" data-testid="capture-demo">
                <summary>Demo: esempi</summary>
                <p className="hint">Nella demo l&apos;interpretazione è simulata: funziona con queste frasi.</p>
                <ul>
                  {EXAMPLES.map((ex) => (
                    <li key={ex}><button type="button" className="link-button" onClick={() => { setText(ex); field.current?.focus(); }}>{ex}</button></li>
                  ))}
                </ul>
                <button type="button" className="link-button" onClick={onDetailed}>Esempi guidati da foto</button>
              </details>
            )}
          </div>
        )}

        {error && <p className="error" role="alert">{error}</p>}

        {mode === "text" && review && view && view.items.length > 0 && (
          <div className="capture-confirm">
            {label && deferredNote(view) && <p className="hint" data-testid="capture-deferred-note">{deferredNote(view)}</p>}
            <div className="actions">
              {label
                ? <button type="button" className="primary" disabled={busy} onClick={confirm} data-testid="capture-confirm">{label}</button>
                : <button type="button" className="primary" onClick={() => { reset(); onClose(); }}>Chiudi</button>}
              <button type="button" className="secondary" disabled={busy} onClick={cancel}>Annulla</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function Rows({ view, selected, onToggle, editing, onEdit, onPatch, onRemove, busy }: {
  view: CaptureView;
  selected: Set<string>;
  onToggle: (id: string) => void;
  editing: string | null;
  onEdit: (id: string | null) => void;
  onPatch: (it: CaptureItem, body: Record<string, unknown>) => void;
  onRemove: (it: CaptureItem) => void;
  busy: boolean;
}) {
  const ready = view.items.filter((i) => i.state === "READY" && isNew(i));
  const moves = view.items.filter((i) => isChange(i) && i.state !== "DUPLICATE");
  const clarify = view.items.filter(toClarify);
  const dupes = view.items.filter((i) => i.state === "DUPLICATE");
  const many = [ready, moves, clarify, dupes].filter((x) => x.length).length > 1;
  const row = (it: CaptureItem, selectable: boolean) => (
    <li key={it.id} className={`capture-row state-${it.state.toLowerCase()}`} data-testid="capture-row">
      <div className="capture-line">
        {selectable
          ? <input type="checkbox" id={`sel-${it.id}`} checked={selected.has(it.id)} onChange={() => onToggle(it.id)} />
          : <span className="capture-dot" aria-hidden="true" />}
        <label htmlFor={selectable ? `sel-${it.id}` : undefined} className="capture-what">
          <span className="capture-when">{it.action === "MOVE" ? moveRange(it.target?.due ?? null, it.due) : whenLabel(it.due)}</span>
          {it.action === "LINK" && <span className="capture-subject">Collega {pagesText(it.pages)} a</span>}
          <span className="capture-subject">{it.subject ?? "Materia da chiarire"}</span>
          <span className="capture-title">{it.title ?? "Attività da chiarire"}{detail(it) && <span className="capture-detail"> · {detail(it)}</span>}</span>
        </label>
        {it.state !== "DUPLICATE" && it.action !== "LINK" && (
          <button type="button" className="link-button" aria-expanded={editing === it.id}
            aria-label={`Correggi ${it.subject ?? ""} ${it.title ?? ""}`.trim()}
            onClick={() => onEdit(editing === it.id ? null : it.id)}>Correggi</button>
        )}
        {it.state !== "DUPLICATE" && (
          <button type="button" className="link-button" disabled={busy}
            aria-label={`Togli ${it.subject ?? ""} ${it.title ?? ""} dalla proposta`.replace(/\s+/g, " ")}
            onClick={() => onRemove(it)}>Togli</button>
        )}
      </div>
      {it.action === "COMPLETE" && <p className="hint">Completa un&apos;attività che era in Da chiarire.</p>}
      {it.action === "LINK" && <p className="hint">Prima: {pagesText(it.target?.pages)} · Dopo: {pagesText(it.pages)}. Nessuna attività nuova; la foto non viene conservata.</p>}
      {it.action === "MOVE" && <p className="hint">Prima: {whenLabel(it.target?.due ?? null)} · Dopo: {whenLabel(it.due)}. Il piano non cambia da solo.</p>}
      {toClarify(it) && it.reasons.length > 0 && <p className="hint">{reasonText(it)}</p>}
      {it.duplicateOf && <p className="hint">{it.duplicateOf}</p>}
      {editing === it.id && <RowEditor it={it} busy={busy} onSave={(b) => onPatch(it, b)} onCancel={() => onEdit(null)} />}
    </li>
  );
  return (
    <>
      {ready.length > 0 && (
        <section className="capture-section">
          {many && <h3>Pronte</h3>}
          <ul className="capture-rows">{ready.map((it) => row(it, true))}</ul>
        </section>
      )}
      {moves.length > 0 && (
        <section className="capture-section">
          <h3>Modifiche all&apos;agenda</h3>
          <ul className="capture-rows">{moves.map((it) => row(it, it.state === "READY"))}</ul>
        </section>
      )}
      {clarify.length > 0 && (
        <section className="capture-section">
          <h3>Da chiarire</h3>
          <ul className="capture-rows">{clarify.map((it) => row(it, false))}</ul>
        </section>
      )}
      {dupes.length > 0 && (
        <section className="capture-section">
          <h3>Già presenti</h3>
          <ul className="capture-rows">{dupes.map((it) => row(it, false))}</ul>
        </section>
      )}
    </>
  );
}

function RowEditor({ it, busy, onSave, onCancel }: {
  it: CaptureItem;
  busy: boolean;
  onSave: (body: Record<string, unknown>) => void;
  onCancel: () => void;
}) {
  const [dueKind, setDueKind] = useState<Due["kind"]>(it.due?.kind ?? "KNOWN");
  const [date, setDate] = useState(it.due?.kind === "KNOWN" ? it.due.date : "");
  const [subject, setSubject] = useState(it.subject ?? "");
  const [title, setTitle] = useState(it.title ?? "");
  const [kind, setKind] = useState<DraftKind | "">(it.kind ?? "");
  const move = it.action === "MOVE";
  function save() {
    const body: Record<string, unknown> = {};
    const due: Due | null = dueKind === "KNOWN" ? (date ? { kind: "KNOWN", date } : null) : { kind: dueKind };
    if (JSON.stringify(due) !== JSON.stringify(it.due ? { kind: it.due.kind, ...(it.due.kind === "KNOWN" ? { date: it.due.date } : {}) } : null) && due) body.due = due;
    if (!move) {
      if (subject.trim() && subject.trim() !== it.subject) body.subject = subject.trim();
      if (title.trim() && title.trim() !== it.title) body.title = title.trim();
      if (kind && kind !== it.kind) body.kind = kind;
    }
    if (Object.keys(body).length) onSave(body);
    else onCancel();
  }
  const id = `ed-${it.id}`;
  return (
    <div className="capture-editor" role="group" aria-label="Correggi la riga">
      <div className="row">
        <div className="field">
          <label htmlFor={`${id}-due`}>Scadenza</label>
          <select id={`${id}-due`} value={dueKind} onChange={(e) => setDueKind(e.target.value as Due["kind"])}>
            <option value="KNOWN">Data</option>
            {!move && <option value="UNKNOWN">Da comunicare</option>}
            {!move && <option value="NONE">Senza scadenza</option>}
          </select>
        </div>
        {dueKind === "KNOWN" && (
          <div className="field">
            <label htmlFor={`${id}-date`}>Giorno</label>
            <input id={`${id}-date`} type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
        )}
      </div>
      {!move && (
        <div className="row">
          <div className="field">
            <label htmlFor={`${id}-subject`}>Materia</label>
            <input id={`${id}-subject`} value={subject} maxLength={80} onChange={(e) => setSubject(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor={`${id}-kind`}>Tipo</label>
            <select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value as DraftKind)}>
              <option value="" disabled>Scegli</option>
              {(Object.keys(KIND_LABEL) as DraftKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
            </select>
          </div>
          <div className="field grow">
            <label htmlFor={`${id}-title`}>Attività</label>
            <input id={`${id}-title`} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </div>
        </div>
      )}
      <div className="actions">
        <button type="button" className="secondary small" disabled={busy} onClick={save}>Salva correzione</button>
        <button type="button" className="link-button" onClick={onCancel}>Lascia com&apos;era</button>
      </div>
    </div>
  );
}
