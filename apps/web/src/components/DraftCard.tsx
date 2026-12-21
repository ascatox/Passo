import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ConfirmResult, DraftKind, DraftView, Due, FieldName, FieldSource } from "../api/types";
import { DraftSaver, type Patch } from "../lib/autosave";
import { clearDraft, stashDraft, stashedDraft } from "../lib/draftStash";
import { newKey } from "../lib/ids";
import { formatDate, KIND_LABEL } from "../lib/italian";
import { EvidenceCrop } from "./EvidenceCrop";

type DueChoice = "" | "KNOWN" | "UNKNOWN" | "NONE";

interface FormState {
  kind: DraftKind | "";
  subject: string;
  title: string;
  dueChoice: DueChoice;
  dueDate: string;
  pagesFrom: string;
  pagesTo: string;
  exercises: string;
}

function toForm(d: DraftView): FormState {
  const f = d.fields;
  return {
    kind: f.kind ?? "",
    subject: f.subject ?? "",
    title: f.title ?? "",
    dueChoice: (f.due?.kind ?? "") as DueChoice,
    dueDate: f.due?.kind === "KNOWN" ? f.due.date : "",
    pagesFrom: f.pages ? String(f.pages.from) : "",
    pagesTo: f.pages ? String(f.pages.to) : "",
    exercises: (f.exercises ?? []).join(", "),
  };
}

function dueFrom(form: FormState): Due | null {
  if (form.dueChoice === "KNOWN") return form.dueDate ? { kind: "KNOWN", date: form.dueDate } : null;
  if (form.dueChoice === "UNKNOWN") return { kind: "UNKNOWN" };
  if (form.dueChoice === "NONE") return { kind: "NONE" };
  return null;
}

function dueText(d: DraftView): string {
  const due = d.fields.due;
  if (!due) return "Scadenza non scelta";
  if (due.kind === "KNOWN") return `Scadenza ${formatDate(due.date)}`;
  if (due.kind === "UNKNOWN") return "Data da chiarire";
  return "Nessuna scadenza";
}

function statusWords(d: DraftView): string {
  if (d.status === "CONFIRMED") return "Confermata";
  if (d.status === "DISCARDED") return "Scartata";
  if (d.deferred) return "Da chiarire";
  return "Da controllare";
}

function SourceHint({ source, provenance, id, sourceId }: {
  source?: FieldSource;
  provenance?: string;
  id: string;
  sourceId?: string | null;
}) {
  const evidence = source?.basis === "EVIDENCE" ? source.evidence[0] : undefined;
  // B18: accanto al campo, il ritaglio del documento da cui viene il valore (anche dopo una modifica).
  const crop = evidence && sourceId ? <EvidenceCrop sourceId={sourceId} evidence={evidence} /> : null;
  if (provenance === "USER") {
    return <div className="source-hint"><p className="hint" id={id}>Modificato da te.</p>{crop}</div>;
  }
  if (!source) return null;
  if (evidence) {
    return <div className="source-hint"><p className="hint" id={id}>Dal documento: «{evidence.quote}»</p>{crop}</div>;
  }
  if (source.basis === "INFERENCE") return <p className="hint" id={id}>Dedotto: {source.inferenceNote}</p>;
  return <p className="hint" id={id}>Non presente nel documento.</p>;
}

const FIELD_ERROR: Partial<Record<FieldName, string>> = {
  kind: "Scegli il tipo per confermare.",
  subject: "Indica la materia per confermare.",
  title: "Scrivi un titolo per confermare.",
  due: "Scegli la scadenza per confermare.",
};

export function DraftCard({ draft, index, expanded, onExpand, onUpdate, focusToken }: {
  draft: DraftView;
  index: number;
  expanded: boolean;
  onExpand: () => void;
  onUpdate: (d: DraftView) => void;
  focusToken: number;
}) {
  const [form, setForm] = useState<FormState>(() => toForm(draft));
  const [errors, setErrors] = useState<Partial<Record<FieldName | "pages" | "form", string>>>({});
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const keys = useRef<Record<string, string>>({});
  const latest = useRef(draft);
  latest.current = draft;

  const saver = useMemo(
    () =>
      new DraftSaver<DraftView>(draft.version, {
        send: (patch: Patch, version: number) =>
          api<DraftView>(`/v1/drafts/${draft.id}`, { method: "PATCH", body: patch, ifMatch: version, keepalive: true }),
        onSaved: (d) => {
          if (!saver.hasPending()) clearDraft(draft.id);
          onUpdate(d);
        },
        onConflict: async () => {
          // 412 solo per modifiche esterne (un'altra scheda): ricarica e avvisa.
          const fresh = await api<DraftView>(`/v1/drafts/${draft.id}`);
          saver.setVersion(fresh.version);
          setForm(toForm(fresh));
          onUpdate(fresh);
          setNotice("Questa consegna è stata modificata in un'altra scheda. Ho caricato la versione più recente.");
        },
        onError: () => setNotice("Salvataggio non riuscito. Riprovo tra poco: le modifiche restano qui."),
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [draft.id],
  );

  useEffect(() => {
    if (expanded && focusToken > 0) headingRef.current?.focus();
  }, [expanded, focusToken]);

  useEffect(() => {
    // Chiusura o ricaricamento della pagina: invia subito quanto in coda (richiesta keepalive) e tiene nella
    // memoria della scheda ciò che il server non ha ancora confermato, compresa la modifica dietro un
    // salvataggio in volo (Fase 7a). Su iPad la chiusura dell'app spesso dà solo visibilitychange.
    const onHide = () => {
      if (document.visibilityState === "visible" && !saver.hasPending()) return;
      stashDraft(draft.id, saver.unsaved());
      void saver.flush();
    };
    window.addEventListener("pagehide", onHide);
    document.addEventListener("visibilitychange", onHide);
    return () => {
      window.removeEventListener("pagehide", onHide);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [saver, draft.id]);

  useEffect(() => {
    // Riapertura dopo una chiusura con modifiche non confermate: si mostrano e si reinviano.
    const stashed = stashedDraft(draft.id);
    if (!stashed) return;
    if (latest.current.status !== "TO_CONFIRM") {
      clearDraft(draft.id);
      return;
    }
    setForm(toForm({ ...latest.current, fields: { ...latest.current.fields, ...stashed } as DraftView["fields"] }));
    saver.schedule(stashed);
    // Solo alla prima apertura della bozza.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saver]);

  useEffect(() => {
    // Versione cambiata fuori dal salvataggio (conferma, rinvio, ricarica): riallinea.
    if (!saver.hasPending() && draft.version !== saver.currentVersion) {
      saver.setVersion(draft.version);
      setForm(toForm(draft));
    }
  }, [draft, saver]);

  const open = draft.status === "TO_CONFIRM";
  const ids = (f: string) => `d${index}-${f}`;

  function update(next: Partial<FormState>, patch: Patch | null) {
    setForm((prev) => ({ ...prev, ...next }));
    setNotice(null);
    if (patch) {
      setErrors((e) => {
        const copy = { ...e };
        Object.keys(patch).forEach((k) => delete copy[k as FieldName]);
        delete copy.form;
        return copy;
      });
      saver.schedule(patch);
    }
  }

  function onPages(from: string, to: string) {
    const a = parseInt(from, 10);
    const b = parseInt(to, 10);
    if (!from && !to) {
      update({ pagesFrom: from, pagesTo: to }, { pages: null });
      setErrors((e) => ({ ...e, pages: undefined }));
    } else if (a > 0 && b > 0 && a <= b && b - a < 200) {
      update({ pagesFrom: from, pagesTo: to }, { pages: { from: a, to: b } });
      setErrors((e) => ({ ...e, pages: undefined }));
    } else {
      update({ pagesFrom: from, pagesTo: to }, null);
      setErrors((e) => ({ ...e, pages: "Indica pagina iniziale e finale, la prima non oltre la seconda." }));
    }
  }

  function onExercises(text: string) {
    const list = text.split(/[,;\s]+/).map((s) => s.trim()).filter(Boolean);
    update({ exercises: text }, { exercises: list.length ? list : null });
  }

  async function decide(op: "confirm" | "defer" | "discard") {
    if (busy) return;
    setBusy(true);
    setNotice(null);
    try {
      await saver.flush();
      // La stessa chiave per lo stesso gesto: un doppio tocco non crea due impegni (C4).
      const key = (keys.current[op] ??= newKey());
      const res = await api<ConfirmResult | DraftView>(`/v1/drafts/${draft.id}/${op}`, {
        method: "POST",
        idempotencyKey: key,
        ifMatch: saver.currentVersion,
      });
      const view = "draft" in res ? res.draft : res;
      saver.setVersion(view.version);
      delete keys.current[op];
      onUpdate(view);
    } catch (err) {
      if (err instanceof ApiError) {
        const p = err.problem;
        delete keys.current[op];
        if (p.code === "MISSING_FIELDS" && p.fields) {
          const e: typeof errors = {};
          p.fields.forEach((f) => (e[f as FieldName] = FIELD_ERROR[f as FieldName]));
          setErrors(e);
        } else if (p.code === "DUE_TO_CLARIFY") {
          setErrors({ due: "La data è ancora da chiarire: puoi lasciarla da chiarire e confermare più avanti." });
        } else if (p.code === "VERSION_MISMATCH" || p.code === "DRAFT_ALREADY_DECIDED") {
          const fresh = await api<DraftView>(`/v1/drafts/${draft.id}`);
          saver.setVersion(fresh.version);
          setForm(toForm(fresh));
          onUpdate(fresh);
          setNotice("La consegna era cambiata in un'altra scheda. Controlla e riprova.");
        } else {
          setErrors({ form: "Operazione non riuscita. Riprova." });
        }
      } else {
        setErrors({ form: "Connessione assente. Riprova." });
      }
    } finally {
      setBusy(false);
    }
  }

  const kindLabel = draft.fields.kind ? KIND_LABEL[draft.fields.kind] : "Tipo da scegliere";
  const title = draft.fields.title || "Senza titolo";
  const unknownDue = draft.fields.due?.kind === "UNKNOWN";

  if (!expanded) {
    return (
      <li className={`draft collapsed status-${draft.status.toLowerCase()}`} data-testid={`draft-${index}`}>
        <button type="button" className="draft-toggle" aria-expanded={false} onClick={onExpand}>
          <span className="draft-index">Consegna {index + 1}</span>
          <span className="draft-summary">{kindLabel} · {title} · {dueText(draft)}</span>
          <span className={`status-word ${draft.status === "CONFIRMED" ? "confirmed" : ""}`} data-testid="status-word">
            {draft.status === "CONFIRMED" && <span aria-hidden="true">✓ </span>}{statusWords(draft)}
          </span>
        </button>
      </li>
    );
  }

  const primary = !open ? null : unknownDue ? (draft.deferred ? null : "defer") : "confirm";
  const primaryLabel = primary === "defer" ? "Lascia da chiarire"
    : draft.fields.kind === "EXAM" ? "Conferma verifica" : "Conferma";

  return (
    <li className={`draft expanded status-${draft.status.toLowerCase()}`} data-testid={`draft-${index}`}>
      <div className="draft-head">
        <h3 ref={headingRef} tabIndex={-1} className="draft-heading">
          Consegna {index + 1} · {kindLabel}
        </h3>
        <span className={`status-word ${draft.status === "CONFIRMED" ? "confirmed" : ""}`} data-testid="status-word">
          {draft.status === "CONFIRMED" && <span aria-hidden="true">✓ </span>}{statusWords(draft)}
        </span>
      </div>
      {draft.issues.includes("MISSING_DUE_DATE") && (
        <p className="issue" data-issue="MISSING_DUE_DATE">La data degli esercizi è ancora da comunicare.</p>
      )}
      <fieldset className="fields" disabled={!open}>
        <legend className="sr-only">Dati della consegna {index + 1}</legend>
        <div className="field">
          <label htmlFor={ids("kind")}>Tipo</label>
          <select id={ids("kind")} value={form.kind} aria-describedby={`${ids("kind-h")} ${ids("kind-e")}`}
            aria-invalid={!!errors.kind}
            onChange={(e) => update({ kind: e.target.value as DraftKind }, { kind: e.target.value || null })}>
            <option value="">— scegli —</option>
            {(Object.keys(KIND_LABEL) as DraftKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
          </select>
          <SourceHint id={ids("kind-h")} source={draft.sources.kind} provenance={draft.provenance.kind}
            sourceId={draft.sourceId} />
          {errors.kind && <p className="error" id={ids("kind-e")}>{errors.kind}</p>}
        </div>
        <div className="field">
          <label htmlFor={ids("subject")}>Materia</label>
          <input id={ids("subject")} value={form.subject} maxLength={80} autoComplete="off"
            aria-describedby={`${ids("subject-h")} ${ids("subject-e")}`} aria-invalid={!!errors.subject}
            onChange={(e) => update({ subject: e.target.value }, { subject: e.target.value || null })} />
          <SourceHint id={ids("subject-h")} source={draft.sources.subject} provenance={draft.provenance.subject}
            sourceId={draft.sourceId} />
          {errors.subject && <p className="error" id={ids("subject-e")}>{errors.subject}</p>}
        </div>
        <div className="field">
          <label htmlFor={ids("title")}>Titolo</label>
          <input id={ids("title")} value={form.title} maxLength={200} autoComplete="off"
            aria-describedby={`${ids("title-h")} ${ids("title-e")}`} aria-invalid={!!errors.title}
            onChange={(e) => update({ title: e.target.value }, { title: e.target.value || null })} />
          <SourceHint id={ids("title-h")} source={draft.sources.title} provenance={draft.provenance.title}
            sourceId={draft.sourceId} />
          {errors.title && <p className="error" id={ids("title-e")}>{errors.title}</p>}
        </div>
        <fieldset className="field due" aria-describedby={`${ids("due-h")} ${ids("due-e")}`}>
          <legend>Scadenza</legend>
          {([["KNOWN", "Data nota"], ["UNKNOWN", "Data da chiarire"], ["NONE", "Nessuna scadenza"]] as const).map(
            ([value, label]) => (
              <label key={value} className="radio">
                <input type="radio" name={ids("due")} value={value} checked={form.dueChoice === value}
                  onChange={() => {
                    const next = { ...form, dueChoice: value as DueChoice };
                    update({ dueChoice: value }, { due: dueFrom(next) });
                  }} />
                {label}
              </label>
            ))}
          {form.dueChoice === "KNOWN" && (
            <div className="field inline">
              <label htmlFor={ids("date")}>Data</label>
              <input id={ids("date")} type="date" value={form.dueDate}
                onChange={(e) => update({ dueDate: e.target.value },
                  { due: dueFrom({ ...form, dueDate: e.target.value }) })} />
            </div>
          )}
          <SourceHint id={ids("due-h")} source={draft.sources.due} provenance={draft.provenance.due}
            sourceId={draft.sourceId} />
          {errors.due && <p className="error" id={ids("due-e")}>{errors.due}</p>}
        </fieldset>
        <div className="field pages">
          <span className="label" id={ids("pages-l")}>Pagine</span>
          <div className="inline-pair" role="group" aria-labelledby={ids("pages-l")}>
            <label htmlFor={ids("pfrom")}>da</label>
            <input id={ids("pfrom")} inputMode="numeric" value={form.pagesFrom} size={5}
              aria-describedby={`${ids("pages-h")} ${ids("pages-e")}`}
              onChange={(e) => onPages(e.target.value, form.pagesTo)} />
            <label htmlFor={ids("pto")}>a</label>
            <input id={ids("pto")} inputMode="numeric" value={form.pagesTo} size={5}
              onChange={(e) => onPages(form.pagesFrom, e.target.value)} />
          </div>
          <SourceHint id={ids("pages-h")} source={draft.sources.pages} provenance={draft.provenance.pages}
            sourceId={draft.sourceId} />
          {errors.pages && <p className="error" id={ids("pages-e")}>{errors.pages}</p>}
        </div>
        <div className="field">
          <label htmlFor={ids("ex")}>Esercizi</label>
          <input id={ids("ex")} value={form.exercises} autoComplete="off" placeholder="es. 31, 32"
            aria-describedby={ids("ex-h")} onChange={(e) => onExercises(e.target.value)} />
          <SourceHint id={ids("ex-h")} source={draft.sources.exercises} provenance={draft.provenance.exercises}
            sourceId={draft.sourceId} />
        </div>
      </fieldset>
      {notice && <p className="notice" role="alert">{notice}</p>}
      {errors.form && <p className="error" role="alert">{errors.form}</p>}
      {open && (
        <div className="actions">
          {primary && (
            <button type="button" className="primary" disabled={busy} onClick={() => decide(primary)}>
              {primaryLabel}
            </button>
          )}
          <button type="button" className="secondary" disabled={busy} onClick={() => decide("discard")}>
            Scarta
          </button>
        </div>
      )}
    </li>
  );
}
