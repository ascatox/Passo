# Fase 4 · Studio · Rapporto di consegna

18 dicembre 2026 · Implementazione di B13, B14 e B17 (Roadmap, fase 4, stima 6,5 giornate) da parte di un coding
agent in un ambiente Linux temporaneo. Solo locale: nessuna risorsa cloud, nessuna spesa, nessuna chiamata a
servizi AI a pagamento. Lo studio non usa l'AI: gli aiuti sono contenuti curati («Scheda Passo»). L'indizio AI con
fonte resta a B16 (Fase 5).

## Ambiente delle prove

| Voce | Valore |
|---|---|
| Sistema | Linux x86_64, Docker 29, Python 3.13 (immagini: 3.12), Node 22 |
| Database | `supabase/postgres:15.8.1.085` in compose |
| Supabase Auth | `supabase/gotrue:v2.186.0` in compose |
| Browser | Chromium di Playwright 1.63, viewport 1024×768, locale it-IT, fuso Europe/Rome |
| Servizi | core, ai e worker avviati sull'host; web sia con Vite in sviluppo sia come build (`vite preview`) |

Come nelle fasi precedenti, le immagini Docker non si costruiscono qui: `make up` completo resta verificato dal
job `stack` della CI.

## Cosa c'è

| Blocco | Contenuto | Prove |
|---|---|---|
| B13 · Contenuti | `passo_core/content/fisica.json`: tre esercizi sulla seconda legge della dinamica (20 N / 5 kg, poi forza e massa), quattro passaggi ciascuno, per ogni passaggio Riformula, Indizio, Formula, Esempio diverso. Il risultato e le stringhe vietate restano nel core: il client non li riceve mai | `test_content.py`: nessun aiuto contiene il risultato (anche 4,0 m/s, 4 m/s^2…), primo indizio della Baseline, nessuna fuga nel JSON pubblico |
| B13 · Macchina a stati | `passo_core.domain.study`, funzione pura: lo stato si rifà da tutti gli eventi ordinati per ora del dispositivo e contatore. Attiva, In pausa, Conclusa. Un passaggio alla volta, aiuti in qualsiasi ordine solo sul passaggio corrente, aiuto aperto che resta visibile dopo pausa e ripresa, completamento autodichiarato | `test_study.py` scritto prima del codice (commit separato), più 300 storie casuali con Hypothesis: ordine d'arrivo e duplicati non cambiano nulla, tempo attivo mai oltre il tempo trascorso |
| B13 · API e Studio | Migrazione `0004_study` (`study_session`, `session_event`, `note`, `summary`, RLS forzata). Scheda **Studio**: consegna sempre consultabile, «Ho finito questo passaggio», «Mi sono bloccato», «Pausa», aiuto umano sempre disponibile. In **Oggi** una sola azione primaria, Inizia o Riprendi, sul primo blocco da fare; il blocco passa a «in corso» | `test_study_flow.py` (9 test), TI03 sulle 7 nuove rotte; e2e «B13 · T04 da tastiera» con axe senza violazioni |
| B14 · Offline | Service worker (solo nella build) che tiene in cache l'app e mai `/v1` o `/auth`; IndexedDB con esercizi curati, sessione in corso e coda degli eventi. Ogni azione si salva prima sul dispositivo, poi parte; il server deduplica per `eventId`. Pausa su `visibilitychange`, segnale ogni 30 s, chiusura senza pausa ricostruita all'ultimo segnale (RN02) | `studySync.test.ts`, test di integrazione sulla coda ripetuta e in disordine, e2e «B14 · senza rete» sulla build |
| B17 · Riepilogo | Voci tra cui scegliere: fatto, da fare (anche i blocchi rimasti nel piano), aiuti usati, tempo, domande, note private. Anteprima sul dispositivo per famiglia o tutor; salvata come istantanea delle sole voci scelte; nessun invio | Test di integrazione T08 (a), e2e «B17» con anteprima famiglia e tutor |

### Le prove richieste dalla Roadmap

| Prova | Atteso | Risultato |
|---|---|---|
| Esercizio 20 N / 5 kg | Passaggio «Trova i dati», indizio «Quale grandezza si misura in newton?», formula F = m × a, nessun 4 m/s² | Uguale. Il risultato non compare in nessun aiuto né nella risposta dell'API |
| T04 | Alla fase 2 aprire un indizio, mettere in pausa e chiudere: «Riprendi» riapre la fase 2 con lo stesso aiuto | Uguale con il server e dopo il ricaricamento della scheda; il punto di ripresa è scritto prima di riprendere |
| Pausa e ripresa offline | — | Senza rete: aiuto, pausa, ricaricamento, Riprendi sullo stesso passaggio e aiuto; al ritorno della rete la coda parte e il server ha lo stesso stato |
| RN02 | Il tempo a schermo chiuso non conta | Una pausa nascosta chiude subito il tempo. Un'app uccisa senza pausa conta solo fino all'ultimo segnale ricevuto, anche se riapre tre ore dopo. Nessun timer a schermo |
| T08 (a) | Nota privata e domanda assenti dal riepilogo famiglia | Uguale. La domanda è selezionata solo per il tutor; la nota privata entra solo se lo studente la sceglie |
| Vincoli | Indizio opzionale, aiuto umano accessibile, lo studente decide cosa mostrare | Nessun aiuto si apre da solo; «Chiedi a una persona» è sempre tra le scelte, anche offline; ogni voce del riepilogo si toglie o si aggiunge |

## Esiti delle esecuzioni locali

- **196 test Python** (erano 172): 10 della macchina a stati, 5 dei contenuti, 9 di integrazione sullo studio, TI03.
- **27 unit test web** (erano 16): casi condivisi client e server, coda offline.
- **18 test e2e Playwright** su Chromium contro la build (erano 15), con login reale. Contro Vite in sviluppo
  17 passano e la prova offline si salta da sola, perché il service worker esiste solo nella build. I tre test
  nuovi sono passati quattro volte di fila su entrambi.
- Ruff, snapshot dei contratti e dell'OpenAPI, tipi TypeScript e build di Vite senza errori.

## Scelte da confermare

- **Esempio diverso del caso 20 N / 5 kg.** La Baseline suggerisce 12 N e 3 kg, che danno 4 m/s², lo stesso
  risultato del problema. Ho usato 12 N e 4 kg (3 m/s²).
- **Contenuti.** Tre esercizi e non dieci; testi scritti da me, con l'etichetta «in attesa di revisione del tutor»
  finché il file non riporta un revisore (rischio K6).
- **Una sola sessione aperta per profilo.** Per iniziare un altro esercizio si conclude quello aperto.
- **Tempo.** Segnale ogni 30 s, soglia di 90 s senza segnali oltre la quale il tempo non conta. Il tempo si vede
  solo nel riepilogo, se lo studente lo sceglie.
- **Pausa automatica.** Schermo chiuso o app in secondo piano mettono in pausa; al ritorno basta «Riprendi».
  Anche uscire dalla scheda Studio e rientrare porta a «In pausa».
- **Aiuti.** Si aprono solo sul passaggio corrente. «Chiedi a una persona» non invia nulla: invita a chiedere a un
  adulto o al tutor e permette di scrivere la domanda, che resta tra le note.
- **Riepilogo.** Per la famiglia sono scelti all'inizio «Fatto» e «Da fare»; per il tutor anche aiuti usati e
  domande. Tempo e nota privata mai. Il riepilogo richiede la rete (l'istantanea è salvata sul server).
- **Piano.** «Inizia» in Oggi mette il blocco «in corso»; la fine dell'esercizio non lo segna come fatto: resta
  «Ho finito» in Oggi, con l'ora.
- **Offline.** Iniziare un esercizio e accedere richiedono la rete. La riapertura offline vale per la stessa
  scheda (ricaricamento, app riaperta da Safari): l'accesso è in `sessionStorage` come deciso in Fase 2, quindi
  una scheda nuova chiede di nuovo il login. All'uscita la coda non ancora inviata resta sul dispositivo, note
  comprese: su un dispositivo condiviso serve il PIN proposto in §3.12, non ancora fatto.
- **Ora degli eventi.** Vale l'orologio del dispositivo; un orario oltre 5 minuti nel futuro del server viene
  riportato all'ora del server.
- **Percorsi.** `/v1/study/exercises`, `/v1/sessions` (+ `/events`, `/summary-items`, `/summaries`),
  `/v1/profiles/{id}/sessions`, `/v1/summaries/{id}`. `POST /sessions/{id}/help` dell'architettura arriva con
  l'indizio AI (B16): oggi gli aiuti aperti sono eventi della coda, così funzionano anche offline.

## Non provato

- **Safari reale su iPad, anche offline.** WebKit non è installato qui. La prova offline automatica gira solo su
  Chromium; su iPad va fatta a mano con `make ipad-offline` (build con service worker su HTTPS). Il certificato
  è autofirmato: se Safari non lo considera valido, il service worker non si registra e la riapertura senza rete
  non funziona, mentre pausa e ripresa senza rete nella stessa pagina sì.
- **RN06 (apertura di una sessione dalla cache entro 1 s).** Non misurato: va fatto sull'iPad di riferimento.
- **`make up` con le immagini su questo ambiente.** Da verificare nel job `stack` della CI.
- **Revisione didattica.** Testi degli aiuti, ordine dei passaggi e quantità di aiuto vanno visti con il tutor.
- **Giornate effettive.** Non misurabili per un coding agent in giornate-persona.

## Demo della fase (Roadmap: «Esercizio 20 N / 5 kg, pausa, ripresa offline, riepilogo selettivo»)

1. `make up migrate seed`, poi accedi come `profilo-a@passo.test`.
2. Facoltativo: in Oggi accetta un piano con un'attività di Fisica (Fase 3) e premi «Inizia».
3. Studio: «Inizia» su «Forza e massa: trova l'accelerazione». Passaggio 1, «Mi sono bloccato», «Indizio»:
   «Quale grandezza si misura in newton?», con l'etichetta «Scheda Passo». «Ho finito questo passaggio».
4. Passaggio 2: apri un aiuto, poi «Pausa». Chiudi e riapri la scheda: «Riprenderai da: passaggio 2 di 4…»,
   «Riprendi» riapre lo stesso aiuto.
5. Offline: con la build (`make up`, oppure `make ipad-offline` su iPad) togli la rete, apri un aiuto, «Pausa»,
   ricarica. La pagina si riapre, «Riprendi» torna allo stesso punto; rimessa la rete, le modifiche partono.
6. Scrivi una nota privata e, con «Chiedi a una persona», una domanda. «Ho finito l'esercizio».
7. Riepilogo: «Mostra l'anteprima» per la famiglia (niente nota né domanda), poi per il tutor (c'è la domanda).
8. Per ripartire: `make reset-trials HOUSEHOLD=fam-1` (cancella anche sessioni, note e riepiloghi).

## Cosa richiede autorizzazione

Un progetto Supabase ospitato o un deploy (D1, D3), chiamate reali a un modello (D2, B16), materiali reali di
minori, contenuti reali di un libro di testo.
