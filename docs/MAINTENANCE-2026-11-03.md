# Correzioni VoiceBridge 1.0.4

Le correzioni dell'audit sono applicate ai sorgenti e al bundle locale `dist/VoiceBridge`.
Edge TTS, trascrizione Word, sottotitoli italiani allineati e sintesi XTTS hanno completato prove reali.
Restano gli advisory upstream di Torch e Transformers nel runtime condiviso, descritti sotto.

## Correzioni applicate

- Aggiornate le dipendenze dell'app: Edge TTS 7.3.1, aiohttp 3.14.5, pypdf 6.21.4,
  Qt/PySide6 6.12, PyMuPDF 2.1, Pillow 13 e gli strumenti di sviluppo/build.
- Aggiornati i pacchetti ML compatibili, inclusi Coqui TTS 0.28, trainer 0.4,
  lazy-loader 0.6 e i componenti con patch disponibili senza cambiare lo stack imposto da WhisperX.
- Aggiornato FFmpeg a 9.0.2, dalla distribuzione imageio-ffmpeg 0.8.0, anche nel percorso
  `.stt-bin/ffmpeg.exe` effettivamente scelto dall'app.
- Preservati runtime, modelli e dati personali anche durante `-Clean` e fallimenti intermedi della build.
  Se un ripristino fallisce, i dati di recupero vengono conservati e il problema viene segnalato.
- Corretto il mirror del runtime: la copia dell'interprete base non cancella più i pacchetti ML
  per poi ricopiarli. Il controllo dopo la sincronizzazione confronta 146 distribuzioni coincidenti.
- Apertura DOC con istanza Word dedicata, macro disabilitate, COM inizializzato nel thread e risorse rilasciate.
- Chiusura coordinata dei job; processi figli e discendenti gestiti con un Windows Job Object.
  La chiusura non avvia nuovi job e attende la pulizia, con limite di 15 secondi per i thread residui.
- Audio e timeline precedenti conservati se la nuova conversione fallisce; rollback se fallisce
  la pubblicazione di uno dei due file.
- Salvataggio atomico di impostazioni, profili e dataset, backup `.json.bak` e recupero della copia valida.
  Gli errori di salvataggio delle impostazioni sono visibili; una migrazione fallita conserva il file originale.
- Download dei file XTTS base e di training fissati a una revisione immutabile con SHA-256 atteso.
  Il modello già presente viene caricato tramite percorsi locali espliciti, senza passare dal catalogo Coqui.
- Telemetria Pyannote/OpenTelemetry disabilitata prima di caricare WhisperX; telemetria Hugging Face
  disabilitata nei worker e nella preparazione dei modelli.
- Versioni riproducibili in `constraints/app.txt` e `constraints/ml.txt`; snapshot precedenti conservati
  in `dev/venv-snapshots`. Spec PyInstaller portabile e inclusa nei sorgenti.
- CI estesa a Windows/Python 3.14, controllo build Windows e audit settimanale delle dipendenze app/OCR.

## Verifiche

| Verifica | Esito |
| --- | --- |
| Suite Windows | 325 test passati; inclusi regressioni di scrittura, rollback, build e processi figli reali |
| Ruff | Passato |
| `pip check` app e ML | Nessun requisito incompatibile o mancante |
| Advisory PyPI nell'app | 0 pacchetti segnalati su 54; 0 errori di interrogazione |
| Advisory PyPI nel runtime ML | 2 pacchetti segnalati su 146: Torch e Transformers |
| Edge TTS singolo | MP3 di 30,46 s generato con il workflow dell'app |
| Edge TTS multivoce | MP3 di 6,96 s, timeline con 2 blocchi e voci differenti |
| STT sorgenti, GPU | Whisper large-v3: transcript DOCX con il testo atteso; 69,5 s di esecuzione |
| XTTS sorgenti, GPU | WAV di 4,54 s da riferimento sintetico; worker completato in 87 s |
| STT bundle, GPU | SRT italiano con allineamento completato; 212,8 s al primo avvio verificato |
| XTTS bundle, GPU | Sintesi completata dal runtime distribuito; 82,8 s |
| FFmpeg 9 | Burn-in e embed sottotitoli, rimozione audio, silenziamento, fade e concatenazione MP3 passati |
| PDF | Estrazione testo con pypdf e rendering con PyMuPDF 2.1 passati |
| Interfaccia Qt sorgenti | Costruzione e selezione delle 7 pagine; chiusura con subprocesso attivo passata |
| Eseguibile | Avvio offscreen mantenuto per 20 s, Qt Widgets caricato, nessuna uscita anticipata |
| Codice congelato | 56 moduli `voicebridge` corrispondenti ai sorgenti dopo normalizzazione dei nomi dei file nel bytecode |
| Distribuzione ML | Versioni dei 146 pacchetti coincidenti con l'ambiente sorgente |

Le prove audio usano solo una frase tecnica sintetica e un riferimento vocale generato per il test,
senza documenti o registrazioni personali. I tempi ML comprendono caricamento del modello e compilazione
delle cache: il primo avvio del bundle può richiedere minuti su questo computer.

Evidenze JSON in `dev/audits/2026-11-03-*-validation.json`, con gli inventari di sicurezza
`2026-11-03-app-after.json` e `2026-11-03-ml-after.json`.

## Limiti rimasti

WhisperX 3.8.6 è ancora la versione corrente verificata e richiede Torch 2.8, torchaudio 2.8,
torchvision 0.23, TorchCodec sotto 0.8 e huggingface-hub sotto 1.0. Le ultime release compatibili
verificate sono Torch 2.8.0 e Transformers 4.57.6; non ci sono patch più recenti nei rispettivi rami.
Transformers 5 richiede uno stack Hugging Face incompatibile con questi vincoli.

Gli advisory di Torch e Transformers restano quindi aperti e visibili nell'inventario. Non sono stati
aggirati i controlli del resolver. Per eliminarli occorre migrare il backend o separare e validare
i runtime STT/XTTS. Caricare solo modelli e checkpoint fidati. I conteggi PyPI non dimostrano
la raggiungibilità di ogni advisory e non comprendono l'audit delle librerie native.

Tesseract non è installato: l'OCR end-to-end resta indisponibile finché non viene installato.
Il rendering PDF è verificato. L'automazione Word è coperta da test con oggetti simulati;
nessun DOC reale è stato aperto. Non sono stati eseguiti training XTTS, registrazioni microfono,
una revisione visiva interattiva dell'eseguibile o un collaudo su un secondo PC senza Python.
I nuovi workflow GitHub Actions sono configurati, ma non sono stati eseguiti da remoto in questa sessione.

## Pacchetto locale

Avviare `dist/VoiceBridge/VoiceBridge.exe` e mantenere insieme l'intera cartella.
Il file `VERSION` del pacchetto riporta `1.0.4`. I modelli restano nella cache sorgente già presente;
il fallback del bundle a quella cache è stato verificato, senza duplicare i pesi nel bundle.

SHA-256 dell'eseguibile:

```text
bbc3f027310557099d42624083ed40602ebf4999f473a588673f10f1e9596141
```

Le modifiche sono locali e non è stata pubblicata una release remota. La cartella sperimentale
preesistente `qml_eval/` è stata conservata.
