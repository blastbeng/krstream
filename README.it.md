# krstream

[English](README.md) · [한국어](README.ko.md) · Italiano

**Guide e tutorial sono sul sito della documentazione: <https://blastbeng.github.io/krstream/>** — avvio
rapido, configurazione, installazione dell'add-on con [l'installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip),
il suo auto-aggiornamento, risoluzione dei problemi e FAQ.

[![CI](https://github.com/blastbeng/krstream/actions/workflows/ci.yml/badge.svg)](https://github.com/blastbeng/krstream/actions/workflows/ci.yml)
[![Docs](https://github.com/blastbeng/krstream/actions/workflows/pages.yml/badge.svg)](https://blastbeng.github.io/krstream/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Servizi self-hosted che alimentano Kodi con contenuti coreani presi in tempo reale.

krstream è un piccolo backend che gira sul tuo Docker host, più un add-on Kodi sottile. Il backend
interroga periodicamente sorgenti comunitarie di terze parti per drama, varietà, notizie e film coreani,
interpreta le risposte dal vivo con il codice, salva ogni elemento con l'istante in cui è stato visto per la
prima volta e serve un'API JSON. L'add-on chiama solo quell'API: ciò che navighi è sempre fresco quanto
l'ultimo polling, mai una playlist congelata al momento della build.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## Perché esiste

Gli add-on Kodi per contenuti coreani sono di solito o una playlist fatta a mano che invecchia, o uno stack
di automazione del browser che non può girare su un box TV. krstream mette la parte difficile — polling,
parsing, cache, resolve — in un container in grado di farla, e lascia l'add-on abbastanza sottile da girare
su LibreELEC e Android con la sola libreria standard di Python.

## Architettura

```mermaid
flowchart LR
  subgraph src["Sorgenti terze (dal vivo)"]
    S1["dotoritv<br/>HTML renderizzato dal server"]
    S5["nunoo<br/>HTML renderizzato dal server"]
    S2["API pubblica Viki"]
    S3["dramacool community"]
    S4["kiwidisk<br/>stub parcheggiato"]
  end

  subgraph host["Docker host — un solo stack"]
    P["ciclo di polling<br/>ogni 10–15 min"]
    DB[("SQLite<br/>series · items · first_seen_at")]
    API["HTTP API /v1<br/>FastAPI + token condiviso"]
    RS["resolve al click<br/>cache a TTL breve"]
    P --> DB
    DB --> API
    API --> RS
  end

  subgraph client["Kodi 21 Omega"]
    A["add-on krstream<br/>client sottile"]
  end

  S1 --> P
  S5 --> P
  S2 --> P
  S3 --> P
  S4 -.-> P
  A -->|"JSON, solo LAN"| API
  RS -->|"mp4 / m3u8 + header"| A
  A -->|"manifest + license URL"| DRM["inputstream.adaptive<br/>Widevine resta in Kodi"]
```

- **Un container, un file SQLite.** Niente Redis, niente object storage, niente interfaccia web.
- **Le sorgenti sono adapter.** Un modulo ciascuna, attivi a runtime; una sorgente che cambia forma fallisce
  in modo visibile invece di servire un file fatto a mano e ormai vecchio.
- **Il feed novità è il punto.** `/v1/new?since=` riporta ciò che la sorgente ha pubblicato dopo la tua
  ultima visita, dal più recente — il segno della sorgente stessa, non il momento in cui il nostro
  polling lo ha notato.
- **Resolve al click.** L'URL riproducibile nasce quando premi play, mai fissato alla build.
- **Il DRM resta in Kodi.** Il backend consegna manifest e license URL e nulla più.
- **Una corsia non raggiungibile direttamente resta riproducibile.** Quando un edge media rifiuta
  questa rete, una scala di rotte percorre diretto → proxy dell'operatore → la rotta che ha funzionato
  per ultima → un pool di proxy pubblici scoperti e verificati a intervalli; i proxy che falliscono
  vengono bannati, messi in blacklist per un TTL e cancellati solo su evidenza. Vedi
  [routing dei media e pool di proxy](https://blastbeng.github.io/krstream/it/proxy-routing/).

## Screenshot

![L'add-on krstream che elenca serie drama coreane in Kodi](docs/assets/kodi-series-ko.png)

## Avvio rapido

```sh
# sul Docker host, nella directory dello stack
git pull --ff-only
install -d -m 700 <secrets-dir>/krstream
install -m 600 /dev/null <secrets-dir>/krstream/krstream.env
# compila KRSTREAM_API_TOKEN e, se serve, KRSTREAM_PORT; gli indirizzi delle sorgenti si scoprono a runtime
KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

`deploy.sh` fa pull quando la directory dello stack è un checkout git, poi fa pull dell'immagine
pubblicata, migrazioni, avvio, attesa di `/v1/health` e attesa che il primo polling inserisca righe.
Eseguito due volte lascia lo stesso stato e non crea duplicati. L'immagine che esegue è quella che la
pipeline pubblica — `ghcr.io/blastbeng/krstream-backend`, tag mobile `latest`. L'add-on Kodi che consuma questa API è
allegato a ogni [release](https://github.com/blastbeng/krstream/releases) come `krstream-installer.zip`.

- [Avvio rapido](https://blastbeng.github.io/krstream/it/quick-start/) · [Installare l'add-on](https://blastbeng.github.io/krstream/it/install-addon/)
- [Configurazione](https://blastbeng.github.io/krstream/it/configuration/) · [Architettura](https://blastbeng.github.io/krstream/it/architecture/)
- [Sorgenti e adapter](https://blastbeng.github.io/krstream/it/sources/) · [Risoluzione dei problemi](https://blastbeng.github.io/krstream/it/troubleshooting/)
- [Installare con l'installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip) — un solo `krstream-installer.zip`; dopo, l'add-on si aggiorna all'avvio di Kodi e ogni volta che lo apri
- [Cartella installabile navigabile](https://blastbeng.github.io/krstream/repo/) — lo stesso zip, copiato dalla Release per *Installa da file zip* di Kodi; non è un repository Kodi e Kodi non si aggiorna da lì
- Inizia da qui: [installare l'add-on dallo zip](https://blastbeng.github.io/krstream/it/tutorials-install-from-zip/), [l'add-on si aggiorna da solo](https://blastbeng.github.io/krstream/it/self-update/), [i titoli coreani sullo schermo](https://blastbeng.github.io/krstream/it/tutorials-korean-title-rendering/), [quando la riproduzione diretta non funziona](https://blastbeng.github.io/krstream/it/tutorials-when-direct-playback-fails/)

## Stato

Un passo di roadmap per release; la tabella è lo stato reale di `main`.

| Passo | Ambito | Stato |
| --- | --- | --- |
| 1 | Spike sulla sorgente dotoritv, report scritto, prove registrate | fatto |
| 2 | Scheletro del repository, CI, sito di documentazione, README e changelog in en/ko/it | fatto |
| 3 | Nucleo del backend: interfaccia adapter, database, parser dotoritv su pagine in codice | fatto |
| 4 | Ciclo di polling, API `/v1`, token, health, compose file, `deploy.sh` | fatto |
| 5 | Scheletro dell'add-on Kodi: impostazioni, menu, lista dal vivo dall'API | fatto |
| 6 | Riproduzione: prima diretta, poi passthrough DRM | fatto |
| 7 | Ricerca, cursore del feed novità, stringhe coreane e italiane | incluso nella 0.5.0; rifinitura pianificata |
| 8 | Adapter Viki browse: browse, ricerca e novità | fatto |
| 9 | Adapter nunoo (la sorgente nunoo): parser, lista episodi, ricerca; riproduzione riportata come bloccata — l'edge rifiuta ogni rotta raggiungibile | fatto — v0.15.0 |
| 10 | Adapter community secondario: browse, ricerca e feed novità, una sorgente live | fatto |
| 11 | Stub kiwidisk: interfaccia più uno stub disabilitato | fatto |
| 12 | Approfondimento della documentazione, screenshot, risoluzione problemi | fatto — v0.16.0 |

Il container del backend, il compose file, lo script di deploy e l'add-on esistono oggi. Lo screenshot
qui sopra è la nostra UI su un box Kodi 21; non viene mai pubblicata una cattura di un sito o di un'app
di terze parti.

## Sorgenti

| Adapter | Offre | Stato |
| --- | --- | --- |
| `dotoritv` | Categorie, serie, episodi, ricerca, feed novità; caricamenti dello stesso giorno | live dal passo 4: polling, storage, feed novità, resolve |
| `nunoo` | Categorie, serie, episodi, ricerca, feed novità; ricerca servita dal vivo; timestamp a granularità di giorno | live dal passo 9: polling, storage, feed novità, ricerca, resolve |
| `viki` | Solo browse, ricerca e novità — la riproduzione resta nell'add-on comunitario sul box | live dal passo 8 |
| `dramacool` | Sorgenti comunitarie per contenuti coreani ospitati all'estero: browse, ricerca, feed novità | Live dal passo 10 |
| `kiwidisk` | Interfaccia più stub disabilitato; tier a pagamento, non implementato | stub parcheggiato dal passo 11: registrato, avviato disabilitato, nessuna rete |

Il [report dello spike sulla sorgente dotoritv](docs/it/spike-dotoritv.md) e lo [spike sulla
seconda](docs/it/spike-nunoo.md) documentano la catena di richieste di ogni sorgente con le prove:
gli URL dei media sono resi dal server, non c'è login, e gli host dello stream rifiutano la nostra rete per
la riproduzione diretta — per questo la riproduzione passa dal media proxy. Il [registro di ricerca dei
provider](docs/it/providers.md) registra ogni candidato controllato e il suo verdetto.

## Struttura del repository

| Percorso | Contenuto |
| --- | --- |
| `backend/` | Servizio FastAPI, adapter, ciclo di polling, database, test |
| `addon/` | Add-on Kodi, impacchettato in zip dalla CI |
| `scripts/` | Script di deploy, release e igiene del repository |
| `docs/` | Sito di documentazione in inglese, coreano e italiano |

## Contribuire

Leggi prima [CONTRIBUTING.md](CONTRIBUTING.md). Le regole che contano: nessun segreto, nessun indirizzo LAN,
nessun hostname e nessun percorso personale in un file committato; nessuna pagina catturata nel
repository — i test costruiscono i loro input in codice; contributi con
licenza MIT.

## Sostieni il progetto

krstream è un progetto per tempo libero: niente pubblicità, niente telemetria, niente piano a
pagamento. Se ha trovato un posto nel tuo setup, una piccola donazione una tantum ripaga il tempo
dietro la prossima correzione.

[![Sponsor su GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Dona con PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

## Licenza

MIT per il nostro codice, vedi [LICENSE](LICENSE). Nessun catalogo, media, logo o marchio di terze parti è
incluso o hot-linkato. Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
