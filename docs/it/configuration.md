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

| Variabile | Default | Scopo |
| --- | --- | --- |
| `KRSTREAM_API_TOKEN` | — (obbligatorio) | Il token condiviso che ogni chiamata `/v1` deve presentare come `Authorization: Bearer <token>`. Senza, il servizio non parte. |
| `KRSTREAM_HOST` | `0.0.0.0` | Indirizzo di bind nel container. |
| `KRSTREAM_PORT` | `8080` | Porta nel container; compose la mappa sull'host. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | L'unico file SQLite, nel volume del container. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Log su stdout, con dati sensibili oscurati. |
| `KRSTREAM_ADAPTERS` | tutti tranne i parcheggiati | Nomi degli adapter da attivare, separati da virgola, es. `primary,viki_api`. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Cadenza di polling per adapter. Valori sotto `10` vengono rifiutati. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | Per quanto una pagina scaricata può essere riusata nel ciclo di polling. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | Per quanto un URL risolto può essere riusato da `/v1/resolve`. Volutamente breve. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+URL repository)` | User-Agent onesto inviato a ogni sorgente. Non mascherare il client. |
| `KRSTREAM_PRIMARY_BASE_URL` | — | Base URL della sorgente primaria, impostato dall'operatore, mai committato. |
| `KRSTREAM_VIKI_APP` | `100005a` | Client id pubblico di Viki, pubblicato nel sorgente dell'add-on comunitario. |
| `KRSTREAM_VIKI_APP_SECRET` | valore pubblicato | Client secret pubblico di Viki, stessa origine. Committabile: non è una credenziale utente. |
| `KRSTREAM_VIKI_DEVICE_ID` | valore pubblicato | Device id usato da quell'add-on. |
| `KRSTREAM_VIKI_APP_VERSION` | valore pubblicato | Versione app usata da quell'add-on. |
| `KRSTREAM_SECONDARY_BASE_URL` | — | Base URL della sorgente comunitaria secondaria, fornita dall'operatore. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Letti solo dallo stub kiwidisk parcheggiato, che resta disabilitato. Tier a pagamento, non implementato. |

Regole pratiche:

- **Mai** un valore reale in `.env.example`, nel compose, nei documenti o nei test. Solo segnaposto.
- Cambiare `KRSTREAM_ADAPTERS` o `KRSTREAM_POLL_INTERVAL_MINUTES` richiede solo un riavvio dello
  stack: sono letti all'avvio.
- Il percorso del database deve restare dentro il volume. Le migrazioni sono additive e partono
  all'avvio, quindi un riavvio dopo un aggiornamento non perde il catalogo.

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
| `GET` | `/v1/new?since=<iso>&source=` | Feed novità: tutto ciò che ha `first_seen_at` dopo `since`. |
| `GET` | `/v1/search?q=` | Ricerca testuale sui titoli, input coreano accettato. |
| `POST` | `/v1/resolve` | `{source, id}` → `{url, headers{}, expires_at, is_direct, drm, subtitles[]}`. |
| `GET` | `/v1/stats` | Conteggi per adapter, dimensione del database, durata degli ultimi polling. |

`/v1/resolve` è l'unico endpoint che parla con una sorgente al momento della richiesta. Restituisce un
URL che funziona adesso e un `expires_at` affidabile per un paio di minuti; l'add-on lo richiama alla
riproduzione successiva.

## Porte ed esposizione

Il servizio ascolta su una porta della LAN. Nessun dominio pubblico, nessun tunnel, nessun requisito di
reverse proxy. Se l'host ha già un reverse proxy su `:80`/`:443`, quello è il futuro aggancio per TLS
sulla LAN, non una configurazione supportata oggi.
