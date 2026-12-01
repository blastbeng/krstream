# Sorgenti e adapter

Language: [English](../en/sources.md) · [한국어](../ko/sources.md) · [Italiano](sources.md)

krstream non ospita contenuti. Legge pagine e API che sorgenti comunitarie di terze parti servono già
pubblicamente e passa a Kodi un URL riproducibile. Ogni sorgente è un modulo adapter, e un adapter si
attiva o disattiva da configurazione.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## Gli adapter

| Adapter | Offre | Riproduzione | Stato |
| --- | --- | --- | --- |
| `primary` | Categorie, serie, episodi, ricerca, feed novità. HTML renderizzato dal server, caricamenti dello stesso giorno | Resolver implementato; l'host dello stream rifiuta la nostra rete (vedi sotto) | Live dal passo 4: polling, storage, feed novità, resolve |
| `primary_b` | Categorie, serie, episodi, ricerca, feed novità. HTML renderizzato dal server, date al giorno dalle titolazioni della sorgente stessa. | Riportata come bloccata: il CDN pull della piattaforma rifiuta la nostra uscita e ogni uscita del proxy media raggiungibile (vedi il rapporto di spike) | Live dal passo 9: polling, storage, feed novità, ricerca, resolve |
| `viki_api` | Browse, ricerca, novità tramite l'API pubblica | Non nostra: la riproduzione resta nell'add-on di riferimento sul box | Live dal passo 8 |
| `secondary` | Sorgenti comunitarie per contenuti coreani ospitati all'estero: browse, ricerca, feed novità | Non nostra: una pagina episodio non porta un URL media (`resolve` risponde 501) | Live dal passo 10 |
| `kiwidisk` | Nulla per ora: interfaccia più stub disabilitato che legge solo credenziali da env | — | Stub parcheggiato consegnato al passo 11 |

## Adapter primary

Il [report dello spike](spike-primary-source.md) documenta l'intera catena di richieste con prove e
fixture sanificate. In breve:

- Le pagine di categoria sono renderizzate dal server e mostrano caricamenti dello stesso giorno; il
  resolver è un singolo `GET` sulla pagina del player, che rende l'URL del media da sola. Non c'è una
  XHR delle sorgenti e non c'è un passo di login.
- L'URL del media non porta firma, query string né scadenza, quindi sul backend non c'è nulla da tenere
  in vita.
- Una query di testo non ha alcuna richiesta senza browser: il modulo di ricerca posta a una homepage
  che non rende nulla e nessun endpoint JSON è aperto, quindi la ricerca risponde dal catalogo salvato,
  che è ciò che il polling riempie.
- L'host dei media risponde ad alcune regioni e rifiuta le altre, e la nostra rete è tra quelle
  rifiutate: la parte elenco funziona da qui, i media no, qualunque cosa il client invii. È una politica
  dell'host dei media, non del sito — lo stesso indirizzo chiesto da un nodo in Nord America, Brasile o
  India restituisce la playlist (la matrice è in
  [`fixtures/primary/2026-11-29/media-geo-matrix.txt`](https://github.com/blastbeng/krstream/blob/main/fixtures/primary/2026-11-29/media-geo-matrix.txt)).

Quindi l'adapter offre oggi categorie, serie, episodi, ricerca e feed novità, e un `resolve` che consegna
un indirizzo riproducibile: il proprio, se l'operatore ha impostato un proxy per i media, altrimenti
quello della sorgente (vedi [Configurazione](configuration.md)). Quello che non fa mai è servire di
soppiatto una copia memorizzata quando la sorgente rifiuta: una riproduzione che non può avvenire viene
riportata come tale.

## Adapter primary_b

Il [rapporto di spike di questa corsia](spike-provider-b.md) documenta l'intera catena con prove e
fixture ripulite. La versione breve — e la ragione per cui questa corsia è una primaria di prima
classe, non una secondaria: risponde a un servizio in esecuzione dall'inizio alla fine, senza
browser, da un unico client anonimo.

- il frontend ruota il dominio, quindi il base URL è configurazione a runtime e l'host di backend
  della piattaforma non è configurato affatto — l'adapter lo impara dalla pagina del programma,
  dall'iframe che la sorgente stessa serve;
- corsie di navigazione, pagine programma e ricerca sono tutte HTML renderizzato dal server;
  l'indirizzo media è stampato nel corpo della pagina embed della piattaforma stessa, quindi il
  resolver sono due fetch di pagine e nessun browser;
- nessun login, in nessun punto; gratuito, perché non c'è nulla a cui registrarsi;
- a differenza della prima sorgente primaria, questa corsia risponde da sé a una query di testo —
  la sua rotta di ricerca risponde al coreano in modo nativo — quindi `/v1/search` può rispondere
  per lei in live;
- le date sono i giorni assoluti della sorgente (la griglia porta un badge, non una data), letti
  come mezzanotte UTC; un numero limitato di consultazioni della pagina programma per polling
  timbra le card sulla corsia che la sorgente stessa segna come nuova, e una riga che la
  consultazione non ha raggiunto resta senza data;
- la riproduzione è riportata come bloccata, con le misure nel rapporto di spike: il CDN pull della
  piattaforma rifiuta questa rete, le uscite del pool del router media sono rifiutate nelle regioni
  dei suoi hint, e un'uscita coreana su rete di hosting è rifiutata anch'essa, quindi nessuna rotta
  raggiungibile porta lo stream. La voce `KRSTREAM_MEDIA_PROXY_SOURCES` della corsia resta, così una
  rotta che l'edge accetta viene usata appena esiste; l'indirizzo media in sé non porta token e non
  ha scadenza, quindi nulla va tenuto in vita.

Niente qui legge a runtime un file committato: le catture sotto `fixtures/primary_b/` esistono perché
i test possano alimentare i parser offline, e un parser che non riconosce più una risposta lo dice
a gran voce.

## Adapter Viki

Viki è una corsia secondaria per scelta. Il catalogo pubblico non porta più la programmazione coreana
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

Nessuna di queste cose legge un file committato a runtime: le catture servono ai test per dare input al
parser offline, e un parser che non riconosce più la risposta lo dice in modo esplicito.

La riproduzione è fuori ambito per scelta. Gli stream Viki sono protetti da DRM e l'add-on comunitario che
li gestisce è già installato sul box: krstream non lo reimplementa, non tocca la sua sessione e non fa
proxy del suo traffico di licenza.

Le credenziali API usate da quell'add-on sono credenziali client pubbliche pubblicate nel suo sorgente,
non credenziali utente; per questo sono committate con il progetto e documentate in
[Configurazione](configuration.md). Un account utente, se serve, è tuo e resta sul tuo box.

Attribuzione: lo schema di firma e la forma degli endpoint derivano dall'add-on comunitario pubblico
`plugin.video.vikir` di Arias800 (GPL-2 nei metadati, AGPL nelle intestazioni dei file). krstream
implementa per conto proprio la forma di richiesta documentata e non copia codice; se mai cambiasse, la
licenza della parte copiata viaggia con essa.

## Adapter secondario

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

Nulla qui legge a runtime un file committato: le catture in `fixtures/secondary/` esistono perché i test
possano dare da mangiare ai parser offline, e un parser che non riconosce più una risposta lo dice a gran
voce. Il contenuto più recente di questa sorgente il 2026-11-30 era stato pubblicato il 2026-11-13,
quindi questa non è la corsia del giorno stesso: lo è l'adapter primary. Questa è la corsia del catalogo.

## kiwidisk

KIWI+ (il servizio kiwidisk / Broad & Media) si rivolge a spettatori non coreani; il tier Android TV
richiede un abbonamento mensile a pagamento e il tier gratuito copre solo contenuti già scaricati.
krstream fornisce un'interfaccia e uno stub disabilitato che legge le credenziali dall'ambiente e nulla
più. Non viene venduto come funzionante, e non lo sarà senza un account dell'operatore.

Lo stub è `backend/krstream/adapters/kiwidisk.py`, registrato nel registro degli adapter e avviato
disabilitato: non fa alcuna richiesta, e ogni funzionalità che l'API può chiedere è un rifiuto
esplicito. Le sole variabili lette sono le due delle credenziali, e solo per dire se sono impostate —
nessun valore delle due finisce nei log.

## Cosa krstream non fa

- Nessuna elusione dei controlli di accesso, nessun DRM gestito nel container, nessuno scraping dietro un
  paywall.
- Nessun download e nessuna gestione di libreria: questo è un front end di streaming, e la parte di
  automazione media sul tuo server è un altro strumento.
- Nessuna ripubblicazione di asset di terzi: titoli, orari dei metadati e URL delle locandine vengono
  letti a runtime, e le locandine sono linkate, non copiate.
