# CR-004 · O2 · Materiale e punti attesi

24 dicembre 2026. Si sceglie il materiale, si controllano i punti attesi e si conferma il perimetro. Il confronto con
la spiegazione non c'è ancora (O3) e la schermata lo dice in una riga, senza pulsanti.

## Che cosa fa

- **Da Oggi.** «Ripeti» sui blocchi di oggi di studio o verifica, o con un materiale collegato. Azione secondaria:
  «Inizia», «Riprendi» e «Ho finito» restano come prima. La prova è legata al blocco e il piano non cambia.
- **Proposta del materiale**, solo con un legame affidabile: materiale già usato per lo stesso impegno, pagine del
  compito presenti in una fonte della stessa materia, oppure l'ultimo usato per ripetere la stessa materia. Mai una
  fonte di un'altra materia: quella si apre apposta con «Mostra l'altro materiale».
- **Scelta.** Fonti e pagine (al massimo 5 fonti e 20 pagine), appunti incollati (8000 caratteri) o solo riascolto.
- **Punti attesi.** Il motore propone da 0 a 7 punti dalle sole pagine scelte. Il core accetta la risposta solo se ogni
  frase citata sta nella pagina indicata. Si escludono, si correggono titolo e idea, si aggiungono scegliendo una frase.
- **Perimetro.** Ogni modifica chiede una nuova conferma. Se la fonte è eliminata o cambia versione, i passi risultano
  non disponibili e si scelgono di nuovo le pagine.

## API (/v1/oral)

`GET materials`, `PUT sessions/{id}/materials`, `POST sessions/{id}/concepts` (proposta, con `requestId`),
`PATCH sessions/{id}/concepts/{conceptId}`, `POST sessions/{id}/grid/concepts` (aggiunta),
`POST sessions/{id}/grid/confirm`. L'aggiunta ha un percorso suo, diverso da quello della proposta, per non avere due
corpi sulla stessa rotta. `OralSessionView` acquista `grid`, `materials`, `pastedText`, `compareReady`,
`compareBlocked`; `DeletionImpact` acquista `oralQuotesRemoved`.

## Dati e cancellazione

- `0020_oral_concepts`: `app.oral_source`, `app.oral_concept` e colonne nuove in `app.oral_session`. Con la sola 0019
  la O1 funziona come prima (`grid` nullo, rotte del materiale 404).
- Eliminando una fonte spariscono le frasi citate e tutto ciò che il punto aveva preso da lì. Restano titolo, pagina
  e versione; l'idea resta solo se l'ha riscritta lo studente.
- Chiudendo senza conservare il testo, o allo scadere dei 30 giorni, restano titolo, pagina e versione. Frasi e
  appunti incollati spariscono. Scarto, scadenza dopo 24 ore e «Elimina tutti i miei dati» tolgono tutto.
- I log non contengono testi.

## Scelte da confermare

- La schermata «Pronto?» mostra il materiale e «Inizia a ripetere». Il microfono parte subito, il materiale si salva
  con la prima risposta (o quando si aprono i punti).
- Senza legame affidabile la scelta non è un passaggio obbligato: si può iniziare e solo riascoltarsi.
- Cambiare pagine, fonte o appunti scarta la griglia di prima, comprese le correzioni fatte.
- «Ripeti» compare anche sulle altre righe di studio del piano, non solo nel blocco in cima.
- Aprendo i punti prima di parlare la prova nasce sul server e, se si esce, resta tra le «Prove a metà» per 24 ore.

## Prove

Esiti OR04–OR06 e conteggi nella sezione O2 di [UX_progress.md](UX_progress.md).

- **Motore:** quello a regole di `passo-ai`, vero e in locale. Per la scheda sintetica usa la griglia curata
  (`synthetic/oral/augusto.concepts.json`), quindi OR04 non misura la qualità dell'estrazione su testi nuovi.
- **Trascrizione:** nelle prove O2 nel browser il testo è scritto a mano; il microfono finto serve solo a verificare
  che durante l'ascolto la scaletta non ci sia.
- **A mano:** screenshot a 810×1080, 1080×810 e 390×844, chiaro e scuro, in `passo/cr-004-o2/`.

## Non provato

- Safari su iPad, app dalla schermata Home, WebKit di Playwright.
- Documenti veri (foto, PDF di libri) e materie diverse da quelle sintetiche.
- Adattatore `LIVE` con un fornitore: resta spento.
- La suite pytest completa non è stata ripetuta dopo l'aggiornamento delle 7 prove: sono stati rilanciati i nove file
  toccati.
