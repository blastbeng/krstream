# Architettura

Language: [English](../en/architecture.md) · [한국어](../ko/architecture.md) · [Italiano](architecture.md)

Due processi, un contratto:

- un **backend** in container che interroga le sorgenti, le interpreta, salva ciò che trova e risolve
  gli stream su richiesta;
- un **add-on Kodi sottile** che parla solo HTTP con quel backend.

Il backend non può spingere nulla dentro Kodi e l'add-on non interpreta mai una pagina di terze parti.

![Architettura di krstream: sorgenti live, un backend che indicizza e fa da relay, un client Kodi sottile](../assets/architecture.svg)

## Flusso dei dati

```mermaid
sequenceDiagram
  participant Src as Sorgente terza
  participant Poll as Ciclo di polling
  participant DB as SQLite
  participant API as /v1 API
  participant Ladder as Scala di uscita
  participant Relay as /v1/relay
  participant Addon as Add-on Kodi

  loop ogni 10–15 min, per adapter
    Poll->>Src: GET condizionale (If-None-Match / If-Modified-Since)
    Src-->>Poll: HTML o JSON
    Poll->>Poll: interpreta con il codice, normalizza
    Poll->>DB: upsert serie + elementi (first_seen_at, description, poster_url)
  end

  Addon->>API: GET /v1/news?since=<ultima visita>
  API->>DB: seleziona gli elementi più recenti, paginati
  API-->>Addon: elenco JSON (description + URL del poster)

  Addon->>API: POST /v1/resolve {source, id}
  API->>Src: recupera la pagina che porta l'indirizzo dei media
  API->>Ladder: prova diretto, poi relay, pool e VPN
  Ladder-->>API: metodi ordinati, ciascuno con la sua prova
  API-->>Addon: methods[] + trace
  Addon->>Relay: GET /v1/relay/{token} (quando il metodo è un relay)
  Relay->>Src: trasmette attraverso l'uscita scelta
  Src-->>Relay: byte
  Relay-->>Addon: byte, in memoria limitata
  Addon->>API: POST /v1/playback/failed (quando il primo metodo muore)
  API-->>Addon: il metodo successivo, o la traccia esaurita
```

## Scelte

| Componente | Scelta | Perché |
| --- | --- | --- |
| Framework web | FastAPI su `python:3.12-slim` | SQLite e richieste alle sorgenti sincrone nei thread worker di FastAPI; risposte tipizzate, immagine piccola |
| Scheduler | APScheduler | Un job di polling per adapter, con jitter, nessuna coda esterna |
| Storage | Un file SQLite in un volume nominato | Il disco dell'host è stretto: niente Redis, niente object storage, nessun secondo servizio |
| Client HTTP | Un client robusto per adapter | GET condizionale, timeout, retry con backoff, circuit breaker per host |
| Client Kodi | solo libreria standard | Deve girare su LibreELEC x86_64 e Android Kodi 21: nessuna dipendenza compilata |

## Runtime implementato

| Modulo | Responsabilità |
| --- | --- |
| `krstream/config.py` | Legge e valida l'ambiente una volta; un valore mancante o segnaposto ferma l'avvio invece di produrre richieste verso il nulla. |
| `krstream/httpclient.py` | GET condizionale, single-flight per URL, cache TTL, un retry con backoff, circuit breaker per host e User-Agent onesto. Gli adapter lo ricevono come semplice callable `fetch`. Solo i fallimenti dell'host (5xx, 401/403/429, un errore di rete) contano per il breaker e ritirano un front ricordato; una risposta 4xx semplice da un host sano non fa né l'uno né l'altro, e l'adapter riporta comunque l'errore. Health e breaker leggono l'indirizzo ricordato senza avviare una ricerca di discovery. |
| `krstream/discovery.py` | Dove risponde oggi ogni sorgente: una regola per corsia (le query e il marcatore che dimostra un candidato), il ranking dei candidati e la blocklist degli host che non sono mai una sorgente, la prova scaricando il percorso di sonda, un salto nelle pagine di risultato, la decodifica dei redirect con cui alcuni motori avvolgono le risposte, un breve backoff dopo una ricerca che non ha trovato nulla, e l'indirizzo ricordato nella tabella `source_hosts` così un riavvio non paga una ricerca. Un elenco senza schede non ritira il front da solo — una sezione che la sorgente pubblica vuota è identica — e un polling lo ritira solo quando tutte le corsie sono tornate così mentre le pagine rispondevano ancora. |
| `krstream/mediaproxy.py` | Il trasporto delle sonde dietro la scala delle rotte: una richiesta piccola e a budget per rotta, per dimostrare che porta il nostro contenuto, più il vocabolario con cui si riportano i suoi errori. Il relay trasmette con lo stesso vocabolario; questo modulo non è montato sull'API e non riscrive nulla. |
| `krstream/relay.py` | L'unica superficie media: token di capacità legati a un elemento, un metodo e un client; passthrough Range; riscrittura di manifest HLS/DASH, chiavi, init-map e sottotitoli perché ogni segmento passi da noi; passthrough della licenza quando quell'host è bloccato; buffer in memoria limitati, abort alla disconnessione, tetti di concorrenza rigidi, zero byte su disco. Quando una singola connessione upstream è limitata sotto il bitrate dello stream, il relay legge quell'oggetto — una risposta 206 o una 200 intera che dichiara i byte range — su due connessioni ranged in ordine di oggetto, prelevate dallo stesso budget per host. |
| `krstream/vpn.py` | Il gradino VPN nel container: scopre profili WireGuard/OpenVPN pubblici o legge quello dell'operatore dalla cartella dei segreti, esegue un tunnel in un contesto privato con policy routing, marca solo i socket in uscita del relay, rifiuta invece di perdere quando il tunnel è giù, e smonta tutto allo stop. |
| `krstream/proxypool.py`, `proxysources.py`, `proxyrouter.py` | Il pool di proxy e il suo router: proxy pubblici scoperti da liste senza chiave a intervalli, verificati tramite un endpoint neutro che rivela il paese d'uscita, ordinati per host (cosa che un candidato ha già fatto per quell'host, poi il paese, poi la velocità sostenuta misurata attraverso di esso e la sua latenza) e rimossi con ban, blacklist a TTL e cancellazione basata sull'evidenza. Il router dimostra quale indirizzo può portare un host e rimanda indietro ogni esito; la scala vive in `api.py` e i byte passano da `relay.py`. |
| `krstream/poller.py` | Un job per adapter: prima legge dal vivo la lista di categorie della sorgente e la salva (una lettura fallita ripiega sull'ultima lista salvata e viene riportata), poi scarica, interpreta e upserta ogni categoria. Una categoria fallita viene registrata e le pagine buone restano; un adapter senza categorie riuscite non viene segnato come riuscito. Ogni polling legge la pagina 1 di ogni corsia; le pagine più profonde di una griglia paginata vengono percorse attraverso i polling dentro un budget di pagine per adapter. |
| `krstream/storage.py` | Una connessione SQLite dietro un lock: il thread dello scheduler scrive, i worker dell'API leggono, le migrazioni partono all'avvio. |
| `krstream/api.py` | Le rotte `/v1`, la dipendenza dalle credenziali (chiave API o HTTP Basic), la cache breve di resolve e il report di health. |
| `krstream/auth.py` | Derivazione delle password, digest delle chiavi API, sessioni, registrazione e regole di approvazione. |
| `krstream/web.py` | La piccola interfaccia renderizzata dal server: accesso, registrazione, dashboard/configurazione, approvazione dell'amministratore. |
| `krstream/__main__.py` | Entry point: logging con URL oscurati, migrazioni, APScheduler (un job a intervallo per adapter, jitter 60 s, primo giro immediato) e uvicorn. |

`--migrate-only` e `--poll-once` sono le modalità per l'operatore: `deploy.sh` esegue la prima prima di
avviare lo stack, la seconda è uno smoke test sincrono che stampa una riga JSON per adapter.

## Contratto dell'adapter

Ogni sorgente è un modulo che implementa la stessa piccola interfaccia, così l'API e il ciclo di
polling non conoscono i dettagli di nessuna sorgente:

```python
class SourceAdapter(ABC):
    name: str                     # "dotoritv", "nunoo", "viki", "dramacool", "kiwidisk"
    enabled: bool                 # gli adapter parcheggiati arrivano disabilitati

    categories_page: str = "/"     # dove la sorgente pubblica la propria lista di sezioni
    fetches_categories: bool = False

    def fetch_categories(self) -> list[Category]: ...   # dal vivo a ogni poll; ``lanes()`` per una
                                                       # sorgente senza pagina da leggere
    def lanes(self) -> Sequence[Category]: ...          # corsie API fisse, senza pagina
    def listing_path(self, category: Category) -> str: ...  # il percorso che la sorgente linka

    def parse_listing(self, html, category, *, now=None) -> list[ContentItem]: ...  # puro
    def play_path(self, item) -> str: ...
    def parse_play_page(self, html, item=None) -> ResolvedStream: ...               # puro

    def fetch_listing(self, category) -> list[ContentItem]: ...                     # live
    def resolve(self, item) -> ResolvedStream: ...                                  # live
```

I metodi puri ricevono una pagina già in memoria; quelli live passano da una callable `fetch`
iniettata. È questa separazione che permette di provare lo stesso parser offline in CI — su pagine
costruite in `backend/tests/pages.py` — e che impedisce a una pagina salvata di diventare la risposta a
runtime.

`resolve()` restituisce `url`, `headers`, `expires_at`, `is_direct`, `drm` (o `null`) e `subtitles`.
Un adapter che non sa risolvere restituisce un errore esplicito: mai un URL vecchio, mai una supposizione.
Il contratto è implementato in `backend/krstream/adapters/base.py`; la sorgente dotoritv è
`backend/krstream/adapters/dotoritv.py`, la sorgente nunoo è
`backend/krstream/adapters/nunoo.py`, la corsia Viki è `backend/krstream/adapters/viki.py`, che legge
JSON e rifiuta di risolvere sotto la protezione documentata, e la corsia kiwidisk è
`backend/krstream/adapters/kiwidisk.py`: attiva come indicizzatore live, legge navigazione, pagine di
elenco, ricerca, sinossi e URL della locandina della sorgente, e rifiuta `resolve` con il blocco
login/a pagamento che la sorgente stessa risponde — mai un URL media inventato.

Gli indirizzi degli adapter sono dati runtime risolti dal finder, con due eccezioni documentate di
piattaforma canonica: l'indirizzo API pubblicato di `viki` (più il suo indirizzo pubblico del client
web) e l'ingresso canonico della piattaforma `kiwidisk` sono servizi fissi, non front che ruotano, e
portano costanti `platform_url` invece di una regola di discovery (proposta di emendamento
§9.2/§17 registrata nei documenti e nell'audit).

## Le due metà dell'add-on

L'add-on Kodi è un solo zip installabile con due punti d'ingresso, e la separazione è un fatto
misurato: Kodi ferma lo script del plugin appena risolve un elemento, quindi un clic non può guardare
ciò che ha avviato.

| Punto d'ingresso | Cosa fa |
| --- | --- |
| `default.py` → `krstream.plugin` | I menu, la procedura guidata, le impostazioni e il clic: chiede `/v1/resolve`, consegna a Kodi il primo metodo — un indirizzo della sorgente o un URL di capability del relay — scrive la nota di consegna e risponde a Kodi con `setResolvedUrl`. Non esegue proxy né VPN. Tutto ciò che viene dopo quella riga appartiene al servizio. |
| `service.py` → `krstream.service` | Gira per tutta la sessione di Kodi. Legge la nota, segue la posizione e la distanza dalla fine, e quando una rotta smette di portare il flusso chiede `/v1/playback/failed`, applica la rotta successiva e la consegna al player. Uno stop chiesto dall'utente resta com'è. |

Entrambe le metà costruiscono l'elemento di riproduzione tramite `krstream.playback`, quindi una rotta
consegnata dal servizio è lo stesso identico elemento che avrebbe consegnato il plugin, header,
proprietà DRM e sottotitoli compresi.

## Database

Solo migrazioni additive, applicate in ordine di nome da `backend/krstream/migrations/` e registrate in
`schema_migrations`:

| Tabella | Colonne principali |
| --- | --- |
| `series` | `id`, `source`, `source_id`, `title`, `category`, `poster_url`, `description`, `metadata_at`, `first_seen_at`, `last_seen_at` |
| `items` | `id`, `source`, `source_id`, `series_id`, `title`, `episode_no`, `episode_label`, `published_at`, `published_hint`, `page_path`, `data_target`, `thumb_url`, `description`, `uploader`, `payload_hash`, `first_seen_at`, `last_seen_at` |
| `adapters` | `name`, `enabled`, `last_poll_at`, `last_ok_at`, `last_error`, `breaker_state` |
| `categories` | `source`, `key`, `title`, `path`, `kind`, `position`, `seen_at` — riscritta dalla lista della sorgente a ogni poll, così una sezione tolta smette di essere offerta |
| `source_hosts`, `endpoints` | dove ogni sorgente risponde ora, con provenienza, stato e ultima prova |
| `proxies` | il pool media: indirizzo, host provati, stato, strike, ban fino a |
| `credentials` | una credenziale client scoperta, provenienza, TTL, ultima verifica |

L'unicità è `(source, source_id)` su entrambe le tabelle, quindi un polling ripetuto è un upsert e non
può duplicare righe. `first_seen_at` viene scritto una volta e mai aggiornato: è il record della
scoperta, e non è più il campo a cui viene confrontato il cursore del feed novità, che ora guarda
l'ora di pubblicazione derivata. Un primo polling vede l'intera griglia in un colpo solo, e una clip di
sei anni che si trova sulla prima riga di una categoria non è una novità. La sorgente pubblica orari
relativi ("4 시간 전"): li salviamo accanto al valore assoluto che ne ricaviamo, così un cambio nel
parsing si vede invece di passare in silenzio. Un elemento della cui ora di pubblicazione non si può
leggere nulla resta nel database e resta fuori dal feed: il feed preferisce tacere piuttosto che
indovinare.

## Scoperta paginata e ordine di un elenco

Una griglia di navigazione raramente è una pagina sola, e un polling che legge solo la prima mostra solo
la fetta più recente di un catalogo — cioè esattamente ciò che all'add-on mancherebbe. Ogni adapter
dichiara perciò se le sue griglie sono paginate e quante pagine in più un polling può chiedere. A ogni
polling il poller legge la pagina 1 di ogni categoria, la corsia che tiene esatta la freschezza e il
feed novità, e poi spende il budget di pagine di quell'adapter sulle pagine più profonde una corsia
alla volta: una corsia tiene il budget finché non arriva alla propria fine o finché le pagine del
polling non finiscono, e la corsia da cui parte il polling successivo ruota, così nessuna corsia resta
a secco e nessun polling martella un solo host. Svuotare una corsia invece di spargere una pagina su
tutte è ciò che raggiunge davvero un archivio profondo — una corsia profonda centinaia di pagine
avanzava meno di una pagina per polling quando il budget era condiviso, e il suo catalogo più profondo
non veniva mai letto. La camminata di una categoria finisce quando la sorgente
risponde con una pagina vuota, quando la prima scheda di una pagina più profonda ripete quella già
vista (la sorgente ha troncato la richiesta), o dopo due fallimenti consecutivi; allora il cursore si
azzera e la camminata riparte dalla pagina 2, ma solo dopo un intervallo di qualche ora: la pagina 1
viene già letta a ogni polling, e rileggere un intero archivio a ogni ciclo spenderebbe il budget senza
imparare nulla. Le pagine profonde non hanno freschezza propria, quindi i
loro elementi conservano l'ordine della sorgente tramite uno scostamento di rango, e una pagina profonda
fallita non viene mai addebitata alla corsia che ha risposto alla pagina 1. La posizione di ogni
corsia — cursore, ultima pagina misurata, scostamento di rango, fallimenti e il momento in cui il suo
sweep scade — è salvata nel database accanto al catalogo, così un riavvio, un deploy o un crash
riprende la camminata da dove si era fermata invece di ripartire dalla pagina 2 di ogni corsia; gli
upsert restano comunque idempotenti, quindi rileggere una pagina non può duplicare una riga.

Ogni elenco è ordinato per cronologia di uscita, dal più recente: `/v1/news`, `/v1/new`, `/v1/search`,
una lista episodi e `/v1/series` ordinano tutti sull'ora di pubblicazione dell'elemento. Dove la
sorgente non stampa un'ora di uscita ma la sua stessa pagina nomina il mese in cui l'ha archiviato —
il bucket della copertina che la piattaforma stampa nel percorso dell'immagine — quel mese è la
cronologia, e solo un elemento che non ha né l'una né l'altro ricade sull'istante in cui è stato visto
per la prima volta. I pari si sciolgono sull'id di riga crescente. In `/v1/news` una riga datata viene sempre prima di una non
datata: l'archivio profondo viene letto molto dopo la pubblicazione e un istante di scoperta non è una
data di uscita; le righe non datate seguono, ordinate per scoperta. Un polling scrive un solo istante per tutto ciò che ha
trovato, quindi gli elementi scoperti insieme condividono `first_seen_at` e l'ordine degli id — l'ordine
che la sorgente stessa ha stampato — decide tra loro: il più recente viene prima, e una pagina non
ripete mai ciò che la pagina precedente ha già mostrato. Le serie sono ordinate per l'ora di uscita del
loro episodio più recente, mai per il polling che le ha toccate per ultimo.

## Metadati degli elementi: il testo della sorgente e l'indirizzo della sua immagine

Ogni elemento restituito dall'API — da `/v1/news`, `/v1/series`, da una lista episodi, da `/v1/new` e
da `/v1/search` — porta due campi presi dalla sorgente stessa:

- `description`: la sinossi che la pagina della sorgente pubblica, letta dall'adapter dalla risposta che
  già scarica e aggiornata a ogni polling. Una sorgente che non ne pubblica nessuna restituisce `""`;
  nulla viene generato, tradotto, riassunto o sostituito dal titolo.
- `poster`: l'URL assoluto dell'immagine che la pagina della sorgente usa per quell'elemento. Quando la
  pagina non ha immagine il valore è `null`; il client disegna allora la propria icona neutra.

Il backend conserva l'indirizzo, mai i byte. Non tiene file immagine, né directory di miniature, né
BLOB, né un endpoint la cui risposta sia un'immagine, e non riscrive mai un poster verso un host nostro.
Il client passa l'URL a Kodi, che lo scarica dall'host di terzi. Se una sorgente rifiuta quell'immagine
a un client senza `Referer` o senza cookie, è un limite di metadati che si registra nel suo source log
— il servizio non diventa un host di immagini per aggirarlo. Dove la griglia di navigazione non porta
sinossi e la pagina del programma sì, il poller interroga un numero limitato di pagine per ciclo e
registra la risposta, compreso il "nessuna sinossi", così il costo resta dentro il budget di polling.

## Cortesia verso le sorgenti

- Al massimo un polling ogni 10 minuti per adapter, imposto dal codice, non dalla buona volontà.
- GET condizionale e cache della risposta dentro la finestra di polling.
- Single-flight: una seconda richiesta per lo stesso URL attende la prima, e un secondo polling dello
  stesso adapter attende quello in corso; nessuno dei due duplica il traffico.
- Backoff esponenziale sugli errori, circuit breaker per host che si apre dopo fallimenti ripetuti e si
  richiude da solo.
- `User-Agent` onesto con nome e URL del progetto. Nessun replay di cookie oltre a quelli che le pagine
  pubbliche della sorgente impostano, nessuna elusione dei controlli di accesso.

## Comportamento in caso di guasto

- Una sorgente che cambia forma fallisce in modo visibile: l'adapter registra l'errore di parsing,
  `/v1/health` risponde `status: "degraded"` con un messaggio oscurato e il catalogo tiene gli ultimi
  dati buoni invece di inventare righe.
- Un resolve che non può produrre un URL fresco risponde `502`; un breaker aperto risponde `503` con
  `Retry-After`. Gli URL in cache durano poco e non vengono serviti oltre `expires_at`.
- Gli input dei test sono codice, non file catturati: la suite costruisce le sue pagine in
  `backend/tests/pages.py`, quindi nulla su disco cambia il servizio — è un test di accettazione
  esplicito.
- Due minuti di rete assente aprono il breaker e lo richiudono senza crash loop; riavviare lo stack
  conserva i dati perché stanno nel volume.

## Confine DRM

Il container non decifra nulla. Per un contenuto DRM il backend restituisce manifest e license URL, e
`inputstream.adaptive` in Kodi fa lo scambio Widevine sul client. Nessuna libreria Widevine, nessun CDM,
nessun proxy del traffico di licenza nell'immagine.

Il servizio è anche un relay. Quando un flusso non riesce a raggiungere il player dalla rete del
player, la scala fabbrica un percorso: il player chiede `/v1/relay/<token>` e il backend raggiunge la
sorgente dalla propria uscita, attraverso un proxy provato o attraverso la VPN che esegue in questo
container. I byte passano in memoria a blocchi limitati e vengono dimenticati; una disconnessione
interrompe la richiesta a monte. Ogni rotta non diretta è un sotto-percorso del relay, quindi l'add-on
non esegue mai proxy né VPN.

![La scala di uscita: diretto, diretto con metadati, relay, relay attraverso il pool, relay attraverso la VPN nel container, poi le alternative](../assets/egress-ladder.svg)

## Postura di sicurezza

- Ogni chiamata `/v1`, health inclusa, richiede un account. Una **chiave API** (`X-Api-Key` o bearer) è
  accettata su ogni percorso. Un **nome utente e password** (HTTP Basic) è accettato solo da un peer
  privato o loopback su una connessione diretta; una richiesta arrivata dall'ingresso pubblico viene
  rifiutata prima che il segreto sia verificato, con un motivo che nomina la chiave API. Non c'è alcun
  token condiviso nell'ambiente.
- L'interfaccia web dell'operatore (`/web/*`) è una superficie LAN/VPN. Una richiesta `/web` arrivata
  dall'ingresso pubblico riceve `404` — nessun form, nessun redirect, nessun cookie — da un controllo
  nel gestore delle richieste, non da una regola del proxy. Il reverse proxy è un semplice terminatore
  TLS: termina TLS e inoltra la richiesta invariata, e nessuna garanzia dipende dalla sua configurazione.
- Gli header inoltrati (`X-Forwarded-Proto`, `-Host`, `-Port`, `-For`, `Forwarded`) sono onorati solo dai
  peer nominati in `KRSTREAM_TRUSTED_PROXIES`. Una richiesta da un proxy fidato conta come proxata anche
  quando il proxy non nomina alcun client: un'origine sconosciuta è pubblica, mai LAN.
- Gli account si registrano su `/web/register` e restano inutilizzabili finché un amministratore non li
  approva. Le password sono derivate con PBKDF2-HMAC-SHA256, le chiavi API sono digest SHA-256; una
  chiave è mostrata una sola volta, quando viene creata, e si revoca senza toccare la password.
- Le sessioni del browser sono cookie HttpOnly, SameSite=Lax, e ogni form che cambia stato è un POST
  con token CSRF a doppio invio.
- Il percorso documentato è solo LAN/VPN. Un operatore può pubblicare l'API JSON su un solo nome HTTPS
  tramite il proprio reverse proxy; il progetto non possiede domini e non offre relay a terzi. Il relay
  esiste per i client di questa installazione, e il tunnel di uscita gira solo nel container del
  backend (§9.2b).
- I segreti stanno sull'host fuori dal repository, permessi 600; compose li interpola.
- Log su stdout con credenziali, cookie e identificativi di account oscurati.
- Container in sola lettura e senza privilegi nei termini dell'host — nessuna modalità privilegiata,
  nessuna rete host, nessun PID host — con esattamente `NET_ADMIN` e `/dev/net/tun` per il proprio
  tunnel.

## Disposizione del deploy

Una directory per stack sotto la directory degli stack dell'host, governata dall'unità systemd
`docker-compose@<name>.service` già presente. krstream fornisce un compose file e uno script idempotente
`scripts/deploy.sh` (pull, migrazioni, up, health, verifica) invece di un proprio supervisore, e non
tocca gli altri stack dell'host.
