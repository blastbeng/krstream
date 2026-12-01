# Routing dei media e pool di proxy

Language: [English](../en/proxy-routing.md) · [한국어](../ko/proxy-routing.md) · [Italiano](proxy-routing.md)

Sfogliare una corsia e riprodurre da quella corsia sono due reti diverse. Il catalogo e la pagina del
player rispondono a questa rete; un edge media può decidere, in base alla regione da cui arriva la
richiesta, di non servirla. Quel rifiuto non è un bug dell'add-on e non è un problema di login: lo
stesso indirizzo, chiesto tramite un proxy con uscita in una regione che risponde, restituisce la
playlist (la prova è in `docs/en/spike-dotoritv.md` e
`fixtures/media/2026-11-30/proxy-answer.txt`).

Questa pagina descrive cosa fa il servizio: una **scala di rotte** davanti a ogni flusso diretto e un
**pool di proxy** che il servizio continua a trovare, verificare, usare, bannare, mettere in blacklist
e cancellare da solo.

## Cosa fa il router

Il servizio non trasporta i media. `POST /v1/resolve` risponde con l'indirizzo **della sorgente**
stessa più la rotta che lo raggiunge, e il player scarica il flusso da sé attraverso quel proxy: una
riproduzione costa al servizio una piccola richiesta, non una serie di segmenti. La rotta si sceglie
con la stessa scala in entrambi i casi:

1. la rotta che ha funzionato per ultima su quell'host (sticky), così una sessione legata a un solo
   indirizzo d'uscita lo mantiene;
2. il proxy dell'operatore, quando è impostato — una decisione esplicita viene prima;
3. il pool, ordinato per ciò che il servizio già sa.

Quando invece è il servizio a trasportare la risposta (`KRSTREAM_MEDIA_PROXY_MODE=service`, oppure un
host per cui non c'è nessuna rotta da indicare), la scala qui sotto viene percorsa dentro la
richiesta e il player riceve un indirizzo del servizio (`/v1/media/...`). Le due strade condividono il
pool e la sua memoria: cambia solo chi scarica.

La scala lato servizio, usata per scegliere la rotta e per quel fallback, prova le rotte in
quest'ordine, fermandosi alla prima risposta:

1. **Diretto.** Il più economico, nessuna terza parte. Dopo che un host ha rifiutato una richiesta
   diretta, il diretto viene saltato per quell'host per 15 minuti, così una corsia irraggiungibile
   direttamente non paga lo stesso rifiuto su ogni segmento.
2. **Il proxy dell'operatore** — `KRSTREAM_MEDIA_PROXY_URL`, quando è impostato. Una decisione
   esplicita viene prima; se fallisce ripetutamente si fa da parte per dieci minuti e torna da solo.
3. **La rotta fissa (sticky)** — il proxy che ha funzionato per ultimo su quell'host, finché continua a
   funzionare. Una sessione media è di solito legata all'indirizzo d'uscita che l'ha presa, quindi si
   tiene la stessa rotta per l'host invece di rilanciare i dadi a ogni segmento.
4. **Il pool** — candidati ordinati per ciò che il servizio già sa: proxy che hanno funzionato per
   quell'host, poi proxy in una regione che risponde, poi il miglior record e la latenza più bassa.

Ogni esito torna indietro. Un successo rende quel proxy la rotta fissa per quell'host e ne alza il
punteggio; un fallimento pesa per host e globalmente. Una richiesta prova al massimo
`KRSTREAM_PROXY_ATTEMPTS` rotte entro `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS`, così un pool scadente
costa secondi, non minuti. Quando nulla risponde, la richiesta fallisce **in modo esplicito** con
`502` e l'elenco di ciò che è stato provato: il servizio non serve mai una pagina in cache, un file
salvato o un corpo vuoto al posto di un flusso.

### Prima le rotte economiche, il pool in parallelo

Le tre rotte che portano una richiesta sana — diretto, il proxy dell'operatore, la rotta fissa — si
provano una alla volta e in quest'ordine, perché nel caso normale una di esse risponde e la richiesta
costa esattamente un tentativo. Solo quando si fanno da parte entra in gioco il pool: i candidati
vengono presi in **finestre** parallele di `KRSTREAM_PROXY_PARALLEL` (default 3), dal meglio
classificato, e la prima risposta chiude la finestra. Due conseguenze da sapere:

- il tempo è limitato dal numero di *finestre*, non da quello dei candidati: otto tentativi con sei
  secondi di timeout stanno in un budget di venti invece di sforarlo;
- un tentativo che perde la corsa viene chiuso, non abbandonato: non resta nulla a metà lettura, e chi
  perde non viene incolpato per una corsa che non ha vinto.

La **rotta fissa** ha un tentativo in più prima di essere abbandonata, e quel tentativo non pesa su di
essa. Una sessione media è legata all'uscita che ha preso la playlist (`nimblesessionid` e simili),
quindi la rotta fissa è spesso l'*unica* che accetterà un segmento: un singolo stallo non deve
bandirla e mandare i segmenti a uscite che rispondono `403` per una sessione che non hanno mai aperto.

### Quando il certificato dell'edge fallisce

Un edge media può essere raggiungibile ma presentare un certificato che questa macchina non accetta —
scaduto, o emesso per un altro nome, deciso per singolo nodo d'uscita: per questo un proxy del pool può
riuscire dove un altro fallisce. `KRSTREAM_MEDIA_TLS_VERIFY` decide cosa fare:

| Modalità | Comportamento |
| --- | --- |
| `auto` *(default)* | Il primo passaggio verifica ogni certificato. Se una rotta fallisce *per il certificato*, quel fallimento non viene addebitato a nessuno, l'host viene ricordato come TLS-rilassato per sei ore e la scala riparte una volta **senza** verifica. |
| `strict` | Non rilassa mai. I fallimenti di certificato vengono riportati come fallimenti, e un host il cui edge non è verificabile resta non riproducibile — la scelta onesta se preferisci saperlo. |
| `off` | Nessuna verifica fin dal primo tentativo. Il più veloce, adatto solo a indirizzi di flusso che non portano dati privati (portano una playlist di breve durata, non credenziali). |

La verifica resta il default: il passaggio rilassato esiste perché un edge con certificato rotto e non
riproducibile è un esito peggiore di un flusso che il servizio sa già pubblico. Ciò che esce dalla
macchina restano l'`User-Agent` onesto e le intestazioni che la sorgente si aspetta — mai il tuo token.

Il router copre **solo i flussi diretti, non DRM**, e solo per le corsie nominate in
`KRSTREAM_MEDIA_PROXY_SOURCES`. Il DRM (Widevine) non viene mai proxato: manifest e URL di licenza
vanno al player e il resto lo fa il player.

## Come la rotta arriva al player

`POST /v1/resolve` risponde con l'indirizzo della sorgente in `url` e, per una corsia proxata, un
oggetto `proxy` accanto:

```json
{
  "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8",
  "headers": {"Referer": "https://source.example.invalid/view/PLAY.php"},
  "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http"},
  "via": "proxy:sticky"
}
```

`proxy` è una rotta, mai una riscrittura di `url`, e `via` dice quale (`direct`, `proxy:sticky`,
`proxy:static`, `proxy:pool`, oppure `service` per il fallback). L'add-on imposta allora il proxy HTTP
**globale** di Kodi su quell'host e quella porta per il clic — Kodi 21 non ha un proxy per singolo
flusso, quindi è l'unico posto dove nominarlo — e rimette le impostazioni del dispositivo al
successivo avvio dell'add-on. Il flusso non passa mai da krstream.

Poiché i media non tornano qui, il servizio non può vedere se una rotta ha funzionato: lo dice
l'add-on, con `POST /v1/proxy_outcome` e `{host, proxy, ok, source?, reason?}`, che alimenta la stessa
memoria del pool. Una rotta riferita come funzionante diventa sticky per quell'host; una riferita come
fallita pesa contro di essa e può essere bannata per quell'host. Un indirizzo che il servizio non ha
mai indicato viene risposto come `recorded: false`, non aggiunto sulla parola di un client.

Il fallback `service` funziona esattamente come prima: il player chiede l'indirizzo del servizio, il
servizio percorre la scala, rimette le intestazioni della sorgente sulla richiesta, lascia passare
intatti i range di byte e riscrive la playlist perché la richiesta successiva torni qui. Si
autentica con lo stesso token di casa, che arriva in `headers` come `Authorization: Bearer <token>`.

## Quali proxy sono utilizzabili

Misurato, non assunto (spike del 2026-11-30, cinque liste pubbliche, un ciclo):

| Domanda | Risposta |
| --- | --- |
| I proxy pubblici gratuiti trasportano i media di questa corsia? | **Sì.** 10 candidati su 14 con uscita in una regione che risponde hanno restituito la playlist; ffmpeg ha riprodotto cinque secondi attraverso 4 dei 6 provati. |
| Quali uscite rispondono? | Quelle della matrice geografica: `US`, `CA`, `BR`, `IN` hanno risposto; le uscite europee, asiatiche e mediorientali sono state rifiutate (`403`), come il diretto. |
| Quanto è grande il pool in pratica? | Un ciclo ha letto cinque liste e trovato circa 1 700 indirizzi distinti; il pool tiene i migliori 240 (`KRSTREAM_PROXY_POOL_MAX`). |
| Quanto sono stabili? | Poco: in un campione, 35 su 80 hanno risposto, e due su sei sono morti nello stesso minuto. La latenza era 0,7–2,7 s per quelli funzionanti, con picchi a 12 s. |
| Cosa significa per la riproduzione? | Un singolo proxy fisso è un singolo punto di guasto. Un pool ordinato con fallback no: la scala va avanti e la richiesta successiva ricorda. |

Ciò che **non** è utilizzabile viene filtrato automaticamente: proxy morti all'arrivo, voci SOCKS
(questa release parla solo proxy HTTP) e qualsiasi cosa che risolva dentro questa rete (privata,
loopback, link-local, spazio condiviso) — una lista pubblica non deve mai poter puntare il servizio
sulla LAN.

## Da dove arriva il pool

Nove endpoint pubblici e senza chiave sono i default, e ognuno ha risposto dalla nostra rete il giorno
in cui è entrato. Ognuno è una `GET` per ciclo di scoperta; nessuno richiede un account, un token o un
cookie, e nulla del telespettatore viene inviato.

| Lista | Forma | Cosa aggiunge |
| --- | --- | --- |
| `raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt` | un `ip:port` per riga | volume, nessuna geografia |
| `raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt` | un `http://ip:port` per riga | volume, nessuna geografia |
| `api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=us&ssl=yes&anonymity=elite` | `ip:port` per riga, solo USA | piccolo, già regionale |
| `www.proxy-list.download/api/v1/get?type=http&country=US` | `ip:port` per riga, solo USA | piccolo, già regionale |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=US` | righe JSON con `ip`, `port`, `country`, `protocols` | geografia, prima di interrogare un proxy |
| `raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt` | un `ip:port` per riga | volume, nessuna geografia |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=CA` | righe JSON, solo `CA` | uscite in regione che risponde |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=BR` | righe JSON, solo `BR` | uscite in regione che risponde |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=IN` | righe JSON, solo `IN` | uscite in regione che risponde |

Il ciclo gira ogni `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` (default 60, minimo 15), con jitter, e
una volta 45 secondi dopo l'avvio. Ammette ciò che è nuovo, verifica un lotto di candidati e fa pulizia.
Una verifica è una richiesta attraverso il proxy verso un endpoint neutro che risponde con il paese
d'uscita del chiamante (`https://www.cloudflare.com/cdn-cgi/trace` per default): è così che un proxy
impara la propria regione, ed è perché il pool può preferire un'uscita che l'edge media accetta.

Un operatore può sostituire l'intero elenco con `KRSTREAM_PROXY_LIST_URLS` (separate da punto e
virgola, **solo https**), spostare la verifica con `KRSTREAM_PROXY_PROBE_URL` e cambiare le regioni che
rispondono con `KRSTREAM_PROXY_COUNTRY_HINTS`. Dopo, vince la cronologia appresa per host: un proxy che
ha funzionato per un host è preferito a qualsiasi ipotesi statica sul suo paese.

## Rimuovere un proxy: ban, blacklist, cancellazione

Quattro rimozioni diverse, di proposito, in ordine crescente di evidenza:

- un **ban** è breve e locale. Quattro fallimenti di fila (default, `KRSTREAM_PROXY_BAN_FAILURES`) e il
  proxy non viene interrogato per `KRSTREAM_PROXY_BAN_MINUTES` (default 180). Per host la soglia è più
  bassa: due fallimenti di fila e quel proxy viene saltato per quell'host per venti minuti — un proxy
  può essere buono per un edge e rifiutato da un altro. I ban scadono da soli; un successo li cancella
  subito.
- un **ritiro** è per l'indirizzo che non ha mai risposto una volta: tre verifiche (default) senza
  successi e non è più un candidato. La sua storia resta nel pool, perché è l'evidenza per il passo
  successivo.
- la **blacklist** tiene un indirizzo fuori da scoperta e routing per un **TTL**, non per sempre. Un
  indirizzo ritirato, e ogni indirizzo poi cancellato, va in blacklist per
  `KRSTREAM_PROXY_BLACKLIST_MINUTES` (default 1440, un giorno). Finché la voce vive, una lista che
  continua a pubblicare quell'indirizzo non può farlo riammettere né riprovare; quando il TTL scade, il
  ciclo di scoperta successivo toglie la voce e l'indirizzo ha una nuova possibilità. Morto oggi non
  significa morto per sempre: i proxy pubblici cambiano proprietario e uno riparato torna.
- la **cancellazione** è l'unico passo irreversibile e chiede evidenza, non una giornata storta. Una
  voce viene cancellata quando è ritirata da più di sei ore (abbastanza per essere stata vista da più di
  un ciclo), oppure quando è stata verificata almeno sei volte, il tasso di successo è al massimo del
  10 % e nulla ha funzionato per due giorni. Un proxy che ha trasportato un flusso stamattina e fallisce
  nel pomeriggio viene bannato, non cancellato. La cancellazione toglie la riga `proxies` e la memoria
  per host; la riga della blacklist resta fino alla scadenza del TTL.

Un operatore può mettere indirizzi in blacklist direttamente con `KRSTREAM_PROXY_BLACKLIST`: `ip:port`
toglie un proxy, un `ip` nudo toglie ogni porta di quell'host. Quelle voci sono configurazione, non
evidenza, quindi valgono finché sono configurate e non sono soggette al TTL.

Il pool ha un tetto. Quando un ciclo di scoperta trova più di `KRSTREAM_PROXY_POOL_MAX` candidati, le
voci meno utili vengono espulse: prima le ritirate, poi le bannate, poi il record peggiore e le più lente.

## Configurazione

Tutte opzionali; i default sono quelli descritti sopra. La tabella completa, con ogni altra variabile,
è in [Configurazione](configuration.md).

| Variabile | Default | Scopo |
| --- | --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto` attiva il router per le corsie nominate sotto; `off` lascia ogni richiesta diretta (un `KRSTREAM_MEDIA_PROXY_URL`, se impostato, resta in uso). |
| `KRSTREAM_MEDIA_PROXY_SOURCES` | *(vuoto)* | Corsie i cui media possono essere instradati. `all` copre ogni corsia abilitata. Vuoto significa router costruito ma mai usato. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(vuoto)* | Il proxy dell'operatore: il primo proxy della scala. |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadenza del ciclo di scoperta; sotto 15 viene rifiutata all'avvio. |
| `KRSTREAM_PROXY_LIST_URLS` | le cinque liste default | Quali liste vengono lette. Separate da punto e virgola, solo https. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | Quanti candidati conserva il pool. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | Quanti candidati verifica un ciclo (otto alla volta). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | L'endpoint neutro usato per conoscere paese d'uscita e latenza di un proxy. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout di una verifica e di un tentativo proxy durante la riproduzione. |
| `KRSTREAM_PROXY_ATTEMPTS` | `8` | Quante rotte può provare una richiesta media. |
| `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `20` | Tempo totale concesso a quei tentativi. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | Quante rotte del pool una finestra prende insieme (1–8). `1` ripristina l'ordine rigoroso una alla volta. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | Politica dei certificati sulla corsia media. `auto` ritenta senza verifica l'host che fallisce per certificato, `strict` non rilassa mai, `off` non verifica mai. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | Quando un proxy viene bannato, e per quanto. |
| `KRSTREAM_PROXY_BLACKLIST` | *(vuoto)* | Indirizzi da non usare mai: `ip:port`, o un `ip` nudo per tutte le porte di quell'host. Configurazione, non evidenza; vale finché è impostata. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL di una voce automatica della blacklist (ritirato o morto). Dopo, l'indirizzo può essere scoperto di nuovo. Sotto 30 viene rifiutato all'avvio. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regioni note per essere accettate dall'edge media di dotoritv. Un suggerimento, non una regola. |

## Vederlo funzionare

- `GET /v1/health` porta un blocco `media_router`: se è attivo, quanti proxy sono utilizzabili, quanti
  sono bannati o in blacklist, quando è girata l'ultima scoperta. Non rende mai il servizio `degraded`.
- `GET /v1/stats` (token richiesto) porta il quadro completo: pool, paesi, rotte fisse per host, conteggi
  della blacklist (`blacklisted`, `operator_blacklist`), richieste instradate e fallite, tentativi,
  finestre parallele (`parallel_attempts`), la modalità TLS (`tls_verify`), gli host letti ora senza
  verifica (`tls_relaxed_hosts`) e quanti tentativi sono usciti così (`unverified`), host con diretto
  rifiutato e quante voci della blacklist ha rilasciato l'ultimo ciclo.
- `python -m krstream --discover-once` esegue un ciclo e stampa cosa ha fatto, senza avviare il servizio:
  il modo più rapido per vedere il pool riempirsi.
- Il log del container ha una riga per ciclo: cosa è stato trovato, aggiunto, verificato e funzionante.

Un primo avvio ha il pool vuoto: la scoperta gira 45 secondi dopo, e la prima riproduzione può ancora
percorrere diverse rotte prima che una risponda. È previsto; la richiesta successiva parte dalla rotta
appresa.

## Risoluzione dei problemi

| Sintomo | Cosa significa | Cosa fare |
| --- | --- | --- |
| `/v1/health` mostra `"pool": 0` per un po' | la scoperta non è girata o tutte le liste hanno fallito | cerca le righe `proxy-discovery` nel log del container; gli endpoint delle liste devono essere raggiungibili dall'host |
| Ogni riproduzione è `502` con `no route carried the stream` | la scala è stata percorsa e nulla ha risposto | guarda il dettaglio: se elenca solo `direct: HTTP 403`, il pool è vuoto o tutto bannato; alza `KRSTREAM_PROXY_VERIFY_BATCH`, o imposta `KRSTREAM_MEDIA_PROXY_URL` su un proxy di cui ti fidi |
| La riproduzione parte ma si blocca dopo un minuto | il proxy fisso è diventato lento o è morto a metà flusso | la richiesta successiva ripiega; se continua, il pool è troppo piccolo per questo host — alza `KRSTREAM_PROXY_POOL_MAX` |
| Un `502` che su ogni rotta dice `certificate has expired` (o `certificate verify failed`) | l'edge media presenta un certificato che questa macchina non accetta, per singolo nodo d'uscita | `auto` ritenta già quegli host senza verifica; se hai scelto `strict`, è la risposta che hai voluto. Guarda `tls_relaxed_hosts` in `/v1/stats` |
| La playlist si apre, poi ogni segmento è `403` | una uscita ha aperto la sessione e i segmenti vengono chiesti da un'altra: la sorgente lega la sessione all'indirizzo d'uscita | è il caso per cui esiste il ritentativo della rotta fissa; se persiste, la rotta fissa è morta. Nulla da configurare: il resolve successivo apre una nuova sessione su una rotta viva |
| `media_router.enabled` è `false` | nessuna corsia è nominata in `KRSTREAM_MEDIA_PROXY_SOURCES` | nomina la corsia, oppure `all` |
| Molti `banned` e nulla di utilizzabile | sfortuna, o una rete che blocca i proxy in generale | aspetta il ciclo successivo (i ban scadono) e guarda `countries` in `/v1/stats` |
| Un proxy che sai funzionante non appare | è in `operator_blacklist`, o il TTL della blacklist automatica non è scaduto | controlla `/v1/stats`; togli il pattern da `KRSTREAM_PROXY_BLACKLIST`, o aspetta il TTL (un giorno per default) |
| Un indirizzo morto continua a tornare | il TTL è scaduto e la lista lo pubblica ancora, come previsto | mettilo in `KRSTREAM_PROXY_BLACKLIST` se è fastidioso, o abbassa `KRSTREAM_PROXY_BLACKLIST_MINUTES` |
| Un indirizzo che avevi messo in blacklist è tornato | era in blacklist automatica (TTL), non dell'operatore | le voci dell'operatore non scadono; quelle automatiche sì |

## Sicurezza e cortesia

- Una lista pubblica è input non fidato: si ammettono solo indirizzi IPv4 instradabili e porte reali, e
  nulla che punti dentro questa rete.
- Il servizio invia uno `User-Agent` onesto e nulla di personale. Nessun account, cookie o token va a una
  lista o a un proxy.
- I proxy vedono la richiesta media e gli header che la sorgente si aspetta (la pagina del player come
  `Referer`), non il tuo token: il token protegge le chiamate del player a questo servizio, che poi
  scarica a monte.
- Il carico è limitato: una `GET` per lista per ciclo, verifiche otto alla volta, al massimo
  `KRSTREAM_PROXY_ATTEMPTS` tentativi e una scadenza per richiesta.
- Il DRM non viene mai proxato. Nulla viene memorizzato: un recupero fallito è un recupero fallito.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
