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
| `viki_api` | Browse, ricerca, novità tramite l'API pubblica | Non nostra: la riproduzione resta nell'add-on di riferimento sul box | Pianificato (8) |
| `secondary` | Sorgenti comunitarie per contenuti coreani ospitati all'estero | Diretta, risolta dal backend | Pianificato (9) |
| `kiwidisk` | Nulla per ora: interfaccia più stub disabilitato che legge solo credenziali da env | — | Parcheggiato (10) |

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
- L'host dello stream rifiuta ogni richiesta sotto il suo percorso media dalla nostra rete: client
  semplice e browser reale allo stesso modo. La parte elenco funziona, la riproduzione da questa rete no.

Per questo il resolver è costruito ma non celebrato: l'adapter offre oggi categorie, serie, episodi,
ricerca e feed novità, e un `resolve` che fallisce in modo esplicito invece di fingere.

## Adapter Viki

Viki è una corsia secondaria per scelta. Il catalogo pubblico non porta più la programmazione coreana
del giorno stesso: il catalogo KOCOWA ha lasciato Viki alla fine del 2025, quindi "novità su Viki" non è
"nuova TV coreana stasera". L'adapter offre perciò **solo browse, ricerca e novità**.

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

Sorgenti comunitarie che ospitano contenuti coreani all'estero, scelte al passo 9. L'adapter è ordinario:
fetch dal vivo, parsing, upsert, resolve. Una sorgente che inizia a richiedere un account che l'operatore
non ha viene disabilitata, non aggirata.

## kiwidisk

KIWI+ (il servizio kiwidisk / Broad & Media) si rivolge a spettatori non coreani; il tier Android TV
richiede un abbonamento mensile a pagamento e il tier gratuito copre solo contenuti già scaricati.
krstream fornisce un'interfaccia e uno stub disabilitato che legge le credenziali dall'ambiente e nulla
più. Non viene venduto come funzionante, e non lo sarà senza un account dell'operatore.

## Cosa krstream non fa

- Nessuna elusione dei controlli di accesso, nessun DRM gestito nel container, nessuno scraping dietro un
  paywall.
- Nessun download e nessuna gestione di libreria: questo è un front end di streaming, e la parte di
  automazione media sul tuo server è un altro strumento.
- Nessuna ripubblicazione di asset di terzi: titoli, orari dei metadati e URL delle locandine vengono
  letti a runtime, e le locandine sono linkate, non copiate.
