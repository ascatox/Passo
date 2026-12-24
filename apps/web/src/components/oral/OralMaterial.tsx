import { useEffect, useRef, useState } from "react";
import type { OralMaterials, OralMaterialSource } from "../../api/types";
import { oralApi } from "../../lib/oral/api";
import { ADD_MATERIAL, type BlockRef, NO_MATERIAL, pageList, type Selection } from "../../lib/oral/model";

const MAX_PAGES = 20;
const MAX_SOURCES = 5;

/** La prima proposta affidabile del server, già pronta da usare. */
export function suggestion(found: OralMaterials): Selection | null {
  const first = found.suggested[0];
  const source = found.sources.find((s) => s.sourceId === first?.sourceId);
  return first && source
    ? { sources: [{ sourceId: source.sourceId, label: source.label, pages: first.pages }], pastedText: null } : null;
}

function SourceChoice({ source, pages, onPages }: {
  source: OralMaterialSource;
  pages: number[];
  onPages: (pages: number[]) => void;
}) {
  const all = source.pages.map((p) => p.pageNumber);
  return (
    <li className="oral-source">
      <label className="check">
        <input type="checkbox" checked={pages.length > 0}
          onChange={(e) => onPages(e.target.checked ? all.slice(0, MAX_PAGES) : [])} />
        <span><strong>{source.label}</strong>{source.subject && !source.sameSubject ? ` · ${source.subject}` : ""}</span>
      </label>
      {pages.length > 0 && source.pages.length > 1 && (
        <fieldset className="oral-pages">
          <legend>Pagine di «{source.label}»</legend>
          {source.pages.map((p) => (
            <label key={p.pageNumber} className="check">
              <input type="checkbox" checked={pages.includes(p.pageNumber)} onChange={(e) => onPages(e.target.checked
                ? [...pages, p.pageNumber].sort((a, b) => a - b) : pages.filter((n) => n !== p.pageNumber))} />
              <span>Pagina {p.pageNumber}{!p.hasText && " (senza testo)"}</span>
            </label>
          ))}
        </fieldset>
      )}
    </li>
  );
}

/**
 * Che cosa confrontare: materiale della materia, appunti incollati oppure solo il riascolto. Il materiale di un'altra
 * materia compare solo se lo si apre apposta. Con un legame affidabile (`auto`) si passa subito avanti.
 */
export function OralMaterialStep({ profileId, subject, block, current, auto, busy, onPick, onBack }: {
  profileId: string;
  subject: string;
  block: BlockRef | null;
  current: Selection;
  auto: boolean;
  busy: boolean;
  onPick: (s: Selection) => void;
  onBack: () => void;
}) {
  const [found, setFound] = useState<OralMaterials | null>(null);
  const [failed, setFailed] = useState(false);
  const [chosen, setChosen] = useState<Record<string, number[]>>(
    () => Object.fromEntries(current.sources.map((s) => [s.sourceId, s.pages])));
  const [pasted, setPasted] = useState(current.pastedText ?? "");
  const [others, setOthers] = useState(false);
  const pick = useRef(onPick);
  pick.current = onPick;

  useEffect(() => {
    let live = true;
    oralApi.materials(profileId, subject, block).then((m) => {
      if (!live) return;
      const ready = auto ? suggestion(m) : null;
      if (ready) pick.current(ready);
      else setFound(m);
    }).catch(() => live && setFailed(true));
    return () => { live = false; };
  }, [profileId, subject, block, auto]);

  // Il titolo prende il focus quando compare, cioè a materiale letto.
  useEffect(() => {
    if (found) document.getElementById("oral-step-title")?.focus();
  }, [found]);

  if (failed) {
    return (
      <div className="card">
        <p role="alert">Non riesco a leggere il tuo materiale. Puoi andare avanti senza.</p>
        <div className="actions">
          <button type="button" className="primary" onClick={() => onPick(current)}>Vai avanti</button>
          <button type="button" className="link-button" onClick={onBack}>Indietro</button>
        </div>
      </div>
    );
  }
  if (!found) return <p role="status">Cerco il tuo materiale…</p>;
  const mine = found.sources.filter((s) => s.sameSubject || chosen[s.sourceId]?.length);
  const rest = found.sources.filter((s) => !mine.includes(s));
  const list = found.sources.filter((s) => chosen[s.sourceId]?.length)
    .map((s) => ({ sourceId: s.sourceId, label: s.label, pages: chosen[s.sourceId] }));
  const total = list.reduce((a, s) => a + s.pages.length, 0);
  const tooMany = total > MAX_PAGES || list.length > MAX_SOURCES;
  const text = pasted.trim() || null;
  const noText = !text && list.length > 0 && list.every((s) => s.pages.every((n) =>
    !found.sources.find((x) => x.sourceId === s.sourceId)!.pages.find((p) => p.pageNumber === n)?.hasText));
  const choice = (s: OralMaterialSource) => (
    <SourceChoice key={s.sourceId} source={s} pages={chosen[s.sourceId] ?? []}
      onPages={(pages) => setChosen((c) => ({ ...c, [s.sourceId]: pages }))} />
  );
  return (
    <div className="card" data-testid="oral-material">
      <h3 id="oral-step-title" tabIndex={-1}>Con che cosa confronti?</h3>
      <p className="hint">Scegli le pagine che stai studiando. I punti attesi vengono solo da quelle.</p>
      {mine.length ? <ul className="oral-sources">{mine.map(choice)}</ul>
        : <p>Non hai ancora materiale di {subject}. Puoi incollare i tuoi appunti.</p>}
      {rest.length > 0 && (
        <>
          <button type="button" className="link-button" aria-expanded={others} onClick={() => setOthers(!others)}>
            {others ? "Nascondi l'altro materiale" : "Mostra l'altro materiale"}
          </button>
          {others && <ul className="oral-sources">{rest.map(choice)}</ul>}
        </>
      )}
      <div className="field">
        <label htmlFor="oral-pasted">Oppure incolla i tuoi appunti</label>
        <textarea id="oral-pasted" rows={4} maxLength={8000} value={pasted} onChange={(e) => setPasted(e.target.value)} />
        <p className="hint">Restano solo dentro questa prova.</p>
      </div>
      {noText && <p className="issue" role="status">Queste pagine non hanno testo. {ADD_MATERIAL}: incolla qui gli appunti.</p>}
      {tooMany && <p className="issue" role="status">Al massimo {MAX_PAGES} pagine da {MAX_SOURCES} fonti.</p>}
      {list.length > 0 && <p className="hint">Hai scelto {list.map((s) => `${s.label}, ${pageList(s.pages)}`).join("; ")}.</p>}
      <div className="actions">
        <button type="button" className="primary" disabled={busy || tooMany || (!list.length && !text)}
          onClick={() => onPick({ sources: list, pastedText: text })}>Usa questo materiale</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => onPick(NO_MATERIAL)}>Solo riascolto</button>
        <button type="button" className="link-button" onClick={onBack}>Indietro</button>
      </div>
    </div>
  );
}
