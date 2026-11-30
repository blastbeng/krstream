# Configurazione

Language: [English](../en/configuration.md) · [한국어](../ko/configuration.md) · [Italiano](configuration.md)

Le superfici di configurazione sono due: il backend (variabili d'ambiente nel file dei segreti
sull'host) e l'add-on (impostazioni Kodi). Non serve altro, e nessun valore di configurazione viene
mai committato.

## Ambiente del backend

Il file viene letto da compose nella directory dei segreti dell'host, per esempio
`<secrets-dir>/krstream/krstream.env`, permessi 600.
[`.env.example`](https://github.com/blastbeng/krstream/blob/main/.env.example) elenca ogni chiave con
un segnaposto.

`<secrets-dir>` indica dove l'host tiene lo stato dell'operatore. Se tiene una directory per ogni
stack compose — la convenzione usuale con l'add-on Docker di LibreELEC — il file sta in
`<configs-dir>/krstream/krstream.env` e quel percorso si passa come `KRSTREAM_ENV_FILE`; la
directory dello stack resta un semplice checkout di questo repository.

| Variabile | Default | Scopo |
| --- | --- | --- |
| `KRSTREAM_API_TOKEN` | — (obbligatorio) | Il token condiviso che ogni chiamata `/v1` deve presentare come `Authorization: Bearer <token>`. Senza, il servizio non parte. |
| `KRSTREAM_HOST` | `0.0.0.0` | Indirizzo di bind nel container. |
| `KRSTREAM_PORT` | `8080` | Porta nel container; compose la mappa sull'host. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | L'unico file SQLite, nel volume del container. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Log su stdout, con dati sensibili oscurati. |
| `KRSTREAM_ADAPTERS` | `primary` | Nomi degli adapter da attivare, separati da virgola. Questa release pubblica `primary` e `viki_api`; un nome sconosciuto rifiuta l'avvio invece di essere ignorato. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Cadenza di polling per adapter. Valori sotto `10` vengono rifiutati. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | Per quanto una pagina scaricata può essere riusata nel ciclo di polling. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | Per quanto un URL risolto può essere riusato da `/v1/resolve`. Volutamente breve. |
| `KRSTREAM_REQUEST_TIMEOUT_SECONDS` | `20` | Timeout per singola richiesta verso una sorgente. |
| `KRSTREAM_BREAKER_FAILURES` | `3` | Fallimenti consecutivi dopo i quali il breaker per host si apre. |
| `KRSTREAM_BREAKER_RESET_SECONDS` | `60` | Primo cooldown del breaker; raddoppia a ogni riapertura, massimo 15 minuti. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+URL repository)` | User-Agent onesto inviato a ogni sorgente. Non mascherare il client. |
| `KRSTREAM_PRIMARY_BASE_URL` | — | Base URL della sorgente primaria, impostato dall'operatore, mai committato. |
| `KRSTREAM_VIKI_BASE_URL` | — | Base URL dell'API della corsia Viki. Obbligatoria quando `viki_api` è attivo, impostata dall'operatore, mai committata. |
| `KRSTREAM_SECONDARY_BASE_URL` | — | Base URL della sorgente comunitaria secondaria. Obbligatoria quando `secondary` è attivo, impostata dall'operatore, mai committata. La sorgente risponde a un client anonimo: nessun account, nessun cookie, nessuna chiave. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Letti solo dallo stub kiwidisk parcheggiato, che resta disabilitato. Tier a pagamento, non implementato. |

I valori pubblici del client Viki diffusi nel sorgente dell'add-on comunitario (app id, app secret,
device id, versione app) sono incorporati come default nell'adapter `viki_api`, perché sono credenziali
client pubbliche e non credenziali utente: non sono segreti, non appartengono al file dei segreti e non
sono tuoi. Il tuo base URL per quell'API, invece, lo è, e resta nel file d'ambiente.

Regole pratiche:

- **Mai** un valore reale in `.env.example`, nel compose, nei documenti o nei test. Solo segnaposto.
- Il servizio rifiuta di partire se `KRSTREAM_API_TOKEN` manca, è più corto di 16 caratteri o contiene
  ancora il valore di esempio, se `KRSTREAM_POLL_INTERVAL_MINUTES` è sotto `10`, o se un adapter
  abilitato non ha un base URL. Un fallimento rumoroso all'avvio è meglio di un servizio che non fa
  polling da nessuna parte.
- Cambiare `KRSTREAM_ADAPTERS` o `KRSTREAM_POLL_INTERVAL_MINUTES` richiede solo un riavvio dello
  stack: sono letti all'avvio.
- Il percorso del database deve restare dentro il volume. Le migrazioni sono additive e partono
  all'avvio (e una volta in più da `deploy.sh`), quindi un riavvio dopo un aggiornamento non perde il
  catalogo.

## Variabili di deploy

`scripts/deploy.sh` legge alcune variabili dal proprio ambiente; non arrivano mai al container.

| Variabile | Default | Scopo |
| --- | --- | --- |
| `KRSTREAM_IMAGE` | l'immagine pubblicata, tag mobile `latest` | Cosa esegue il container. Impostala per fissare una versione; `deploy.sh` la valida e la scrive nel `.env` locale dello stack, che è anche quello che l'unità systemd legge. |
| `KRSTREAM_ENV_FILE` | `./.env` se presente | Percorso del file dei segreti descritto sopra. Obbligatorio se nessuno dei due esiste. |
| `KRSTREAM_STACK_NAME` | non impostata | Quando l'host governa lo stack con `docker-compose@<name>.service`, `deploy.sh` riavvia quell'unità invece di chiamare `docker compose up`. |
| `KRSTREAM_PORT` | `8080` | Letta dal file dei segreti, esportata per la mappatura delle porte del compose e per l'health check. |

## Impostazioni dell'add-on

`settings.xml` porta una sola impostazione significativa più i controlli di cache, quindi non c'è
molto da sbagliare:

| Id impostazione | Default | Scopo |
| --- | --- | --- |
| `backend_url` | vuoto | `http://<host>:<port>` del tuo backend. Obbligatorio. |
| `api_token` | vuoto | Lo stesso valore di `KRSTREAM_API_TOKEN`. |
| `cache_ttl` | `300` | Secondi di riuso di una lista prima di richiedere di nuovo al backend. |
| `new_page_size` | `50` | Elementi per pagina in "Novità dall'ultima visita". |
| `preferred_audio` | `ko` | Suggerimento passato al player quando uno stream ha più tracce audio. |

L'add-on conserva un solo dato sul box Kodi: l'istante dell'ultima visita al feed novità. Tutto il
resto viene chiesto al backend.

## Endpoint

Tutte le risposte sono JSON. Ogni richiesta richiede il token, tranne l'health.

| Metodo | Percorso | Scopo |
| --- | --- | --- |
| `GET` | `/v1/health` | Stato degli adapter, ultimo polling, circuit breaker. Nessun token, nessun dato esposto. |
| `GET` | `/v1/categories` | Categorie raggruppate per adapter. |
| `GET` | `/v1/series?category=&source=` | Elenco serie, con filtri. |
| `GET` | `/v1/series/{id}/episodes` | Episodi di una serie, dal più recente. |
| `GET` | `/v1/new?since=<iso>&source=` | Feed novità: gli elementi pubblicati dalla sorgente dopo `since`, dal più recente. |
| `GET` | `/v1/search?q=` | Ricerca testuale sui titoli, input coreano accettato. |
| `POST` | `/v1/resolve` | `{source, id}` → `{url, headers{}, expires_at, is_direct, drm, subtitles[]}`. |
| `GET` | `/v1/stats` | Conteggi per adapter, dimensione del database, durata degli ultimi polling. |

`/v1/resolve` è l'unico endpoint che parla con una sorgente al momento della richiesta. Restituisce un
URL che funziona adesso e un `expires_at` affidabile per un paio di minuti; l'add-on lo richiama alla
riproduzione successiva. Una sorgente che non riesce a rispondere dà `502`; un breaker aperto per
quell'host dà `503` con `Retry-After`, mai una supposizione e mai un URL vecchio. `/v1/new` senza
`since` restituisce gli ultimi sette giorni, così la prima esecuzione è utile invece che vuota.
`/v1/search` interroga il catalogo salvato e, quando un adapter lo supporta, anche la sorgente live;
in questa release `primary` è solo catalogo. Lo è perché la sorgente, senza un browser, non risponde
proprio a una query di testo: il modulo di ricerca posta alla homepage, che rende una griglia vuota, e
nessun endpoint JSON è aperto (il [rapporto dello spike](spike-primary-source.md) documenta i sondaggi).
Il catalogo salvato è ciò che il polling live riempie, quindi un risultato di ricerca è vecchio al più
di un ciclo di polling.

`/v1/health` risponde `200` con `status: "ok"` o `status: "degraded"`. Degraded significa che almeno un
adapter abilitato ha un `last_error` oscurato o un breaker aperto; il processo continua a servire le
letture. L'endpoint non richiede token e non contiene dati del catalogo: è ciò che lo rende usabile
come health check del container.

## Porte ed esposizione

Il servizio ascolta su una porta della LAN. Nessun dominio pubblico, nessun tunnel, nessun requisito di
reverse proxy. Se l'host ha già un reverse proxy su `:80`/`:443`, quello è il futuro aggancio per TLS
sulla LAN, non una configurazione supportata oggi.
