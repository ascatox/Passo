# Confronto orale · valutazione O3

CR-004 · 24 dicembre 2026 · motore `rules-1` (regole locali, senza rete e senza costi).

## Come ripetere

```
make eval-oral                    # rapporto in var/eval
make eval-oral ARGS="--strict"    # esce con 1 se fallisce un caso non marcato come limite
uv run pytest services/ai/tests/test_oral_rules.py
```

## Metodo

- Casi in `synthetic/oral/confronto.casi.json`: testo «confermato» scritto a mano, pagine scelte e, se serve, domanda,
  turno su un punto o turno di correzione. La griglia è quella curata di `synthetic/oral/augusto.concepts.json`.
- Per ogni concetto si confrontano lo stato e `self_corrected`. Un concetto non elencato deve risultare
  `NOT_MENTIONED`: un contrasto o un «incompleto» in più fa fallire il caso.
- Gli attesi sono stati scritti prima di far girare il motore e poi non sono stati cambiati.
- I casi sono di chi ha scritto il motore: non sono una prova indipendente. Nessuno viene da studenti veri, nessuno
  passa dalla trascrizione vocale.

## Esiti

| Serie | Quando è stata scritta | Primo colpo | Dopo le correzioni |
|---|---|---|---|
| prima (8 casi del paragrafo 7 della CR e 59 formulazioni) | prima del motore | **51 su 67** | 66 su 67 |
| seconda (24 formulazioni) | dopo le prime correzioni, prima di eseguirle | **22 su 24** | 24 su 24 |
| regressioni sui contrasti falsi (6) | dopo averli trovati: non valgono come misura | non applicabile | 6 su 6 |
| limiti noti (7) | dopo, per documentarli | non applicabile | 0 su 7 |

Totale attuale: **96 su 104**. Gli 8 non superati sono tutti marcati `known_limit`.
La seconda serie è stata scritta conoscendo come è fatto il motore: 22 su 24 è un tetto ottimistico. Su frasi di
studenti veri c'è da aspettarsi meno.

Gli 8 casi del paragrafo 7 della CR, al primo colpo: 5 superati. Fallivano il secondo giorno (Filippi e titolo) e la
correzione «è il contrario». Ora passano tutti e 8.

Cosa è stato corretto:

- un luogo di contorno nel concetto del titolo toglieva ad Azio il carattere distintivo;
- una correzione ritirava anche luogo e avversari, non solo l'affermazione;
- la data sbagliata non veniva contestata (conseguenza del primo punto);
- in una risposta a domanda ora si chiede solo ciò che la domanda chiede;
- contrasti falsi, l'errore più grave: «si scontrarono… e persero», «…che li sconfissero», «non riuscì a
  sconfiggere», «non si proclamò re, ma il Senato gli diede…», una data seguita da «l'anno dopo», il solo «Senato»
  accanto a una data in un testo lungo e fedele. Questi sei sono stati trovati con prove mirate, non dai casi: è
  ragionevole che ne esistano altri.

## Limiti noti

- Lessico chiuso: verbi come «mettere in fuga», «schiacciare», «umiliare» e parafrasi lontane («aveva in mano lo
  Stato», «lo onorò») non sono riconosciuti. L'esito è di solito «incompleto».
- Non si risolvono i riferimenti «i primi», «il secondo», né un soggetto sottinteso tra due episodi nella stessa frase.
- «Non X ma Y» può restare incompleto.
- Un solo nome distintivo basta per «incompleto», anche se si parla d'altro (il «Senato» che dichiara guerra).
- Un luogo storpiato o simile («Anzio») non è un contrasto: resta incompleto con segnalazione.
- La griglia considera essenziale la data di C1: «formarono il triumvirato» senza «43» è incompleto.
- Concetti ricavati dalle regole (materiale non curato): pochi elementi, quasi nessuna relazione. Il confronto è molto
  più grossolano che sulla griglia curata, e i titoli possono essere poco sensati.
- Il motore capisce solo vincitori e vinti, alleanze, conferimenti e successioni. Fuori da questo schema conta elementi
  e verbi.

## Tempi

Testo ripetuto da `synthetic/oral/ripetizione-lunga.txt`, 130 parole al minuto, segmenti di 60 parole, 7 concetti,
20 ripetizioni. Solo confronto e validazione: senza HTTP e senza trascrizione (misurata a parte in `voce-O1.md`).

| Parlato | Parole | Segmenti | Mediana | Massimo |
|---|---:|---:|---:|---:|
| 1 minuto | 130 | 3 | 7,5 ms | 10,5 ms |
| 3 minuti | 390 | 7 | 17,6 ms | 23,0 ms |
| 5 minuti | 650 | 11 | 28,3 ms | 40,5 ms |

Hardware: Intel Xeon 2,10 GHz, 4 core (macchina virtuale), 16 GB, Linux x86_64, Python 3.13.18. I tempi variano tra
un'esecuzione e l'altra (per 5 minuti si è vista una mediana tra 28 e 39 ms). Nessuna misura su altro hardware.
Costo: zero.

## Adattatore LIVE

Spento di default. Si accende solo con `PASSO_AI_MODE=LIVE` e `PASSO_AI_ORAL_LIVE=1`, con il tetto di spesa di
sempre, e accetta solo fonti del catalogo dei materiali sintetici. Provato **solo con un client finto**: nessuna
chiamata vera, quindi qualità, tempi e costo del modello sono sconosciuti. Per le pagine con griglia curata i concetti
non si chiedono al fornitore. Se il fornitore fallisce o risponde male l'errore è `AI_UNAVAILABLE` o
`INVALID_RESPONSE`, senza ripiegare sulle regole.
