# Rapporto di spike — resolver della sorgente nunoo

Language: [English](../en/spike-nunoo.md) · [한국어](../ko/spike-nunoo.md) · [Italiano](spike-nunoo.md)

Passo 9 della roadmap. Obiettivo: risolvere da zero la sorgente nunoo — il frontend
rotante di una piattaforma comunitaria coreana — e rispondere con prove alle tre domande di
riferimento: (a) serve un login, ed è gratuito; (b) una sorgente è riproducibile direttamente da un
client HTTP semplice / ffmpeg, senza browser; (c) l'URL porta token legati alla sessione o una
scadenza. Nulla è trasferito dalla sorgente dotoritv: gira su un'altra piattaforma. Gli utenti
sono responsabili dei diritti sui contenuti a cui accedono.

## Metodo

Le prove sono state eseguite con un client HTTP semplice (`curl`) e uno `User-Agent` onesto, dalla
macchina di sviluppo e dall'host Docker — le due macchine condividono la stessa uscita di rete,
quindi la conclusione sulla raggiungibilità è unica e non per macchina. Nessun browser è stato
coinvolto, e non ne serve nessuno: ogni salto della catena è renderizzato dal server. Le risposte
non sono committate come file: le forme che l'adapter deve riconoscere sono riprodotte in codice dalla
suite di test (`backend/tests/pages.py`), così la CI analizza le pagine senza rete e senza una cattura
salvata, e le conclusioni ripulite vivono in questo rapporto. Il base URL reale
è configurazione a runtime — il dominio del frontend appartiene a una famiglia che lo ruota, ed è
esattamente per questo che il repository contiene solo segnaposto.

## La catena di richieste

| Passo | Richiesta | Risultato anonimo |
| --- | --- | --- |
| 1 | `GET <front>/all/program_list.php` (la rotta di navigazione della sorgente; il suo frontend redirige qui) | 200, renderizzato dal server: card con link `program_view.php?id=<n>`, manifestazioni sul backend della piattaforma, le card recenti portano il badge *nuovo* della sorgente; la griglia non stampa date, ma ogni copertina sta sotto `/uploads/movie/YYMM/`, il mese in cui la piattaforma l'ha archiviata (misurato il 2026-12-06) |
| 2 | `GET <front>/all/program_view.php?id=<n>` | 200, renderizzato dal server: titolo e sinossi in coreano, la lista episodi come voci con link `epi_id=<n>`, ogni titolo timbrato dalla sorgente con una data assoluta (`YYYY-MM-DD`) o col numero dell'episodio (`제14회`) — entrambi misurati live il 2026-12-06 — e un `iframe` — l'embed del player della piattaforma |
| 3 | `GET https://<backend-host>/stream/getPlayer/<id>` (l'indirizzo dell'iframe) | 200, e **questa pagina stampa l'indirizzo media nel corpo** (`var hls_url = "https://<cdn>/<yyyymmdd>/<sha>.mp4`; alcune voci rispondono `.m3u8`) |
| 4 | `GET <indirizzo media>` diretto, come lo chiede il player | **200 `video/mp4`** quando il `Referer` della richiesta è l'origine dell'edge media stesso; **403** senza referer o con la pagina del player come referer — la condizione dell'edge è una lista di referer ammessi, non la geografia: vedi (b), corretto il 2026-12-03 |

Il passo 3 è il resolver. È una normale renderizzazione del server, non una XHR: l'indirizzo arriva
nell'HTML della pagina embed, quindi tutta la catena sono due `GET` sulle pagine più uno sul media,
senza browser, senza sessione, nulla da tenere in vita. La catena è stata rieseguita in live il
2026-12-01 e ha risposto allo stesso modo: griglia 200, pagina programma 200, pagina
embed che stampa l'indirizzo, edge media 403 dalla nostra uscita. Il salto embed risponde per intero
senza portachiavi di cookie; i cookie di sessione che imposta (`XSRF-TOKEN`, `laravel_session`) non
servono a nulla.

Due rotte valeva verificarle, e entrambe funzionano senza browser, cosa che la sorgente
dotoritv non può fare:

- **lista**: l'ordine di default è quello che il frontend della sorgente mostra da sé, e le card
  recenti la sorgente le marca da sé; `?genre=<parola coreana>` restringe e `?page=<n>` paginata,
  tutto renderizzato dal server;
- **ricerca**: `GET <front>/family/search.php?stx=<testo>` (la rotta che la famiglia della
  piattaforma usa; la cattura committata ne mostra la forma) risponde in modo nativo a una query in
  coreano — risultati con titoli, etichette di genere della sorgente e sinossi — in HTML
  renderizzato dal server, senza JavaScript.

## (a) Serve un login, ed è gratuito?

Nessun login, in nessun punto della catena, ed è gratuito perché non c'è nulla a cui registrarsi:
lista, pagina programma, pagina embed e indirizzo media hanno tutti risposto a un client HTTP
anonimo. La cattura è stata fatta senza portachiavi di cookie e ogni salto ha risposto per intero.

## (b) Una sorgente è riproducibile da un client HTTP semplice / ffmpeg?

La risoluzione lo è — nessun hop richiede un browser, ed è esattamente la parte che su altre corsie
avrebbe richiesto un browser. Lo è anche la riproduzione, e questa sezione è riscritta perché la
lettura precedente era sbagliata: la condizione dell'edge è una **lista di referer ammessi**, non un
cancello geografico. L'edge serve il media a una richiesta il cui `Referer` è l'origine dell'edge
stesso; rifiuta una richiesta senza referer, e rifiuta quella che nomina l'host del player. Il `403`
nomina il paese della richiesta in un header di risposta, ed è questo che aveva fatto leggere i pass
precedenti come rifiuto regionale; il paese non è mai stato la causa, e nessuna uscita, in nessuna
regione o su nessuna rete, avrebbe cambiato l'esito di quelle sonde.

Misurato il 2026-12-03 dalla nostra uscita con un client HTTP semplice, tre episodi dello stesso
programma, esattamente contro l'indirizzo stampato dalla pagina embed (`CDN-PullZone: 5662044`):

| Richiesta | Esito |
| --- | --- |
| nessun `Referer` | **403** |
| `Referer: https://<host del player>/` | **403** |
| `Referer: https://<edge media>/` | **200, `video/mp4`, `Content-Length: 425766194`** |

Le misure del pool del pass precedente restano storia e sono coerenti con questa lettura: ognuna
mandava nessun referer o la pagina del player come referer, quindi ognuna era rifiutata per la stessa
ragione, e gli hint di paese del pool non avrebbero potuto aiutare. Con il referer giusto il file
riproduce da questa rete senza alcun proxy: `ffmpeg` sul box di test ha riprodotto **30,04 s** in
tempo reale (722 frame) direttamente dall'edge, senza cookie, senza sessione, senza rotte di terzi.

La lista ammessa è per **pull zone**, non per piattaforma: misurato di nuovo il 2026-12-03, la zona
`CDN-PullZone: 5845833` ha servito il file sia alla propria origine sia all'host del player, mentre
una seconda zona (pool `e128`) lo ha servito **solo** alla propria origine e ha risposto **403**
all'host del player. Un referer giusto per una zona è quindi sbagliato per un'altra, e l'adapter non
presuppone né l'uno né l'altro: presenta prima l'origine dell'edge media e, quando la sonda la
rifiuta, l'origine della pagina del player — entrambe lette da ciò che la sorgente ha stampato in
quel clic.

Verdetto, secondo la regola di riproduzione: la corsia **non è bloccata** — è riproducibile in
diretta. L'adapter porta la condizione dell'edge come metadato: resolve deriva il referer
dall'indirizzo media stampato dalla pagina embed (mai una costante, così una rotazione del CDN si
porta dietro da sola) e lo consegna al player e alla sonda del router. Un indirizzo media che non
risponde viene richiesto di nuovo, un numero limitato di volte, perché la piattaforma nomina a caso
uno di più edge equivalenti.

## (c) Token legati alla sessione / scadenza

Nell'indirizzo media non scade nulla e nulla è legato a una sessione: nessuna query string, nessuna
firma, nessun timestamp. La directory con la data nel percorso è il giorno di caricamento sotto cui
la piattaforma ha archiviato il file, non una finestra di validità, e l'indirizzo che l'embed stampa
per un episodio è stato chiesto due volte ed è tornato identico byte per byte. Non c'è una
capacità da rinfrescare né una scadenza da inseguire; l'id per-richiesta del 403 è contabilità del
CDN, non un token.

## Di cosa ha quindi bisogno l'adapter

- l'indirizzo corrente del frontend dalla fase di discovery, a runtime — non esiste alcuna
  impostazione per sorgente; nemmeno l'host di backend è configurato, perché l'adapter lo impara
  dalla pagina del programma, dall'iframe che la sorgente stessa serve;
- nessun cookie e nessuna sessione, e lo user agent onesto su ogni hop di pagina; GET condizionale
  attraverso il client condiviso, così i polling ripetuti rispondono `304`;
- un header che l'edge media pretende: un `Referer` sull'origine dell'edge stesso, derivato
  dall'indirizzo media al momento del click — il metadato che resolve consegna al player e alla
  sonda del router;
- un budget di polling di una richiesta per corsia di navigazione, più un numero limitato di
  consultazioni della pagina programma sulla corsia che la sorgente segna come nuova — la griglia
  porta solo il badge, e solo la pagina programma porta una data; la stessa pagina viene letta una
  volta per la sinossi e per la lista episodi della serie, e una riga che la consultazione non ha
  raggiunto resta senza data (il mese nel percorso della copertina la ordina comunque);
- la ricerca è la rotta della sorgente stessa, chiesta con un GET, perché risponde al coreano in
  modo nativo — questa corsia risponde alla ricerca in live, a differenza della sorgente
  dotoritv;
- le date si prendono solo come la sorgente le stampa: giorni assoluti, letti come mezzanotte UTC,
  mai inventati.

## Punti decisionali che questo chiude

1. **Corsia di riproduzione:** diretta, con la condizione di referer dell'edge portata come
   metadato — nessun proxy, nessun cookie, nessuna sessione, nessun account. Il verdetto "bloccata"
   precedente veniva da un `403` letto male ed è superato qui; l'evidenza e i 30 secondi di
   riproduzione sono in (b).
2. **Mai un nuovo account per questa corsia:** l'anonimato funziona dall'inizio alla fine.
3. **Nulla è cotto a tempo di build:** l'indirizzo media si legge dalla pagina embed al click; le
   pagine che i test analizzano si riproducono in codice, e il servizio non ne legge mai una.

## Stato della sessione

Questo rapporto e l'adapter che giustifica sono committati insieme
(`backend/krstream/adapters/nunoo.py`, test in `backend/tests/test_nunoo_adapter.py`):
parser esercitati solo sulle pagine generate in codice, catena rieseguita in live il 2026-12-01 e di
nuovo il 2026-12-03 — navigazione, pagina programma, pagina embed e un indirizzo media al momento del
click per l'episodio del giorno — e riproduzione rimisurata il 2026-12-03, quando la condizione di
referer dell'edge è stata isolata: 30 s di riproduzione in tempo reale, in diretta, registrati in (b).

## Corretto il 2026-12-03: il referer dell'edge è la pagina embed, e un edge era sospeso

Il gate ha misurato due cose che la sezione qui sopra enuncia in modo troppo stretto:

- **Il referer che l'edge accetta è quello della pagina embed che porta il player** — l'host del
  player che la pagina del programma nomina al momento della richiesta — non il dominio front e non
  l'edge media. Dalla nostra uscita, `Referer: https://<host embed>/` ha risposto `200 video/mp4`;
  il dominio front come referer ha risposto 403. L'adapter deriva il referer dall'URL embed appena
  letto, mai da una costante, così una rotazione di quell'host si segue da sola.
- **Uno degli edge media della piattaforma rispondeva con una pagina "domain suspended"** mentre un
  fratello serviva lo stesso file. L'adapter richiede già di nuovo la pagina embed, un numero
  limitato di volte, quando l'indirizzo ricevuto non risponde: un edge sospeso diventa una risposta
  saltata, non un elemento rotto.

La riproduzione è quindi diretta da questa rete — 30 s di `ffmpeg` in tempo reale nel gate — e
l'indirizzo media si legge al momento del click, invariato.

## Misurato il 2026-12-06: il bucket della copertina è la cronologia, e un episodio senza data è un episodio

Due fatti che la prima passata leggeva in modo troppo stretto, entrambi misurati live in questa data:

- **Il percorso della copertina porta il mese in cui la piattaforma ha archiviato il programma.** Ogni
  poster della griglia sta sotto `/uploads/movie/YYMM/`, e la "data registrata" della pagina programma
  concorda con quel bucket (osservato `2609` contro `2026-09`). La griglia non stampa date, quindi quel
  mese è l'unica cronologia che una card porta; l'adapter lo salva come `posted_at`, che ordina lo
  scaffale senza far finta che l'elemento sia uscito oggi (il feed novità lo ignora ancora). Ora le
  serie seguono il mese di uscita, non l'ordine in cui questo servizio ha camminato l'archivio.
- **Un episodio il cui titolo non porta una data è comunque un episodio.** La maggior parte delle serie
  stampa `제14회` e nessuna data: il primo parser pretendeva una data assoluta e quindi li scartava, e
  un programma con quattordici episodi appariva come uno solo. Entrambe le forme sono parole della
  sorgente; il numero resta come numero dell'episodio e solo la data stampata, quando c'è, diventa un
  orario di uscita.

Nessuna cattura viene salvata: le forme sono riprodotte in `backend/tests/pages.py` e l'esecuzione è
registrata nella memoria del progetto.


## Misurato il 2026-12-19: la pagina embed risponde per referer, e le pull zone vive sono sospese

- **L'host del player sceglie la risposta in base al referer.** Lo stesso URL embed
  (`/stream/getPlayer/<id>`) ha risposto con `noonoo-e128.b-cdn.net` senza referer e con
  `noonoo-e133.b-cdn.net` quando ha ricevuto il referer del front stesso
  (`Referer: https://<front>/`). L'adapter manda quindi il front come referer sull'hop embed,
  derivato dall'indirizzo che il finder ha risolto in quel momento, mai da una costante.
- **In questa data entrambe le pull zone hanno risposto con la pagina del CDN "domain suspended or
  not configured".** L'indirizzo media ha restituito 403 HTML dalla nostra uscita e attraverso proxy
  e uscite VPN nel container di diversi paesi: il blocco è quindi il CDN della sorgente, non la
  geografia e non la ladder. Il resolve dell'adapter restituisce l'indirizzo vivo quando il CDN
  torna; fino ad allora la ladder riporta il rifiuto con il verdetto del CDN invece di una rotta
  che sembra funzionare.
