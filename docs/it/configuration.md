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
| `KRSTREAM_ADMIN_USERNAME` | `admin` | Il primo amministratore, creato una volta al primo avvio. Poi gli account vivono nel database e si approvano dall'interfaccia web. |
| `KRSTREAM_ADMIN_PASSWORD` | `admin` | Password di quel primo amministratore. Cambiala sull'host prima di esporre il servizio, e subito dopo il primo accesso. |
| `KRSTREAM_SESSION_HOURS` | `168` | Durata di una sessione browser sull'interfaccia web. Non tocca chiavi API né password. |
| `KRSTREAM_REGISTRATION_OPEN` | `true` | Se `/web/register` accetta nuovi account. Restano comunque in attesa di approvazione. Metti `false` quando il nucleo familiare ha i suoi account. |
| `KRSTREAM_PUBLIC_URL` | vuoto | L'indirizzo che i client digitano quando un reverse proxy risponde al posto del backend, es. `https://krstream.example.org`. Vuoto significa "usa l'indirizzo su cui è arrivata la richiesta", già corretto per un IP LAN, un indirizzo VPN o `host:port`. Solo schema e host: le pagine usano link relativi alla radice, quindi un proxy che monta il servizio sotto un prefisso di percorso non è supportato. |
| `KRSTREAM_TRUSTED_PROXIES` | vuoto | Indirizzi o CIDR (separati da virgola) del reverse proxy davanti a questa installazione. Una richiesta il cui peer è uno di questi è arrivata dall'ingresso pubblico ed è quindi pubblica, qualunque indirizzo nomini il suo `X-Forwarded-For`: il proxy è la porta internet. Gli header inoltrati da ogni altro peer vengono ignorati. Vuoto quando i client raggiungono il backend direttamente. I client LAN e VPN mantengono la credenziale LAN collegandosi al backend direttamente. |
| `KRSTREAM_HOST` | `0.0.0.0` | Indirizzo di bind nel container. |
| `KRSTREAM_PORT` | `8080` | Porta nel container; compose la mappa sull'host. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | L'unico file SQLite, nel volume del container. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. Log su stdout, con dati sensibili oscurati. |
| `KRSTREAM_ADAPTERS` | `dotoritv,nunoo,dramacool,viki,kiwidisk` | Nomi degli adapter da attivare, separati da virgola. Le due corsie primarie partono per impostazione predefinita, e così `dramacool`, la corsia del catalogo comunitario (categorie WordPress live, elenchi, ricerca, pagine di dettaglio e catena del player con il referer della sorgente), `viki`, la corsia di browse/ricerca/novità (legge il proprio identificativo client dal client web pubblico del provider a runtime, quindi non serve alcun segreto sul host), e `kiwidisk`, che indicizza il catalogo pubblico live e porta sinossi e URL della locandina mentre riporta con onestà il blocco di riproduzione login/a pagamento tramite `resolve` (vedi [Sorgenti e adapter](sources.md)). Un nome sconosciuto rifiuta l'avvio invece di essere ignorato. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | Cadenza di polling per adapter. Valori sotto `10` vengono rifiutati. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | Per quanto una pagina scaricata può essere riusata nel ciclo di polling. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | Per quanto un URL risolto può essere riusato da `/v1/resolve`. Volutamente breve. |
| `KRSTREAM_REQUEST_TIMEOUT_SECONDS` | `20` | Timeout per singola richiesta verso una sorgente. |
| `KRSTREAM_BREAKER_FAILURES` | `3` | Fallimenti consecutivi dopo i quali il breaker per host si apre. |
| `KRSTREAM_BREAKER_RESET_SECONDS` | `60` | Primo cooldown del breaker; raddoppia a ogni riapertura, massimo 15 minuti. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+URL repository)` | User-Agent onesto inviato a ogni sorgente. Non mascherare il client. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(vuoto)* | Il proxy dell'operatore: il primo proxy della scala che ogni flusso riceve. Un indirizzo proxy `http(s)`, impostato dall'operatore, mai committato. Vuoto significa che la scala parte dal pool scoperto (o, con il router spento, dal solo indirizzo della sorgente). |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto` costruisce la scala di rotte e il pool di proxy scoperto per ogni corsia abilitata; `off` consegna solo l'indirizzo della sorgente (il proxy statico sopra resta in uso quando impostato). Nulla è nominato per corsia: quale flusso ha bisogno di una rotta lo decidono la sonda e ciò che riferisce il player. Vedi [Routing dei media e pool di proxy](proxy-routing.md). |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadenza del ciclo di scoperta che legge le liste pubbliche e verifica i candidati. Sotto `15` viene rifiutata. |
| `KRSTREAM_PROXY_LIST_URLS` | cinque liste pubbliche | Da dove arrivano i candidati, separate da punto e virgola, **solo https**. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | Quanti candidati conserva il pool. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | Quanti candidati verifica un ciclo (otto alla volta). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | Endpoint neutro che risponde con il paese d'uscita del chiamante, usato per verificare un proxy e conoscerne la regione. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout di una verifica di scoperta (classifica di un candidato). |
| `KRSTREAM_PROXY_ATTEMPT_TIMEOUT_SECONDS` | `12` | Timeout di un tentativo proxy durante un clic. Un proxy gratuito che trasporta i media impiega otto-dieci secondi al primo byte, quindi è più lungo della sonda di scoperta di proposito; qui un timeout conta come tentativo, mai come strike contro la rotta. |
| `KRSTREAM_PROXY_ATTEMPTS` / `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `8` / `20` | Quante rotte può provare una richiesta media, e il tempo totale concesso. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | Quante rotte del pool una finestra prende insieme (1–8). Diretto, proxy statico e rotta fissa restano sempre una alla volta. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | Politica dei certificati sulla corsia media. `auto` ritenta senza verifica l'host che fallisce per certificato, per sei ore; `strict` non rilassa mai e riporta il fallimento; `off` non verifica mai. API e richieste di catalogo non sono toccate. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | Fallimenti consecutivi prima del ban di un proxy, e durata del ban. Per host la soglia è due fallimenti e venti minuti. |
| `KRSTREAM_PROXY_BLACKLIST` | *(vuoto)* | Indirizzi da non usare mai: `ip:port` per un proxy, un `ip` nudo per tutte le porte di quell'host. È configurazione, non evidenza: vale finché è impostata. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL di una voce automatica della blacklist (ritirato o morto). Dopo, l'indirizzo può essere scoperto di nuovo. Sotto `30` viene rifiutato. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regioni le cui uscite l'edge media di dotoritv accetta. Un suggerimento di ranking, non una regola. |
| `KRSTREAM_PROXY_REVERIFY_HOURS` | `6` | Per quanto una prova è creduta, sia per il pool di proxy sia per quello VPN. Un candidato il cui ultimo successo è più vecchio viene ricontrollato, dal più vecchio, nello stesso lotto limitato — così una rotta morta durante la notte smette di conservare il premio di un successo che nessuno vede più. |
| `KRSTREAM_SOURCE_HOST_TTL_MINUTES` | `360` | Per quanto un indirizzo di sorgente scoperto resta credibile prima di essere riprovato. Sotto `15` viene rifiutato. |
| `KRSTREAM_VPN_ENABLED` | `true` | Se il gradino VPN nel container esiste nella scala. `false` toglie `relay-vpn`; relay e pool continuano a funzionare. |
| `KRSTREAM_VPN_DIR` | `<secrets>/vpn` | Directory dei profili WireGuard o OpenVPN dell'operatore, permessi 600, fuori dal repository. Se è vuota il gradino usa solo gli endpoint scoperti a runtime. |
| `KRSTREAM_VPN_INTERFACE` / `KRSTREAM_VPN_MARK` | `krstream-vpn` / `0x6B72` | Nome dell'interfaccia del tunnel e il fwmark che portano solo i socket upstream del relay. Cambiali solo se collidono con qualcos'altro sul host. |
| `KRSTREAM_VPN_CATALOGUE_URLS` | un catalogo pubblico di endpoint gratuiti | Da dove arrivano gli endpoint VPN gratuiti, separati da punto e virgola, **solo https**. Una lettura per catalogo a ogni ciclo; il profilo client di una riga è quello che il catalogo serve a un browser, e resta un dato runtime. Entrano solo le righe che si dialano senza account. |
| `KRSTREAM_VPN_DISCOVERY_MINUTES` | `60` | Ogni quanto gira il ciclo che riempie il pool VPN. Sotto `15` è rifiutato; vive nello stesso budget di polling degli adapter. |
| `KRSTREAM_VPN_POOL_MAX` | `24` | Quanti endpoint il pool conserva. |
| `KRSTREAM_VPN_VERIFY_BATCH` | `3` | Quanti endpoint un ciclo diala. Un tunnel è una risorsa sola: ne diala pochi, uno alla volta, e lo smonta prima di finire il ciclo. |
| `KRSTREAM_VPN_CATALOGUE_TIMEOUT_SECONDS` | `45` | Timeout di una lettura del catalogo. |
| `KRSTREAM_VPN_VERIFY_TIMEOUT_SECONDS` | `15` | Timeout di una richiesta di prova attraverso il tunnel dialato. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | Credenziali dell'account per il tier a pagamento kiwidisk, tenute solo sull'host nel file dei segreti (mode 600), mai nel repository. L'adapter le legge solo per riportare che sono impostate e non stampa mai un valore. La corsia indicizza e cerca comunque; la riproduzione attraverso il flusso POST autenticato della sorgente risponde con il blocco onesto login/pagamento finché un tale account non esiste. |

La corsia `viki` ha bisogno di un identificativo client pubblico per firmare le chiamate, e questo
repository non ne contiene nessuno: né l'app id, né un segreto, né un device id. Non esiste nemmeno
un'impostazione sull'host, di proposito: niente `VIKI_APP_ID`, niente file nella directory dei segreti.
La corsia legge gli identificativi che il client pubblico vivo del provider pubblica, li prova con una
richiesta firmata prima dell'uso e salva in SQLite il primo accettato con provenienza e TTL; se nessuno
viene accettato si dichiara degradata in `/v1/health` con il motivo, e si riapprovvigiona da sola quando
il TTL scade o il provider rifiuta un valore in cache. Una rotazione non richiede quindi di modificare
un file sull'host. L'indirizzo dell'API Viki è invece una costante di piattaforma, parte dell'adapter.

## Da dove viene l'indirizzo di una sorgente

Nessun indirizzo di sorgente è configurazione. Non esiste una variabile `*_BASE_URL` per nessuna
corsia — né per dotoritv, né per nunoo, né per dramacool, né per kiwidisk. Ogni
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
5. Qualunque fetch fallito attraverso un adapter ritira l'indirizzo, e lo stesso fa un elenco che
   risponde senza la corsia: un frontend che serve HTTP 200 con una shell e nessuna card è un frontend
   spostato, non un guasto. Il ritiro non cancella la riga: la lascia come **indizio**, mai come
   risposta corrente. La richiesta successiva la riprova con una sola richiesta alla pagina viva prima
   di interrogare il web, e solo un indizio che non regge più manda il resolver a una ricerca. Un
   motore di ricerca che ci rifiuta (limitano un indirizzo condiviso) non può quindi abbattere una
   sorgente che risponde ancora, e una corsia che ruota il frontend si ripara comunque entro una
   richiesta, senza riavvio e senza intervento dell'operatore.

Due conseguenze da conoscere. Primo: un frontend che ruota non è un guasto, quindi una riproduzione
rotta dopo una rotazione è un bug della scoperta, non un motivo per configurare un hostname — e viene
riportato su `/v1/health` sotto `sources`, con l'indirizzo in uso, da dove viene (`discovered`,
`database`, `lead` o `platform`), quando è stato provato l'ultima volta e le statistiche di scoperta. Secondo:
dato che nulla nomina un host, una sorgente che sparisce dai risultati di ricerca viene riportata come
tale invece di essere servita da una costante vecchia. Nulla qui legge una pagina committata a runtime:
gli input dei test si generano in codice, in `backend/tests/pages.py`.

La corsia Viki e la corsia kiwidisk sono le eccezioni documentate per gli indirizzi canonici:
l'indirizzo API pubblicato di `viki` e l'ingresso canonico della piattaforma `kiwidisk` sono servizi
fissi della piattaforma, non front che ruotano, quindi quei moduli portano una costante
`platform_url` (e `viki` anche il proprio indirizzo pubblico del client web come `web_client_url`)
invece di una regola di ricerca. L'ingresso kiwidisk reindirizza all'host contro cui si risolvono i
suoi link relativi e i percorsi delle locandine; entrambi appartengono allo stesso servizio pubblico,
e non esiste variabile d'ambiente per l'URL di nessuna delle due corsie. `scripts/spec_lint.py`
ammette letterali URL solo su quelle righe di assegnazione per quei due moduli. Poiché §9.2/§17
altrimenti vieta un base URL di terzi come default nel codice, questo è registrato come proposta di
emendamento al contratto nell'audit di sessione.

Regole pratiche:

- **Mai** un valore reale in `.env.example`, nel compose, nei documenti o nei test. Solo segnaposto.
- Il servizio rifiuta di partire se `KRSTREAM_POLL_INTERVAL_MINUTES` è sotto `10`, se
  `KRSTREAM_ADAPTERS` nomina una corsia che la build non pubblica, o se l'amministratore di bootstrap
  non può essere creato. Un fallimento rumoroso all'avvio è meglio di un servizio che non fa polling da
  nessuna parte. Una sorgente che non si riesce a scoprire non è un fallimento d'avvio: viene riportata
  su `/v1/health` e ritentata.
- Non c'è alcun token API condiviso nell'ambiente. L'autenticazione è la tabella degli account: una
  chiave API oppure nome utente e password, creati e approvati dall'interfaccia web (vedi
  [Account e interfaccia web](accounts.md)).
- Cambiare `KRSTREAM_ADAPTERS` o `KRSTREAM_POLL_INTERVAL_MINUTES` richiede solo un riavvio dello
  stack: sono letti all'avvio.
- Il percorso del database deve restare dentro il volume. Le migrazioni sono additive e partono
  all'avvio (e una volta in più da `deploy.sh`), quindi un riavvio dopo un aggiornamento non perde il
  catalogo.

## Routing dei media

La corsia di elenco e i media di una sorgente possono rispondere da posti diversi, e un edge dei media
può rispondere ad alcune regioni e rifiutarne altre. Da una rete che rifiuta, una richiesta di playlist
torna rifiutata qualunque cosa il client invii — header, user agent, cookie, forma TLS (misurato il
2026-11-29; la matrice delle uscite è nel [report dello spike](spike-dotoritv.md)).

Il backend è una directory **e un relay**. `POST /v1/resolve` risponde con un **elenco ordinato di modi
per riprodurre** (`methods`): prima l'indirizzo della sorgente, poi lo stesso flusso trasportato da questo
servizio — direttamente dalla propria uscita, attraverso un proxy provato dal pool, o attraverso il
client VPN che il backend esegue nel proprio container. L'add-on non esegue mai proxy né VPN: un metodo
non diretto è un URL di capability `/v1/relay/<token>`, e il manifest viene riscritto perché ogni
segmento, chiave e sottotitolo torni attraverso la stessa rotta. I flussi DRM e non DRM seguono questa
unica via — un metodo DRM differisce solo perché porta un blocco `drm`, e un host della licenza bloccato
viene inoltrato byte per byte, mai decifrato.

I candidati proxy vengono da un pool che il servizio scopre e mantiene: con `KRSTREAM_MEDIA_ROUTER=auto`
legge le liste pubbliche di proxy a intervalli, verifica i candidati, tiene quelli che rispondono, banna e
mette in blacklist quelli che non lo fanno, e dimentica i morti dopo il loro TTL.
`KRSTREAM_MEDIA_PROXY_URL` è un candidato, mai una scorciatoia che salta la scala. Il gradino VPN usa i
profili dell'operatore dal segreto sull'host (`<secrets>/vpn`, oppure `KRSTREAM_VPN_DIR`); nessun endpoint
è mai configurazione.

Niente viene memorizzato: i byte passano in memoria a blocchi limitati, un client che si disconnette
interrompe la richiesta a monte, e `/v1/relay` è limitato per client, per host e in totale.

Quando il primo modo non riproduce, l'add-on lo riferisce con `POST /v1/playback/failed` e riceve il modo
successivo per lo stesso elemento; solo quando la scala è esaurita compare un messaggio, che nomina
quello che è stato provato. L'intero meccanismo è descritto in
[Routing dei media, relay e scala di uscita](proxy-routing.md).

## Variabili di deploy

`scripts/deploy.sh` legge alcune variabili dal proprio ambiente; non arrivano mai al container.

| Variabile | Default | Scopo |
| --- | --- | --- |
| `KRSTREAM_IMAGE` | l'immagine pubblicata, tag mobile `latest` | Cosa esegue il container. Impostala per fissare una versione (`<image>:<version>`) o, meglio, l'artefatto esatto pubblicato dalla CI (`<image>@sha256:<digest>`); `deploy.sh` accetta entrambe le forme e la scrive nel `.env` locale dello stack, che è anche quello che l'unità systemd legge. |
| `KRSTREAM_ENV_FILE` | `./.env` se presente | Percorso del file dei segreti descritto sopra. Obbligatorio se nessuno dei due esiste. |
| `KRSTREAM_STACK_NAME` | non impostata | Quando l'host governa lo stack con `docker-compose@<name>.service`, `deploy.sh` riavvia quell'unità invece di chiamare `docker compose up`. |
| `KRSTREAM_PORT` | `8080` | Letta dal file dei segreti, esportata per la mappatura delle porte del compose e per l'health check. |

## Impostazioni dell'add-on

`settings.xml` porta l'indirizzo del backend, le credenziali e i controlli di riproduzione e cache —
nulla d'altro, quindi c'è poco da sbagliare:

| Id impostazione | Default | Scopo |
| --- | --- | --- |
| `backend_url` | vuoto | `http://<host>:<port>` del tuo backend. Obbligatorio: finché non è impostato l'add-on dice che non è configurato invece di indovinare un indirizzo. |
| `auth_method` | `api_key` | La credenziale che presenta l'add-on: `api_key` o `password`. |
| `api_key` | vuoto | La chiave creata nella dashboard `/web` del backend. Mascherata; inviata come `X-Api-Key`. |
| `username` | vuoto | Il nome dell'account registrato su `/web`. Usato quando `auth_method` è `password`. |
| `password` | vuoto | La password di quell'account, inviata come HTTP Basic. Mascherata. |
| `cache_ttl` | `300` | Secondi di riuso di una lista prima di richiedere di nuovo al backend. |
| `request_timeout` | `60` | Secondi di attesa di una risposta. Un clic può durare: prima di rispondere il backend prova il percorso sullo stream stesso (sonda diretta, poi la scala di uscita: relay, pool, VPN nel container), quindi accorciarlo trasforma uno stream riproducibile in un errore. |
| `request_retries` | `1` | Quante volte viene ripetuta la lettura di un elenco quando il backend non risponde affatto. Un clic non viene ripetuto: il player chiede il modo successivo di riprodurre. |
| `page_size` | `50` | Elementi per pagina in "Novità dall'ultima visita" e nelle altre liste. |
| `language` | `auto` | La lingua dei menu, delle etichette e delle notifiche dell'add-on: `auto` segue la lingua dell'interfaccia di Kodi e ripiega sull'inglese quando quella lingua non è una delle tre incluse; `en`, `ko`, `it` la fissano. La schermata delle impostazioni segue la lingua di Kodi. |
| `self_update` | `true` | Controlla il repository pubblicato all'avvio e installa una release più recente dell'add-on stesso. |
| `device_id` | vuoto | Un'etichetta per questo box nel cursore "novità dall'ultima visita". Cambiarlo azzera il cursore alla prossima visita a Novità; vuoto si comporta come prima. |
| `source_filter` | vuoto | Slug o nomi di sorgente separati da virgola da mostrare in Canali e nei menu (per esempio `dotoritv, nuunuu`). Vuoto significa tutte le sorgenti che il backend riporta attive. |
| `verbose_logging` | `false` | Scrive le righe di debug dell'add-on in `kodi.log`. Il log resta oscurato in ogni caso. |
| `reset_wizard` | `false` | Riapre la procedura guidata al prossimo avvio dell'add-on. L'interruttore si spegne da solo a fine procedura. |

Su un'installazione nuova (nessun indirizzo del backend salvato) o con `reset_wizard` attivo, l'add-on
apre una procedura guidata prima di qualsiasi menu: chiede la lingua, l'indirizzo del backend (il
default documentato `krstream.local:8787` <!-- secret-check: allow --> oppure un base URL completo
`http://`/`https://` senza percorso) e, facoltativamente, credenziali, TTL della cache e
auto-aggiornamento. Verifica la connessione prima di concludere e, se fallisce, conserva ogni valore
così come digitato e permette di riprovare.

Il file è nella forma che Kodi 21 legge: una `<section>`, le categorie dentro, e un elemento `<default>`
per impostazione. Kodi scarta un'impostazione che non riesce a leggere senza dire nulla a schermo, quindi
`addon/tests/test_settings_xml.py` tiene il file a quelle regole e la pagina dei problemi nomina il
sintomo (`requested setting (backend_url) was not found` in `kodi.log` con il log di debug attivo).

L'add-on conserva un solo dato sul box Kodi: l'istante dell'ultima visita al feed novità. Tutto il
resto viene chiesto al backend.

## Endpoint

Tutte le risposte sono JSON e ogni richiesta richiede credenziali: una chiave API (`X-Api-Key` o
`Authorization: Bearer <key>`) oppure HTTP Basic (`username:password`). Non c'è una rotta senza
autenticazione né un'eccezione LAN.

| Metodo | Percorso | Scopo |
| --- | --- | --- |
| `GET` | `/v1/health` | Stato degli adapter, ultimo polling, circuit breaker. Richiede le stesse credenziali di ogni altra rotta. |
| `GET` | `/v1/sources` | Le sorgenti abilitate con il loro nome reale, l'indirizzo su cui rispondono ora e l'origine (`primary` / `research` / `api`). |
| `GET` | `/v1/categories` | Categorie raggruppate per adapter. |
| `GET` | `/v1/series?category=&source=` | Elenco serie, con filtri. |
| `GET` | `/v1/series/{id}/episodes` | Episodi di una serie, dal più recente. |
| `GET` | `/v1/news?limit=&offset=&since=` | I media più recenti di ogni provider, paginati e raggruppati per sorgente; `since` li limita a ciò che è più nuovo. |
| `GET` | `/v1/new?since=<iso>&source=` | Feed novità: gli elementi pubblicati dalla sorgente dopo `since`, dal più recente. |
| `GET` | `/v1/search?q=` | Ricerca testuale sui titoli, input coreano accettato. |
| `POST` | `/v1/resolve` | `{source, id}` → `{methods:[{kind,url,headers{},expires_at,via,proxy,drm,subtitles[]}, …]}`: l'elenco ordinato dei modi per riprodurre. `proxy` nomina la rotta da usare, oppure è `null`; le chiavi piatte ripetono il primo metodo per i client più vecchi. |
| `POST` | `/v1/playback/failed` | `{source, id, method_tried, tried[], error?}` → il modo successivo per lo stesso elemento, oppure `{exhausted:true, tried:[…]}` quando ogni rotta ha fallito. |
| `POST` | `/v1/proxy_outcome` | `{host, proxy, ok, source?, reason?}` — il verdetto del player su una rotta ricevuta. Restituisce `{recorded, host, proxy, reason}`; un indirizzo che il servizio non ha mai nominato non viene registrato. |
| `GET` | `/v1/stats` | Conteggi per adapter, dimensione del database, durata degli ultimi polling. |

`/v1/resolve` è l'unico endpoint che parla con una sorgente al momento della richiesta. Restituisce un
URL che funziona adesso e un `expires_at` affidabile per un paio di minuti; l'add-on lo richiama alla
riproduzione successiva. Una sorgente che non riesce a rispondere dà `502`; un breaker aperto per
quell'host dà `503` con `Retry-After`, mai una supposizione e mai un URL vecchio. `/v1/news` percorre
l'intero catalogo una pagina alla volta; `/v1/new` è il feed a cursore sul tempo di pubblicazione della
sorgente e, senza `since`, restituisce gli ultimi sette giorni, così la prima esecuzione è utile
invece che vuota.
`/v1/search` interroga il catalogo salvato e, quando un adapter lo supporta, anche la sorgente live;
in questa release `dotoritv` è solo catalogo. Lo è perché la sorgente, senza un browser, non risponde
proprio a una query di testo: il modulo di ricerca posta alla homepage, che rende una griglia vuota, e
nessun endpoint JSON è aperto (il [rapporto dello spike](spike-dotoritv.md) documenta i sondaggi).
Il catalogo salvato è ciò che il polling live riempie, quindi un risultato di ricerca è vecchio al più
di un ciclo di polling.

`/v1/health` risponde `200` con `status: "ok"` o `status: "degraded"`. Degraded significa che almeno un
adapter abilitato ha un `last_error` oscurato o un breaker aperto; il processo continua a servire le
letture. L'health check del container e `deploy.sh` si autenticano con l'amministratore di bootstrap
nell'ambiente dell'host, quindi l'endpoint non è una finestra senza autenticazione sul servizio.

## Porte ed esposizione

Il servizio ascolta su una porta, e quella basta. Questo progetto non la pubblica. Se l'operatore ha
già un reverse proxy su `:80`/`:443`, quel proxy può terminare TLS per un nome e inoltrare la richiesta
invariata a questa porta: stesso metodo, stesso percorso, stessi header più `X-Forwarded-*`, nessun
prefisso di percorso, nessuna regola propria. È un semplice terminatore TLS, non parte del confine di
sicurezza: la chiave API vale su ogni percorso, nome utente e password sono accettati solo da LAN/VPN,
e `/web` risponde `404` a una richiesta che arriva dall'ingresso pubblico. Queste decisioni le prende
il servizio, mai il proxy.

**Lo streaming attraverso il proxy.** I media possono attraversare questo ingresso. Quando la scala
consegna al player un indirizzo `/v1/relay/<token>`, quella risposta resta aperta per tutta la durata
della riproduzione e i byte arrivano a blocchi, quindi il proxy deve inoltrarla senza buffer:
buffering della risposta disattivato (`proxy_buffering off`), nessun file temporaneo
(`proxy_max_temp_file_size 0`), timeout di lettura e invio lunghi abbastanza da coprire una pausa tra
i segmenti e nessun limite alla dimensione della risposta. Resta un semplice pass-through: è un
requisito di streaming del deployment, non una regola di sicurezza, e non è il posto dove aggiungere
autenticazione o filtrare percorsi.

**Identità del proxy dietro Docker.** Un proxy che raggiunge questa porta attraverso la porta
*pubblicata* dell'host appare al container come il gateway del bridge Docker, non come il proxy: i
suoi header inoltrati vengono ignorati e la richiesta è trattata come pubblica, quindi funziona solo
la chiave API. Per far valere l'indirizzo che il proxy riporta — e per tenere fuori da esso
l'interfaccia web e la credenziale a password — collega il proxy alla rete Docker del backend e
indica il suo indirizzo lì in `KRSTREAM_TRUSTED_PROXIES`. Il fallback è sempre la chiusura: un peer
senza nome non ottiene i diritti LAN, e nemmeno una richiesta inoltrata, qualunque indirizzo nomini
la sua catena. Un dispositivo di casa che apre il nome pubblico è una richiesta inoltrata come le
altre; per usare la password e l'interfaccia web si collega al backend direttamente, sull'indirizzo
LAN.
