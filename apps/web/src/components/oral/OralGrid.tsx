import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { OralConcept, OralRef, OralSessionView, PageLink } from "../../api/types";
import { newKey } from "../../lib/ids";
import { oralApi } from "../../lib/oral/api";
import { sentences } from "../../lib/oral/model";
import { PageViewer } from "../SourcesScreen";

const PASTED = "pasted";
const MIN = 3;

const problemText = (err: unknown): string => {
  if (!(err instanceof ApiError)) return "Serve la rete. Riprova quando torna.";
  if (err.status === 412) return "I punti sono cambiati altrove. Li ho riletti: controlla e riprova.";
  // Il titolo del problema è la frase per lo studente; se è solo il codice si dice qualcosa di generico.
  return err.problem.title !== String(err.problem.code) ? err.problem.title : "Operazione non riuscita. Riprova.";
};

const where = (r: OralRef): string => (r.sourceId === PASTED ? "Appunti incollati"
  : `${r.label ?? "Fonte non più disponibile"}, pagina ${r.printedNumber ?? r.pageNumber}`);

function Concept({ concept, busy, onPatch, onOpen }: {
  concept: OralConcept;
  busy: boolean;
  onPatch: (body: { excluded?: boolean; title?: string; idea?: string }) => Promise<boolean>;
  onOpen: (ref: OralRef) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(concept.title);
  const [idea, setIdea] = useState(concept.idea);
  const name = `«${concept.title}»`;
  return (
    <li className={`oral-concept${concept.excluded ? " excluded" : ""}`} data-testid="oral-concept">
      <h4>{concept.title}
        {concept.excluded && <span className="badge">Escluso</span>}
        {concept.edited && <span className="hint"> · modificato da te</span>}
        {concept.origin === "STUDENT" && <span className="hint"> · aggiunto da te</span>}
      </h4>
      {editing ? (
        <form onSubmit={(e) => {
          e.preventDefault();
          void onPatch({ title: title.trim(), idea: idea.trim() }).then((ok) => ok && setEditing(false));
        }}>
          <div className="field">
            <label htmlFor={`oral-title-${concept.id}`}>Titolo</label>
            <input id={`oral-title-${concept.id}`} value={title} maxLength={120} required autoFocus
              onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor={`oral-idea-${concept.id}`}>Idea</label>
            <textarea id={`oral-idea-${concept.id}`} rows={3} value={idea} maxLength={400} required
              onChange={(e) => setIdea(e.target.value)} />
          </div>
          <div className="actions">
            <button type="submit" className="secondary small" disabled={busy || !title.trim() || !idea.trim()}>Salva</button>
            <button type="button" className="link-button" onClick={() => setEditing(false)}>Annulla</button>
          </div>
        </form>
      ) : concept.idea && !concept.refs.some((r) => r.quote === concept.idea) && <p>{concept.idea}</p>}
      {concept.refs.map((r, i) => (
        <div key={i} className="oral-ref">
          {r.quote && <blockquote>{r.quote}</blockquote>}
          <p className="hint">{where(r)}{!r.available && " · questo passo non è più disponibile"}</p>
          {r.available && r.sourceId !== PASTED && (
            <button type="button" className="secondary small" onClick={() => onOpen(r)}
              aria-label={`Apri la pagina ${r.printedNumber ?? r.pageNumber} per ${name}`}>Apri la pagina</button>
          )}
        </div>
      ))}
      {!editing && (
        <div className="actions">
          <button type="button" className="secondary small" disabled={busy}
            aria-label={`${concept.excluded ? "Ripristina" : "Escludi"} ${name}`}
            onClick={() => void onPatch({ excluded: !concept.excluded })}>{concept.excluded ? "Ripristina" : "Escludi"}</button>
          <button type="button" className="link-button" disabled={busy} aria-label={`Modifica ${name}`} onClick={() => {
            setTitle(concept.title);
            setIdea(concept.idea);
            setEditing(true);
          }}>Modifica</button>
        </div>
      )}
    </li>
  );
}

/** «Aggiungi un punto»: si sceglie una pagina e poi una sua frase, così il punto ha sempre il suo passo. */
function AddConcept({ view, busy, onAdd }: {
  view: OralSessionView;
  busy: boolean;
  onAdd: (sourceId: string, pageNumber: number, quote: string, title: string | null) => Promise<boolean>;
}) {
  const pages = [
    ...(view.materials ?? []).filter((m) => m.available).flatMap((m) => m.pages.filter((p) => p.hasText).map((p) => ({
      key: `${m.sourceId}:${p.pageNumber}`, sourceId: m.sourceId, pageNumber: p.pageNumber,
      label: `${m.label}, pagina ${p.printedNumber ?? p.pageNumber}` }))),
    ...(view.pastedText ? [{ key: `${PASTED}:1`, sourceId: PASTED, pageNumber: 1, label: "Appunti incollati" }] : []),
  ];
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState("");
  const [list, setList] = useState<string[] | null>(null);
  const [quote, setQuote] = useState("");
  const [title, setTitle] = useState("");
  const page = pages.find((p) => p.key === key) ?? pages[0];

  useEffect(() => {
    if (!open || !page) return;
    let live = true;
    setList(null);
    setQuote("");
    const text = page.sourceId === PASTED ? Promise.resolve(view.pastedText)
      : api<PageLink>(`/v1/sources/${page.sourceId}/pages/${page.pageNumber}/url`).then((l) => l.text);
    text.then((t) => live && setList(sentences(t ?? ""))).catch(() => live && setList([]));
    return () => { live = false; };
  }, [open, page?.key, view.pastedText]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!page) return null;
  return (
    <div className="oral-add">
      <button type="button" className="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
        Aggiungi un punto
      </button>
      {open && (
        <div data-testid="oral-add">
          <div className="field">
            <label htmlFor="oral-add-page">Da quale pagina?</label>
            <select id="oral-add-page" value={page.key} onChange={(e) => setKey(e.target.value)}>
              {pages.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}
            </select>
          </div>
          {!list ? <p role="status">Leggo la pagina…</p> : (
            <fieldset className="oral-sentences">
              <legend>Scegli la frase</legend>
              {list.map((s) => (
                <label key={s} className="check">
                  <input type="radio" name="oral-sentence" checked={quote === s} onChange={() => setQuote(s)} />
                  <span>{s}</span>
                </label>
              ))}
              {!list.length && <p>Non trovo frasi in questa pagina.</p>}
            </fieldset>
          )}
          <div className="field">
            <label htmlFor="oral-add-title">Titolo (facoltativo)</label>
            <input id="oral-add-title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <button type="button" className="secondary" disabled={busy || !quote}
            onClick={() => void onAdd(page.sourceId, page.pageNumber, quote, title.trim() || null).then((ok) => {
              if (!ok) return;
              setQuote("");
              setTitle("");
              setOpen(false);
            })}>Aggiungi questa frase</button>
        </div>
      )}
    </div>
  );
}

/**
 * I punti attesi, da controllare prima o dopo aver parlato (mai durante). Si aprono solo qui: la schermata di
 * registrazione non li mostra.
 */
export function OralGrid({ view, compare, onView, onBack, onMaterial, onAnnounce }: {
  view: OralSessionView;
  /** CR-004 O3: il confronto c'è. */
  compare?: boolean;
  onView: (v: OralSessionView) => void;
  onBack: () => void;
  onMaterial: () => void;
  onAnnounce: (text: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [page, setPage] = useState<{ label: string; link: PageLink; quote: string } | null>(null);
  const request = useRef<string | null>(null); // lo stesso tentativo non crea due griglie
  const tried = useRef(false);
  const grid = view.grid!;
  const active = grid.concepts.filter((c) => !c.excluded);
  const blocked = view.compareBlocked;
  const lost = (view.materials ?? []).some((m) => !m.available);
  const noText = blocked === "NO_SOURCE" || blocked === "NO_TEXT";

  const run = useCallback(async (call: () => Promise<OralSessionView>, said: string): Promise<boolean> => {
    setBusy(true);
    setProblem(null);
    try {
      onView(await call());
      onAnnounce(said);
      return true;
    } catch (err) {
      setProblem(problemText(err));
      await oralApi.get(view.id).then(onView).catch(() => undefined);
      return false;
    } finally {
      setBusy(false);
    }
  }, [onView, onAnnounce, view.id]);

  const propose = useCallback(async () => {
    request.current ??= newKey();
    setWorking(true);
    if (await run(() => oralApi.propose(view.id, request.current!), "Ho preparato i punti.")) request.current = null;
    setWorking(false);
  }, [run, view.id]);

  const empty = grid.concepts.length === 0;
  useEffect(() => {
    // La prima volta i punti si propongono da soli: lo studente ha appena chiesto di vederli.
    if (tried.current || !empty || noText || lost) return;
    tried.current = true;
    void propose();
  }, [empty, noText, lost, propose]);

  async function open(ref: OralRef) {
    try {
      const link = await api<PageLink>(`/v1/sources/${ref.sourceId}/pages/${ref.pageNumber}/url`);
      setPage({ label: ref.label ?? "Fonte", link, quote: ref.quote ?? "" });
      requestAnimationFrame(() => document.getElementById("viewer-title")?.focus());
    } catch (err) {
      setProblem(problemText(err));
    }
  }

  return (
    <div className="card" data-testid="oral-grid" data-state={grid.state}>
      <h3 id="oral-step-title" tabIndex={-1}>Punti attesi</h3>
      <p className="hint">Sono le idee che ho trovato nelle pagine scelte. Cambiale come ti serve. Mentre parli restano
        chiuse.</p>
      {noText && <p className="notice" role="status">Aggiungi il materiale per confrontare la tua spiegazione</p>}
      {lost && <p className="notice" role="status">Una fonte è cambiata o è stata eliminata. Scegli di nuovo le pagine.</p>}
      {!lost && grid.state === "STALE" && (
        <p className="notice" role="status">Il materiale è cambiato: controlla i punti e conferma il nuovo perimetro.</p>
      )}
      {grid.reconfirm && grid.state === "DRAFT" && (
        <p className="notice" role="status">Hai cambiato il perimetro: conferma di nuovo i punti.</p>
      )}
      {problem && <p className="issue" role="alert">{problem}</p>}
      {working && <p role="status">Preparo i punti dalle tue pagine…</p>}
      {!working && !noText && !lost && (empty || active.length < MIN) && (
        <p data-testid="oral-few">{empty ? "Non ci sono ancora punti." : `Qui ho solo ${active.length} punti.`} Puoi
          aggiungerne uno, oppure andare avanti così.</p>
      )}
      <ul className="oral-concepts">
        {grid.concepts.map((c) => (
          <Concept key={c.id} concept={c} busy={busy} onOpen={(r) => void open(r)}
            onPatch={(body) => run(() => oralApi.patchConcept(view.id, c.id, { revision: grid.revision, ...body }),
              body.excluded === true ? `Escluso: ${c.title}.` : body.excluded === false ? `Ripristinato: ${c.title}.`
                : "Punto salvato.")} />
        ))}
      </ul>
      {page && <PageViewer source={page.label} link={page.link} quote={page.quote} onClose={() => setPage(null)} />}
      {!noText && !lost && (
        <AddConcept view={view} busy={busy} onAdd={(sourceId, pageNumber, quote, title) =>
          run(() => oralApi.addConcept(view.id, { revision: grid.revision, sourceId, pageNumber, quote, title }),
            "Punto aggiunto.")} />
      )}
      {grid.state === "CONFIRMED" && (
        <p className="notice" role="status" data-testid="oral-confirmed">{compare
          ? "Punti confermati. Il confronto parte dopo che hai confermato il tuo testo."
          : "Punti confermati. Il confronto con la tua spiegazione arriva con un prossimo aggiornamento."}</p>
      )}
      <div className="actions">
        {grid.state !== "CONFIRMED" && !noText && !lost && active.length > 0 && (
          <button type="button" className="primary" disabled={busy}
            onClick={() => void run(() => oralApi.confirmGrid(view.id, grid.revision), "Punti confermati.")}>
            Confermo questi punti</button>
        )}
        {empty && !noText && !lost && !working && (
          <button type="button" className="secondary" disabled={busy} onClick={() => void propose()}>
            Proponi i punti</button>
        )}
        {(lost || noText) && <button type="button" className="primary" onClick={onMaterial}>Scegli il materiale</button>}
        <button type="button" className="secondary" onClick={onBack}>Torna indietro</button>
      </div>
    </div>
  );
}
