/** CR-004 O8: punti da rivedere, «Ripasso veloce», ripasso in agenda e riepiloghi condivisi. */
import { useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import type {
  OralAudience, OralMemoryNote, OralMemoryView, OralReviewLink, OralReviewPreview, OralSessionView, OralShare,
  OralShareDraft, OralShareSnapshot,
} from "../../api/types";
import { newKey } from "../../lib/ids";
import { oralApi } from "../../lib/oral/api";
import { helpText, history, STATUS_WORD } from "../../lib/oral/review";
import { day } from "./OralPast";

const WHO: Record<OralAudience, string> = { FAMILY: "la famiglia", TUTOR: "chi ti segue nello studio" };
const said = (err: unknown, fallback: string): string =>
  err instanceof ApiError && err.problem.title !== err.problem.code ? err.problem.title : fallback;

export function MemoryNotes({ notes }: { notes: OralMemoryNote[] | undefined }) {
  if (!notes?.length) return null;
  return (
    <div role="status" data-testid="oral-memory-note">
      {notes.map((n) => <p key={n.conceptId} className="notice">{n.text}</p>)}
    </div>
  );
}

/** Anteprima, poi conferma esplicita. «Annulla» non scrive niente. */
export function ReviewBooking({ sessionId, label }: { sessionId: string; label: string }) {
  const [preview, setPreview] = useState<OralReviewPreview | null>(null);
  const [id, setId] = useState("");
  const [on, setOn] = useState("");
  const [minutes, setMinutes] = useState(10);
  const [booked, setBooked] = useState<OralReviewLink | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function show() {
    setMessage(null);
    setBooked(null);
    setBusy(true);
    try {
      const p = await oralApi.reviewPreview(sessionId);
      setPreview(p);
      setId(newKey());
      setOn(p.existing?.day ?? p.day);
      setMinutes(p.existing?.minutes ?? p.minutes);
    } catch (err) {
      setMessage(said(err, "Non riesco a preparare il ripasso. Riprova."));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    setMessage(null);
    try {
      setBooked(await oralApi.review({ id, sessionId, day: on, minutes }));
      setPreview(null);
    } catch (err) {
      setMessage(said(err, "Non sono riuscito a metterlo in agenda. Riprova."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="oral-booking" data-testid="oral-booking">
      {!preview && !booked && <button type="button" className="secondary" disabled={busy} onClick={() => void show()}>
        {label}</button>}
      {preview && (
        <form className="oral-form" data-testid="oral-booking-preview" onSubmit={(e) => { e.preventDefault(); void confirm(); }}>
          <p><strong>{preview.subject}</strong> · {preview.title}</p>
          {preview.existing && <p className="notice">C'è già un ripasso il {day(preview.existing.day)}
            ({preview.existing.minutes} minuti).</p>}
          <label className="field">Giorno
            <input type="date" required value={on} onChange={(e) => setOn(e.target.value)} /></label>
          <label className="field">Minuti
            <input type="number" required min={5} max={preview.maxMinutes} value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))} /></label>
          <p className="hint">Aggiunge un impegno in agenda. Il piano che hai accettato non cambia: lo ripianifichi tu.</p>
          <div className="actions">
            <button type="submit" className="primary" disabled={busy}>Conferma</button>
            <button type="button" className="link-button" onClick={() => setPreview(null)}>Annulla</button>
          </div>
        </form>
      )}
      {booked && <p role="status" data-testid="oral-booked">{booked.existing ? "Il ripasso c'era già: " : "Messo in agenda: "}
        {day(booked.day)}, {booked.minutes} minuti.</p>}
      {message && <p className="notice" role="alert">{message}</p>}
    </div>
  );
}

function Snapshot({ content }: { content: OralShareSnapshot }) {
  return (
    <div data-testid="oral-snapshot">
      <p><strong>{content.subject}</strong>{content.topic ? ` · ${content.topic}` : ""} · {day(content.day)}</p>
      <ul className="oral-results">
        {content.items.map((i) => (
          <li key={i.title} className="oral-result">
            <h4>{i.title} <span className="badge">{STATUS_WORD[i.after ?? i.first]}</span></h4>
            {history(i) && <p>{history(i)}</p>}
            {helpText(i.autonomy) && <p>{helpText(i.autonomy)}</p>}
            {i.pages.length > 0 && <p className="hint">Pagine: {i.pages.join(", ")}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Una condivisione aperta. Ogni «Mostra» la rilegge dal server: se è chiusa non si vede più. */
function Shared({ share, manage, onChange }: { share: OralShare; manage: boolean; onChange: () => void }) {
  const [content, setContent] = useState<OralShareSnapshot | null>(null);
  const [days, setDays] = useState(7);
  const [message, setMessage] = useState<string | null>(null);
  const run = (work: Promise<unknown>, done: string) => {
    setMessage(null);
    void work.then(() => { setMessage(done || null); onChange(); })
      .catch((err) => { setContent(null); setMessage(said(err, "Non sono riuscito. Riprova.")); onChange(); });
  };
  return (
    <li className="oral-result" data-testid="oral-share">
      <p>Per {WHO[share.audience]}, fino al {day(share.expiresAt)}.</p>
      <div className="actions">
        <button type="button" className="secondary small" aria-expanded={!!content} onClick={() => {
          if (content) return setContent(null);
          run(oralApi.shared(share.id).then((s) => setContent(s.snapshot)), "");
        }}>{content ? "Nascondi" : "Mostra"}</button>
        {manage && <button type="button" className="link-button danger-text" onClick={() => {
          setContent(null);
          run(oralApi.revokeShare(share.id), "Revocata. Il contenuto è stato cancellato.");
        }}>Revoca</button>}
      </div>
      {manage && (
        <div className="actions">
          <label className="field">Giorni da oggi
            <input type="number" min={1} max={30} value={days} onChange={(e) => setDays(Number(e.target.value))} /></label>
          <button type="button" className="secondary small" onClick={() =>
            run(oralApi.shareExpiry(share.id, days), "Scadenza cambiata.")}>Cambia scadenza</button>
        </div>
      )}
      {content && <Snapshot content={content} />}
      {message && <p role="status">{message}</p>}
    </li>
  );
}

/** Da una prova conclusa: si sceglie che cosa, si guarda l'anteprima, poi si condivide. */
export function ShareBox({ view }: { view: OralSessionView }) {
  const choices = (view.outcomes ?? []).filter((o) => !o.contested);
  const [open, setOpen] = useState(false);
  const [off, setOff] = useState<string[]>([]);
  const [audience, setAudience] = useState<OralAudience>("FAMILY");
  const [days, setDays] = useState(7);
  const [preview, setPreview] = useState<{ id: string; body: OralShareDraft; content: OralShareSnapshot } | null>(null);
  const [shares, setShares] = useState<OralShare[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => void oralApi.shares(view.profileId)
    .then((all) => setShares(all.filter((s) => s.sessionId === view.id))).catch(() => undefined);
  useEffect(load, [view.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const chosen = choices.map((o) => o.conceptId).filter((id) => !off.includes(id));
  const work = (run: () => Promise<void>) => {
    setBusy(true);
    setMessage(null);
    void run().catch((err) => setMessage(said(err, "Non sono riuscito. Riprova."))).finally(() => setBusy(false));
  };

  if (!choices.length && !shares.length) return null;
  return (
    <section className="oral-share" aria-label="Condividi un riepilogo" data-testid="oral-share-box">
      <h4>Condividi un riepilogo</h4>
      <p className="hint">Non parte nessun messaggio: l'adulto lo guarda su questo dispositivo. Niente audio, frasi,
        note o punti contestati.</p>
      {shares.length > 0 && <ul className="oral-results">
        {shares.map((s) => <Shared key={s.id} share={s} manage onChange={load} />)}
      </ul>}
      {!open && choices.length > 0 && <button type="button" className="secondary" onClick={() => setOpen(true)}>
        Prepara un riepilogo</button>}
      {open && !preview && (
        <form className="oral-form" onSubmit={(e) => {
          e.preventDefault();
          const body = { sessionId: view.id, audience, conceptIds: chosen, days };
          work(async () => setPreview({ id: newKey(), body, content: await oralApi.sharePreview(body) }));
        }}>
          <fieldset className="choice-group">
            <legend>Che cosa</legend>
            {choices.map((o) => (
              <label key={o.conceptId} className="check">
                <input type="checkbox" checked={!off.includes(o.conceptId)} onChange={(e) => setOff((x) =>
                  e.target.checked ? x.filter((id) => id !== o.conceptId) : [...x, o.conceptId])} />
                <span>{o.title}</span>
              </label>
            ))}
          </fieldset>
          <fieldset className="choice-group">
            <legend>Per chi</legend>
            {(["FAMILY", "TUTOR"] as const).map((a) => (
              <label key={a} className="check">
                <input type="radio" name="oral-audience" checked={audience === a} onChange={() => setAudience(a)} />
                <span>{a === "FAMILY" ? "La famiglia" : "Chi mi segue nello studio"}</span>
              </label>
            ))}
          </fieldset>
          <label className="field">Quanti giorni resta
            <input type="number" required min={1} max={30} value={days}
              onChange={(e) => setDays(Number(e.target.value))} /></label>
          <div className="actions">
            <button type="submit" className="primary" disabled={busy || !chosen.length}>Vedi l'anteprima</button>
            <button type="button" className="link-button" onClick={() => setOpen(false)}>Annulla</button>
          </div>
        </form>
      )}
      {preview && (
        <div className="oral-form" data-testid="oral-share-preview">
          <p>Si condivide solo questo, con {WHO[preview.body.audience]}, per {preview.body.days} giorni:</p>
          <Snapshot content={preview.content} />
          <div className="actions">
            <button type="button" className="primary" disabled={busy} onClick={() => work(async () => {
              await oralApi.share({ ...preview.body, id: preview.id });
              setPreview(null);
              setOpen(false);
              setMessage("Riepilogo pronto.");
              load();
            })}>Condividi</button>
            <button type="button" className="link-button" onClick={() => setPreview(null)}>Indietro</button>
          </div>
        </div>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}

/** Nella prima schermata: che cosa rivedere e quando, e i riepiloghi che l'adulto può guardare. */
export function MemoryHome({ memory, shares, busy, onQuick, onChange }: {
  memory: OralMemoryView | null;
  shares: OralShare[];
  busy: boolean;
  onQuick: () => void;
  onChange: () => void;
}) {
  const points = memory?.points ?? [];
  const trials = [...new Set(points.map((p) => p.sessionId))];
  return (
    <>
      {points.length > 0 && (
        <section className="card" aria-labelledby="oral-memory-title" data-testid="oral-memory">
          <h3 id="oral-memory-title">Da rivedere</h3>
          <ul className="oral-results">
            {points.map((p) => (
              <li key={p.conceptId} className="oral-result" data-testid="oral-memory-point">
                <strong>{p.title}</strong> · {p.subject}
                <p className="hint">{p.why} {p.dueNow ? "Da oggi." : `Dal ${day(p.due)}.`}</p>
              </li>
            ))}
          </ul>
          {memory!.quick.length > 0 && (
            <>
              <p>Ripasso veloce di oggi ({memory!.quickSubject}): {memory!.quick.join(", ")}.</p>
              <button type="button" className="primary" disabled={busy} onClick={onQuick}>Ripasso veloce</button>
            </>
          )}
          {trials.map((id) => <ReviewBooking key={id} sessionId={id} label={trials.length > 1
            ? `Metti un ripasso in agenda: ${points.find((p) => p.sessionId === id)!.title}`
            : "Metti un ripasso in agenda"} />)}
        </section>
      )}
      {shares.length > 0 && (
        <section className="card" aria-labelledby="oral-shared-title" data-testid="oral-shared">
          <h3 id="oral-shared-title">Riepiloghi condivisi</h3>
          <ul className="oral-results">
            {shares.map((s) => <Shared key={s.id} share={s} manage={false} onChange={onChange} />)}
          </ul>
        </section>
      )}
    </>
  );
}

/** Fine del «Ripasso veloce»: breve. Ciò che non hai ripreso resta aperto, senza errore. */
export function QuickDone({ view, busy, onSave, onNothing }: {
  view: OralSessionView;
  busy: boolean;
  onSave: (concepts: string[]) => void;
  onNothing: () => void;
}) {
  const results = new Map((view.comparison?.results ?? []).map((r) => [r.conceptId, r]));
  return (
    <div className="card" data-testid="oral-quick-done">
      <h3 id="oral-step-title" tabIndex={-1}>Ripasso finito</h3>
      <MemoryNotes notes={view.memoryNotes} />
      <ul className="oral-results">
        {(view.grid?.concepts ?? []).map((c) => (
          <li key={c.id} className="oral-result" data-testid="oral-quick-point">
            <strong>{c.title}</strong>: {results.has(c.id) ? STATUS_WORD[results.get(c.id)!.status].toLowerCase()
              : "resta aperto"}
          </li>
        ))}
      </ul>
      <p className="hint">Il piano non cambia. Restano gli esiti, senza le frasi.</p>
      <div className="actions">
        <button type="button" className="primary" disabled={busy} onClick={() => onSave([...results.keys()])}>
          Salva e chiudi</button>
        <button type="button" className="secondary" disabled={busy} onClick={onNothing}>Non conservare niente</button>
      </div>
    </div>
  );
}
