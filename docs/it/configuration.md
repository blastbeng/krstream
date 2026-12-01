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
| `KRSTREAM_ADAPTERS` | `dotoritv` | Nomi degli adapter da attivare, separati da virgola. La build pubblica `dotoritv`, `nunoo`, `viki` e `dramacool`, più lo stub `kiwidisk` disabilitato; un nome sconosciuto rifiuta l'avvio invece di essere ignorato. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Cadenza di polling per adapter. Valori sotto `10` vengono rifiutati. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | Per quanto una pagina scaricata può essere riusata nel ciclo di polling. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | Per quanto un URL risolto può essere riusato da `/v1/resolve`. Volutamente breve. |
| `KRSTREAM_REQUEST_TIMEOUT_SECONDS` | `20` | Timeout per singola richiesta verso una sorgente. |
| `KRSTREAM_BREAKER_FAILURES` | `3` | Fallimenti consecutivi dopo i quali il breaker per host si apre. |
| `KRSTREAM_BREAKER_RESET_SECONDS` | `60` | Primo cooldown del breaker; raddoppia a ogni riapertura, massimo 15 minuti. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+URL repository)` | User-Agent onesto inviato a ogni sorgente. Non mascherare il client. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(vuoto)* | Proxy per il traffico media, per le corsie elencate sotto. Un indirizzo proxy `http(s)`, impostato dall'operatore, mai committato. Vuoto significa che ogni richiesta va diretta. |
| `KRSTREAM_MEDIA_PROXY_SOURCES` | *(vuoto)* | Quali corsie abilitate possono ricevere una rotta proxy. Solo flussi diretti: il DRM resta lato client. `all` copre ogni corsia abilitata. |
| `KRSTREAM_MEDIA_PROXY_MODE` | `client` | Come la rotta arriva al player: `client` risponde con l'indirizzo della sorgente più il proxy che il player deve usare (il flusso non passa dal servizio), `service` consegna invece un indirizzo di questo servizio. |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | Con una corsia nominata sopra, `auto` attiva la scala di rotte e il pool di proxy scoperto; `off` lascia ogni richiesta diretta (il proxy statico sopra, se impostato, resta in uso). Vedi [Routing dei media e pool di proxy](proxy-routing.md). |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadenza del ciclo di scoperta che legge le liste pubbliche e verifica i candidati. Sotto `15` viene rifiutata. |
| `KRSTREAM_PROXY_LIST_URLS` | cinque liste pubbliche | Da dove arrivano i candidati, separate da punto e virgola, **solo https**. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | Quanti candidati conserva il pool. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | Quanti candidati verifica un ciclo (otto alla volta). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | Endpoint neutro che risponde con il paese d'uscita del chiamante, usato per verificare un proxy e conoscerne la regione. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout di una verifica e di un tentativo proxy durante la riproduzione. |
| `KRSTREAM_PROXY_ATTEMPTS` / `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `8` / `20` | Quante rotte può provare una richiesta media, e il tempo totale concesso. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | Quante rotte del pool una finestra prende insieme (1–8). Diretto, proxy statico e rotta fissa restano sempre una alla volta. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | Politica dei certificati sulla corsia media. `auto` ritenta senza verifica l'host che fallisce per certificato, per sei ore; `strict` non rilassa mai e riporta il fallimento; `off` non verifica mai. API e richieste di catalogo non sono toccate. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | Fallimenti consecutivi prima del ban di un proxy, e durata del ban. Per host la soglia è due fallimenti e venti minuti. |
| `KRSTREAM_PROXY_BLACKLIST` | *(vuoto)* | Indirizzi da non usare mai: `ip:port` per un proxy, un `ip` nudo per tutte le porte di quell'host. È configurazione, non evidenza: vale finché è impostata. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL di una voce automatica della blacklist (ritirato o morto). Dopo, l'indirizzo può essere scoperto di nuovo. Sotto `30` viene rifiutato. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regioni le cui uscite l'edge media di dotoritv accetta. Un suggerimento di ranking, non una regola. |
| `KRSTREAM_SOURCE_HOST_TTL_MINUTES` | `360` | Per quanto un indirizzo di sorgente scoperto resta credibile prima di essere riprovato. Sotto `15` viene rifiutato. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Letti solo dallo stub kiwidisk parcheggiato, che resta disabilitato, e letti solo per dire se sono impostati: nulla parte mai verso l'esterno con loro. Tier a pagamento, non implementato. |

I valori pubblici del client Viki diffusi nel sorgente dell'add-on comunitario (app id, app secret,
device id, versione app) sono incorporati come default nell'adapter `viki`, perché sono credenziali
client pubbliche e non credenziali utente: non sono segreti e non appartengono al file dei segreti.
L'indirizzo dell'API Viki è invece una costante di piattaforma, parte dell'adapter.

## Da dove viene l'indirizzo di una sorgente

Nessun indirizzo di sorgente è configurazione. Non esiste una variabile `*_BASE_URL` per nessuna
corsia — né per dotoritv, né per nunoo, né per dramacool, né per lo stub kiwidisk parcheggiato. Ogni
adapter parte dal proprio nome e trova il proprio indirizzo attuale sul web, come farebbe uno
spettatore:

1. Una **regola di scoperta** per corsia contiene le query di ricerca da eseguire e la pagina che
   dimostra che un candidato è davvero quella corsia (una stringa marcatore su un percorso noto — il
   footer della piattaforma, una rotta di elenco, una pagina di genere). Le regole stanno in
   `backend/krstream/discovery.py`, una per corsia.
2. Il backend cerca sul web pubblico con quelle query, raccoglie gli host che compaiono, scarta tutto
   ciò che non può mai essere una sorgente (motori di ricerca, piattaforme social, aggregatori che non
   servono media) e ordina il resto in base alla presenza nelle query della corsia stessa.
3. Ogni candidato viene **provato scaricandolo**: prima HTTPS, poi HTTP, con percorso e marcatore
   verificati. Un host che risponde al marcatore è l'indirizzo della corsia, oggi. Un marcatore deve
   essere markup che il parser della corsia legge, non una parola che una pagina può semplicemente
   menzionare: un front che risponde a ogni percorso con la stessa shell — il proprio nome in un
   link, e nulla di parsabile — viene rifiutato, perché un nome che una porta nel proprio URL non è
   la prova che serva quella corsia.
4. L'indirizzo è messo in cache in memoria e nella tabella `source_hosts` dello stesso file SQLite,
   così un riavvio riusa ciò che era già stato provato, e viene riprovato dopo
   `KRSTREAM_SOURCE_HOST_TTL_MINUTES`.
5. Qualunque fetch fallito attraverso un adapter dimentica l'indirizzo, e lo stesso fa un elenco che
   risponde senza la corsia: un frontend che serve HTTP 200 con una shell e nessuna card è un frontend
   spostato, non un guasto. Dimenticare cancella anche la riga memorizzata, così la richiesta
   successiva riscopre e un riavvio non restituisce mai il frontend morto. Una corsia che ruota il
   frontend si ripara quindi entro una richiesta, senza riavvio e senza intervento dell'operatore.

Due conseguenze da conoscere. Primo: un frontend che ruota non è un guasto, quindi una riproduzione
rotta dopo una rotazione è un bug della scoperta, non un motivo per configurare un hostname — e viene
riportato su `/v1/health` sotto `sources`, con l'indirizzo in uso, da dove viene (`discovered`,
`cached` o `platform`), quando è stato provato l'ultima volta e le statistiche di scoperta. Secondo:
dato che nulla nomina un host, una sorgente che sparisce dai risultati di ricerca viene riportata come
tale invece di essere servita da una costante vecchia. Nulla qui legge una pagina committata a runtime:
le catture ripulite sotto `fixtures/` esistono per i test.

La corsia Viki e lo stub kiwidisk parcheggiato sono l'eccezione, e il codice dice perché: un indirizzo
API pubblicato e uno stub volutamente disabilitato non ruotano, quindi quei due portano una costante
`platform_url` invece di una regola di ricerca.

Regole pratiche:

- **Mai** un valore reale in `.env.example`, nel compose, nei documenti o nei test. Solo segnaposto.
- Il servizio rifiuta di partire se `KRSTREAM_API_TOKEN` manca, è più corto di 16 caratteri o contiene
  ancora il valore di esempio, se `KRSTREAM_POLL_INTERVAL_MINUTES` è sotto `10`, o se
  `KRSTREAM_ADAPTERS` nomina una corsia che la build non pubblica. Un fallimento rumoroso all'avvio è
  meglio di un servizio che non fa polling da nessuna parte. Una sorgente che non si riesce a scoprire
  non è un fallimento d'avvio: viene riportata su `/v1/health` e ritentata.
- Cambiare `KRSTREAM_ADAPTERS` o `KRSTREAM_POLL_INTERVAL_MINUTES` richiede solo un riavvio dello
  stack: sono letti all'avvio.
- Il percorso del database deve restare dentro il volume. Le migrazioni sono additive e partono
  all'avvio (e una volta in più da `deploy.sh`), quindi un riavvio dopo un aggiornamento non perde il
  catalogo.

## Proxy per i media

La parte elenco e i media della sorgente dotoritv rispondono da posti diversi, e l'host dei media
risponde ad alcune regioni e ne rifiuta altre. Da una rete che rifiuta, una richiesta di playlist viene
rifiutata qualunque cosa il client invii — header, user agent, cookie, forma TLS (la prova è in
[`fixtures/dotoritv/2026-11-29/media-geo-matrix.txt`](https://github.com/blastbeng/krstream/blob/main/fixtures/dotoritv/2026-11-29/media-geo-matrix.txt)).

Quando la tua rete è una di quelle, la risposta è un proxy che si trova in una regione cui l'host dei
media risponde, e solo il traffico media ci passa attraverso:

- `KRSTREAM_MEDIA_PROXY_URL` — il proxy, un indirizzo `http(s)`, sulla macchina, mai committato;
- `KRSTREAM_MEDIA_PROXY_SOURCES` — le corsie abilitate i cui media vi transitano.

Allora `POST /v1/resolve` risponde con l'indirizzo della sorgente e un oggetto `proxy` accanto che nomina
la rotta, e il player scarica il flusso da sé attraverso quel proxy: i media non passano mai da questo
servizio e il payload non porta credenziali in più. Poiché il servizio non vede l'esito, è l'add-on a
riferirlo con `POST /v1/proxy_outcome`, ed è così che una rotta funzionante diventa sticky per quell'host.

"il player la scarica attraverso la rotta" su Kodi 21.3 sono due cose, misurate sul box. Kodi usa due
stack di rete per un solo flusso: il suo strato HTTP legge le impostazioni globali del proxy, mentre il
player vero e proprio è ffmpeg, che non le legge affatto e prende il proxy da `http_proxy` nell'ambiente
del processo. Con le sole impostazioni prese in prestito le playlist tornavano attraverso la rotta e la
riproduzione falliva con `OpenDemuxStream - Error creating demuxer`; con la stessa rotta in `http_proxy`
il flusso è partito. Quindi l'add-on scrive una rotta nominata in entrambi i posti, ne salva una copia di
entrambi e restituisce entrambi al successivo avvio dell'add-on. Una rotta presa in prestito arriva così
anche agli altri add-on finché krstream non viene rieseguito: è il prezzo del fatto che Kodi 21 non ha un
proxy per singolo elemento. Le chiamate dell'add-on a questo servizio ignorano l'ambiente, quindi l'API è
sempre raggiunta direttamente.

`KRSTREAM_MEDIA_PROXY_MODE=service` cambia questo: il player riceve un indirizzo di questo servizio, la
richiesta esce dal proxy con lo user agent onesto e gli header che il player della sorgente stesso
invia, e una playlist torna riscritta perché anche la richiesta successiva del player torni qui. Quel
percorso richiede il token, quindi il payload lo include in `headers`: è lo stesso token che l'add-on già
presenta a ogni chiamata.

Un singolo proxy fisso è un singolo punto di guasto, quindi il servizio può anche gestire un pool
proprio: con `KRSTREAM_MEDIA_ROUTER=auto` e una corsia nominata in `KRSTREAM_MEDIA_PROXY_SOURCES`, ogni
richiesta media percorre una scala — diretto, il proxy statico sopra, la rotta che ha funzionato per
ultima su quell'host, poi un pool ordinato di proxy pubblici scoperti e verificati a intervalli. I proxy
che falliscono vengono bannati finché falliscono, messi in blacklist per un TTL (un giorno di default)
quando non rispondono mai, e cancellati solo quando l'evidenza dice che sono morti; una richiesta media
fallisce in modo esplicito quando nessuna rotta risponde. L'intero meccanismo, compreso
`KRSTREAM_PROXY_BLACKLIST`, è descritto in [Routing dei media e pool di proxy](proxy-routing.md).

Due cose che deliberatamente non è. Non è un proxy per il DRM: un manifest DRM e la sua licenza restano
tra l'add-on inputstream di Kodi e la sorgente, e infatti il campo `drm` del payload non viene mai
riscritto. E non è una cache: ogni riproduzione viene presa dal vivo, e un rifiuto dell'host dei media
è riportato come un rifiuto, così una riproduzione rotta non diventa mai di nascosto una copia memorizzata.

## Variabili di deploy

`scripts/deploy.sh` legge alcune variabili dal proprio ambiente; non arrivano mai al container.

| Variabile | Default | Scopo |
| --- | --- | --- |
| `KRSTREAM_IMAGE` | l'immagine pubblicata, tag mobile `latest` | Cosa esegue il container. Impostala per fissare una versione; `deploy.sh` la valida e la scrive nel `.env` locale dello stack, che è anche quello che l'unità systemd legge. |
| `KRSTREAM_ENV_FILE` | `./.env` se presente | Percorso del file dei segreti descritto sopra. Obbligatorio se nessuno dei due esiste. |
| `KRSTREAM_STACK_NAME` | non impostata | Quando l'host governa lo stack con `docker-compose@<name>.service`, `deploy.sh` riavvia quell'unità invece di chiamare `docker compose up`. |
| `KRSTREAM_PORT` | `8080` | Letta dal file dei segreti, esportata per la mappatura delle porte del compose e per l'health check. |

## Impostazioni dell'add-on

`settings.xml` porta l'indirizzo del backend, il token e i controlli di riproduzione e cache — nulla
d'altro, quindi c'è poco da sbagliare:

| Id impostazione | Default | Scopo |
| --- | --- | --- |
| `backend_url` | vuoto | `http://<host>:<port>` del tuo backend. Obbligatorio: finché non è impostato l'add-on dice che non è configurato invece di indovinare un indirizzo. |
| `api_token` | vuoto | Lo stesso valore di `KRSTREAM_API_TOKEN`. Mascherato a schermo. |
| `cache_ttl` | `300` | Secondi di riuso di una lista prima di richiedere di nuovo al backend. |
| `use_proxy` | `true` | Segue il percorso che `/v1/resolve` indica per questo stream: prende in prestito le impostazioni del proxy HTTP globale di Kodi e la variabile `http_proxy` che il player stesso legge mentre riproduce, e restituisce entrambe ai valori del box al successivo avvio. Disattivato, la riproduzione va sempre diretta. |
| `page_size` | `50` | Elementi per pagina in "Novità dall'ultima visita" e nelle altre liste. |
| `language` | `auto` | La lingua dei menu, delle etichette e delle notifiche dell'add-on: `auto` segue la lingua dell'interfaccia di Kodi e ripiega sull'inglese quando quella lingua non è una delle tre incluse; `en`, `ko`, `it` la fissano. La schermata delle impostazioni segue la lingua di Kodi. |
| `self_update` | `true` | Controlla il repository pubblicato all'avvio e installa una release più recente dell'add-on stesso. |

Il file è nella forma che Kodi 21 legge: una `<section>`, le categorie dentro, e un elemento `<default>`
per impostazione. Kodi scarta un'impostazione che non riesce a leggere senza dire nulla a schermo, quindi
`addon/tests/test_settings_xml.py` tiene il file a quelle regole e la pagina dei problemi nomina il
sintomo (`requested setting (backend_url) was not found` in `kodi.log` con il log di debug attivo).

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
| `GET` | `/v1/media/<host>/<path>` | Un indirizzo media di una corsia che l'operatore ha messo dietro il proxy: la richiesta esce di lì, una playlist torna riscritta. GET e HEAD, streaming, range di byte passati. |
| `POST` | `/v1/resolve` | `{source, id}` → `{url, headers{}, expires_at, is_direct, drm, subtitles[], proxy, via}`. `proxy` nomina la rotta da usare, oppure è `null`. |
| `POST` | `/v1/proxy_outcome` | `{host, proxy, ok, source?, reason?}` — il verdetto del player su una rotta ricevuta. Restituisce `{recorded, host, proxy, reason}`; un indirizzo che il servizio non ha mai nominato non viene registrato. |
| `GET` | `/v1/stats` | Conteggi per adapter, dimensione del database, durata degli ultimi polling. |

`/v1/resolve` è l'unico endpoint che parla con una sorgente al momento della richiesta. Restituisce un
URL che funziona adesso e un `expires_at` affidabile per un paio di minuti; l'add-on lo richiama alla
riproduzione successiva. Una sorgente che non riesce a rispondere dà `502`; un breaker aperto per
quell'host dà `503` con `Retry-After`, mai una supposizione e mai un URL vecchio. `/v1/new` senza
`since` restituisce gli ultimi sette giorni, così la prima esecuzione è utile invece che vuota.
`/v1/search` interroga il catalogo salvato e, quando un adapter lo supporta, anche la sorgente live;
in questa release `dotoritv` è solo catalogo. Lo è perché la sorgente, senza un browser, non risponde
proprio a una query di testo: il modulo di ricerca posta alla homepage, che rende una griglia vuota, e
nessun endpoint JSON è aperto (il [rapporto dello spike](spike-dotoritv.md) documenta i sondaggi).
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
