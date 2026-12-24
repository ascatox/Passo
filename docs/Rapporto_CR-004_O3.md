# CR-004 · O3 · Confronto con il materiale

24 dicembre 2026. Dopo il testo confermato, con i punti confermati, si vede per ogni punto l'esito a parole, con la frase
detta e quella della pagina affiancate. Il riscontro breve e la ripetizione di un punto arrivano con la O4.

## Che cosa fa

- `POST /v1/oral/sessions/{id}/compare` con `requestId`, revisione della griglia e turni con la loro revisione. La
  chiamata a `passo-ai` è fuori transazione. Al ritorno si scrive solo se griglia, turni e fonti sono ancora quelli
  mandati; altrimenti il risultato si butta (409). Stesso `requestId`: nessuna seconda chiamata.
- Le prove stanno in `app.oral_evidence`: esito, citazioni, parti mancanti, motore e versione, legate alle revisioni.
  Se cambia un testo, un punto o il materiale, o una fonte si elimina, le righe si cancellano.
- La risposta del motore si ricontrolla nel core con lo stesso validatore: frase inventata, esito «Da verificare»;
  punto sconosciuto, confronto rifiutato (503).
- Fonti in conflitto: il passo di una fonte si confronta, con il motore a regole, con i punti presi dalle altre. Se
  risulta un contrasto, i due punti restano «Da verificare» finché lo studente non sceglie; la scelta resta.
- Punti senza elementi (aggiunti dallo studente, o con l'idea riscritta): gli elementi si ricavano dal passo citato.
  Se non bastano: «Da verificare» con il motivo.
- Nessuna percentuale, voto o punteggio.

## Fornitore

`allow_provider` (contratto privato) è vero solo per le famiglie di prova o con il consenso ai documenti; il servizio
ai chiama il fornitore solo se anche `PASSO_AI_ORAL_LIVE=1` e le pagine sono di materiali ammessi, altrimenti usa le
regole. Il passo usato per cercare conflitti non va mai a terzi. La schermata dice se è a regole o un modello.

## Migrazione

`0021_oral_evidence`: tabella `oral_evidence` (RLS), colonne `concept_id` e `question` su `oral_turn` (servono a O4 e
O5), colonne della richiesta e dei conflitti su `oral_session`. Senza la 0021 il confronto non compare
(`config.compare` falso, rotta 404) e O1 e O2 restano come prima; senza la 0020 resta la O1.

## Prove

| Prova | Come | Esito |
|---|---|---|
| OR07 | parafrasi con lo stesso esito della frase letterale; i soli nomi «da completare» | superata |
| OR08 | parti invertite con le due frasi; battaglia omessa «non ne hai parlato» | superata |
| OR09 | «Asio» corretto in «Azio»; testo cambiato a confronto in corso: risposta buttata | superata |

`tests/integration/test_oral_compare.py` (18) e `apps/web/e2e/cr004-o3-confronto.spec.ts` (3); O1 e O2 nel browser
ripetute (21 superate). pytest di oral, isolamento, ai, core e contratti: 507 superati. vitest 97.

- **Replay o regole:** il motore è quello a regole, vero; il testo nelle prove è scritto a mano.
- **Fornitore LIVE:** solo client finto.
- **A mano:** screenshot a 810×1080, 1080×810, 390×844 e tema scuro in `passo/cr-004-o3/`.

## Limiti

- I limiti del motore a regole restano quelli di [confronto-O3.md](valutazione/confronto-O3.md).
- Il conflitto tra fonti si vede solo se il punto di una delle due ha relazioni o date riconoscibili. Un punto
  aggiunto a mano non ha elementi e non fa emergere conflitti.
- Non provato su iPad, Safari o WebKit; nessuna famiglia vera.
