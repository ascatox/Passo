/**
 * Aiuti alla rilettura: punti incerti segnalati dal motore, nomi, date e negazioni (CR-004 §3). Non giudicano il
 * contenuto: dicono solo «qui conviene rileggere». Le regole sono volutamente semplici.
 */
export type MarkKind = "uncertain" | "name" | "date" | "negation";
export interface Span { from: number; to: number }
export interface Fragment extends Span { text: string; kinds: MarkKind[] }

const MONTHS = "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre";
const DATE = new RegExp(
  `(?<![\\p{L}\\p{N}])(?:(?:\\d{1,2}\\s+(?:${MONTHS})(?:\\s+\\d{1,4})?|\\d{1,4})(?:\\s*(?:a\\.\\s?C\\.|d\\.\\s?C\\.|avanti Cristo|dopo Cristo))?`
  + "|[IVXL]{1,7}\\s+secolo)(?![\\p{L}\\p{N}])", "giu");
const NEGATION = /(?<!\p{L})(?:non|no|né|mai|nessun[oa']?|niente|nulla|senza|neppure|nemmeno|neanche)(?!\p{L})/giu;
const WORD = /\p{Lu}\p{Ll}+/gu;
/** Parole che hanno la maiuscola solo perché aprono la frase. */
const NOT_NAMES = new Set(("il lo la i gli le un uno una l nel nella nei nelle negli al allo alla ai agli alle del dello della dei "
  + "degli delle dal dalla dai sul sulla per con tra fra di a da in su e ed ma o oppure poi dopo prima quando mentre così quindi "
  + "però perché anche infine inoltre allora dunque invece questo questa questi queste quello quella quelli quelle suo sua suoi "
  + "sue loro egli essi lui lei si ci ne non no né mai che chi cui come dove anzi cioè infatti intanto insomma ecco è era erano fu "
  + "furono sono ha hanno aveva nessuno nessuna niente nulla senza neppure nemmeno neanche qui lì anni anno secondo primo in "
  + "avanti cristo grazie tutto tutti ogni molti alcuni se").split(" "));

function matches(re: RegExp, text: string): Span[] {
  return Array.from(text.matchAll(re), (m) => ({ from: m.index, to: m.index + m[0].length }));
}

export function names(text: string): Span[] {
  return matches(WORD, text).filter((s) => {
    const word = text.slice(s.from, s.to).toLowerCase();
    return !NOT_NAMES.has(word);
  });
}
export const dates = (text: string): Span[] => matches(DATE, text);
export const negations = (text: string): Span[] => matches(NEGATION, text);

/** Il testo spezzato in frammenti, ognuno con le sue etichette. Gli intervalli fuori dal testo si ignorano. */
export function fragments(text: string, uncertain: readonly Span[] = []): Fragment[] {
  const marks: [MarkKind, Span[]][] = [
    ["uncertain", uncertain.filter((s) => s.from >= 0 && s.to <= text.length && s.from < s.to)],
    ["date", dates(text)], ["name", names(text)], ["negation", negations(text)],
  ];
  const cuts = new Set([0, text.length]);
  for (const [, spans] of marks) for (const s of spans) cuts.add(s.from).add(s.to);
  const sorted = [...cuts].sort((a, b) => a - b);
  const out: Fragment[] = [];
  for (let i = 0; i + 1 < sorted.length; i++) {
    const [from, to] = [sorted[i], sorted[i + 1]];
    const kinds = marks.filter(([, spans]) => spans.some((s) => s.from <= from && s.to >= to)).map(([k]) => k);
    out.push({ from, to, text: text.slice(from, to), kinds });
  }
  return out;
}
