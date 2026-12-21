import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { Agenda, AgendaItem, CaptureView, Commitment, ConflictView, DraftView, SameAsResult } from "../api/types";
import { activityLabel, draftOf, shortName } from "../lib/activity";
import { outcomeText } from "../lib/capture";
import { newKey } from "../lib/ids";
import { dayBefore, dueSentence, longDate } from "../lib/italian";
import { ActivityForm } from "./ActivityForm";
import { Announcer } from "./Announcer";
import { DraftCard } from "./DraftCard";

function shortDue(item: AgendaItem): string {
  return dueSentence(item.commitment.due);
}

function ConflictBox({ conflict, onResolve, busy }: {
  conflict: ConflictView;
  onResolve: (c: ConflictView, choice: "KEEP" | "OTHER") => void;
  busy: boolean;
}) {
  const kept = dueSentence(conflict.kept);
  const other = dueSentence(conflict.other);
  return (
    <div className="conflict" role="group" aria-labelledby={`cf-${conflict.id}`} data-testid="conflict">
      <p id={`cf-${conflict.id}`}>
        <strong>Date diverse per la stessa verifica.</strong> Vale <strong>{kept}</strong>, già confermata, finché
        non scegli. {conflict.otherSourceLabel ?? "L'altra fonte"} indica <strong>{other}</strong>.
      </p>
      <div className="actions">
        <button type="button" className="secondary" disabled={busy} onClick={() => onResolve(conflict, "KEEP")}>
          Tieni {kept}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={() => onResolve(conflict, "OTHER")}>
          Usa {other}
        </button>
      </div>
    </div>
  );
}

/** Agenda (B10): impegni confermati, preparazione delle verifiche, bozze da chiarire, simili e conflitti (T09). */
const SEEN_KEY = "passo.captureSeen";

export function AgendaScreen({ onAdd }: { onAdd: (opener: HTMLElement) => void }) {
  const [agenda, setAgenda] = useState<Agenda | null>(null);
  const [lastCapture, setLastCapture] = useState<CaptureView | null>(null);
  const [notes, setNotes] = useState<CaptureView[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [editingPrep, setEditingPrep] = useState<string | null>(null);
  const [prepDate, setPrepDate] = useState("");
  const [prepError, setPrepError] = useState<string | null>(null);
  // CR-002 I3.2: una sola azione aperta per volta su un impegno (modifica, duplica o conferma dell'eliminazione).
  const [action, setAction] = useState<{ id: string; kind: "edit" | "copy" | "delete" } | null>(null);

  const load = useCallback(async () => {
    try {
      const [a, recent, n] = await Promise.all([
        api<Agenda>("/v1/agenda"),
        api<CaptureView[]>("/v1/captures?state=APPLIED&limit=1").catch(() => []),
        api<CaptureView[]>("/v1/captures?state=NOTE").catch(() => []),
      ]);
      setAgenda(a);
      // ACQ11: l'esito dell'ultimo inserimento resta visibile anche dopo una ricarica, finché non lo si chiude.
      setLastCapture(recent[0] && localStorage.getItem(SEEN_KEY) !== recent[0].id ? recent[0] : null);
      setNotes(n);
    } catch {
      setMessage("Non riesco a leggere l'agenda. Riprova tra poco.");
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(fn: () => Promise<string>) {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      setAnnounce(await fn());
      await load();
    } catch (err) {
      setMessage(err instanceof ApiError && err.problem.code === "CONFLICT_ALREADY_RESOLVED"
        ? "Questo conflitto era già stato risolto." : "Operazione non riuscita. Riprova.");
      await load();
    } finally {
      setBusy(false);
    }
  }

  const sameAs = (a: AgendaItem, b: AgendaItem) => act(async () => {
    const r = await api<SameAsResult>(`/v1/commitments/${a.commitment.id}/same-as`, {
      method: "POST", idempotencyKey: newKey(), body: { otherId: b.commitment.id },
    });
    return r.conflict ? "Unite in una sola verifica. Le date sono diverse: scegli quale vale."
      : "Unite in un solo impegno.";
  });

  const distinct = (a: AgendaItem, b: AgendaItem) => act(async () => {
    await api(`/v1/commitments/${a.commitment.id}/distinct`, { method: "POST", body: { otherId: b.commitment.id } });
    return "Restano due impegni distinti.";
  });

  const resolve = (c: ConflictView, choice: "KEEP" | "OTHER") => act(async () => {
    await api(`/v1/conflicts/${c.id}/resolve`, { method: "POST", idempotencyKey: newKey(), body: { choice } });
    return `Data confermata: ${dueSentence(choice === "KEEP" ? c.kept : c.other)}.`;
  });

  async function savePrep(item: AgendaItem) {
    if (!item.preparation) return;
    setPrepError(null);
    try {
      await api(`/v1/commitments/${item.commitment.id}/preparation`, {
        method: "PATCH", ifMatch: item.preparation.version, body: { deadline: prepDate },
      });
      setEditingPrep(null);
      setAnnounce(`Preparazione entro ${longDate(prepDate)}.`);
      await load();
    } catch (err) {
      setPrepError(err instanceof ApiError && err.problem.code === "PREPARATION_AFTER_DUE"
        ? "La preparazione deve finire entro il giorno della verifica." : "Data non valida. Riprova.");
    }
  }

  function onDraftUpdate(d: DraftView) {
    setAgenda((a) => a && {
      ...a,
      toClarify: a.toClarify.map((x) => (x.id === d.id ? d : x)),
      toConfirm: a.toConfirm.map((x) => (x.id === d.id ? d : x)),
    });
    if (d.status !== "TO_CONFIRM") {
      setAnnounce(d.status === "CONFIRMED" ? "Confermata: ora è in agenda." : "Scartata.");
      void load();
    }
  }

  function focusItem(id: string) {
    requestAnimationFrame(() => document.getElementById(`act-${id}`)?.focus());
  }

  const remove = (c: Commitment) => act(async () => {
    await api(`/v1/commitments/${c.id}`, { method: "DELETE", ifMatch: c.version });
    setAction(null);
    requestAnimationFrame(() => document.getElementById("ag-items")?.focus());
    return `Eliminata: ${shortName(c)}.`;
  });

  const byId = new Map((agenda?.items ?? []).map((i) => [i.commitment.id, i]));
  const shown = new Set<string>();
  const openDrafts = agenda ? [...agenda.toClarify, ...agenda.toConfirm] : [];

  // Un solo <h1> stabile: il focus spostato dalla navigazione resta lì mentre l'agenda arriva.
  return (
    <main className="agenda" aria-labelledby="page-title">
      <div className="page-head">
        <h1 id="page-title" tabIndex={-1}>Agenda</h1>
        <button type="button" className="primary add-button" aria-haspopup="dialog" data-testid="agenda-add"
          onClick={(e) => onAdd(e.currentTarget)}>+ Aggiungi</button>
      </div>
      <Announcer message={announce} />
      {lastCapture?.outcome && (
        <div className="notice capture-last" data-testid="capture-last">
          <p><strong>Ultimo inserimento:</strong> {outcomeText(lastCapture.outcome)}.</p>
          <button type="button" className="link-button" onClick={() => {
            localStorage.setItem(SEEN_KEY, lastCapture.id);
            setLastCapture(null);
          }}>Ho visto</button>
        </div>
      )}
      {message && <p className="notice" role="alert">{message}</p>}
      {agenda && <>

      <section aria-labelledby="ag-items">
        <h2 id="ag-items" tabIndex={-1}>In agenda</h2>
        {agenda.items.length === 0 && <p>Nessun impegno confermato. Le bozze entrano in agenda solo dopo la conferma.</p>}
        <ol className="agenda-items">
          {agenda.items.map((item) => {
            const c = item.commitment;
            const pairs = item.similar.map((id) => byId.get(id)).filter((o): o is AgendaItem => !!o)
              .filter((o) => !shown.has(`${o.commitment.id}|${c.id}`));
            pairs.forEach((o) => shown.add(`${c.id}|${o.commitment.id}`));
            return (
              <li key={c.id} className="agenda-item" data-testid="agenda-item">
                <h3 id={`act-${c.id}`} tabIndex={-1}>{activityLabel(c)} · {c.subject}</h3>
                <p className="agenda-title">{c.title}</p>
                <p><span className="label">Quando:</span> <strong data-testid="due">{shortDue(item)}</strong>
                  {item.sourceLabel && <span className="hint"> · da {item.sourceLabel}</span>}
                  {c.sourceDeleted && <span className="hint" data-testid="source-deleted"> · fonte eliminata</span>}</p>
                {(c.topic || c.estimateMinutes || c.notes) && (
                  <p className="hint">
                    {[c.topic && `Argomento: ${c.topic}`, c.estimateMinutes && `circa ${c.estimateMinutes} minuti`,
                      c.notes].filter(Boolean).join(" · ")}
                  </p>
                )}
                {item.preparation && c.due.kind === "KNOWN" && (
                  <div className="prep">
                    {editingPrep === c.id ? (
                      <div className="field inline">
                        <label htmlFor={`prep-${c.id}`}>Preparazione entro</label>
                        <input id={`prep-${c.id}`} type="date" value={prepDate} max={c.due.date}
                          aria-invalid={!!prepError} aria-describedby={`prep-err-${c.id}`}
                          onChange={(e) => setPrepDate(e.target.value)} />
                        <button type="button" className="primary" onClick={() => void savePrep(item)}>Salva</button>
                        <button type="button" className="link-button" onClick={() => setEditingPrep(null)}>Annulla</button>
                        {prepError && <p className="error" id={`prep-err-${c.id}`}>{prepError}</p>}
                      </div>
                    ) : (
                      <p data-testid="prep">
                        Preparazione entro <strong>{longDate(item.preparation.deadline)}</strong>
                        {item.preparation.rule === "DAY_BEFORE"
                          ? <span className="hint"> · proposta: il giorno prima, puoi cambiarla</span>
                          : <span className="hint"> · scelta da te</span>}
                        {" "}
                        <button type="button" className="link-button" onClick={() => {
                          setEditingPrep(c.id);
                          setPrepDate(item.preparation!.deadline);
                          setPrepError(null);
                        }}>Cambia<span className="sr-only"> la data di preparazione</span></button>
                        {item.preparation.rule === "CUSTOM" && c.due.kind === "KNOWN" && (
                          <span className="sr-only">Il giorno prima sarebbe {longDate(dayBefore(c.due.date))}.</span>
                        )}
                      </p>
                    )}
                  </div>
                )}
                {item.openConflict && <ConflictBox conflict={item.openConflict} onResolve={resolve} busy={busy} />}
                {pairs.map((o) => (
                  <div key={o.commitment.id} className="similar" role="group" aria-label="Possibile doppione"
                    data-testid="similar">
                    <p>Simile a: {activityLabel(o.commitment).toLowerCase()} di {o.commitment.subject},{" "}
                      {shortDue(o)}{o.sourceLabel && <> (da {o.sourceLabel})</>}. È la stessa?</p>
                    <div className="actions">
                      <button type="button" className="secondary" disabled={busy} onClick={() => void sameAs(item, o)}>
                        Sì, è la stessa
                      </button>
                      <button type="button" className="secondary" disabled={busy} onClick={() => void distinct(item, o)}>
                        No, sono diverse
                      </button>
                    </div>
                  </div>
                ))}
                {action?.id !== c.id && (
                  <div className="actions item-actions">
                    <button type="button" className="link-button" onClick={() => setAction({ id: c.id, kind: "edit" })}>
                      Modifica<span className="sr-only"> {shortName(c)}</span></button>
                    <button type="button" className="link-button" onClick={() => setAction({ id: c.id, kind: "copy" })}>
                      Duplica<span className="sr-only"> {shortName(c)}</span></button>
                    <button type="button" className="link-button danger-text" onClick={() => setAction({ id: c.id, kind: "delete" })}>
                      Elimina<span className="sr-only"> {shortName(c)}</span></button>
                  </div>
                )}
                {action?.id === c.id && action.kind === "delete" && (
                  <div className="confirm-delete" role="group" aria-labelledby={`del-${c.id}`} data-testid="confirm-delete">
                    <p id={`del-${c.id}`}><strong>Eliminare «{shortName(c)}»?</strong> Esce dall&apos;agenda e dai prossimi piani.</p>
                    <div className="actions">
                      <button type="button" className="danger" disabled={busy} autoFocus onClick={() => void remove(c)}>Elimina</button>
                      <button type="button" className="secondary" onClick={() => { setAction(null); focusItem(c.id); }}>Annulla</button>
                    </div>
                  </div>
                )}
                {action?.id === c.id && action.kind !== "delete" && (
                  <div className="activity-edit" role="group"
                    aria-label={action.kind === "edit" ? `Modifica ${shortName(c)}` : `Copia di ${shortName(c)}`}>
                    {action.kind === "copy" && <p className="hint">Copia: cambia quello che serve, poi aggiungila.</p>}
                    <ActivityForm key={action.kind} editing={action.kind === "edit" ? c : undefined}
                      initial={action.kind === "copy" ? draftOf(c) : undefined}
                      onCancel={() => { setAction(null); focusItem(c.id); }}
                      onSaved={(saved, created) => {
                        setAction(null);
                        setAnnounce(created ? `Aggiunta: ${shortName(saved)}.` : `Salvata: ${shortName(saved)}.`);
                        void load().then(() => focusItem(saved.id));
                      }} />
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </section>

      <section aria-labelledby="ag-open">
        <h2 id="ag-open">Da chiarire o confermare</h2>
        {openDrafts.length === 0 ? <p>Niente in sospeso.</p> : (
          <ul className="agenda-drafts">
            {openDrafts.map((d, i) => (
              <DraftCard key={d.id} draft={d} index={i} expanded={expanded === d.id}
                onExpand={() => setExpanded(d.id)} onUpdate={onDraftUpdate} focusToken={expanded === d.id ? 1 : 0} />
            ))}
          </ul>
        )}
      </section>

      {notes.length > 0 && (
        <section aria-labelledby="ag-notes">
          <h2 id="ag-notes">Appunti</h2>
          <p className="hint">Testi salvati da «Aggiungi». Non entrano nel piano finché non li aggiungi.</p>
          <ul className="agenda-drafts">
            {notes.map((n) => (
              <li key={n.id} className="agenda-item" data-testid="capture-note">
                {n.messages.map((m) => <p key={m.seq} className="note-text">{m.text}</p>)}
                <button type="button" className="secondary small" disabled={busy}
                  onClick={() => act(async () => {
                    await api(`/v1/captures/${n.id}`, { method: "DELETE" });
                    return "Appunto eliminato.";
                  })}>Elimina appunto</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      </>}
    </main>
  );
}
