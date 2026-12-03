# Rapporto di spike — resolver della sorgente dotoritv

Language: [English](../en/spike-dotoritv.md) · [한국어](../ko/spike-dotoritv.md) · [Italiano](spike-dotoritv.md)

Passo 1 della roadmap. Obiettivo: individuare la richiesta che restituisce sorgenti video
riproducibili sulla sorgente dotoritv di terze parti (un'istanza YouPHPTube v7.8) e rispondere con
prove a tre domande: (a) serve un login, ed è gratuito; (b) una sorgente è riproducibile
direttamente da un client HTTP semplice / ffmpeg, senza browser; (c) l'URL porta token legati alla
sessione o una scadenza. Nessun codice di funzionalità in questo passo. Gli utenti sono
responsabili dei diritti sui contenuti a cui accedono.

## Metodo

Le prove sono state eseguite dall'host Docker con un client HTTP semplice (`curl`) e `ffprobe`;
per il confronto lato browser, con Chrome headless sulla macchina di sviluppo. Le due macchine
condividono la stessa uscita di rete, quindi la conclusione sulla raggiungibilità è unica e non
per macchina.

Nessuna risposta è committata come file. Le forme che l'adapter deve riconoscere sono riprodotte in
codice dalla suite di test (`backend/tests/pages.py`), così la CI analizza le pagine senza rete e senza
una cattura salvata; le conclusioni ripulite vivono in questo rapporto.

## La catena delle richieste

| Passo | Richiesta | Risultato anonimo |
| --- | --- | --- |
| 1 | `GET /cat/<categoria>` (griglia renderizzata dal server) | 200; la griglia drama contiene 360 anchor su 180 elementi distinti, con date delle miniature dalle ultime cinque settimane fino al giorno corrente — caricamenti nello stesso giorno confermati |
| 2 | anchor della griglia: `videos_id="aNNNNNN"`, `data-target="<opaco>"`, `title="<titolo coreano>"` | `data-target` è un token opaco emesso dal server (deterministico per elemento); serve solo come chiave di navigazione |
| 3 | `GET /video/<data-target>` (forma URL-encoded; il base64 grezzo con `+` o `/` risponde 404) | pagina 200, nessun media |
| 4 | `GET /view/PLAY.php?v=<id>&title=<titolo>&data=<data-target>` | 200, e **questa pagina contiene l'URL riproducibile** |
| 5 | `GET https://eN.<sito>/A/<AAAAMMGG>/<mediaId>.mp4/playlist.m3u8` | 403 per ogni client provato, client semplice e browser |

Il passo 4 è il resolver. Per un visitatore anonimo il server renderizza:

```html
<source src="https://e8.<sito>/A/AAAAMMGG/<mediaId>.mp4/playlist.m3u8" type="application/x-mpegURL">
...
Cookies.set('dtrToken', '<11 caratteri hex>', {path: '/', expires: 1});
var mediaId = "<mediaId>";
var isMember = "";
var adtagurl = (isMember == "1") ? "" : "//<sito>/dotori_vmap.php?cb=<n>";
```

`mediaId` è il nome file già visibile nel percorso della miniatura, invertito (un'offuscazione
reversibile, non una capability). L'URL non ha query string: nessuna firma, nessun timestamp.

### Non esiste alcuna XHR che restituisca le sorgenti

L'ipotesi iniziale — che `var autoPlaySources = [];` fosse vuoto perché le sorgenti arrivano via
XHR autenticata — è sbagliata. Sono stati enumerati e interrogati tutti gli endpoint referenziati
dall'HTML servito e dal JavaScript della pagina:

| Endpoint | Risultato anonimo | Restituisce sorgenti? |
| --- | --- | --- |
| `/view/videosListRelate.json.php` | 200, corpo `[]` | no |
| `/ZOHO/userGetMembershipInfo.json.php` | pagina 404 del sito | no |
| `/subscribe.json.php`, `/subscribeNotify.json.php` | pagina 404 del sito | no |
| `/videoAddViewCount.json.php` | contatore visualizzazioni | no |
| `/configurationGenerateSiteMap.json.php`, `/configurationClearCache.json.php` | solo amministratore | no |
| `/api.php?op=*`, `/api_v1*`, `/rss*`, `/opensearch.php`, `POST /ajax/plugin_agallery*` | pagina 404 del sito | no |

`var autoPlaySources` è codice morto lasciato dal player precedente; il player attivo usa
l'elemento `<source>` nello stesso documento. Conseguenza per l'adapter: una sola `GET` sulla
pagina del player restituisce l'URL del media — nessuna sessione, nessun login, nessun JavaScript,
nessun browser. È il resolver più economico dell'intera catena, ed è un rendering di pagina, non
una XHR.

## (a) Serve un login, ed è gratuito?

Ottenere l'URL non richiede login: la pagina del player anonima lo contiene già, e ogni rendering
anonimo catturato lo conteneva.

La registrazione esiste — la pagina account rimanda a `/sign_Up?redirectUri=` — ma quella rotta è
servita dietro una challenge interattiva di Cloudflare (`HTTP 403`, `cf-mitigated: challenge`), che
un client HTTP semplice non può superare e che Chrome headless non ha superato. Quindi:

- nessun account è stato creato, e nessuno serviva per lo spike;
- `var isMember = ""` per i visitatori anonimi, e il percorso senza pubblicità (`adtagurl` vuoto)
  è quello dei membri. Se un membro riceva anche un URL *diverso* o firmato è **non provato**:
  serve un account posseduto da una persona, e le credenziali devono restare fuori dal repository;
- l'affermazione "nessuna registrazione, nessuna pubblicità" dei vecchi articoli della community
  non è né confermata né smentita: il blocco che abbiamo incontrato sta sotto il livello account,
  al CDN.

## (b) La sorgente è riproducibile da un client HTTP semplice / ffmpeg?

**No — non da questa rete, e nemmeno da un browser.** Prove, tutte riprodotte oggi:

| Variabile provata | Esito |
| --- | --- |
| `User-Agent` onesto, nessun cookie, nessun referer | 403 |
| `PHPSESSID` della sessione sull'origin | 403 |
| cookie `dtrToken` emesso dalla pagina, e il valore come parametro di query | 403 |
| `Referer` esatto della pagina player, `Origin`, hint video `Sec-Fetch-*`, `Range: bytes=0-` | 403 |
| `User-Agent` di Chrome | 403 |
| nodi `e1`, `e6`, `e8`, `e9`; quattro elementi su quattro giorni diversi | 403 su tutti |
| `.mp4` semplice invece di `/playlist.m3u8` | 403 |
| Chrome reale, pagina player, pubblicità lasciate caricare | manifest 403 |

L'esecuzione nel browser è importante: con lo stack pubblicitario del player raggiungibile,
`dotori_vmap.php` risponde 200 e `pagead2.googlesyndication.com/gampad/ads` risponde 200, e la
richiesta del media è **comunque** 403. Quindi l'ipotesi precedente "il blocco pubblicitario rompe
la riproduzione" è smentita — la pubblicità non è il cancello.

L'osservazione decisiva è che il rifiuto non è per elemento né per token: anche un percorso
**inesistente** sotto `/A/` risponde 403, mentre `/` e `/robots.txt` sullo stesso nodo rispondono
404. L'intero albero `/A/` viene rifiutato ai nostri indirizzi dal CDN (`server: Nimble`, range
OVH), prima di qualsiasi controllo per file.

Dunque la premessa che giustificava tenere una sessione lato server qui non vale: non c'è nessun
passo di sessione da replicare. Il backend non può risolverlo facendo login, scaldando cookie o
guidando un browser — il rifiuto è a livello di rete e di percorso.

Cosa non è stato possibile provare, e perché la risposta resta condizionata:

1. una richiesta da una rete che il CDN permette (i proxy pubblici hanno rifiutato il dominio o
   sono falliti; non c'era altro punto di osservazione);
2. un account membro, perché la registrazione è protetta da challenge e un account deve appartenere
   a una persona;
3. il player del sito in un browser interattivo (non headless) su una macchina con pubblicità
   consentita — Chrome headless è il più vicino a cui siamo arrivati.

## (c) Token legati alla sessione / scadenza

Nell'URL non scade nulla e nulla è legato a una sessione: nessuna query string, nessuna firma,
nessun timestamp, e la stessa forma di percorso è riusata in giorni diversi.

Esistono due token, ed entrambi sono irrilevanti per la riproduzione:

- `data-target` sull'anchor della griglia — validato dall'origin quando si naviga alla pagina del
  video;
- `dtrToken` — scritto dalla pagina del player come cookie host-only con scadenza a un giorno.
  Essendo host-only, il browser **non** lo invia a `eN.<sito>`: la richiesta del manifest fatta dal
  browser non porta alcun cookie (verificato negli header catturati).

Quindi non c'è capability da rinnovare né scadenza da anticipare.

## La ricerca, verificata allo stesso modo (passo 7 della roadmap)

La domanda a cui un servizio in esecuzione deve rispondere è se una query di testo possa essere
risolta con una richiesta senza browser. Non può. Il modulo che la pagina pubblica invia
`search=<query>` alla radice del sito; il server risponde a quella richiesta con una pagina la cui
griglia è vuota, e la griglia di quella pagina è riempita dal JavaScript, non dalla renderizzazione.
Ogni indirizzo che avrebbe potuto rispondere è stato sondato:

| Richiesta | Risultato anonimo | Restituisce risultati? |
| --- | --- | --- |
| `GET /?search=<query>` (il target del modulo, input coreano) | 200, la pagina scheletro, nessun card nell'HTML | no |
| `GET /search/<query>` | 404 con lo stile del sito | no |
| `GET /index.php?op=search&qa=<query>` | 200, la stessa pagina scheletro | no |
| `GET /opensearch.php` | 404 con lo stile del sito | no |
| `GET /api.php?op=search&qa=<query>&pn=1` | 404 con lo stile del sito | no |
| `GET /ajax/plugin_agalleryYouPHPtube.php` | 404 con lo stile del sito | no |

Il confronto con il browser chiude la questione. Un browser headless è stato puntato sull'URL di
ricerca con una query in coreano: l'evento analitico `view_search_results` parte con il termine, quindi
il server la query l'ha ricevuta, ma la griglia resta vuota e nessuna richiesta di risultati viene mai
fatta — le uniche richieste della pagina sono asset, pubblicità e analisi.

Le conseguenze, enunciate una volta qui e riportate nella documentazione per gli utenti:

- una query di testo non ha alcuna richiesta senza browser su questa sorgente, quindi `/v1/search`
  risponde dal catalogo salvato, che è ciò che il polling live riempie; `Adapter.search` per `dotoritv`
  resta non implementato;
- il feed novità è ancorato all'ora di pubblicazione impressa dalla sorgente (in coreano `4 시간 전` =
  quattro ore fa, `어제` = ieri, `방금` = proprio ora), non a `first_seen_at`: un primo polling vede
  l'intera griglia in un colpo solo, e
  una clip di sei anni seduta sulla prima riga di una categoria non è una novità;
- non serviva una nuova cattura: le forme che i test analizzano sono già riprodotte in codice dalla
  suite (pagine lista, video e player), e la CI resta offline.

## Punti di decisione prima del passo 3

1. **La corsia di riproduzione della sorgente dotoritv è bloccata al CDN.** L'adapter può
   consegnare oggi l'elenco e il feed delle novità (categorie, elementi, timestamp di prima
   osservazione, ricerca sui titoli) ma non può consegnare un URL riproducibile da questa rete.
   Opzioni: (i) verificare se il blocco è di rete provando da una rete consentita, (ii) provare il
   percorso membro con un account posseduto dall'operatore, (iii) trattare la sorgente dotoritv
   come corsia *solo elenco* e risolvere la riproduzione altrove.
2. **Il parser si può scrivere dalle forme registrate** — griglia, pagina video e pagina player,
   riprodotte in codice, bastano per costruire e testare l'adapter del passo 3 senza toccare la rete.
3. **Nessun account self-service**: la registrazione sta dietro una challenge interattiva, quindi
   il progetto non deve mai dipendere dalla creazione automatica di account.

## Risposto, da una rete consentita (2026-11-30)

Le tre domande sono state chiuse con il metodo che il rapporto stesso chiedeva: lo stesso indirizzo
media, richiesto da molte reti contemporaneamente. La tabella sotto è un registro di osservazioni, non
una fonte di verità — il servizio interroga il vivo.

| Da dove esce la richiesta | Risposta |
| --- | --- |
| questa rete | **403** |
| gran parte d'Europa (it, de, fr, uk, nl, es, ch, at, se, pl, pt, ro, rs, si, tr, ua, hu, is, md, az, ru, bg) e molta Asia (hk, jp, kr, sg, vn, id, il, kz) | **403** |
| Nord America (ca, us), Brasile (br), India (in) | **200** con la playlist |

Header, user agent, cookie, il token della pagina, `Range`, HTTP/1.1 contro HTTP/2, le forme TLS e
l'impronta del browser non cambiano nulla; il DNS è identico per ogni client della nostra LAN, quindi il
DNS non è il meccanismo. Nota che `kr1` — il paese in cui il contenuto è prodotto — risponde 403 anche
lui: l'uscita deve essere una delle regioni cui viene risposto, non il paese del contenuto.

- **(a) login:** non serve — nessun account, nessuna challenge interattiva in questo percorso. Come
  confermato in precedenza.
- **(b) riproducibile da un client HTTP semplice / ffmpeg:** sì, da una rete cui l'host media risponde — lo
  stesso indirizzo serve l'intera playlist e i suoi segmenti a un client HTTP semplice su quei nodi, senza
  browser. Dal nostro indirizzo la risposta resta 403, e anche una nostra richiesta instradata attraverso
  un'uscita in una regione rifiutata resta 403: a rispondere è la regione da cui la richiesta arriva.
- **(c) token legati alla sessione / scadenza:** nessuno; l'indirizzo è stabile e non porta firma, quindi
  non c'è nulla da rinnovare.

Il punto di decisione è quindi chiuso a favore dell'opzione (i): l'host media applica una politica di
rete, la corsia degli elenchi non è toccata, e la corsia media può essere instradata attraverso un proxy
`http(s)` che l'operatore piazza in una regione cui viene risposto — implementato come
[routing dei media](configuration.md#routing-dei-media), dove resolve risponde con un elenco ordinato di
modi e una rotta via proxy è uno di questi. **Corretto il 2026-12-03:** quel report precede il motore di
uscita; ora il backend è anche un relay (§9.2b), quindi una rotta non riproducibile direttamente viene
servita come `/v1/relay/{token}` e il servizio trasporta davvero i byte — in memoria, attraverso un
proxy o la VPN nel container quando la scala lo richiede, senza conservarne nessuno.

## Stato della sessione

Questo rapporto e i test che riproducono quelle forme in codice sono committati; la release di questo
passo è pubblicata da quel commit.
Nessun codice di funzionalità è stato scritto — è il punto di stop-and-report richiesto prima del
passo 3.

## Corretto al momento del click (2026-12-03, 0.30.1)

Due fatti sul resolver sono emersi nel gate della 0.30.0 e sostituiscono le frasi corrispondenti
qui sopra:

- **La chiave di navigazione è legata alla sessione e dura poco.** `GET /view/PLAY.php` con la
  chiave salvata dal polling rende la pagina con l'elemento media vuoto — la pagina risponde 200 e
  non nomina nulla. La chiave che la lista stampa *adesso* è quella che funziona, quindi resolve
  rilegge la griglia della categoria dell'elemento una volta al click e prende l'ancora con lo
  stesso `videos_id`; la chiave salvata resta come ripiego per un elemento che la griglia non elenca
  più.
- **La rotta del player porta `&T=1`,** e la pagina del player nomina a ogni richiesta uno di
  diversi edge media equivalenti (`e1`…`e9`). Un edge può essere giù, o rifiutare questa rete,
  mentre un fratello risponde. Resolve sonda l'indirizzo ricevuto e richiede la pagina, senza cache,
  al massimo tre volte, prima di passare l'ultima risposta alla scala dei proxy — così un edge morto
  costa un tentativo, non l'elemento.

Il resto di questo rapporto vale ancora: nessun login, nessun cookie, il render della pagina è il
resolver, e l'indirizzo media non porta alcuna firma. Il `wmsAuthSign` del template più vecchio è una
durata, letta come `expires_at`, non un token di sessione.
