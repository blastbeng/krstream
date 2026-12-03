# krstream

Language: [English](../en/index.md) · [한국어](../ko/index.md) · [Italiano](index.md)

Servizi self-hosted che alimentano Kodi con contenuti coreani presi in tempo reale.

krstream è un piccolo backend che gira sul tuo Docker host, più un add-on Kodi sottile. Il backend
interroga periodicamente sorgenti comunitarie di terze parti per drama, varietà, notizie e film
coreani, interpreta le risposte dal vivo con il codice, salva ogni elemento con l'istante in cui è
stato visto per la prima volta e serve un'API JSON. L'add-on non fa altro che chiamare quell'API:
quello che vedi è sempre fresco quanto l'ultimo polling, mai una playlist congelata al momento della
build.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## Perché esiste

La maggior parte degli add-on Kodi per contenuti coreani è o una playlist fatta a mano che invecchia,
o uno stack di automazione del browser che non può girare su un box TV. krstream tiene la parte
difficile su una macchina in grado di farla — un container che interroga, interpreta, mette in cache
e risolve — e lascia l'add-on abbastanza sottile da girare su LibreELEC e Android con la sola
libreria standard di Python.

## Come si incastra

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
    API["HTTP API /v1<br/>FastAPI + account"]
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

Un container, un file SQLite, niente Redis, niente object storage, niente interfaccia web. L'add-on è
un client separato e sottile: il backend non può spingere nulla dentro Kodi.

## Cosa c'è dentro

| Componente | Cosa fa |
| --- | --- |
| Adapter di sorgente | Un modulo per sorgente: dotoritv, nunoo e viki attivi a runtime (Viki legge l'identificativo client dal client web pubblico del provider, quindi non serve un segreto), più la corsia dramacool parcheggiata e uno stub kiwidisk |
| Ciclo di polling | APScheduler, 10–15 minuti per adapter, GET condizionale, cache aggressiva, single-flight, backoff esponenziale, circuit breaker per host |
| Storage | SQLite: `series`, `items` (con `first_seen_at`), registro `adapters`. Solo migrazioni additive |
| API HTTP | `/v1/health`, `/v1/sources`, `/v1/categories`, `/v1/series`, `/v1/series/{id}/episodes`, `/v1/news?limit=&offset=`, `/v1/new?since=`, `/v1/search?q=`, `POST /v1/resolve`, `/v1/stats`. Chiave API o HTTP Basic, più una piccola interfaccia `/web` per gli account. |
| Resolver | Chiamato al click: restituisce un URL riproducibile adesso, o manifest più license URL se lo stream è DRM. Mai un URL fissato alla build |
| Add-on Kodi | Menu: novità dall'ultima visita, categorie, serie, ricerca, sorgenti. Riproduce gli stream diretti e delega il DRM a `inputstream.adaptive` |

## Stato

krstream avanza un passo di roadmap per release. La tabella è lo stato reale di `main`.

| Passo | Ambito | Stato |
| --- | --- | --- |
| 1 | Spike sulla sorgente dotoritv, report scritto, prove registrate | fatto — [report](spike-dotoritv.md) |
| 2 | Scheletro del repository, CI, sito di documentazione, README e changelog in inglese, coreano e italiano | fatto |
| 3 | Nucleo del backend: interfaccia adapter, database, parser dotoritv testato su pagine in codice | fatto |
| 4 | Ciclo di polling, API `/v1`, token, health, compose file, `deploy.sh` | fatto |
| 5 | Scheletro dell'add-on Kodi: impostazioni, menu, lista dal vivo dall'API | fatto |
| 6 | Riproduzione: prima diretta, poi passthrough DRM | fatto |
| 7 | Ricerca, cursore del feed novità, stringhe coreane e italiane | incluso nella 0.5.0; rifinitura pianificata |
| 8 | Adapter Viki browse: browse, ricerca e novità | fatto |
| 9 | Adapter nunoo (la sorgente nunoo): parser, lista episodi, ricerca; riproduzione riportata come bloccata — l'edge rifiuta ogni rotta raggiungibile | fatto — v0.15.0, [report](spike-nunoo.md) |
| 10 | Adapter community secondario: browse, ricerca e feed novità, una sorgente live | fatto |
| 11 | Stub kiwidisk: interfaccia più uno stub disabilitato | fatto |
| 12 | Approfondimento della documentazione, screenshot, risoluzione problemi | fatto — v0.16.0 |
| 13 | Media router: pool di proxy scoperti, fallback per host, ban, blacklist TTL, cancellazione basata sulle prove | fatto |
| 14 | Categorie lette dal vivo per sorgente, la navigazione a quattro porte (Notizie · Canali · Ricerca · Impostazioni) con viste aggregate e per provider, e la scelta della sorgente | fatto — v0.22.0, [menu](navigation.md) |

L'immagine del backend, lo stack compose e `scripts/deploy.sh` esistono dal passo 4 e sono verificati su
un Docker host reale. Da questa release l'immagine che lo stack esegue è quella pubblicata dalla pipeline:
una release pubblica il suo tag di versione e `latest` dalla stessa build, e lo stack esegue quel
`latest` pubblicato invece di uno costruito su una workstation. Dal passo 5 l'add-on si installa su Kodi 21 dallo zip della release ed elenca
categorie, serie, episodi, risultati di ricerca e il feed novità dall'API live. Dal passo 6 un clic in
quell'elenco viene risolto sul momento e passato al player: un flusso diretto con le condizioni che la
sorgente richiede, un flusso DRM a `inputstream.adaptive`, e i sottotitoli quando la sorgente li elenca.
Dal passo 8 anche la corsia Viki è viva: quattro corsie di browse, una ricerca che accetta input in
coreano e il feed novità, tutti risposti dalla sua API pubblica, con la riproduzione lasciata di
proposito all'add-on comunitario sul box. Su questo sito tutto ciò che non è costruito è marcato come
pianificato, non descritto come funzionante.

![L'add-on krstream che elenca serie drama coreane in Kodi](../assets/kodi-series-ko.png)

## Da dove iniziare

- [Avvio rapido](quick-start.md) — cosa eseguirai e come è disposto lo stack.
- [Installare l'add-on Kodi](install-addon.md) — da zip, poi punta al tuo backend.
- [I menu in Kodi](navigation.md) — le quattro porte, le viste per sorgente e come un titolo viene
  riprodotto dalla sorgente che scegli.
- [Configurazione](configuration.md) — ogni variabile d'ambiente e impostazione dell'add-on.
- [Architettura](architecture.md) — componenti, flusso dei dati, regole di cortesia verso le sorgenti.
- [Sorgenti e adapter](sources.md) — cosa offre ogni adapter e cosa non offre.
- [Risoluzione dei problemi](troubleshooting.md) e [Domande frequenti](faq.md) — quando qualcosa non è
  verde.

## Documenti del progetto

- [README](https://github.com/blastbeng/krstream/blob/main/README.it.md) ·
  [English](https://github.com/blastbeng/krstream#readme) ·
  [한국어](https://github.com/blastbeng/krstream/blob/main/README.ko.md)
- [CHANGELOG](https://github.com/blastbeng/krstream/blob/main/CHANGELOG.md)
- [Contribuire](contributing.md)
- [Licenza](license.md) — MIT per il nostro codice.

## Sostieni il progetto

krstream è un progetto per tempo libero: niente pubblicità, niente telemetria, niente piano a
pagamento. Se ha trovato un posto nel tuo setup, una piccola donazione una tantum ripaga il tempo
dietro la prossima correzione.

[![Sponsor su GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Dona con PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)
