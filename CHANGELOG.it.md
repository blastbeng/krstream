# Changelog

[English](CHANGELOG.md) · [한국어](CHANGELOG.ko.md) · Italiano

Tutte le modifiche rilevanti di questo progetto sono documentate in questo file.

Il formato segue [Keep a Changelog](https://keepachangelog.com/it/1.1.0/) e il progetto aderisce al
[Versionamento Semantico](https://semver.org/lang/it/).

## [Unreleased]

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

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
