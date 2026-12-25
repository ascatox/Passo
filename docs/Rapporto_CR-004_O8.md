# CR-004 · O8 · Memoria e ripasso adattivo

24 dicembre 2026. Ciò che si è ripetuto resta come esito (senza frasi), torna a distanza, si può mettere in agenda e
condividere con un adulto. Nessun voto.

## Che cosa fa

- **Da rivedere:** punti parziali, con indizio o guidati, dal giorno dopo. Intervalli di 1, 3 e 7 giorni, mai oltre il
  giorno prima della verifica se è nota (ma mai prima di domani). Il motivo è scritto a parole.
- **Ripasso veloce:** fino a tre domande di una materia, con una domanda diversa da quella usata. Ci si ferma quando si
  vuole: il punto resta aperto. Riepilogo breve.
- **Progresso:** «Ieri ti è servito un indizio. Oggi hai ricostruito…» solo con due tentativi comparabili: stesso
  punto, stessa versione della fonte e delle regole, domanda che chiede almeno le stesse cose, non più strumenti.
- **In agenda:** anteprima, conferma, un impegno di studio di un blocco al massimo. Il piano accettato non cambia.
- **Condivisione:** punti scelti, anteprima, scadenza (7 giorni, modificabile), revoca. Titoli, esiti, aiuti e pagine:
  niente audio, frasi, note o contestazioni. Non parte nessun messaggio.
- **PIN:** le prove salvate e le risposte a metà si aprono dopo il PIN. Come per le note, è una protezione
  dell'interfaccia: il server non la controlla a ogni richiesta.

## Scelte da sapere

- La memoria si salva solo alla chiusura, per gli esiti scelti. Gli esiti contestati non generano proposte; senza una
  frase a sostegno un punto non conta mai come riuscito.
- Il ripasso in agenda è proposto dal piano solo nel suo giorno.
- Se c'è già un impegno uguale non se ne crea un altro.
- Di una condivisione chiusa resta la riga senza contenuto (serve a rispondere 410). Eliminando la prova se ne va
  tutto. Le scadute si cancellano alla lettura o dal controllo periodico: se il servizio dorme, al risveglio.
- **Competenze CR-003:** c'è il punto di aggancio (`CONCEPT_SKILLS`, vuoto). Nessuna mappatura inventata e nessun
  effetto sulle competenze.
- Il README pubblico non cambia: la funzione è spenta in produzione.

## Migrazione

`0025_oral_memory`: `oral_result`, `oral_agenda`, `oral_share` (RLS, cancellazione della famiglia, reset) e modalità
`QUICK`. Ha il ritorno. Senza, queste funzioni non compaiono e le rotte danno 404. Guida: [Migrazioni_CR-004.md](Migrazioni_CR-004.md).

## Prove

| Prova | Come | Esito |
|---|---|---|
| OR22 | giorno dopo, domanda diversa, frase documentata, punto saltato aperto; ricalcolo ed esiti contestati | superata |
| OR23 | anteprima e annulla senza scritture, doppia conferma, un impegno, un blocco, piano invariato | superata |
| OR24 | anteprima, contenuto, revoca, scadenza e sweeper, altra famiglia 404, PIN | superata |
| Demo | giorno 1 e giorno 2 di seguito | superata |
| Migrazioni | 0018 → head → 0018 → head con dati | superata |

- Browser: OR22–OR24 e demo in Chromium e WebKit.
- Il «giorno dopo» è simulato spostando indietro le date dei dati sintetici.
- Testo scritto a mano e confronto con le regole in tutte le prove O8.
- A mano: screenshot in `passo/cr-004-o8/`.

## Limiti

- Nessuna prova su iPad, con uno screen reader vero, con la voce vera o con uno studente.
- Gli intervalli 1, 3, 7 sono una scelta semplice, non validata.
- Se si cancella a mano l'impegno e si ripete la stessa conferma, il server risponde che c'era già.
- La frase di progresso dice «da solo» per tutti: non conosce il genere di chi studia.
