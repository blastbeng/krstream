# Contribuire

Language: [English](../en/contributing.md) · [한국어](../ko/contributing.md) · [Italiano](contributing.md)

Adapter, correzioni ai parser, traduzioni e documentazione sono benvenuti. Il repository è pubblico:
tratta ogni byte come pubblico.

## Regole di base

- **Mai segreti.** Nessuna credenziale, token, cookie, file di sessione, hostname, indirizzo LAN o percorso
  personale in codice, documenti, test, log o screenshot. `scripts/check_no_secrets.py` gira in CI
  e fa fallire la build al primo riscontro.
- **Nessuna pagina catturata nel repository.** L'input dei test si costruisce in codice
  (`backend/tests/pages.py`): una cattura ripulita è ciò che leggi mentre scrivi il generatore, non
  ciò che committi.
- **I test sono test, non dati.** A runtime non si serve mai nulla da una pagina salvata.
- **La cortesia è una funzione.** Nessun polling più rapido di dieci minuti per adapter, nessuna tempesta
  di retry, nessuna elusione dei controlli di accesso di una sorgente.
- **Linguaggio neutro.** Il progetto tratta sorgenti comunitarie non ufficiali: niente parole come
  "piracy", "cracked", "warez", "illegal", "scene" o "rip" in nomi, documenti, commit o release.
- **MIT in, MIT out.** Contribuendo accetti che il tuo codice sia distribuito con la licenza del progetto.
  Il codice derivato da un altro progetto mantiene licenza e attribuzione di quel progetto.

## Sviluppo

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
```

Documentazione:

```sh
pip install -r requirements-docs.txt
mkdocs serve
```

Tutto ciò che la CI controlla deve passare prima in locale. La CI non usa mai la rete: i test dei parser
girano su pagine generate in codice.

## Test

- Test unitari dei parser con le pagine in codice; un test del parser deve fallire quando la pagina
  generata smette di corrispondere al parser.
- Uno smoke test dal vivo per adapter si esegue a mano su una macchina autorizzata a raggiungere la
  sorgente e il risultato si riporta nella pull request, non si ripete in CI.
- Ogni correzione di un parser porta con sé la più piccola modifica alla pagina in codice che
  riproduce il guasto.

## Struttura

| Percorso | Contenuto |
| --- | --- |
| `backend/` | Servizio FastAPI, adapter, ciclo di polling, database, test |
| `addon/` | Add-on Kodi, impacchettato in zip dalla CI |
| `scripts/` | Script di deploy, release e igiene del repository |
| `docs/` | Sito di documentazione, inglese / coreano / italiano |
| `.github/workflows/` | Lint, test, build dell'immagine, pubblicazione dell'immagine, packaging add-on, Pages, bozza di release |

## Commit e release

- Commit piccoli e mirati; un passo di roadmap per release.
- L'immagine container è costruita e pubblicata dalla pipeline, mai da una workstation. Una release
  pubblica esattamente due tag da una sola build — la `<version>` immutabile e `latest`, lo stesso
  digest; un push di branch compila l'immagine e non pubblica nulla. Lo stack esegue `latest`. La
  pipeline fa login con i secret del repository, che non finiscono mai in un file committato.
- Le note di release vengono da `CHANGELOG.md` (formato Keep a Changelog) e sono pubblicate da un'esecuzione
  `workflow_dispatch`, non a mano.
- L'inglese è la lingua predefinita; le traduzioni coreana e italiana si aggiornano nella stessa modifica.

## Politica linguistica

L'inglese è la lingua predefinita (`README.md`, `docs/en/`). Coreano (`README.ko.md`, `docs/ko/`) e
italiano (`README.it.md`, `docs/it/`) vanno tenuti sincronizzati a ogni release: una pull request che cambia
il comportamento senza aggiornare le tre lingue è incompleta.

## Segnalare problemi

Includi l'output di `/v1/health`, il nome dell'adapter, l'endpoint e il codice di stato, e i log oscurati.
Non incollare mai token, cookie, hostname o indirizzi LAN.
