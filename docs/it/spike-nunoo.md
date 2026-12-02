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
| 1 | `GET <front>/all/program_list.php` (la rotta di navigazione della sorgente; il suo frontend redirige qui) | 200, renderizzato dal server: card con link `program_view.php?id=<n>`, manifestazioni sul backend della piattaforma, le card recenti portano il badge *nuovo* della sorgente; la griglia di per sé non porta date |
| 2 | `GET <front>/all/program_view.php?id=<n>` | 200, renderizzato dal server: titolo e sinossi in coreano, la lista episodi come voci con link `epi_id=<n>`, ogni titolo timbrato dalla sorgente con una data assoluta (`YYYY-MM-DD`), e un `iframe` — l'embed del player della piattaforma |
| 3 | `GET https://<backend-host>/stream/getPlayer/<id>` (l'indirizzo dell'iframe) | 200, e **questa pagina stampa l'indirizzo media nel corpo** (`var hls_url = "https://<cdn>/<yyyymmdd>/<sha>.mp4`; alcune voci rispondono `.m3u8`) |
| 4 | `GET <indirizzo media>` diretto dalla nostra uscita | **403** — il CDN pull rifiuta l'indirizzo della nostra rete e il rifiuto nomina il paese della richiesta (`cdn-requestcountrycode: IT`); provato anche il proxy media contro lo stesso edge, e rifiuta anche le sue uscite — vedi (b) |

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
avrebbe richiesto un browser. La riproduzione non lo è, da questa rete: l'edge media rifiuta ogni
uscita che riusciamo a raggiungere, e le misure si annotano per intero perché correggono una lettura
precedente di questo rapporto.

| Rotta | Esito |
| --- | --- |
| la nostra uscita (IT) | 403, con il rifiuto che nomina il paese della richiesta |
| il pool del proxy media — le 116 uscite che tiene nelle regioni dei suoi hint (US, BR, IN) | 100 irraggiungibili, 16 rifiutate con 403 |
| tre uscite coreane da una lista pubblica | irraggiungibili |
| una quarta uscita coreana, su rete di hosting | **403, e il rifiuto nomina KR** |

È l'ultima riga a chiudere la lettura: l'edge rifiuta anche un'uscita dentro il paese della
piattaforma, quando quell'uscita sta su una rete di hosting — quindi il limite non è la geografia da
sola. Tre ulteriori allestimenti sono stati provati e nessuno porta lo stream: uno user agent da
browser, la pagina del player come `Referer` con il sito come `Origin`, e una richiesta range con
tutte le intestazioni di un browser. Gli hint di paese del pool erano scritti per l'edge della prima
sorgente dotoritv e non dicono nulla di questo.

Verdetto, secondo la regola di riproduzione: la corsia è **bloccata** sulla riproduzione, e questa è
l'opzione scelta. `nunoo` resta abilitata per navigazione, ricerca e feed delle novità — risponde
anonima alla domanda del giorno stesso, e lo fa ogni giorno — mentre `/v1/resolve` continua a
coniare l'indirizzo del momento del click che ha trovato, così il giorno in cui esisterà una rotta
che l'edge accetta (un'uscita residenziale nella regione della piattaforma fornita dall'operatore, o
un cambiamento sull'edge) la corsia riproduce senza toccare l'adapter. Non esiste alcun interruttore
di instradamento per sorgente: le sonde decidono per ogni corsia, così una rotta che risponde viene
usata appena esiste, e nulla viene proxato in silenzio. Ciò che questa corsia dimostra oggi è lista e risoluzione,
non riproduzione: il log di ricerca lo dice, e la correzione è del passo del router media.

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
- nessun header oltre allo user agent onesto, nessun cookie, nessuna sessione; GET condizionale
  attraverso il client condiviso, così i polling ripetuti rispondono `304`;
- un budget di polling di una richiesta per corsia di navigazione, più un numero limitato di
  consultazioni della pagina programma sulla corsia che la sorgente segna come nuova — la griglia
  porta solo il badge, e solo la pagina programma porta una data; una riga che la consultazione non
  ha raggiunto resta senza data;
- la ricerca è la rotta della sorgente stessa, chiesta con un GET, perché risponde al coreano in
  modo nativo — questa corsia risponde alla ricerca in live, a differenza della sorgente
  dotoritv;
- le date si prendono solo come la sorgente le stampa: giorni assoluti, letti come mezzanotte UTC,
  mai inventati.

## Punti decisionali che questo chiude

1. **Corsia di riproduzione:** la diretta è rifiutata e anche le uscite del proxy media lo sono,
   reti di hosting nel paese della piattaforma comprese. Il rifiuto è una politica di rete
   dell'edge, non un problema di sessione (il backend non tiene alcuna sessione per questa corsia),
   ed è riportato come bloccato secondo la regola di riproduzione, con l'opzione scelta in (b).
2. **Mai un nuovo account per questa corsia:** l'anonimato funziona dall'inizio alla fine.
3. **Nulla è cotto a tempo di build:** l'indirizzo media si legge dalla pagina embed al click; le
   pagine che i test analizzano si riproducono in codice, e il servizio non ne legge mai una.

## Stato della sessione

Questo rapporto e l'adapter che giustifica sono committati insieme
(`backend/krstream/adapters/nunoo.py`, test in `backend/tests/test_nunoo_adapter.py`):
parser esercitati solo sulle pagine generate in codice, catena rieseguita in live il 2026-12-01 — navigazione,
pagina programma, pagina embed e un indirizzo media al momento del click per l'episodio del giorno —
e riproduzione misurata contro ogni rotta che questa rete raggiunge, con l'esito e l'opzione scelta
in (b).
