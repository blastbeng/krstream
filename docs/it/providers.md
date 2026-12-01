# Registro di ricerca dei provider

Language: [English](../en/providers.md) · [한국어](../ko/providers.md) · [Italiano](providers.md)

krstream si alimenta da più di una sorgente, e l'elenco cresce attraverso il loop di ricerca, non a
memoria: ogni sessione controlla dei candidati, registra le prove ed esprime un verdetto —
implementare, o parcheggiare con una ragione. Al massimo un candidato viene promosso per sessione;
promuovere significa un adapter vero: modulo proprio, fixture, test e slot di polling proprio. I
candidati si nominano per piattaforma e ruolo, non per marchio; gli hostname qui sono i segnaposto
configurati, mai quelli reali.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## 2026-12-01 — la sessione dell'updater dell'add-on

Il lavoro di roadmap di questa sessione è lato client: l'add-on ora si aggiorna da solo all'avvio, dal
repository che questo progetto pubblica (vedi [L'add-on si aggiorna da solo all'avvio](self-update.md)).
Nessun candidato è stato promosso, quindi nessun adapter è stato costruito e la quota di un adapter per
sessione resta non usata; la tabella sotto è la fetta di ricerca delimitata, sondata dal vivo dalla
nostra rete oggi.

Candidati verificati in questa sessione:

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| Catalogo VOD gratuito di un'emittente (episodi pubblicati dall'emittente stessa) | Sondato dal vivo dalla nostra rete: la pagina VOD gratuita risponde `200 text/html` (~10 KB) ma è una shell Next.js — il `__NEXT_DATA__` incorporato è di 992 byte, non contiene catalogo, e l'HTML servito non ha alcun indirizzo `.m3u8`/`.mp4` | **Parcheggiato** — nulla da analizzare in codice e nessun indirizzo senza browser nella risposta così com'è servita; promuoverlo richiede l'API di catalogo che la pagina chiama dopo l'idratazione, che questa fetta non ha individuato |
| Corsia drama coreano di una piattaforma panasiatica (piattaforma app-first) | `302` a un client semplice dalla nostra rete, zero byte serviti | **Parcheggiato** — gate di registrazione/app; nessun elenco anonimo e nessun resolver proprio |
| Famiglia di rotte player/on-air di un'emittente | Due rotte provate: il percorso player sul dominio principale risponde `404`, la radice on-air risponde `302` con corpo vuoto | **Parcheggiato** — porta con sé il motivo del gate regionale già registrato; oggi non è emersa alcuna rotta senza browser |
| Una seconda istanza pubblica della piattaforma della prima sorgente primaria (gemello della famiglia di istanze) | Non ri-sondato: l'ultima ricerca di gemelli non ha fatto emergere una seconda istanza pubblica e non è comparso nulla di nuovo | **Parcheggiato** — riportato, motivo invariato; un secondo base URL vivo sul modulo `primary` è più di una fetta di sessione |

Lo stack è stato ri-verificato dal vivo, perché è la stessa macchina con cui parla l'add-on: `/v1/health`
è verde con tre adapter attivi (`primary`, `primary_b`, `secondary`), ognuno con un `last_ok_at` nella
fascia di polling di oggi e tutti i breaker chiusi; 1543 elementi e 446 serie nell'unico file SQLite; il
media router attivo con pool 240 e nulla bandito. `/v1/new` sulle ultime 24 ore risponde 40 righe — 35
per la prima primaria, 5 per la seconda, 0 per `secondary`, che è il ritardo previsto per quella corsia e
non un guasto. Il resolve è stato rieseguito sulla riga più recente di ciascuna primaria: la prima
restituisce l'indirizzo media del servizio stesso, e un client semplice che manda il token riceve `200`
con un manifest HLS reale (280 byte letti); la seconda restituisce il suo indirizzo al click attraverso
il media router, il cui prelievo di byte risponde `502` — bloccata come registra
[il suo spike report](spike-provider-b.md), invariata oggi. `secondary` non è stata risolta in questa
sessione; il suo feed non aveva righe nella finestra.

## 2026-12-01 — la sessione della documentazione approfondita

Passo 12 della roadmap: tutorial in inglese, coreano e italiano — installare dallo zip, i titoli coreani
sullo schermo, la riproduzione attraverso il servizio — più una riga di risoluzione dei problemi
sull'indirizzo media del servizio stesso. Nessun candidato è stato promosso in questa sessione, quindi
nessun adapter è stato costruito; questa voce registra cosa il slice di ricerca ha controllato dall'host
Docker, e distingue i verdetti portati avanti dalle prove raccolte oggi.

Candidati controllati in questa sessione:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Una seconda istanza pubblica della piattaforma della prima primaria (candidato istanza-famiglia) | La ricerca del gemello è corsa in live dall'host Docker oggi e non ha trovato nessuna seconda istanza pubblica: le liste di istanze che rispondono, a un client semplice rispondono vuote o non rispondono | **Parcheggiato** — portato avanti; non c'è nulla da sondare finché un'istanza non si presenta, e la ragione della sessione precedente resta (un secondo base URL live sul modulo `primary` è più della fetta di una sessione) |
| Canali ufficiali di emittenti/studi che pubblicano gli episodi da sé | Sondato in live oggi: ogni rotta della corsia di distribuzione risponde `302` — il cancello regionale di registrazione, dalla nostra uscita | **Parcheggiato** — portato avanti; un client HTTP semplice non supera il cancello, quindi il test «risolvibile in codice, senza browser» fallisce ancora per il backend |
| Un catalogo di contenuti coreani mantenuto dalla comunità, nuovo per questo registro | Sondato in live oggi: `HTTP 500` a un client semplice dall'host Docker — non raggiungibile per il backend, così com'è | **Parcheggiato** — oggi fallisce «risolvibile in codice, senza browser» e resta di soli metadati: nessun resolver proprio, nessuno slot di polling |
| Il frontend della famiglia della seconda primaria e la sua catena (riverifica) | Riverificato in live oggi: root del frontend `302` → corsia di navigazione `200` (41 KB serviti), pagina programma `200`; l'host di backend della piattaforma risponde a un client anonimo e stampa l'indirizzo media lato server — il campo nomina un indirizzo hls, e il commento dell'embed stesso dice che in realtà l'ottanta per cento è MP4 — mentre il CDN pull risponde `403` dalla nostra uscita e ffmpeg rifiuta | **Coperto** — una piattaforma, un adapter; lo stato di riproduzione bloccata è invariato, come riporta il suo report di spike |

La macchina è stata ricontrollata per quanto riguarda la salute — il codice condiviso non è stato
toccato. `/v1/health` è verde con tre adapter abilitati su slot di polling scaglionati. `/v1/new`
sulle ultime 24 ore risponde 35 righe per la prima primaria e 2 per la seconda (timbrate entrambe oggi
secondo la regola a granularità di giorno); `secondary` risponde 0, la sua riga più nuova è di ~17 ore
fa, coerente con il ritardo committato per quella corsia, quindi nessuna azione. Resolve sulle righe
più nuove: la prima primaria restituisce l'indirizzo media del servizio stesso, che risponde `200` a un
client semplice quando gli mandi il token (il proxy copre quella corsia); la seconda primaria restituisce
un indirizzo al click la cui lettura di byte `502` — nessuna rotta raggiunge l'edge, bloccata come
rapportato; `secondary` risponde `501` con la sua ragione registrata. Il container non porta nessuna
directory di fixture — solo il suo volume nome — quindi tutto quanto sopra è stato parsato in live,
ed è tutto il senso del test di accettazione 8.

Screenshot: l'asset nostro esistente resta, verificato pulito in questa sessione. Un capture nuovo della
nostra UI vuole una mano al pannello frontale del box — JSON-RPC sa fare lo screenshot ma non sa
camminare per la GUI fino all'add-on — e un capture sintetico sarebbe peggio di niente.

## 2026-12-01 — la sessione della seconda sorgente primaria

Passo 9 della roadmap: la seconda sorgente primaria — il frontend rotante di una piattaforma
comunitaria coreana — ha avuto il suo spike e il suo adapter. La catena completa, le tre risposte
dello spike e le fixture sono nel [rapporto di spike](spike-provider-b.md); questa voce registra solo
la fetta di ricerca attorno ad esso.

**Promossa e implementata (quella di questa sessione):** la seconda sorgente primaria stessa, come
pianificato. Il suo adapter (`primary_b`) legge in live corsie di navigazione, pagine programma,
embed del player e ricerca su HTTP semplice, e risolve l'indirizzo media dalla pagina embed al click.
La riproduzione è **bloccata** su questa rete ed è riportata come tale: il CDN pull della piattaforma
rifiuta la nostra uscita, le uscite del pool del proxy media sono rifiutate nelle regioni dei suoi
hint, un'uscita coreana su rete di hosting è rifiutata anch'essa (il rifiuto nomina il paese, KR), e
tre allestimenti di intestazioni non cambiano nulla. L'opzione scelta è scritta nella sezione (b) del
rapporto di spike: la corsia resta abilitata per navigazione, ricerca e feed delle novità,
`/v1/resolve` continua a coniare l'indirizzo al click, e la correzione è del passo del router media.
Fixture ripulite committate:
[`fixtures/primary_b/2026-12-01/`](https://github.com/blastbeng/krstream/tree/main/fixtures/primary_b/2026-12-01).

Candidati controllati in questa sessione:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| L'host di backend della piattaforma della seconda primaria, trattato come sorgente a sé (gemello di piattaforma) | È già il passo 3 della catena che l'adapter percorre: risponde a un client HTTP anonimo e stampa l'indirizzo media lato server. Una "sorgente" la cui lista si raggiunge solo attraverso una pagina programma è lo stesso database dietro i frontend rotanti | **Coperta** — una piattaforma, un adapter; il base URL di qualunque frontend della famiglia è configurazione, non un nuovo modulo |
| Un frontend rotante fratello della famiglia della seconda primaria (candidato famiglia-mirror) | La famiglia ruota spesso il dominio del frontend; il base URL dell'adapter è configurazione a runtime per progettazione, quindi qualunque frontend della famiglia che è su serve le stesse rotte e la stessa catena. Riverificato in live il 2026-12-01: griglia 200, pagina programma 200, embed che stampa l'indirizzo, edge media 403 dalla nostra uscita (fixture) | **Coperto** — unirsi a questa famiglia significa cambiare il base URL configurato, non aggiungere un adapter; non matura uno slot di polling separato |
| Un'altra istanza pubblica della piattaforma della prima primaria (candidato istanza-famiglia) | Stessa piattaforma della prima sorgente primaria, quindi la stessa forma di richiesta: griglie di categorie renderizzate dal server, una pagina player che stampa l'indirizzo media, e la stessa politica CDN sul media edge. Nulla è stato sondato in questa sessione oltre a ciò che lo spike della prima primaria aveva già registrato | **Parcheggiato** — promuovere significherebbe un secondo base URL live sul modulo `primary` (uno slot di registro e una decisione di budget di polling per la regola per-adapter), che è più della fetta-di-un-adapter di questa sessione; prossima sessione |
| Canali ufficiali di emittenti/studi che pubblicano gli episodi da sé | Pubblicano in una grande piattaforma video cui il backend non può soddisfare senza browser o senza stack DRM: non esiste un resolver browser-free per il backend, e il DRM resta client-side. Il box esegue già l'add-on di quella piattaforma per questi canali | **Parcheggiato** — fallisce il test «risolvibile in codice, senza browser» per il backend; la corsia resta servita sul box dall'add-on della piattaforma |
| Cataloghi e indici di contenuti coreani mantenuti dalla comunità | Rispondono ad anonimi e si parsano in codice, ma sono cataloghi: puntano a player che non controllano, quindi non c'è un URL di stream che il backend possa risolvere al click; una corsia così esiste già nel registro come `secondary`, e quello slot se l'è guadagnato con un resolver vero | **Parcheggiato** — nessun percorso di riproduzione browser-free proprio; i sorgenti di soli metadati non maturano uno slot di polling |

Nessun altro candidato è stato promosso in questa sessione, quindi nulla d'altro è stato costruito:
la seconda sorgente primaria è l'adapter di questa sessione, e il resto della tabella è parcheggiato
con la ragione dichiarata, come dicono le regole del loop.

## Come si legge questo registro

- la voce più recente per prima; le voci sono datate per sessione;
- ogni affermazione ha bisogno di prove committate insieme a essa — una fixture, una risposta di
  sondo, una rotta che ha risposto;
- **implementare** significa: rapporto di spike → modulo adapter → fixture → test dei parser → prove
  di accettazione 3, 4 e 8 eseguite;
- **parcheggiato** dice perché il candidato non può passare com'è, o cosa servirebbe;
- un base URL è sempre configurazione a runtime; il registro nomina piattaforme e ruoli, la macchina
  tiene gli hostname.
