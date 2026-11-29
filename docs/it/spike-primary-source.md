# Report dello spike — resolver della fonte primaria

Lingua: [English](../en/spike-primary-source.md) · [한국어](../ko/spike-primary-source.md) · [Italiano](spike-primary-source.md)

Passo 1 della roadmap. Ambito: trovare la richiesta che restituisce le sorgenti video riproducibili
sulla fonte primaria di terze parti (un'istanza YouPHPTube v7.8) e rispondere con prove a tre
domande: (a) serve il login, ed è gratuito; (b) una sorgente è riproducibile direttamente da un
client HTTP qualunque / ffmpeg, senza browser; (c) l'URL porta token legati alla sessione o una
scadenza. In questo passo non si scrive codice di funzione. Gli utenti sono responsabili dei diritti
sui contenuti a cui accedono.

## Metodo

Tutte le sonde sono state eseguite con un client HTTP qualunque dalla macchina che ospiterà lo
stack, e — per il confronto con il browser — con un browser headless da questa macchina di
sviluppo. Macchina di sviluppo e Docker host sono macchine diverse, quindi ogni conclusione sulla
raggiungibilità è dichiarata per singola macchina. I fixture sanificati verranno ricatturati in
live dal Docker host quando il blocco qui sotto sarà rimosso; nulla di catturato in questa sessione
viene committato come fixture, perché le risposte di griglia/pagine contengono ancora valori derivati
dalla sessione.

## La catena di richieste

| Passo | Richiesta | Risultato anonimo |
| --- | --- | --- |
| 1 | `GET /cat/<category>` (griglia renderizzata server-side) | 200, elementi con "today" / "1 hour ago" / "yesterday" → caricamenti in giornata confermati |
| 2 | ancora della griglia `videos_id="aNNNNNN"` + `data-target="<opaque>"` | token opaco emesso dal server (prefisso fisso tra elementi ⇒ crittografia deterministica con un segreto di server); non decifrabile lato client |
| 3 | `GET /video/<data-target>` (funziona solo la forma URL-encoded; la base64 grezza con `+` o `/` dà 404) | pagina 200, ma il player è renderizzato senza sorgenti |
| 4 | `GET /view/PLAY.php?v=<id>&title=<t>&data=<data-target>` | 200, ed è qui che compare il media reale |
| 5 | `GET https://eN.<site>/A/<YYYYMMDD>/<mediaId>.mp4/playlist.m3u8` | 403 per un client qualunque, 403 anche per il browser headless |

È la risposta del passo 4 a portare l'indirizzo riproducibile. Per un visitatore anonimo il server
renderizza:

- un elemento `<source>` del player il cui `src` è l'URL della playlist edge qui sopra (nessuna
  query, nessuna firma);
- `Cookies.set('dtrToken', '<11 byte>', {path: '/', expires: 1})` — token opaco, un giorno, scritto
  dalla pagina stessa, cioè emesso server-side a ogni render;
- `var mediaId = "<REDACTED>"`, che è esattamente il nome file invertito del percorso edge (anche i
  nomi in `/thumbs/YYYYMMDD/` sono stringhe invertite);
- `var isMember = ""` e `adtagurl = (isMember == "1") ? "" : "/<site-vmap>.php?cb=<n>"` — il tag
  pubblicitario vale per i non iscritti, quindi il percorso supportato dagli annunci è il percorso
  normale degli anonimi.

L'endpoint JSON di livello griglia (`/view/videosListRelate.json.php`) risponde in JSON (`200`,
corpo `[]`) a GET e POST anonimi: esiste, ma non è il resolver delle sorgenti. Tutti gli altri
endpoint JSON pubblici sondati (API, RSS, opensearch, plugin ajax) restituiscono la pagina 404
personalizzata del sito. `POST /login` è un'API JSON viva (risponde `{"error":"User and Password
can not be blank"}` e, con credenziali vuote, l'elenco completo delle categorie più `isLogged:false`).

## (a) Serve il login, ed è gratuito?

In pratica sì, perché il player riceva le sorgenti: ogni render anonimo ha prodotto un elenco di
sorgenti vuoto, e l'endpoint JSON che comunica l'iscrizione (`/ZOHO/userGetMembershipInfo.json.php`)
risponde con la pagina 404 agli anonimi, cioè si aspetta una sessione. L'endpoint di login è attivo
ed è JSON.

Gratuito: non dimostrato su questa istanza — le rotte di registrazione sono chiuse (`/register`,
`/signup`, `/join` fanno tutti 404) e non c'è alcun punto di ingresso per registrarsi nella
navigazione anonima, quindi serve un account esistente e il claim della community "nessuna
registrazione"
non è riproducibile. Resta aperto finché non sarà testato con un account reale, sulla macchina, con
credenziali fuori dal repository.

## (b) Una sorgente è riproducibile da un client HTTP qualunque / ffmpeg?

Non ancora — e il motivo è locale, non del sito. Dal Docker host i client HTTP qualunque (curl con e
senza cookie, con il `dtrToken` emesso dalla pagina, con header da browser, con `Range`) e `ffprobe`
ricevono tutti `403` dai nodi edge (`e1`, `e8`, `e9`), inclusa la richiesta diretta al `.mp4`. Anche
il browser headless riceve `403`, e la console mostra perché il flusso non può completarsi nemmeno
lì: il player passa il proprio URL media all'SDK pubblicitario (`GET
https://pagead2.googlesyndication.com/gampad/ads?...&media_url=https://e8...`
`.../playlist.m3u8`), e quella richiesta pubblicitaria su questa rete non ottiene risposta.

Quindi, leggendo onestamente le prove: l'URL della playlist pubblicato viene passato prima all'SDK
degli annunci, e il media parte solo dopo lo passo degli annunci; a un client che salta lo passo
degli annunci viene rifiutato. È esattamente il lavoro per cui questo progetto esiste — tenere
sessione e passo pubblicitari server-side e consegnare a Kodi un URL riproducibile.

## (c) Token legati alla sessione / scadenza

Sì, su entrambi i livelli osservabili:

- il token della griglia (`data-target`) è opaco, deterministico per elemento con un segreto di
  server, e accettato solo dal server che l'ha emesso;
- la pagina emette un cookie di token per ogni render con scadenza (un giorno, visto aggiornarsi tra
  sessioni), e il nodo edge lo associa alla sessione;
- l'edge rifiuta l'URL pubblicato senza firma ai client che non hanno seguito il flusso della pagina.

Se il manifest carichi anche una query firmata per i client che hanno seguito il flusso è l'unico
punto aperto; lo deciderà il rerun qui sotto, non un'assunzione.

## Nota su AdGuard (perché il test nel browser non poteva concludersi)

Il resolver della LAN è AdGuard Home (questa macchina di sviluppo). **Non** sta bloccando il dominio
della fonte primaria: tutte le 936 query DNS viste per esso sono state risolte, nessuna regola di
filtro lo ha colpito, e i nomi edge risolvono a indirizzi CDN reali. Ciò che filtra, per le liste di
blocco attive, sono i domini pubblicitari di cui il player ha bisogno (`||google-analytics.com^`,
`||acscdn.com^`, `||cleftplumous.com^`, `||alphonso.tv^`, `securepubads.g.doubleclick.net`,
`pagead2.googlesyndication.com`). L'azione concordata è aggiungere esclusioni per quei domini perché
il passo degli annunci del player possa completarsi; fino ad allora, nessuna conclusione su playback
via browser è valida su questa rete.

## Aperto prima del passo 3

1. Applica le esclusioni AdGuard, riesegui il flusso nel browser, registra se il manifest diventa 200
   e se l'URL porta una firma.
2. Ricattura in live dal Docker host i fixture sanificati: griglia di categoria, pagina video,
   risposta `PLAY`, risposte degli endpoint JSON, un manifest, una probe edge senza cookie. Togli
   cookie, session id e identificatori di account.
3. Prova il login con un account comunitario reale sul Docker host (credenziali fuori dal repo).
4. Solo allora scrivi il parser (passo 3 della roadmap), testato su quei fixture.

## Stato della sessione

Commit spinto su questo ramo; la release GitHub per questo passo non è ancora pubblicata — lo strumento
che pubblica le release non ha credenziali su questa macchina, quindi la release sarà emessa dal
workflow introdotto nel passo 2 (o manualmente dall'operatore).

In questa sessione non è stato scritto codice di funzione.
