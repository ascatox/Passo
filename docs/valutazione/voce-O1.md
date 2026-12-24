# Trascrizione locale · misura O1

Generato da `make voce-misura` (`scripts/misura_voce.py`) il 2026-12-24. **Solo voce sintetica** (pico2wave, italiano): non dice come va con la voce di un ragazzo, con rumore, con un microfono di iPad o con l'accento. Una sola esecuzione per traccia.

## Ambiente

- Hardware: Intel(R) Xeon(R) Processor @ 2.10GHz, 4 core, 16 GB di RAM, Linux x86_64, senza GPU.
- Modello: Whisper small (CTranslate2), int8, faster-whisper 1.2.1, ctranslate2 4.9.4, av 16.1.0, thread predefiniti.
- Opzioni: `language=it`, `condition_on_previous_text=False`, `vad_filter=True`, `word_timestamps=True`, nessun `initial_prompt`.
- Modello pronto dopo 2,2 s dall'avvio del servizio (già sul disco). Picco di memoria del processo: 891 MB.

## Durata e tempi

Fattore tempo reale = tempo di trascrizione / durata dell'audio (sotto 1 è più veloce del parlato).

| Traccia | Durata audio | Trascrizione | Fattore tempo reale | Errore sulle parole | Intervalli incerti |
|---|---:|---:|---:|---:|---:|
| 1 min (wav) | 68,1 s | 9,2 s | 0,14 | 6,8% (147 parole) | 2 |
| 3 min (wav) | 186,1 s | 25,1 s | 0,13 | 6,3% (398 parole) | 7 |
| 5 min (wav) | 304,5 s | 42,2 s | 0,14 | 9,7% (648 parole) | 13 |

Carico del computer prima di ogni traccia (media a 1 minuto, di tutti i processi): 1 min 1,7, 3 min 2,1, 5 min 3,1. Con 4 core un carico alto di altri programmi allunga molto i tempi.

## Termini chiave e date

Occorrenze riconosciute con la grafia esatta / occorrenze lette. Una grafia diversa conta come errore.

| Termine | 1 min | 3 min | 5 min |
|---|---:|---:|---:|
| Azio | 0/0 | 0/0 | 1/1 |
| Filippi | 0/0 | 2/2 | 2/3 |
| Ottaviano | 0/0 | 3/3 | 10/10 |
| Antonio | 0/0 | 5/5 | 12/12 |
| Lepido | 0/0 | 0/1 | 2/4 |
| Cleopatra | 0/0 | 0/0 | 2/3 |
| Bruto | 1/1 | 3/3 | 3/3 |
| Cassio | 1/1 | 3/3 | 3/3 |
| triumvirato | 0/0 | 2/2 | 2/3 |
| Anni (a.C.) | 3/3 | 6/6 | 10/10 |

## Silenzio e formati

«Silenzio» = due frasi separate da 20 secondi di silenzio nello stesso segmento. La prima frase dura circa 2,9 s.

| Prova | Byte | Trascrizione | Durata letta | Pezzi (inizio-fine, s) | Errore sulle parole |
|---|---:|---:|---:|---|---:|
| silenzio di 20 s, wav | 854956 | 2,0 s | 26,7 s | 0,0-2,4, 22,9-26,1 | 26,7% |
| silenzio di 20 s, webm/opus | 40337 | 2,0 s | 26,7 s | 0,0-2,3, 22,9-26,2 | 20,0% |
| silenzio di 20 s, mp4/aac | 59799 | 1,8 s | 26,8 s | 0,0-2,4, 22,9-26,1 | 26,7% |
| traccia da 1 minuto, webm/opus | 256129 | 9,5 s | 68,1 s | 10 pezzi | 6,8% |
| traccia da 1 minuto, mp4/aac | 536681 | 9,2 s | 68,1 s | 10 pezzi | 6,8% |
| traccia da 1 minuto, ogg/opus | 240182 | 7,8 s | 68,1 s | 10 pezzi | 6,8% |

## Che cosa è uscito dalle prove con il silenzio

Testo dettato: «Ottaviano vinse la battaglia di Azio. Dopo la vittoria l'Egitto diventò una provincia romana.»

- silenzio di 20 s, wav: «Ottaviano vince la battaglia di Azzio. Dopo la vittoria legitto diventò una provincia romana.»
- silenzio di 20 s, webm/opus: «Ottaviano vince la battaglia di Azio. Dopo la vittoria legitto diventò una provincia romana.»
- silenzio di 20 s, mp4/aac: «Ottaviano vince la battaglia di Azzio. Dopo la vittoria legitto diventò una provincia romana.»
