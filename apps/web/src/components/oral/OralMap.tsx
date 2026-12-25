import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { OralConcept, OralSessionView, OralSourceQuote, OralStatus } from "../../api/types";
import { STATUS_WORD } from "../../lib/oral/review";
import { pageName, usePage } from "./OralResults";

/** «review»: dopo la prova. «tool»: strumento consentito prima di ripetere (solo nomi sicuri e collegamenti).
 * «past»: prova conclusa. */
export type MapKind = "review" | "tool" | "past";

const PASTED = "pasted";
const GONE = "La frase non è stata conservata.";
/** Lo stato è scritto a parole; la forma lo ripete per chi guarda, senza affidarsi al colore. */
const SHAPE: Record<OralStatus | "NONE", string> = {
  EXPOSED: "●", PARTIAL: "◐", CONTRAST: "▲", NOT_MENTIONED: "○", TO_VERIFY: "◇", NONE: "□",
};

interface Node {
  id: string;
  label: string;
  status: OralStatus | "NONE";
  concept: OralConcept | null;
}

function nodesOf(view: OralSessionView, kind: MapKind): Node[] {
  const latest = new Map<string, OralStatus>();
  if (kind === "past") for (const o of view.outcomes ?? []) latest.set(o.conceptId, o.after ?? o.first);
  if (kind === "review") {
    for (const r of view.comparison?.results ?? []) if (r.followUp || !latest.has(r.conceptId)) latest.set(r.conceptId, r.status);
  }
  const safe = new Map((view.hintPoints ?? []).map((p) => [p.conceptId, p.label]));
  return (view.grid?.concepts ?? []).filter((c) => !c.excluded).map((c, i) => ({
    id: c.id,
    // Prima di ripetere un titolo può essere la risposta: vale il nome sicuro che usano gli indizi.
    label: kind === "tool" ? safe.get(c.id) ?? `Punto ${i + 1}` : c.title,
    status: kind === "tool" ? "NONE" : latest.get(c.id) ?? "NONE",
    concept: kind === "tool" ? null : c,
  }));
}

const stateWord = (s: Node["status"]): string => (s === "NONE" ? "Non confrontato" : STATUS_WORD[s]);

/** Archi a mano tra i pulsanti in colonna. Solo disegno: le stesse informazioni sono scritte sotto. */
function Arcs({ edges }: { edges: [string, string][] }) {
  const svg = useRef<SVGSVGElement>(null);
  const [paths, setPaths] = useState<{ d: string; key: string; ends: [number, number][] }[]>([]);
  const key = edges.map((e) => e.join(">")).join("|");
  useLayoutEffect(() => {
    // L'elenco si trova dal disegno: quando parte questo effetto il ref del genitore non c'è ancora.
    const box = svg.current?.closest("ul");
    if (!box) return;
    const draw = () => {
      const at = (id: string): [number, number] | null => {
        const b = box.querySelector<HTMLElement>(`[data-node="${id}"]`);
        return b ? [b.offsetLeft + b.offsetWidth, b.offsetTop + b.offsetHeight / 2] : null;
      };
      setPaths(edges.flatMap(([a, b], i) => {
        const p = at(a), q = at(b);
        if (!p || !q) return [];
        const bend = 28 + (i % 4) * 18;
        return [{ key: `${a}>${b}`, ends: [p, q],
          d: `M ${p[0]} ${p[1]} C ${p[0] + bend} ${p[1]}, ${q[0] + bend} ${q[1]}, ${q[0]} ${q[1]}` }];
      }));
    };
    draw();
    const watch = new ResizeObserver(draw);
    watch.observe(box);
    return () => watch.disconnect();
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <svg className="oral-map-arcs" aria-hidden="true" focusable="false" ref={svg}>
      {paths.map((p) => (
        <g key={p.key}>
          <path d={p.d} />
          {p.ends.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="4" />)}
        </g>
      ))}
    </svg>
  );
}

/** Le frasi di un punto, ciò che hai detto, la pagina e «Ripeti questo punto». */
function Detail({ node, view, kind, onRepeat, onOpen, onClose }: {
  node: Node;
  view: OralSessionView;
  kind: MapKind;
  onRepeat?: (conceptId: string, title: string) => void;
  onOpen: (q: OralSourceQuote) => void;
  onClose: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), [node.id]);
  const results = kind === "review" ? (view.comparison?.results ?? []).filter((r) => r.conceptId === node.id) : [];
  const turns = view.turns.filter((t) => t.role === "STUDENT").sort((a, b) => a.ord - b.ord);
  return (
    <section className="oral-map-detail" data-testid="oral-map-detail" aria-labelledby="oral-map-detail-title">
      <h4 id="oral-map-detail-title" ref={heading} tabIndex={-1}>{node.label}</h4>
      <p>Stato: {stateWord(node.status)}.</p>
      <h5>Dalla fonte</h5>
      {(node.concept?.refs ?? []).map((r, i) => {
        const where = { sourceId: r.sourceId, label: r.label, pageNumber: r.pageNumber, printedNumber: r.printedNumber };
        return (
          <div key={i} className="oral-ref">
            {r.quote ? <blockquote>{r.quote}</blockquote> : <p>{GONE}</p>}
            <p className="hint">{pageName(where)}{!r.available && " · questo passo non è più disponibile"}</p>
            {r.available && r.sourceId !== PASTED && (
              <button type="button" className="secondary small" onClick={() => onOpen({ ...where, quote: r.quote ?? "" })}>
                Apri la pagina {r.printedNumber ?? r.pageNumber}</button>
            )}
          </div>
        );
      })}
      <h5>La tua risposta</h5>
      {kind === "past" ? <p>{GONE}</p>
        : !results.some((r) => r.studentQuotes.length) ? <p>Non ho una tua frase su questo punto.</p>
          : results.filter((r) => r.studentQuotes.length).map((r) => {
            const n = turns.findIndex((t) => t.id === r.turnId);
            const asked = turns[n]?.question;
            return (
              <div key={r.id}>
                <p className="hint">{n >= 0 ? `Risposta ${n + 1}` : "Risposta"}{asked ? `, alla domanda «${asked}»` : ""}</p>
                {r.studentQuotes.map((q, i) => <blockquote key={i}>{q}</blockquote>)}
              </div>
            );
          })}
      <div className="actions">
        {onRepeat && <button type="button" className="secondary" onClick={() => onRepeat(node.id, node.label)}>
          Ripeti questo punto</button>}
        <button type="button" className="link-button" onClick={onClose}>Chiudi il punto</button>
      </div>
    </section>
  );
}

/**
 * CR-004 O7 · La mappa di ripasso: i punti della griglia e i collegamenti che le fonti sostengono. «Mappa» ed «Elenco»
 * hanno gli stessi contenuti e le stesse azioni: cambia solo il disegno degli archi.
 */
export function OralMap({ view, kind, onRepeat, onBack }: {
  view: OralSessionView;
  kind: MapKind;
  onRepeat?: (conceptId: string, title: string) => void;
  onBack: () => void;
}) {
  const [drawn, setDrawn] = useState(() => !window.matchMedia("(max-width: 640px)").matches);
  const [open, setOpen] = useState<string | null>(null);
  const list = useRef<HTMLUListElement>(null);
  const { open: openPage, viewer } = usePage();
  const nodes = nodesOf(view, kind);
  const label = new Map(nodes.map((n) => [n.id, n.label]));
  const links = (view.mapLinks ?? []).filter((l) => label.has(l.fromId) && label.has(l.toId));
  const near = (id: string) => links.flatMap((l) => (l.fromId === id ? [l.toId] : l.toId === id ? [l.fromId] : []));
  const picked = nodes.find((n) => n.id === open && n.concept);

  function close() {
    const id = open;
    setOpen(null);
    requestAnimationFrame(() => list.current?.querySelector<HTMLElement>(`[data-node="${id}"]`)?.focus());
  }

  return (
    <div className="card oral-map" data-testid="oral-map" data-kind={kind}>
      <h3 id="oral-step-title" tabIndex={-1}>La mappa</h3>
      <p className="hint">{kind === "tool" ? "È uno dei tuoi strumenti: i nomi dei punti e come sono collegati. Nessuna frase."
        : "I punti di questa prova. Un collegamento c'è solo se le frasi della fonte lo sostengono."}</p>
      <fieldset className="oral-map-switch">
        <legend>Come la vuoi vedere?</legend>
        {[true, false].map((d) => (
          <label key={String(d)} className="check">
            <input type="radio" name="oral-map-view" checked={drawn === d} onChange={() => setDrawn(d)} />
            <span>{d ? "Mappa" : "Elenco"}</span>
          </label>
        ))}
      </fieldset>
      <div data-testid="oral-map-content">
        <ul className={`oral-map-nodes${drawn ? " drawn" : ""}`} ref={list} aria-label="Punti">
          {drawn && <li className="oral-map-draw" aria-hidden="true">
            <Arcs edges={links.map((l) => [l.fromId, l.toId])} /></li>}
          {nodes.map((n) => {
            const others = near(n.id);
            const body = (
              <>
                <span className="oral-map-shape" aria-hidden="true">{SHAPE[n.status]}</span>
                <span><strong>{n.label}</strong>
                  {kind !== "tool" && <span className="oral-map-state"> · {stateWord(n.status)}</span>}</span>
              </>
            );
            return (
              <li key={n.id}>
                {n.concept
                  ? <button type="button" className={`oral-map-node ${n.status}`} data-node={n.id}
                    aria-expanded={open === n.id} onClick={() => setOpen(open === n.id ? null : n.id)}>{body}</button>
                  : <div className={`oral-map-node ${n.status}`} data-node={n.id}>{body}</div>}
                <p className="hint">{others.length
                  ? `Collegato a: ${others.map((o) => label.get(o)).join("; ")}.` : "Nessun collegamento."}</p>
              </li>
            );
          })}
        </ul>
        <h4>Collegamenti</h4>
        {links.length === 0 ? <p data-testid="oral-map-no-links">Non ho collegamenti sostenuti dalle fonti.</p> : (
          <ul data-testid="oral-map-links">
            {links.map((l) => (
              <li key={`${l.fromId}>${l.toId}`}>{label.get(l.fromId)} e {label.get(l.toId)}
                {kind === "tool" ? ": sono collegati." : `: le frasi di entrambi nominano ${l.names.join(" e ")}.`}</li>
            ))}
          </ul>
        )}
        {picked && <Detail node={picked} view={view} kind={kind} onRepeat={onRepeat} onClose={close}
          onOpen={(q) => void openPage(q)} />}
      </div>
      {viewer}
      <div className="actions">
        <button type="button" className={kind === "tool" ? "primary" : "secondary"} onClick={onBack}>
          {kind === "tool" ? "Ho guardato la mappa" : "Torna indietro"}</button>
      </div>
    </div>
  );
}
