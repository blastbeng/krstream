# Routing dei media e pool di proxy

Language: [English](../en/proxy-routing.md) · [한국어](../ko/proxy-routing.md) · [Italiano](proxy-routing.md)

Sfogliare una corsia e riprodurre da quella corsia sono due reti diverse. Il catalogo e la pagina del
player rispondono a questa rete; un edge media può decidere, in base alla regione da cui arriva la
richiesta, di non servirla. Quel rifiuto non è un bug dell'add-on e non è un problema di login: lo
stesso indirizzo, chiesto tramite un proxy con uscita in una regione che risponde, restituisce la
playlist (la prova è in `docs/en/spike-dotoritv.md`). Questa pagina descrive cosa fa il servizio:
consegna al player un **elenco ordinato di modi per riprodurre**, e mantiene un **pool di proxy** che
trova, verifica, usa, banna, mette in blacklist e cancella da solo.

## Cosa fa il servizio, e cosa non fa mai

Il servizio non trasporta i media. Né una playlist, né un segmento, né un manifest riscritto: non
esiste un endpoint il cui corpo sia un media, e il backend non apre socket di streaming per il
client. `POST /v1/resolve` risponde con l'indirizzo **della sorgente** stessa più le rotte che lo
raggiungono, e il player scarica il flusso da sé, diretto o attraverso un proxy indicato nella
risposta. Una riproduzione costa al servizio una piccola richiesta, non una serie di segmenti.

I flussi DRM e non-DRM seguono esattamente questa strada. Un metodo DRM porta in più solo un blocco
`drm` (keysystem e URL della licenza): elenco, parsing, archiviazione, scala e fallback sono lo
stesso codice.

## La scala

Per un flusso diretto, i modi per riprodurre nascono in quest'ordine:

1. **Diretto** — l'indirizzo della sorgente, nessuna terza parte. Quando un host ha rifiutato una
   richiesta diretta, il diretto viene saltato per quell'host per 15 minuti, così una corsia
   irraggiungibile non paga lo stesso rifiuto a ogni clic.
2. **Il proxy dell'operatore** — `KRSTREAM_MEDIA_PROXY_URL`, quando è impostato. Una decisione
   esplicita viene prima; se fallisce ripetutamente si fa da parte per dieci minuti e torna da solo.
3. **La rotta sticky** — il proxy che ha funzionato per ultimo su quell'host, finché continua a
   funzionare **e finché quella prova è recente** (15 minuti). Una sessione media è di solito legata
   all'indirizzo d'uscita che l'ha aperta — ma un proxy gratuito può morire senza mai fallire qui, e
   una prova di un'ora fa è solo un'ipotesi.
4. **Il pool** — candidati ordinati per ciò che il servizio già sa: proxy che hanno funzionato per
   quell'host, poi proxy in una regione che l'edge serve, poi il miglior storico e la latenza minore.

Un flusso che la sorgente ha già risolto con l'indirizzo di qualcun altro (un player incorporato) ha
un solo modo per riprodurre, e la risposta lo dice.

La scala è un **passaggio di consegne**: la rotta viene indicata al client, che chiede alla sorgente il
proprio indirizzo attraverso di essa. Il servizio fa solo **probe** — richieste piccole e in cache —
per sapere quali rotte rispondono; non scarica mai un segmento al posto del player.

### Una rotta si indica solo con la prova

Un client a cui viene dato un indirizzo morto aspetta il proprio timeout del player prima di chiedere
il successivo, quindi un primo tentativo sbagliato costa all'utente l'intero clic. Per questo **la
prima rotta è quella che ha appena risposto**: prima di indicare un indirizzo, l'indirizzo della
sorgente viene chiesto direttamente, una volta — una richiesta limitata a 8 secondi per il manifest —
e quando quella viene rifiutata si chiedono le rotte che potrebbero trasportarlo e si indica quella
che ci è riuscita.

- **memoria recente** — un indirizzo diretto che ha risposto negli ultimi due minuti, la rotta sticky
  qualificata sopra (un successo registrato negli ultimi 15 minuti) e **il proxy dell'operatore**, che
  è una decisione esplicita, vengono indicati senza chiedere di nuovo;
- altrimenti **un probe, subito** — l'indirizzo diretto e, se rifiuta, la scala. La rotta che ha
  risposto viene indicata per prima e registrata esattamente come un successo del player, così i clic
  successivi sono memoria e non un altro probe;
- se il probe non prova nulla, il clic riceve un **rifiuto** (`503`, `Retry-After: 60`) invece
  dell'ordine per rank: un indirizzo che il servizio ha appena fallito a provare non è un modo per
  riprodurre, e nominarne otto fa aspettare al player otto timeout prima dello stesso errore.
  Quell'host è poi risparmiato da un altro probe per due minuti, mentre la scoperta in background
  riempie il pool.

Ciò che il probe accerta è anche ciò che un player non può accertare da solo: una sorgente che rifiuta
questa rete non viene più offerta in diretta per 15 minuti, e un certificato che questa macchina non
accetta diventa un fatto che **ogni** modo di riprodurre porta con sé, così il player non fallisce un
controllo che la sorgente non può superare. Anche un rifiuto deve arrivare alla scala come risposta: il
client HTTP sotto di essa solleva un'eccezione sui `4xx`, quindi il trasporto restituisce quello stato
come risposta — altrimenti un `403` dell'edge verrebbe archiviato come rotta fallita invece che come
rete rifiutata, e il diretto verrebbe richiesto di nuovo a ogni clic.

È un passaggio di consegne come il resto della scala: il probe legge una risposta e chiude il corpo,
quindi nessun segmento passa mai dal servizio.

Ogni esito torna indietro. Un successo rende quel proxy la rotta sticky per quell'host e ne alza il
punteggio; un fallimento pesa su di lui, per host e globalmente. Se nulla risponde, la richiesta di
resolve fallisce **rumorosamente** con `502` e il motivo; il servizio non serve mai una pagina in
cache, un file salvato o un corpo vuoto al posto di un flusso.

### Quando il certificato dell'edge fallisce

Un edge media può essere raggiungibile ma presentare un certificato che questa macchina non accetta —
scaduto, o emesso per un altro nome, deciso per nodo d'uscita. `KRSTREAM_MEDIA_TLS_VERIFY` decide cosa
fa un probe:

| Modo | Comportamento |
| --- | --- |
| `auto` *(predefinito)* | Un probe verifica prima il certificato; una rotta che fallisce *per il certificato* viene ricordata come TLS-rilassata per quell'host per sei ore, e la scala viene percorsa una volta ancora senza verifica. La risposta di resolve poi lo dice per ogni modo che indica, così anche il player salta il controllo. |
| `strict` | Non rilassare mai. I fallimenti di certificato vengono riportati e un host il cui edge non è verificabile resta non riproducibile — la scelta onesta se preferisci sapere. |
| `off` | Salta la verifica dal primo tentativo. Adatto solo a indirizzi di flusso che non portano dati privati. |

## Come la rotta arriva al player

`POST /v1/resolve` risponde con i `methods` ordinati, e ripete il primo in cima per i client
precedenti all'elenco:

```json
{
  "kind": "proxy",
  "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8",
  "headers": {"Referer": "https://source.example.invalid/view/PLAY.php"},
  "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http", "name": "sticky"},
  "via": "proxy:sticky",
  "methods": [
    {"kind": "direct", "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8", "proxy": null, "via": "direct"},
    {"kind": "proxy", "url": "https://media.example.invalid/A/20261130/TITLE_91.mp4/playlist.m3u8", "proxy": {"host": "203.0.113.7", "port": 8080, "type": "http", "name": "sticky"}, "via": "proxy:sticky"}
  ],
  "subtitles": []
}
```

`proxy` è una rotta, mai una riscrittura di `url`. L'add-on imposta allora il proxy HTTP **globale**
di Kodi su quell'host e porta per il clic — Kodi 21 non ha un proxy per singolo flusso, quindi è
l'unico posto dove nominarlo — e rimette a posto le impostazioni della macchina al successivo avvio
dell'add-on.

Un metodo può anche portare `"tls": {"verify": false}` quando le sonde hanno dimostrato che il
certificato di quell'host è uno che la macchina non accetta (tipicamente scaduto). L'add-on aggiunge
`verifypeer=false` a quel solo indirizzo, perché altrimenti Kodi si rifiuterebbe di aprirlo qualunque
sia la rotta; un host con un certificato valido non porta alcun blocco `tls`. Ogni metodo viene
interrogato prima della consegna, diretto compreso: una richiesta range da 2 KB con le stesse
intestazioni (e attraverso la stessa rotta) sostituisce una riproduzione fallita e la finestra che la
accompagna. Un rifiuto — uno stato HTTP d'errore o un host irraggiungibile — passa al metodo
successivo; una risposta lenta non è un rifiuto, quindi quella rotta viene comunque provata. Dopo la
consegna anche il player viene tenuto d'occhio.

"È il player a scaricarlo attraverso la rotta" sono due cose su Kodi 21.3, misurate sulla macchina.
Kodi usa due stack di rete per un solo flusso: il suo livello HTTP legge le impostazioni globali del
proxy, e il player stesso è ffmpeg, che non le legge e prende il proxy da `http_proxy` nell'ambiente
del processo. Prestando solo le impostazioni, le playlist tornavano attraverso la rotta e la
riproduzione falliva con `OpenDemuxStream - Error creating demuxer`; con la stessa rotta anche in
`http_proxy` il flusso si riproduceva. L'add-on scrive quindi la rotta in entrambi i posti, ne salva
una copia e restituisce entrambe al successivo avvio. Una rotta prestata raggiunge quindi anche altri
add-on finché krstream non viene eseguito di nuovo — il prezzo che Kodi 21 non abbia un proxy per
singolo elemento. Le chiamate dell'add-on a questo servizio ignorano l'ambiente, così l'API è sempre
raggiunta in diretta.

Kodi scrive le impostazioni `network.*` in `guisettings.xml` quando si spegne, non quando cambiano: una
rotta ancora in prestito quando il box si spegne torna al successivo avvio. L'istantanea è ciò che rende
recuperabile la cosa — la corsa successiva dell'add-on rimette i valori del box — ma solo una rilettura
prova che sia successo. Un ripristino che Kodi accetta e scarta lascerebbe il box su una rotta di terzi
mentre l'istantanea dice che non si deve nulla, e la sessione dopo scambierebbe quella rotta in prestito
per il valore del box. `restore()` rilegge quindi le quattro impostazioni dopo averle scritte e tiene
l'istantanea se una non è stata presa: la corsa successiva riprova e il log nomina l'impostazione invece
di dichiarare il box ripristinato. `apply()` tiene un prestito allo stesso standard, così una rotta che
Kodi accetta e scarta non conta come prestata.

Poiché i media non tornano qui, il servizio non può vedere se una rotta ha funzionato, quindi lo dice
l'add-on: `POST /v1/proxy_outcome` con `{host, proxy, ok, source?, reason?}` alimenta la stessa
memoria del pool che usa la scala. Una rotta riportata come funzionante diventa sticky per quell'host;
una riportata come fallita pesa su di lui. Un indirizzo che il servizio non ha mai indicato viene
riportato come `recorded: false` invece di essere aggiunto sulla parola di un client.

### Quando una rotta muore sotto il player

La sonda intercetta un rifiuto, quindi al player arriva una rotta che ha risposto. Una rotta può
comunque smettere di portare il flusso dopo minuti di riproduzione — un proxy che inizia a limitare
la velocità si presenta esattamente così — e qualcuno deve accorgersene. Non può essere il codice che
ha risposto al clic: **Kodi ferma lo script del plugin appena l'elemento è risolto**, misurato sul box
(`setResolvedUrl` ritorna e non una riga dopo viene eseguita). Per questo l'add-on include un
**servizio** in background nello stesso add-on — uno zip, un'installazione — e le due metà parlano
tramite una piccola nota nel profilo dell'add-on: quale elemento sta suonando, su quale rotta, e quali
modi sono già stati segnalati come morti.

Il servizio segue la riproduzione e la dichiara morta su queste osservazioni:

- il player è aperto ma **non riproduce affatto per 10 secondi** — Kodi tiene su il player mentre
  bufferizza e dice "non sta riproducendo" finché audio e video non partono davvero, ed è l'aspetto
  di un proxy che smette di rispondere;
- la posizione si ferma per **25 secondi mentre il player dice ancora che sta riproducendo**;
- su una **finestra di 40 secondi la rotta consegna meno di metà del tempo reale** — un proxy che
  limita la banda dopo un po' tiene su il player e lascia avanzare l'orologio a rilento, cosa che il
  solo controllo del blocco non vedrebbe mai. La riproduzione in tempo reale passa senza problemi;
  l'avvio viene misurato solo dentro la finestra, e una **pausa non è un guasto** (la finestra
  riparte quando lo stream riprende);
- la riproduzione **finisce molto prima della sua fine** (oltre un minuto prima del totale) — Kodi
  legge un flusso troncato come fine del file;
- la rotta **non parte mai** entro la sua finestra di avvio di 90 secondi.

Uno stop arrivato **senza una fine** è una decisione dell'utente: la nota viene eliminata, nulla
riparte, nessun dialogo compare. Quando una rotta è morta il servizio manda ciò che ha provato a
`POST /v1/playback/failed`:

```json
{"source": "dotoritv", "id": "a497548", "method_tried": "proxy:sticky 203.0.113.7:8080", "error": "route stopped carrying the stream"}
```

Il servizio conta la rotta indicata nel pool, la ricorda per quell'elemento, e risponde con il
prossimo modo per riprodurre — lo stesso payload di resolve di qualsiasi altra risposta. L'add-on
applica la sua rotta (le impostazioni proxy di Kodi vengono prese in prestito di nuovo) e la consegna
al player: nessun prompt, nessun dialogo di retry. Solo quando la risposta dice `exhausted`, con
`tried` che elenca ogni rotta, compare un messaggio, e dice cosa è stato provato. Un indirizzo morto è
escluso **per indirizzo**, non solo per l'etichetta che portava, così lo stesso proxy non può tornare
con un secondo nome e far girare a vuoto il fallback.

## Quali proxy sono utilizzabili

Misurato, non assunto (spike del 2026-11-30, cinque liste pubbliche, un ciclo):

| Domanda | Risposta |
| --- | --- |
| I proxy pubblici gratuiti trasportano i media di questa corsia? | **Sì.** 10 dei 14 candidati con uscita in una regione che risponde hanno restituito la playlist; ffmpeg ha riprodotto cinque secondi attraverso 4 dei 6 provati. |
| Quali uscite rispondono? | Quelle della matrice geografica: `US`, `CA`, `BR`, `IN` rispondevano; le uscite europee, asiatiche e mediorientali erano rifiutate (`403`), come il diretto. |
| Quanto è grande il pool in pratica? | Un ciclo ha letto cinque liste e trovato ~1 700 indirizzi distinti; il pool tiene i migliori 240 (`KRSTREAM_PROXY_POOL_MAX`). |
| Quanto sono stabili? | Poco: in un campione, 35 su 80 rispondevano, e due su sei fallivano nello stesso minuto. La latenza andava da 0,7 a 2,7 s per quelli funzionanti, con punte a 12 s. |
| Cosa significa per la riproduzione? | Un proxy fisso è un singolo punto di guasto. Un pool ordinato con fallback no: la scala va avanti e la richiesta successiva ricorda. |

Ciò che **non** è utilizzabile, e viene filtrato automaticamente: proxy morti in partenza, voci SOCKS
(questa release parla solo HTTP proxy) e qualsiasi cosa che risolva dentro questa rete (privata,
loopback, link-local, spazio condiviso) — una lista pubblica non deve mai poter puntare il servizio
alla LAN.

Una rotta non si dimostra con i suoi primi byte. Rispondere a un manifest e poi sgocciolare il media è
ciò che fa un proxy che limita la banda, e un tempo superava la sonda del clic: bastavano quattro
kilobyte di risposta. Ora la sonda legge un pezzo reale dello stream attraverso la stessa rotta — fino
a **256 KB**, e una rotta che chiude da sola un corpo deve aver consegnato almeno **32 KB a 32 KB/s**
— quindi un proxy che non riesce a sostenere uno stream non viene indicato al player. Il servizio
dell'add-on continua comunque a sorvegliare la rotta dopo, perché un proxy può peggiorare dopo minuti
di riproduzione.

## Da dove viene il pool

Nove endpoint pubblici e senza chiave sono i valori predefiniti, e ognuno ha risposto dalla nostra
rete il giorno in cui è entrato. Ognuno è una `GET` per ciclo di scoperta; nessuno richiede un account,
un token o un cookie, e nulla del visualizzatore viene inviato.

| Lista | Forma | Cosa aggiunge |
| --- | --- | --- |
| `raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt` | una `ip:port` per riga | volume, nessuna geografia |
| `raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt` | una `http://ip:port` per riga | volume, nessuna geografia |
| `api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=us&ssl=yes&anonymity=elite` | `ip:port` per riga, solo US | piccola, già regionale |
| `www.proxy-list.download/api/v1/get?type=http&country=US` | `ip:port` per riga, solo US | piccola, già regionale |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=US` | righe JSON con `ip`, `port`, `country`, `protocols` | geografia, prima di chiedere a un proxy |
| `raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt` | una `ip:port` per riga | volume, nessuna geografia |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=CA` | righe JSON, solo `CA` | uscite in regione che risponde |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=BR` | righe JSON, solo `BR` | uscite in regione che risponde |
| `proxylist.geonode.com/api/proxy-list?limit=100&...&country=IN` | righe JSON, solo `IN` | uscite in regione che risponde |

Il ciclo gira ogni `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` (predefinito 60, minimo 15), con
jitter, e una volta 45 secondi dopo l'avvio. Ammette ciò che è nuovo, verifica un lotto di candidati e
fa pulizia. Una verifica è una richiesta attraverso il proxy a un endpoint neutro che risponde con il
paese d'uscita del chiamante (`https://www.cloudflare.com/cdn-cgi/trace` per impostazione
predefinita): è così che un proxy impara la propria regione, e perché il pool può preferire un'uscita
che l'edge media serve. Dopo, vince la storia per host riportata dal player.

Un operatore può sostituire le liste con `KRSTREAM_PROXY_LIST_URLS` (separate da punto e virgola,
**solo https**), puntare la verifica altrove con `KRSTREAM_PROXY_PROBE_URL`, e cambiare le regioni
che rispondono con `KRSTREAM_PROXY_COUNTRY_HINTS`.

## Rimuovere un proxy: ban, blacklist, cancellazione

Quattro rimozioni diverse, di proposito, in ordine crescente di prova:

- un **ban** è breve e locale. Quattro fallimenti di fila (predefinito, `KRSTREAM_PROXY_BAN_FAILURES`)
  e al proxy non viene chiesto nulla per `KRSTREAM_PROXY_BAN_MINUTES` (predefinito 180). Per host la
  soglia è più bassa: due fallimenti di fila e quel proxy viene saltato per quell'host per venti
  minuti — un proxy può essere buono per un edge e rifiutato da un altro. I ban scadono da soli; un
  successo li cancella subito.
- un **pensionamento** è per l'indirizzo che non ha mai risposto: tre verifiche (predefinito) senza
  successo e non è più un candidato. La sua storia resta nel pool, perché quella storia è la prova per
  il passo successivo.
- la **blacklist** tiene un indirizzo fuori da scoperta e routing per un **TTL**, non per sempre. Un
  indirizzo pensionato, e ogni indirizzo poi cancellato, va in blacklist per
  `KRSTREAM_PROXY_BLACKLIST_MINUTES` (predefinito 1440, un giorno). Finché la voce vive, una lista che
  continua a pubblicare quell'indirizzo non può farlo riammettere né riprovare; quando il TTL scade,
  il ciclo successivo toglie la voce e l'indirizzo ha una nuova possibilità. Morto oggi non è morto
  per sempre — i proxy pubblici cambiano proprietario, e uno riparato torna.
- la **cancellazione** è l'unico passo irreversibile, e richiede prove, non una brutta giornata. Una
  voce viene cancellata quando è una voce pensionata più vecchia di sei ore (abbastanza da essere
  vista da più di un ciclo), oppure quando è stata verificata almeno sei volte, il suo tasso di
  successo è al massimo del 10 % e nulla ha funzionato per due giorni. Un proxy che ha trasportato un
  flusso stamattina e fallisce questo pomeriggio viene bannato, non cancellato. La cancellazione
  toglie la riga `proxies` e la memoria per host; la riga di blacklist resta fino alla scadenza del
  TTL.

Un operatore può mettere indirizzi in blacklist direttamente con `KRSTREAM_PROXY_BLACKLIST`:
`ip:port` toglie un proxy, un `ip` nudo toglie ogni porta su quell'host. Quelle voci sono
configurazione, non prova, quindi valgono finché sono configurate e non sono soggette al TTL.

Il pool ha un tetto. Quando un ciclo di scoperta trova più di `KRSTREAM_PROXY_POOL_MAX` candidati, le
voci meno utili vengono espulse — prima i pensionati, poi i bannati, poi il record peggiore e i più
lenti.

## Configurazione

Tutte opzionali; i valori predefiniti sono quelli descritti sopra. La tabella completa, con ogni
altra variabile, è in [Configurazione](configuration.md).

| Variabile | Predefinito | Scopo |
| --- | --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto` costruisce scala e pool per ogni corsia abilitata; `off` consegna solo l'indirizzo della sorgente (un `KRSTREAM_MEDIA_PROXY_URL`, se impostato, viene comunque usato). |
| `KRSTREAM_MEDIA_PROXY_URL` | *(vuoto)* | Il proxy dell'operatore: il primo proxy della scala. |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | Cadenza del ciclo di scoperta; sotto 15 viene rifiutato all'avvio. |
| `KRSTREAM_PROXY_LIST_URLS` | i nove predefiniti | Quali liste leggere. Separate da punto e virgola, solo https. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | Quanti candidati tiene il pool. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | Quanti candidati verifica un ciclo (otto alla volta). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | L'endpoint neutro usato per conoscere paese d'uscita e latenza di un proxy. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | Timeout di una verifica, e di un tentativo proxy durante la riproduzione. |
| `KRSTREAM_PROXY_ATTEMPTS` | `8` | Quante rotte del pool una scala può indicare. |
| `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `20` | Budget a orologio per i tentativi di probe. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | Quante rotte del pool un finestra prova insieme (1–8). `1` ripristina l'ordine stretto uno alla volta. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | `auto` ritenta un fallimento di certificato senza verifica per quell'host, `strict` non rilassa mai, `off` non verifica mai. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | Quando un proxy viene bannato, e per quanto. |
| `KRSTREAM_PROXY_BLACKLIST` | *(vuoto)* | Indirizzi da non usare mai: `ip:port` o un `ip` nudo per ogni porta su quell'host. Configurazione, non prova; vale finché è impostata. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | TTL di una voce automatica in blacklist (pensionata o morta). Dopo, l'indirizzo può essere riscoperto. Sotto 30 viene rifiutato all'avvio. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | Regioni note per essere servite dall'edge media di dotoritv. Un suggerimento, non una regola. |

## Vederlo funzionare

- `GET /v1/health` porta un blocco `media_router`: se è abilitato, quanti proxy sono utilizzabili,
  quanti sono bannati o in blacklist, quando è girata l'ultima scoperta. Non rende mai il servizio
  `degraded`.
- `GET /v1/stats` (token richiesto) porta il quadro completo: pool, paesi, rotte sticky per host,
  conteggi blacklist (`blacklisted`, `operator_blacklist`), rotte consegnate, modo TLS (`tls_verify`),
  host attualmente provati senza verifica (`tls_relaxed_hosts`), quali host hanno rifiutato il
  diretto, e quante voci di blacklist ha rilasciato l'ultimo ciclo.
- `python -m krstream --discover-once` esegue un ciclo e stampa cosa ha fatto, senza avviare il
  servizio — il modo più rapido per vedere il pool riempirsi.
- Il log del container ha una riga per ciclo: cosa è stato trovato, aggiunto, verificato e funzionante.

Un primo avvio ha il pool vuoto: la scoperta gira 45 secondi dopo, e la prima riproduzione può ancora
aver bisogno della rotta successiva. È previsto; la richiesta dopo parte dalla rotta appresa.

## Risoluzione dei problemi

| Sintomo | Cosa significa | Cosa fare |
| --- | --- | --- |
| `/v1/health` mostra `"pool": 0` per un po' | la scoperta non è girata o tutte le liste hanno fallito | controlla il log del container per le righe `proxy-discovery`; gli endpoint delle liste devono essere raggiungibili dall'host |
| `POST /v1/resolve` risponde `503` con `Retry-After: 60` | adesso nulla può trasportare questo contenuto: il diretto è rifiutato e nessuna rotta del pool è stata provata | aspetta un ciclo, alza `KRSTREAM_PROXY_VERIFY_BATCH`, o imposta `KRSTREAM_MEDIA_PROXY_URL` su un proxy di cui ti fidi |
| La riproduzione parte ma si blocca dopo un minuto | la rotta è diventata lenta o è morta a metà flusso | l'add-on chiama `POST /v1/playback/failed` e riceve la rotta successiva; se continua, il pool è troppo piccolo per questo host — alza `KRSTREAM_PROXY_POOL_MAX` |
| Ogni metodo fallisce con un errore di certificato nel log | l'edge media serve un certificato che questa macchina non accetta, per nodo d'uscita | `auto` già prova quegli host senza verifica; se hai messo `strict`, quella è la risposta che hai scelto. Controlla `tls_relaxed_hosts` in `/v1/stats` |
| La playlist carica, poi ogni segmento è `403` | la sessione è stata aperta da un'uscita e i segmenti vengono chiesti a un'altra — la sorgente lega la sessione all'indirizzo d'uscita | è per questo che esiste il retry sticky; se persiste, la rotta sticky è morta. Nulla da configurare: il resolve successivo apre una nuova sessione attraverso una rotta viva |
| Molti `banned` e nulla di utilizzabile | sfortuna, o una rete che blocca i proxy in generale | aspetta il ciclo successivo (i ban scadono) e controlla `countries` in `/v1/stats` |
| Un proxy che sai funzionante non appare mai | è in `operator_blacklist`, o il suo TTL automatico non è scaduto | controlla `/v1/stats`; togli il pattern da `KRSTREAM_PROXY_BLACKLIST`, o aspetta il TTL (un giorno per impostazione predefinita) |
| Un indirizzo morto continua a tornare | il suo TTL è scaduto e la lista lo pubblica ancora, come previsto | mettilo in `KRSTREAM_PROXY_BLACKLIST` se è fastidioso, o abbassa `KRSTREAM_PROXY_BLACKLIST_MINUTES` |
| Un indirizzo che avevi messo in blacklist è tornato | era in blacklist automatica (TTL), non dell'operatore | le voci dell'operatore non scadono; quelle automatiche sì |

## Sicurezza e cortesia

- Una lista pubblica è input non fidato: si ammettono solo indirizzi IPv4 instradabili e porte reali,
  e nulla che punti dentro questa rete.
- Il servizio invia uno `User-Agent` onesto e nulla di personale. Nessun account, cookie o token va a
  una lista o a un proxy.
- I proxy vedono la richiesta media e le intestazioni che la sorgente si aspetta (la pagina del
  player come `Referer`), mai il tuo token: il token protegge le chiamate del player a questo
  servizio, e il servizio non fa affatto la richiesta media.
- Il carico è limitato: una `GET` per lista per ciclo, verifiche otto alla volta, probe piccoli e in
  cache.
- Nulla viene conservato: una rotta fallita è una rotta fallita, e si prova la successiva.

Gli utenti sono responsabili dei diritti sul contenuto a cui accedono.
