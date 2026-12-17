# Sorgenti e adapter

Language: [English](../en/sources.md) · [한국어](../ko/sources.md) · [Italiano](sources.md)

krstream non ospita contenuti. Legge pagine e API che sorgenti comunitarie di terze parti servono già
pubblicamente e passa a Kodi un URL riproducibile. Ogni sorgente è un modulo adapter, e un adapter si
attiva o disattiva da configurazione.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## Gli adapter

| Adapter | Offre | Riproduzione | Stato |
| --- | --- | --- | --- |
| `dotoritv` | Categorie, serie, episodi, ricerca, feed novità. HTML renderizzato dal server, caricamenti dello stesso giorno. | Diretto rifiutato dalla nostra rete; la scala la serve col relay, con un proxy del pool provato o con la VPN nel container | Live: polling, storage, feed novità, ricerca, resolve attraverso la scala |
| `nuunuu` | Categorie, serie, episodi, ricerca, feed novità. HTML renderizzato dal server, date al giorno dalle titolazioni della sorgente stessa. | Diretto con il referer dell'edge; la scala copre il resto (corretto il 2026-12-03: il verdetto "bloccata" era una allowlist sul referer, non la geografia). Il 2026-12-07 la pull zone del provider ha risposto con una pagina di sospensione a ogni uscita provata, quindi l'ultimo gradino ha portato il click | Live: polling, storage, feed novità, ricerca, resolve attraverso la scala |
| `viki` | Browse, ricerca, novità tramite l'API pubblica | La pagina player della sorgente stessa nomina lo stream, e lo stream è protetto: FairPlay su HLS, PlayReady e Widevine su DASH, con la licenza rilasciata solo al client app firmato del provider. Un elemento che la sorgente non protegge viene risposto come lo stream; uno protetto viene rifiutato nominando la protezione, e l'add-on mostra il messaggio previsto "solo da sfogliare" | Attiva per impostazione predefinita da 0.29.8: il suo identificativo client è letto a runtime dal client web pubblico del provider e provato prima dell'uso, quindi non serve alcun segreto sul host |
| `dramacool` | Sorgenti comunitarie per contenuti coreani ospitati all'estero: browse, ricerca, feed novità | Non ancora nostra: il modulo rifiuta (`resolve` risponde 501), e il player del front live non ha restituito nessuna sorgente per ogni episodio campionato | Parcheggiato in 0.24.0 e rimisurato il 2026-12-04: un front live della famiglia elenca davvero il catalogo, ma il suo player non risponde con una sorgente (fallimento di handshake TLS verso il proprio upstream) per tre serie campionate — quindi resta disabilitato e non registra nulla da interrogare |
| `kiwidisk` | Catalogo pubblico live: categorie, browse, ricerca, sinossi e URL della locandina dalla sorgente | La riproduzione è bloccata alla sorgente: il controllo anonimo del player risponde login richiesto e un indirizzo media viene rilasciato solo in una sessione autenticata a pagamento, quindi `resolve` risponde 501 nominando il blocco | Attivo come indicizzatore live da 0.37.7 (spike 2026-12-17); riproduzione riportata bloccata secondo §0B.4/§18 |

## Adapter dotoritv

Il [report dello spike](spike-dotoritv.md) documenta l'intera catena di richieste con le prove. In
breve:

- Le pagine di categoria sono renderizzate dal server e mostrano caricamenti dello stesso giorno; il
  resolver è un singolo `GET` sulla pagina del player, che rende l'URL del media da sola. Non c'è una
  XHR delle sorgenti e non c'è un passo di login.
- Una categoria è una griglia di 180 schede che continua su `?page=N`. La pagina 1 di ogni corsia
  viene letta a ogni polling e le pagine più profonde vengono percorse attraverso i polling dentro il
  budget di pagine dell'adapter, così il catalogo che l'add-on naviga non è la sola prima pagina (vedi
  [scoperta paginata](architecture.md#scoperta-paginata-e-ordine-di-un-elenco)).
- L'URL del media non porta firma, query string né scadenza, quindi sul backend non c'è nulla da tenere
  in vita.
- Una query di testo non ha alcuna richiesta senza browser: il modulo di ricerca posta a una homepage
  che non rende nulla e nessun endpoint JSON è aperto, quindi la ricerca risponde dal catalogo salvato,
  che è ciò che il polling riempie.
- L'host dei media risponde ad alcune regioni e rifiuta le altre, e la nostra rete è tra quelle
  rifiutate: la parte elenco funziona da qui, i media no, qualunque cosa il client invii. È una politica
  dell'host dei media, non del sito — lo stesso indirizzo chiesto da un nodo in Nord America, Brasile o
  India restituisce la playlist (la matrice delle uscite è nel [report dello spike](spike-dotoritv.md)).
- il catalogo anonimo non pubblica alcuna sinossi. Una pagina video stampa `No Description` nel proprio
  contenitore di descrizione e la descrizione `meta` è di nuovo il titolo con un trattino finale, quindi una
  riga dotoritv porta una descrizione **vuota**. Vuoto è la risposta della sorgente, e un titolo ripetuto
  come trama — o una sinossi scritta da noi — non prende mai il suo posto (§9.2a.1). Le locandine sono le
  miniature che la sorgente serve, passate a Kodi come URL assoluto; le righe per cui la pagina non offre
  un'immagine utilizzabile sono elencate senza art.

Quindi l'adapter offre oggi categorie, serie, episodi, ricerca e feed novità, e un `resolve` che consegna
la scala (vedi [Instradamento dei media](proxy-routing.md)): prima l'indirizzo della sorgente, poi il relay
dalla nostra uscita, poi il pool di proxy provati e la VPN nel container. Quello che non fa mai il servizio
è conservare un byte di media o servire di soppiatto una copia memorizzata quando la sorgente rifiuta: il
relay trasmette e dimentica, e una riproduzione che non può avvenire viene riportata come tale.

## Adapter nuunuu

Il [rapporto di spike di questa corsia](spike-nunoo.md) documenta l'intera catena con le prove. La
versione breve — e la ragione per cui questa corsia è una sorgente di prima
classe, non una corsia di ripiego: risponde a un servizio in esecuzione dall'inizio alla fine, senza
browser, da un unico client anonimo.

- il frontend ruota il dominio, quindi il base URL è configurazione a runtime e l'host di backend
  della piattaforma non è configurato affatto — l'adapter lo impara dalla pagina del programma,
  dall'iframe che la sorgente stessa serve;
- corsie di navigazione, pagine programma e ricerca sono tutte HTML renderizzato dal server;
  l'indirizzo media è stampato nel corpo della pagina embed della piattaforma stessa, quindi il
  resolver sono due fetch di pagine e nessun browser;
- nessun login, in nessun punto; gratuito, perché non c'è nulla a cui registrarsi;
- le rotte di elenco sono paginate (30 programmi a pagina); la pagina 1 di ogni corsia viene letta a
  ogni polling e le pagine più profonde vengono svuotate una corsia alla volta dentro il budget di
  pagine dell'adapter, con la posizione di ogni corsia salvata accanto al catalogo: un riavvio
  riprende invece di ripartire dalla pagina 2, così il catalogo non si ferma alla prima pagina e un
  archivio profondo viene davvero raggiunto;
- a differenza della sorgente dotoritv, questa corsia risponde da sé a una query di testo —
  la sua rotta di ricerca risponde al coreano in modo nativo — quindi `/v1/search` può rispondere
  per lei in live;
- le date sono i giorni assoluti della sorgente, letti come mezzanotte UTC; la griglia porta un badge,
  non una data, ma il percorso della copertina che serve nomina il mese in cui la piattaforma ha
  archiviato il programma (`/uploads/movie/YYMM/`), salvato come cronologia perché lo scaffale segua
  l'uscita e non la camminata. Un numero limitato di consultazioni della pagina programma per
  polling timbra le card sulla corsia che la sorgente stessa segna come nuova — e quella stessa
  pagina porta anche la lista episodi della serie, le cui voci stampano o una data assoluta o il
  numero dell'episodio (`제14회`): entrambi sono conservati e nessuno è inventato; una riga che la
  consultazione non ha raggiunto resta senza data;
- la riproduzione è diretta quando la richiesta porta il referer dell'edge, che il resolver consegna
  con lo stream; corretto il 2026-12-03: il verdetto "bloccata" di una misura precedente era la allowlist
  sul referer dell'edge, non la geografia — lo stesso edge serve il file. Dove il diretto non basta,
  la scala (relay, pool, VPN nel container) copre il resto; l'indirizzo media in sé non porta token e
  non ha scadenza, quindi nulla va tenuto in vita.

**Rimisurato il 2026-12-07.** Il front risolve ed esegue il polling come prima, ma l'account media del
provider è spento. Quarantasette pagine programma prese da sette pagine di elenco (fino a pagina 100)
nominano una sola e identica pull zone attraverso un unico host embed, e quella zona risponde `403` con la
pagina del CDN stesso — *Domain suspended or not configured* — a un client semplice con e senza il referer,
dal nostro indirizzo, attraverso i proxy del pool e attraverso gli endpoint dei tunnel, in ogni paese
provato. Una zona sospesa è l'interruttore del provider, non la nostra rete, quindi nessuna uscita può
riportarla in vita. La scala finisce perciò dove il contratto dice che deve: l'elemento viene offerto da
un'altra sorgente attiva che porta lo stesso titolo (gradino (i), registrato come "last resort" e
attribuito alla sorgente che riproduce), e un titolo che nessun'altra sorgente porta riceve il messaggio
"nessuna rotta" previsto, che nomina ciò che è stato provato. Nulla è finto e nessun click aspetta per
sempre.

Niente qui legge a runtime una pagina memorizzata: i test riproducono le forme della sorgente in
codice (`backend/tests/pages.py`), e un parser che non riconosce più una risposta lo dice a gran voce.

## Adapter Viki

Viki è una corsia di sola consultazione per scelta. Il catalogo pubblico non porta più la programmazione coreana
del giorno stesso: il catalogo KOCOWA ha lasciato Viki alla fine del 2025, quindi "novità su Viki" non è
"nuova TV coreana stasera". L'adapter offre perciò **solo browse, ricerca e novità**.

Cosa fa dal passo 8, tutto dal vivo:

- quattro corsie di browse — drama, varietà, film e l'ordine "recenti" che l'API dà da sola — servite
  dall'endpoint di ricerca, perché è quello che risponde a un client anonimo;
- una query scritta in coreano è risposta da quello stesso endpoint, quindi questa è la corsia che
  risponde alla ricerca dal vivo e non dal catalogo salvato;
- il feed novità usa i timbri `updated_at` dell'API, non un tempo relativo ipotizzato;
- le righe che la sorgente marca come non servibili a questo client non vengono offerte nemmeno a Kodi;
- la firma si calcola su percorso, query ordinata e timestamp, e si manda come `t` più `sign` nella query
  string, perché l'HTTP client condiviso non aggiunge header. Il 2026-11-30 è tornato lo stesso payload
  con la firma giusta, con una firma messa a caso di proposito e senza firma: quindi questa corsia firma
  perché lo schema pubblicato lo dice, ma non dipende dall'essere verificata. `sort=` è ignorato su
  entrambi gli endpoint, quindi la corsia recenti è "l'ordine che l'API chiama recenti";
- i titoli si mostrano in coreano quando l'API ha un titolo coreano, e si ripiega sull'inglese.

Nessuna di queste cose legge una pagina salvata a runtime: i test riproducono le forme della risposta
in codice (`backend/tests/pages.py`) così il parser si esercita offline, e un parser che non riconosce
più una risposta viva lo dice in modo esplicito.

La riproduzione passa dalla pagina player della sorgente stessa, letta a ogni clic come in ogni altra
corsia. La pagina nomina lo stream che riprodurrebbe e le tracce di sottotitoli che porta con sé. Poi è
lo stream a dichiarare la sua condizione: la variante del suo manifest HLS porta una chiave FairPlay
(`METHOD=SAMPLE-AES`, con un `KEYFORMAT` che nomina la consegna chiavi di Apple), e il manifest DASH
dello stesso elemento nomina sia PlayReady sia Widevine. I segmenti sono cifrati, quindi non esiste una
via pulita attorno alla licenza, e l'indirizzo della licenza viene rilasciato solo a una richiesta
firmata con la coppia del client **app** del provider — una coppia che nessuna pagina raggiungibile da
un browser porta con sé. Un relay, un proxy o la VPN cambiano l'indirizzo da cui si scarica uno stream,
mai se una firma possa essere prodotta, quindi la scala non ha dove salire; e questo backend non tiene
mai una chiave, non ne chiede una e non decifra per il client (§10.3, §13.2b.4). Un elemento che la
sorgente non protegge affatto viene risposto come lo stream. Uno protetto viene rifiutato nominando la
protezione, e l'add-on trasforma quella risposta nel messaggio previsto "solo da sfogliare" invece di
uno stato grezzo. La decisione, con le sue prove, è nel [registro delle sorgenti](providers.md); la
corsia non viene mai presentata come riproducibile per ciò che non può riprodurre.

L'identificativo client che questa corsia invia è una credenziale come le altre, e questo repository è
pubblico: qui non ne è scritto nulla, e nulla è stato ripreso dal sorgente dell'add-on comunitario. La
corsia interroga a runtime `krstream.credentials`, e per questo valore non esiste una via per
l'operatore (§13.2b.4): il client web pubblico del provider nomina i candidati, la corsia prova
ognuno con una richiesta API reale prima dell'uso, e il valore accettato viene messo in cache in SQLite
con TTL e provenienza. L'ambiente dell'host e la directory dei segreti non vengono consultati per
questo valore; quando ogni candidato viene rifiutato la corsia si dichiara degradata in `/v1/health` e
non firma nulla. Un valore compilato dentro l'adapter non è un'opzione: una corsia che non sa firmare
lo dice. Un account utente, se serve, è tuo e resta sul tuo box.

Attribuzione: lo schema di firma e la forma degli endpoint derivano dall'add-on comunitario pubblico
`plugin.video.vikir` di Arias800 (GPL-2 nei metadati, AGPL nelle intestazioni dei file). krstream
implementa per conto proprio la forma di richiesta documentata e non copia codice; se mai cambiasse, la
licenza della parte copiata viaggia con essa.

## Adapter dramacool

**Rimisurato il 2026-12-04.** La forma che questo modulo interpreta non è più quella che serve un front live della famiglia. Un front live, raggiunto attraverso la catena di redirect di un mirror noto, elenca davvero il catalogo (36 card nella home, pagine `/drama-detail/…` con link episodio, un poster assoluto e una descrizione generica), ma il suo player è un iframe sullo stesso host `/streaming.php?id=<n>` che ha risposto `No source found` e un fallimento di handshake TLS verso il proprio upstream per tre serie campionate. Il modulo resta quindi disabilitato; il testo sotto descrive la forma che conosce ancora, non un front live, e rieseguire lo spike è la precondizione del suo passo.

Una sorgente comunitaria che ospita contenuti coreani all'estero, scelta al passo 10 — e risponde a un
client HTTP semplice e anonimo: nessun account tuo, nessun cookie, nessuna chiave. Cosa fa oggi, tutto
letto dal vivo:

- risponde in due forme, e l'adapter ne usa ciascuna solo dove è la porta documentata: le pagine per il
  browser sono HTML renderizzato dal server (lane di generi, pagine serie, pagine episodi), la sua API è
  JSON (il feed e la ricerca);
- la griglia di navigazione non porta nessuna data, quindi nulla lì si può dichiarare pubblicato oggi, e
  l'adapter non ne inventa; le righe che si possono datare in valore assoluto sono quelle che la sua API
  timbra, e sono quelle che `/v1/new` restituisce;
- raggruppa con un termine per serie, quindi il nome della serie viene cercato nella tassonomia della
  sorgente stessa: una richiesta, e uno slug deterministico quando la ricerca non è ancora avvenuta;
- a una digitazione in coreano risponde onestamente con una lista vuota, perché questa sorgente conserva
  titoli in inglese, quindi la ricerca in coreano risponde dal catalogo memorizzato, che è il polling a
  riempire;
- la riproduzione è rifiutata a gran voce. Una pagina episodio non porta un URL media: il contenitore del
  player è vuoto e il bundle che lo riempie è JavaScript offuscato, quindi `POST /v1/resolve` risponde
  501 con quel motivo invece di indovinare. Navigazione, ricerca e "cosa c'è di nuovo" sono compiti di
  questa corsia; il player resta della sorgente.

Nulla qui legge a runtime una pagina memorizzata: i test riproducono le forme della sorgente in codice, e
un parser che non riconosce più una risposta lo dice a gran voce. Il contenuto più recente di questa
sorgente il 2026-11-30 era stato pubblicato il 2026-11-13,
quindi questa non è la corsia del giorno stesso: lo è l'adapter dotoritv. Questa è la corsia del catalogo.

## Adapter kiwidisk

KIWI+ (il servizio kiwidisk / Broad & Media) si rivolge a spettatori non coreani; il tier Android TV
richiede un abbonamento mensile a pagamento e il tier gratuito copre solo contenuti già scaricati.
Misurato dal vivo il 2026-12-17, il servizio pubblico serve ancora a un semplice client HTTP
anonimo un catalogo coreano completo, quindi l'adapter lascia lo stato di stub come indicizzatore
live attivo.

- la navigazione pubblica viene letta dal vivo dai sottomenu TV e film del sito; ogni sezione che
  la sorgente collega diventa una categoria, nulla è hardcoded;
- le pagine di elenco e la ricerca rendono le schede lato server: titolo, marcatore episodio, data
  e URL della locandina. Una query arriva alla rotta di ricerca della sorgente e viene risposta dal
  vivo, anche in coreano;
- la pagina di visualizzazione stampa la sinossi della sorgente, estratta come descrizione
  (§9.2a.1); la locandina è l'URL dell'immagine che la sorgente serve, passata a Kodi assoluta e
  così com'è. L'host delle immagini risponde a un client semplice senza referer né cookie, quindi
  la locandina è hotlinkabile (§9.2a.2);
- la riproduzione è bloccata alla sorgente. Il player si apre con una POST a
  `/content/downplay_check`: in anonimo risponde `{"code":-2,"msg":"로그인이 필요합니다."}` —
  login richiesto — e un indirizzo media viene rilasciato solo con una seconda POST dentro una
  sessione autenticata a pagamento. Relay, proxy o VPN nel container cambiano da dove arriva una
  richiesta, non se la sorgente ha emesso una sessione, e questo adapter emette solo GET; quindi
  `POST /v1/resolve` risponde 501 nominando il blocco login/a pagamento invece di inventare un URL.
  La corsia è attiva, completa e onesta: elenca, cerca e porta i metadati dalla sorgente viva, e
  riporta la riproduzione bloccata secondo §0B.4/§18 con le sue prove nel
  [registro delle sorgenti](providers.md).

Le credenziali dell'account per il tier a pagamento sono dell'operatore e vivono solo nel segreto
sull'host (`KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD`, mode 600), mai nel repository; l'adapter le
legge solo per riportare che sono impostate, e nessun valore finisce nei log. Il modulo è
`backend/krstream/adapters/kiwidisk.py`; i suoi test usano solo letterali inline.

## Cosa krstream non fa

- Nessuna elusione dei controlli di accesso, nessun DRM gestito nel container, nessuno scraping dietro un
  paywall.
- Nessun download e nessuna gestione di libreria: questo è un front end di streaming, e la parte di
  automazione media sul tuo server è un altro strumento.
- Nessuna ripubblicazione di asset di terzi: titoli, orari dei metadati e URL delle locandine vengono
  letti a runtime, e le locandine sono linkate, non copiate.
