# Changelog

[English](CHANGELOG.md) · [한국어](CHANGELOG.ko.md) · Italiano

Tutte le modifiche rilevanti di questo progetto sono documentate in questo file.

Il formato segue [Keep a Changelog](https://keepachangelog.com/it/1.1.0/) e il progetto aderisce al
[Versionamento Semantico](https://semver.org/lang/it/).

## [Unreleased]

## [0.3.0] - 2026-11-29

Passo 3 della roadmap: il nucleo del backend. Esistono il contratto degli adapter, lo schema SQLite con
migrazioni additive e il parser della sorgente primaria, coperti da trentasei test offline. Non ci sono
ancora server HTTP, ciclo di polling né container: arrivano con il passo 4.

### Aggiunto

- `backend/krstream/`, un nucleo con sola libreria standard: `htmltree.py` (un piccolo albero HTML in
  sola lettura su `html.parser`), `models.py` (`ContentItem` e `ResolvedStream` normalizzati),
  `adapters/base.py` (il contratto `SourceAdapter` con `fetch` iniettata), `adapters/primary.py` (il
  parser e il percorso del player al momento del click) e `db.py` (persistenza).
- `backend/krstream/migrations/0001_initial.sql`, applicata in ordine di nome e registrata in
  `schema_migrations`: `series`, `items`, `adapters`, uniche su `(source, source_id)`.
  `first_seen_at` viene scritto una volta, `last_seen_at` a ogni polling, e vengono salvati sia
  l'orario relativo originale sia il valore assoluto che ne deriva.
- `backend/krstream/adapters/primary.py` legge la griglia renderizzata dal server (titolo, numero
  dell'episodio, miniatura, data, orario relativo di caricamento, canale), costruisce il percorso del
  player al click ed estrae l'URL del media dalla pagina del player. Se la pagina cambia forma solleva
  `SourceGone` invece di restituire una lista vuota.
- Trentasei test in `backend/tests/`: l'albero HTML, il parser della griglia sulla cattura committata,
  i titoli coreani, le varianti di orario relativo, la pagina del player, il registro degli adapter,
  l'idempotenza delle migrazioni, un polling ripetuto che non inserisce nulla, la query delle novità e
  un database che sopravvive alla chiusura e riapertura del file.

### Modificato

- Le catture committate in `fixtures/primary/2026-11-29/` sono ora completamente sanificate: host e
  marchio della terza parte sono diventati `source.invalid` / "Primary Source", i nomi dei caricatori
  `channelNN`, e l'id analytics, l'account delle unit pubblicitarie e il nome del tema sono stati
  neutralizzati. Il README delle catture documenta ogni sostituzione.

### Verificato

- `ruff check`, `ruff format --check` e `python -m pytest -q` (36 test) passano, e
  `scripts/check_no_secrets.py --all` passa sull'albero di lavoro.
- Lo stesso parser è stato eseguito a mano sulle pagine di categoria reali dalla macchina di sviluppo:
  drama 180 elementi, variety 180, news 180, movie 60, golf 60, con 44 elementi marcati dello stesso
  giorno ("오늘"); una pagina player reale ha restituito l'URL della playlist HLS, come riportato nello
  spike. Nulla è stato servito da una cattura committata, ed è ciò che il nuovo test di regressione
  verifica.
- La riproduzione è invariata rispetto allo spike: l'host dei media rifiuta ancora questa rete per ogni
  percorso sotto il suo prefisso, quindi l'adapter primary resta su elenco e novità finché quel
  blocco non sarà spiegato.

## [0.2.0] - 2026-11-29

Passo 2 della roadmap: scheletro del repository, integrazione continua e sito di documentazione in tre
lingue. Ancora nessun codice a runtime: il backend arriva con il passo 3, il container e `deploy.sh` con il
passo 4, l'add-on con il passo 5.

### Aggiunto

- Scheletro del repository: `LICENSE` (MIT), `.editorconfig`, un `.gitignore` che esclude segreti, dati di
  runtime e output di build, `.env.example` con soli segnaposto, e la struttura `backend/`, `addon/`,
  `scripts/`, `fixtures/`, `docs/` a cui fa riferimento la roadmap.
- `README.md` in inglese (predefinito) più `README.ko.md` e `README.it.md`, ciascuno con diagramma
  dell'architettura, tabella di stato della roadmap, flusso di avvio rapido, tabella delle sorgenti e
  selettore di lingua.
- `CONTRIBUTING.md` in inglese, coreano e italiano, e la versione estesa in `docs/<lang>/contributing.md`.
- Sito di documentazione per GitHub Pages (`mkdocs.yml` più `requirements-docs.txt`), navigazione in
  inglese / coreano / italiano e undici pagine per lingua: panoramica, avvio rapido, installazione
  dell'add-on, configurazione, architettura, sorgenti e adapter, risoluzione dei problemi, domande
  frequenti, contribuire, licenza e il report dello spike del passo 1.
- Traduzioni di questo file in coreano e italiano (`CHANGELOG.ko.md`, `CHANGELOG.it.md`).
- GitHub Actions:
  - `ci.yml` — igiene del repository, `ruff check` e `ruff format --check`, test unitari e sulle fixture
    offline (saltati finché il backend non esiste), build della documentazione in modalità strict e build
    dell'immagine del backend che si attiva quando compare `backend/Dockerfile`;
  - `pages.yml` — costruisce il sito, rifiuta dati privati nell'artefatto pubblicato e distribuisce su
    GitHub Pages;
  - `release.yml` — release `workflow_dispatch` che estrae la sezione di `CHANGELOG.md` per la versione
    richiesta e impacchetta lo zip dell'add-on quando l'add-on esiste.
- `scripts/check_no_secrets.py`, un controllo senza dipendenze che fallisce su indirizzi IPv4 privati,
  percorsi home personali, hostname in stile LAN, assegnazioni simili a credenziali, formati di token noti
  e valori di cookie di sessione nei file pubblicati.
- `scripts/changelog_section.py`, usato dal workflow di release perché un tag non possa mai pubblicare una
  voce di changelog vuota.

### Verificato

- Il sito di documentazione viene costruito in modalità strict con la navigazione in inglese, coreano e
  italiano, e le pagine generate non contengono dati privati.
- `ruff check` e `ruff format --check` passano su ogni file Python del repository.
- Il controllo di igiene passa sull'intero albero di lavoro e, di proposito, fallisce su un file contenente
  un indirizzo IPv4 privato (provato e rimosso) e su un'assegnazione simile a credenziali (provata e
  rimossa).
- Ogni affermazione di roadmap nei README e sul sito è marcata fatto, prossimo o pianificato: nulla che non
  esista viene descritto come funzionante.

## [0.1.0] - 2026-11-29

Primo passo della roadmap: lo spike sulla sorgente primaria di terze parti. Solo documentazione, nessun
codice del servizio.

### Aggiunto

- Report dello spike sul resolver della sorgente primaria in inglese, coreano e italiano
  (`docs/en|ko|it/spike-primary-source.md`), con le prove per le tre domande aperte: se serve un login, se
  una sorgente è riproducibile da un client HTTP semplice e se l'URL porta token legati alla sessione o una
  scadenza.
- Fixture sanificate catturate dal vivo sul Docker host (`fixtures/primary/2026-11-29/`): la griglia di
  categoria, la pagina video, la pagina del player che contiene l'URL del media e le intestazioni di rifiuto
  del CDN, più un README che descrive la cattura e la sanificazione.

### Risultati

- L'URL del media viene reso nella pagina del player dal server: non c'è una XHR delle sorgenti e non c'è un
  passo di login da replicare. Un `GET` sulla pagina del player è tutto il resolver.
- L'URL della playlist non ha query string, firma né scadenza, e nessun cookie viene inviato al media edge,
  quindi non c'è nulla di legato alla sessione da mantenere vivo sul backend.
- La riproduzione è rifiutata dal CDN per ogni percorso sotto `/A/`, sia per client semplici sia per un
  browser reale con lo stack pubblicitario raggiungibile, da questa rete. La corsia elenco funziona; la
  corsia di riproduzione di questa sorgente è bloccata sotto il livello dell'account.

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/blastbeng/krstream/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
