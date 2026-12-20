# Registro delle sorgenti dei provider

Language: [English](../en/providers.md) · [한국어](../ko/providers.md) · [Italiano](providers.md)

L'insieme delle sorgenti è chiuso a cinque: i due primari e i tre secondari, nell'ordine che il
contratto fissa. Non c'è nessun loop di scoperta e nessuna lista di candidati da far crescere: una
voce datata qui sotto è una nuova esecuzione dello spike per una di quelle cinque, e le voci più
vecchie sono il registro storico di come l'insieme è stato scelto. Una sorgente viene promossa solo
quando risponde con elenco, metadati e una via di riproduzione da questa rete al livello che il
contratto definisce; una sorgente che non ci riesce viene riportata con le sue prove e resta
disabilitata. Le voci nominano una sorgente per piattaforma e ruolo, non per marchio; gli hostname
qui sono i segnaposto configurati, mai quelli reali.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## Stato attuale (2026-12-20)

Tutti e cinque gli adapter sono abilitati nell'insieme predefinito: `dotoritv` e `nunoo` (primari),
e `dramacool`, `viki` e `kiwidisk` (secondari). Le voci datate qui sotto sono il registro storico e
restano come scritte; dove un verdetto più vecchio dice diversamente, questo riepilogo è la verità
attuale:

- `dotoritv` — primario abilitato; catalogo, metadati e riproduzione attraverso la scala.
- `nunoo` — primario abilitato; catalogo, metadati e riproduzione attraverso la scala.
- `dramacool` — secondario abilitato; categorie, browse, ricerca, metadati e riproduzione HLS
  attraverso la scala.
- `kiwidisk` — abilitato come indicizzatore live del catalogo (categorie, browse, ricerca,
  descrizione, locandina); la riproduzione è bloccata dal cancello di login a pagamento della
  sorgente e `POST /v1/resolve` risponde 501 nominando quel blocco. Non è uno stub disabilitato.
- `viki` — abilitato per browse, ricerca, feed novità e per la riproduzione di qualsiasi stream non
  protetto che pubblica; gli stream DRM protetti sono rifiutati con il messaggio progettato perché
  l'indirizzo della licenza è emesso solo a un client app firmato. Non è disabilitato sul box e la
  riproduzione dei titoli non protetti non è fuori da questo progetto.

## 2026-12-19 — la corsia del catalogo comunitario ha risposto con elenco, metadati e una catena di riproduzione

La corsia del catalogo comunitario (`dramacool`) è stata sottoposta a un nuovo spike da zero prima del suo
passo. La famiglia ruota i front, e la query del finder nomina il front live corrente: un sito WordPress con
una radice REST. Misurato dal vivo dal Docker host:

| Letto dalla sorgente | Prova |
| --- | --- |
| Categorie | `GET /wp-json/wp/v2/categories?per_page=100` risponde con una lista JSON (termini di primo livello e conteggi); ogni categoria utilizzabile elenca i propri post attraverso `/wp-json/wp/v2/posts?categories=<id>&per_page=40` |
| Elenchi | ogni post è un episodio: `slug`, `link`, `date_gmt` (UTC), `categories`, `title.rendered`; il `Episode N` in coda al titolo separa serie e numero episodio |
| Sinossi e locandina | la pagina di dettaglio serie `/drama-detail/<series-slug>/` stampa la sinossi dopo `Description:` dentro `div.info` e porta la locandina in `og:image` / nell'immagine di copertina; l'URL della locandina è risolto assoluto sul front live |
| Ricerca | `GET /wp-json/wp/v2/posts?search=<query>&per_page=20` risponde con post episodio; l'adapter apre, dentro un budget limitato, le prime poche serie distinte per locandina e sinossi |
| Player | pagina episodio → iframe del player; l'iframe risponde `403` senza Referer e `200` con quello nominato dalla sorgente, portando il JSON `player-payload` con `sourceUrl`; l'endpoint della sorgente risponde con JSON `status: ok` + `source` HLS + `tracks` dei sottotitoli, oppure un `503` ritentabile ("source may be busy"). L'host dei media (playlist, playlist figlie, segmenti e sottotitoli) rifiuta le richieste senza Referer e riproduce con l'origine o l'embed Referer della sorgente |
| Prova di riproduzione live | ffmpeg sul Docker host ha riprodotto la playlist HLS per 10 s con il Referer dell'embed e uno UA da browser; senza Referer l'host dei media risponde `403` |
| Variabilità | dei 14 episodi recenti campionati dalla home, 6 hanno risposto `status: ok` e 8 il `503` ritentabile; l'adapter riprova qualche volta prima di segnalare l'episodio non disponibile |

Verdetto di riproduzione: la catena si risolve senza browser dal Docker host e lo stream si riproduce
attraverso la scala quando la condizione di Referer della sorgente è soddisfatta (e attraverso i gradini
relay/proxy/VPN quando l'host dei media rifiuta). `POST /v1/resolve` risponde con l'URL HLS e il Referer
richiesto più le tracce dei sottotitoli della sorgente; ogni tratta porta il Referer che la sorgente stessa ha
nominato.

Verdetto: **abilitata nell'insieme predefinito** — categorie, browse, ricerca, descrizione e URL della
locandina live sul box; i suoi test usano solo letterali inline.

## 2026-12-17 — kiwidisk ha risposto con un catalogo live, e il suo player ha dichiarato il proprio cancello

Il secondario di secondo livello (`kiwidisk`) è stato sottoposto a spike da zero prima che il suo
adapter lasciasse lo stato di stub. Il front pubblico reindirizza all'host www, e quell'host serve a
un semplice client anonimo un catalogo coreano completo. Misurato dal vivo:

| Letto dalla sorgente | Prova |
| --- | --- |
| Navigazione dei contenuti | sottomenu TV e film renderizzati dal server su `/content/today`; le sezioni che il sito collega diventano le categorie dell'adapter senza nulla di hardcoded |
| Browse e ricerca | schede in `#content_list` / `#content_rank` con titolo, marcatore episodio, data e URL della locandina; `/content/search?k=C&q=…` risponde dal vivo a una query coreana |
| Sinossi | stampata sulla pagina di visualizzazione dentro `intro-content` (fallback `dd.intro`), estratta invariata come descrizione (§9.2a.1) |
| Locandina | URL dell'immagine della sorgente (`club.kiwidisk.com/amigo/thumb/…` o `/popular/upload/…`), risolto assoluto e passato a Kodi così com'è; un semplice client HTTP l'ha scaricata senza Referer né cookie: hotlinkabile (§9.2a.2). Le icone delle emittenti non sono artwork e vengono saltate |
| Player | aperto con una POST a `/content/downplay_check`; in anonimo risponde `{"code":-2,"msg":"로그인이 필요합니다."}` — login richiesto. Una risposta di paywall (`code` 0) e un indirizzo media rilasciato solo con una seconda POST (`/content/kiwitv_data` con `post_key`) dentro una sessione autenticata a pagamento |

Verdetto sulla riproduzione: l'indirizzo media esiste solo dietro il tier a pagamento con login della
sorgente e una chiamata POST di sessione. Un relay, un proxy o la VPN nel container cambiano da dove
arriva una richiesta, non se la sorgente ha emesso una sessione, e questo adapter emette solo GET;
quindi la scala non ha un gradino per fabbricare un URL che la sorgente non ha rilasciato.
`POST /v1/resolve` risponde perciò 501 nominando il blocco login/a pagamento, con queste prove,
esattamente come §0B.4/§18 consente quando un abbonamento a pagamento è l'unica via.

Verdetto: **attivo come indicizzatore live del catalogo** — categorie, browse, ricerca, descrizione e
URL della locandina dal vivo sul box — con la riproduzione riportata bloccata dal cancello della
sorgente stessa, mai finta e mai disattivata in silenzio. Rilanciare questa voce quando è disponibile
un account a pagamento dell'operatore o la sorgente cambia il proprio cancello di riproduzione.

## 2026-12-15 — la corsia di consultazione ha interrogato il player della sorgente, e lo stream ha detto cosa lo protegge

La corsia con un'API canonica propria (`viki`) è tornata alla sorgente per l'unica domanda che il suo
passo aveva lasciato aperta: cosa si riproduce davvero. La pagina player che il provider pubblica per un
episodio (`/videos/<id>`) incorpora nella sua `queue` lo stream che riprodurrebbe, con le sequenze JSON
protette, e le tracce di sottotitoli che porta con sé (la pagina campionata ne offriva in arabo, tedesco,
inglese, spagnolo, francese, hindi, indonesiano e italiano tra le altre). Leggere quella pagina è una
richiesta della stessa forma che il resto della corsia fa, e l'adapter ora risolve attraverso di essa sul
percorso che ogni altra corsia segue.

| Lettura della sorgente | Prova |
| --- | --- |
| Il master HLS | `200` a un client semplice con uno User-Agent onesto e il Referer della pagina; la sua variante porta `#EXT-X-KEY:METHOD=SAMPLE-AES` con `KEYFORMAT="com.apple.streamingkeydelivery"` — FairPlay, e nessuna resa in chiaro su cui ripiegare |
| Il manifest DASH dello stesso provider | il suo `ContentProtection` nomina sia `urn:uuid:9a04f079-…` (PlayReady) sia `urn:uuid:edef8ba9-…` (Widevine) |
| I segmenti | `encv`/`senc` presenti e i primi byte decodificano a rumore: cifrati, senza una via in chiaro senza la chiave |
| L'indirizzo della licenza | risponde solo a una richiesta firmata con la coppia del client **app** del provider; la coppia del client web viene rifiutata (`invalid signature`, `vcode` 8003), e il segreto dell'app non compare su nessuna pagina raggiungibile da un browser (21 frammenti di script letti) |

Quindi la scala non ha dove salire. Un proxy, un relay o la VPN cambiano l'indirizzo da cui si scarica
uno stream, mai se una firma possa essere prodotta, e questo servizio non tiene chiavi, non ne chiede e
non decifra nulla (§10.3, §13.2b.4). L'adapter legge la pagina, risponde lo stream quando la sorgente
non lo protegge affatto, e altrimenti rifiuta nominando la protezione; l'add-on trasforma quel rifiuto
in un messaggio previsto invece di un `501` grezzo.

Verdetto: **attiva per navigazione, ricerca e feed novità, e per ogni stream che può onestamente
portare.** Gli elementi protetti sono il caso che §14.3 consente, registrato qui con le sue prove
invece che presentato come riproducibile. Rilanciare questa voce se la sorgente pubblicherà una via di
licenza che un browser può portare.

## 2026-12-09 (seconda passata) — il gate ha trovato che la famiglia si era spostata, e il finder l'ha seguita

Ricontrollo del PRIMARY GATE sul box. Il primo primario è rimasto verde nella stessa passata (il suo
clic ha ricevuto come prima rotta un relay-through-proxy e ha riprodotto 30 s). Il secondo è andato
rosso: `/v1/news` non portava righe per lui, `/v1/sources` nominava ancora il front provato
all'inizio della sessione e `/v1/resolve` rispondeva "the page carries no player embed".

La causa era una rotazione, non un blocco. Il vecchio front risponde a ogni percorso con un `301`
verso il dominio che la famiglia serve oggi, pagine di programma comprese, quindi una pagina di
programma arrivava come la home del nuovo dominio. La prova della pagina cercava il marker della
piattaforma nel corpo letto — che era la griglia del *nuovo* host — e quindi provava di nuovo il
vecchio front e lo teneva fresco per sei ore.

Ora la prova della pagina legge l'indirizzo da cui la risposta è arrivata davvero, e una sonda che
atterra su un altro host che porta il marker viene provata e tenuta come sorgente. Ogni pagina che
un adapter legge è anche un rapporto su dove vive la sorgente: un front che inoltra una pagina fa
sì che il finder provi l'host che ha risposto, e lo stesso percorso viene letto lì una volta, così
il poll, la navigazione e il clic seguono il trasferimento dentro la richiesta. Verificato dal vivo
dall'host di sviluppo: la pagina di programma sul nuovo dominio risponde HTTP `200` con il suo
player embed. Un redirect verso un estraneo (un dominio di consenso o pubblicitario) non porta il
marker, non viene adottato e lascia la corsia sul suo front.

## 2026-12-09 — la sessione in cui il nostro orologio ha smesso di condannare la rotta

Ricontrollo del gate primario, e gate rosso corretto alla sua causa. Sul box dotoritv non aveva
nessun gradino funzionante: il clic rispondeva con undici metodi (otto relay-proxy del pool, tre
relay-VPN) e ognuno restituiva `502`, mentre il pool teneva un indirizzo con trentadue successi
contro `e6.dotoritv.com`. Era stato bandito per host, due volte, dalla nostra stessa sonda al clic.
Gli indirizzi che trasportano i media di questa sorgente impiegano 7,9 s e 9,9 s al primo byte del
master e della variante (misurati attraverso il container), e il timeout di sei secondi della sonda
aveva contato ognuno come uno strike. Un timeout ora è un tentativo, mai un verdetto; solo un
rifiuto, un reset o un nome che non risolve contano contro la rotta, e il budget del passaggio è di
dodici secondi perché un proxy gratuito lento ma funzionante venga dimostrato invece che scartato.
Lo stesso proxy ha poi riprodotto lo stream (master `200` in 7,9 s, variante `200` in 9,9 s, primo
segmento 944 888 B a 165 kB/s), direttamente dal container.

## 2026-12-04 — la corsia di catalogo comunitario elenca di nuovo, e il suo player non ha sorgente

La corsia di catalogo comunitario già nell'albero (`dramacool`) è stata rimisurata dal Docker host
prima del suo passo. È una nuova esecuzione della corsia stessa, non un nuovo candidato.

| Sorgente (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| La corsia di catalogo comunitario già nell'albero (`dramacool`) | I front della famiglia hanno risposto in tre forme: gusci identici per ogni percorso, domini parcheggiati dietro la catena di redirect di un mirror, e un indice informativo le cui pagine episodio non portano alcun anchor media. Un front live della famiglia è stato raggiunto attraverso la catena di redirect di un mirror noto e serve davvero il catalogo: home page da 126 KB con 36 card, pagine `/drama-detail/…` con link episodio (`/video-watch/…-episode-N`), un URL poster assoluto e una descrizione generica "Watch …". Il player è un iframe sullo stesso host `/streaming.php?id=<n>`; per tre serie campionate ha risposto HTTP 200 con `No source found` e `{"success": false, "error": "… sslv3 alert handshake failure"}`, perché il server del sito riporta un fallimento di handshake TLS verso il proprio upstream. | **Resta parcheggiata** — il browse è vivo, ma la riproduzione è rotta alla sorgente per ogni episodio campionato, e attivare una corsia il cui player non risponde con una sorgente metterebbe una voce di menu senza nulla dietro (§21.3). Rieseguire quando il suo player risponde con una sorgente. |

## 2026-12-03 (nono passaggio) — la lista dell'operatore, e cosa si poteva attivare davvero

L'operatore ha chiesto che le due corsie secondarie e lo stub a pagamento girassero accanto ai due
primari. Ognuna è stata rimisurata dal Docker host prima di cambiare il default, e solo ciò che
rispondeva è stato attivato.

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| La corsia browse/ricerca con un'API canonica propria (`viki`) | L'API risponde a un elenco firmato di un client semplice. L'identificativo client non viene più dal host: il client web pubblico del provider lo nomina, la corsia prova ogni candidato con una richiesta reale e mette in cache quello accettato con provenienza e TTL. Un elenco live di drama coreani ha restituito 39 righe, e una query in coreano ha risposto con una lista vuota onesta invece che con un errore. | **Attiva per impostazione predefinita** — solo browse, ricerca e feed novità; la riproduzione dei suoi titoli resta fuori da questo progetto, come il contratto registra per questa corsia. |
| La corsia di catalogo comunitario già nell'albero (`dramacool`) | Le query del finder su quattro motori pubblici restituiscono i vecchi domini della piattaforma, che oggi o falliscono (404 sulla corsia coreana) o rispondono come un guscio senza markup delle card, più cloni i cui link episodio sono slug piatti invece delle pagine serie che questo parser legge. Un host serve ancora il markup, ma nessuna ricerca pubblica lo restituisce, e un host scritto nel codice sarebbe configurazione di un front che ruota. | **Resta parcheggiata** — una corsia che il finder non riesce a indirizzare non può fare polling; nominarla la registra disabilitata e non invia richieste. |
| Lo stub della piattaforma a pagamento (`kiwidisk`) | Niente da interrogare: un tier mensile a pagamento, due nomi di credenziali sul host e nessun account dietro. | **Resta uno stub disabilitato** — invariato dal passo 11. |

Nessun candidato di ricerca è stato promosso, quindi lo slot da un adapter di questa sessione è
rimasto inutilizzato.

## 2026-12-03 (ottavo passaggio) — il catalogo JSON apre il suo player, e lo richiude

Il candidato parcheggiato al settimo passaggio è stato riprovato: i parametri che il suo player calcola
sono stati individuati nel bundle pubblico del client della sorgente, reimplementati e provati con
richieste reali dal Docker host.

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| Un catalogo drama pan-asiatico con una API JSON pubblica (la corsia del catalogo JSON) | Le rotte di elenco, dettaglio, ricerca ed episodio rispondono `200` a un client anonimo semplice (13.283 titoli nell'elenco, il filtro coreano ne restituisce 2.737). La chiave calcolata della rotta episodio è stata ricavata dal bundle pubblico e accettata: la risposta porta un indirizzo HLS reale, e `ffprobe` ha letto una durata di 51 minuti direttamente da questa rete, senza proxy. Ma la sorgente limita la maggior parte degli episodi: di 17 episodi di una serie coreana, 5 hanno risposto `200` e 12 `403`; un controllo su quattro paesi ha dato la stessa mescolanza. Solo una frazione di ciò che la corsia elenca è riproducibile in anonimo, il resto richiede un account. | **Parcheggiato** — una corsia che elenca ciò che non può riprodurre è lavoro incompiuto (§18). La navigazione è gratuita e provata; la riproduzione è un tiro di dado per episodio. Promuovere solo se compare una rotta gratuita provata per gli episodi elencati. |

Nessun candidato è stato promosso, quindi la fetta di un adattatore per questa sessione è rimasta
inutilizzata.

## 2026-12-03 (settimo passaggio) — un catalogo JSON al gate del token, e una rotazione colta dal vivo

Verificato dal vivo dal host Docker con un normale client HTTP, senza browser e senza account.

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| Un catalogo drama pan-asiatico che espone un'API JSON pubblica (la corsia catalogo JSON) | La rotta di elenco risponde `200` in JSON: 13.283 titoli e i filtri per paese/tipo che il sito usa; una rotta di dettaglio risponde `200` con gli id degli episodi. La rotta degli episodi esiste ma risponde `403` dal nostro exit finché il client della pagina non invia parametri che calcola lui (`kkey`, `time`, `ts`); il meccanismo è nel bundle client pubblico. | **Parcheggiato in attesa di uno spike di riproduzione** — browse, ricerca ed elenchi episodi sono browser-free, ma nessun indirizzo di stream è ancora disponibile senza i parametri calcolati dal client. Secondo §13 il meccanismo può essere ri-derivato e provato a runtime con una richiesta reale; un candidato non viene promosso sulla sola evidenza del browse. |
| Un VOD pan-regionale di un broadcaster coreano ad-supported (la corsia catalogo gratuito) | La rotta home finisce su un gate regionale di iscrizione prima di ogni elenco. | **Parcheggiato** — il gate precede ogni elenco |
| Un catalogo globale film/drama ad-supported (la corsia film gratuiti) | La rotta home risponde `200` ma è una shell di consenso/regione senza alcun anchor di programma o media. | **Parcheggiato** — gate di regione e consenso; l'elenco esiste solo dopo lo script della pagina |
| Il portale VOD gratuito di un broadcaster coreano | Nessuna risposta dal nostro exit (connessione fallita). | **Parcheggiato** — irraggiungibile |
| I fronti delle due primarie (il core committato, non un candidato) | `nooo42.tv` risponde `200` solo redirigendo a un altro fronte della stessa famiglia, che il finder aveva già risolto e pollato; `dotoritv.com` risponde `200` invariato. | **Riportato** — rotazione osservata e già assorbita dal finder |

Nessun candidato è stato promosso, quindi lo slot singolo di adapter di questa sessione è rimasto
inutilizzato; il catalogo JSON è il prossimo slot se il suo spike di riproduzione risponde sì.

## 2026-12-03 (sesto passaggio) — le corsie ad-supported si fermano al gate

Questo passaggio ha sondato le corsie che le risposte di ricerca indicano per il contenuto coreano.
Verificato dal vivo dal Docker host con un client HTTP semplice, senza browser e senza account.

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Un VOD di un'emittente coreana pan-regionale ad-supported (la corsia del catalogo gratuito) | La rotta home risponde `200` con 1,3 MB, ma la catena di redirect finisce su un gate di registrazione e regione; la pagina non porta né un'ancora di programma né un indirizzo media di alcun tipo. | **Parcheggiato** — il gate viene prima di qualsiasi elenco, e dietro non c'è nulla di renderizzato dal server |
| Un catalogo globale di streaming ad-supported (la corsia film/drama gratuita) | La rotta di categoria risponde `200` ma si risolve in un gate di consenso e regione e serve una shell da 2,8 KB: nessuna ancora di programma, nessun indirizzo media. | **Parcheggiato** — gate di regione e consenso, e l'elenco esiste solo dopo che gira lo script della pagina |
| I fronti dei due primari (il nucleo stabilito, non un candidato) | Entrambi rispondono e fanno polling dopo il deploy della release; nessun cambio di indirizzo oggi. | **Riportato** — invariato |

Nessun candidato è stato promosso, quindi lo slot da un adapter resta inutilizzato e nessun generatore
di pagine è cambiato. La corsia dei canali live resta esattamente come l'ha registrata il quinto
passaggio: un elenco senza una rotta media che si apra dalla nostra uscita.

## 2026-12-02 (quinto passaggio) — il finder stesso, e una corsia che elenca ma non riproduce

Questo passaggio ha speso la sua fetta sulla rotta di scoperta, perché l'audit l'ha trovata il vero
blocco: i due primari sono il nucleo fisso, e `dotoritv.com` aveva perso l'indirizzo dopo un fetch
fallito mentre ogni endpoint di ricerca interrogabile senza chiave rifiutava o non serviva. Sondato
dal vivo dal Docker host con un client semplice, senza browser.

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| L'indice pubblico comunitario dei canali lineari dal vivo (la corsia live-channels, in carico dal terzo passaggio) | La sua API JSON risponde `200` a un client semplice oggi: **311 canali coreani** e **89 indirizzi di flusso**, con la lista viva delle categorie (animazione, business, cucina, cultura, documentari, educazione, intrattenimento, generalisti, bambini, legislativo…). Ma **0 su 12** indirizzi di flusso si sono aperti con `ffprobe` dalla nostra uscita (HLS e HTTP semplice). | **Riportato, non promosso** — la lista non richiede un browser, la rotta media non c'è: il motore continua a cercare un indirizzo che riproduca, e l'adapter non si scrive su una lista sola (§4, §18) |
| La rotta di ricerca da cui dipende il finder (una piattaforma, non una sorgente) | Brave risponde `200` a una singola richiesta onesta dalla nostra uscita e `429` a una raffica; Bing risponde con shell di redirect che il finder non decodifica nella corsia; Naver risponde senza il frontend; Mojeek risponde `403`. | **Riportato** — un motore che rifiuta non è prova che una sorgente si sia spostata, e il finder ora ritira un indirizzo invece di cancellarlo, riprovandolo con una richiesta viva alla pagina prima di ogni ricerca |
| Piattaforme VOD ufficiali delle emittenti | In carico: elenco e indirizzo media sono composti dallo script della pagina. | **Rifiutato** — richiede un browser nel backend (§4) |
| Indici comunitari di metadati / la corsia drama-index | In carico: solo metadati, e `403` come nei passaggi precedenti. | **Parcheggiato** — in carico |

Nessun adapter è stato scritto: il candidato promosso al terzo passaggio è bloccato alla riproduzione
oggi, quindi resta lo slot successivo solo quando si trova una rotta che riproduce, e il passaggio è
andato a tenere indirizzabili i due primari.

## 2026-12-02 (quarto passaggio) — cosa ha trovato la verifica di riproduzione ai media edge

Questo passaggio ha dedicato la sua parte alla riproduzione dei primari invece che a un nuovo
candidato; l'audit e le modifiche al codice sono in `CHANGELOG.md` (0.25.1–0.25.5) e nella memoria del
progetto. Verificato dal vivo dall'host Docker e dal box Kodi, con client HTTP semplici e `ffprobe`,
senza browser.

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| I media edge dei due primari (non un candidato: il nucleo stabilito) | L'host media di `dotoritv.com` risponde **403** a un client semplice e a `ffprobe` dalla nostra uscita, sia in `https` sia in `http`; il media della famiglia nunoo sta su una CDN che risponde **403** allo stesso client con e senza referer. Una sonda su 60 indirizzi del pool ha consegnato **0 su 60** un range di 256 KB, e proxy che la sonda al clic aveva provato pochi secondi prima erano già morti quando il player li ha chiesti. | **Riportato, non parcheggiato** — le sorgenti elencano, analizzano e risolvono; la riproduzione dipende da rotte di terzi che in questa data erano inaffidabili. Il motore ora prova una rotta su **128 KB** di media reale e il servizio del player sostituisce una rotta che affama o non parte mai, quindi appena una rotta porta lo stream la riproduzione tiene. **Corretto il 2026-12-03:** il rifiuto di nunoo era la lista di referer ammessi dell'edge, non la geografia — lo stesso edge serve il file (`200 video/mp4`) a una richiesta il cui referer è la sua origine, e `ffmpeg` ne ha riprodotto 30 s in diretta, senza proxy. Evidenza in `spike-nunoo.md` (b). |
| Un indice di canali live appena promosso (dal terzo passaggio) | Riportato: resta l'unico candidato che ha superato il suo spike. | **Slot della prossima sessione** — un adapter per sessione. |
| Le piattaforme VOD dei broadcaster ufficiali | Riportato: elenco e indirizzo media sono derivati da script della pagina. | **Respinto** — richiede un browser nel backend (§4). |

Nessun adapter è stato scritto in questo passaggio: un candidato che fallisce il suo spike non viene
mai costruito, e il media edge bloccato dei primari è un fatto tecnico da riportare, non una ragione
per retrocederli.

## 2026-12-02 (terzo passaggio) — un indice di canali live e il gate che ci tiene onesti

Il lavoro di audit di questa sessione è in `CHANGELOG.md` (0.24.0) e nella memoria del progetto;
questo passaggio è quello di ricerca. Verificato dal vivo sull'host Docker con un client HTTP semplice
e `ffprobe`, senza browser.

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| Un indice pubblico di canali lineari live mantenuto dalla comunità (la corsia dei canali live) | La sua API JSON risponde `200` a un client semplice: 311 canali coreani e 89 voci di stream, ciascuna con `url`, `user_agent`, `referrer`, `quality` e un tag di categoria da un elenco vivo (news, sport, film, musica…). Sei stream su sei si aprono in `ffprobe` dalla nostra uscita, HLS, senza account. | **Da promuovere la prossima sessione** — è il primo candidato in tre passaggi con elenco *e* indirizzo media entrambi disponibili senza browser. Diventa un adapter con categorie lette live e resolve al clic; un adapter per sessione, quindi non questa. |
| Le piattaforme VOD dei broadcaster ufficiali (la stessa corsia del passaggio scorso) | Confermato: l'elenco è composto dallo script della pagina e l'indirizzo media è derivato per sessione. | **Respinto** — richiede un browser nel backend (§4). |
| La corsia di catalogo comunitario già nell'albero (`dramacool`) | Il suo feed non portava righe nella finestra di polling e una pagina episodio non porta ancora un indirizzo media. | **Parcheggiata in 0.24.0** — parte solo se un operatore la nomina; modulo e test restano, e la ricerca continua a cercare la sua via di riproduzione. |

Nessun adapter è stato scritto in questo passaggio; il candidato promosso sopra è lo slot singolo
della prossima sessione.

## 2026-12-02 (secondo passaggio) — i menu sono andati sul box

Questo passaggio ha portato sul box la navigazione del passo 13 e ha sondato da lì una nuova fetta.

| Candidato (piattaforma e ruolo) | Evidenza | Verdetto |
| --- | --- | --- |
| La piattaforma VOD di un'emittente ufficiale (una sorgente che pubblica i propri episodi) | Dal box, la home VOD risponde `200` con 222 KB di markup reso dal server e 218 riferimenti al proprio host delle locandine, ma la pagina non porta ancore ai programmi né un indirizzo media: la navigazione e ogni link sono assemblati dallo script della pagina. | **Respinto** — un elenco che esiste solo dopo lo script della pagina richiede un browser, e il backend resta senza browser (§4). |
| Pagine di elenco di siti di replica gratuiti (la corsia indexer) | Una pagina di elenco coreana ha onorato un client semplice e ha nominato servizi VOD ufficiali e a registrazione, non host. | **Parcheggiato** — nomi, non indirizzi: il finder ha bisogno di una catena di redirect o di una pagina resa dal server, e un host nominato oggi ruota domani. |
| Il front della famiglia mirror (la seconda sorgente) | Portato: oggi il front del finder ha risposto per `nooo42.tv` e la corsia ha fatto polling senza errore. | **Parcheggiato** — il front è dato di runtime del finder, mai una costante |

Nessun candidato è stato promosso, quindi il posto da un adattatore di questo passaggio resta inutilizzato
e nessun generatore di pagine è cambiato. La corsia `viki` non è ricerca: fa parte dell'albero ed è
disattivata sul box finché l'host non ha un identificatore del client (§13, §21.3) — motivo e seguito
sono nella memoria del progetto.

## 2026-12-02 — la sessione in cui una rotta è stata provata prima di essere nominata

Il lavoro di roadmap di questa sessione è il routing (§18, passo 12), ed è codice condiviso, quindi
questa pagina parla per ogni corsia: sul box resolve ha nominato un proxy la cui unica prova per
quell'host veniva da una sessione precedente. Nel frattempo era morto, quindi un episodio del giorno ha
pagato l'intero timeout del player prima che si provasse il metodo successivo — la lista era ordinata,
ma il primo elemento era una supposizione. Ora una rotta consegnata richiede un successo negli ultimi
quindici minuti; senza, il servizio spende un solo probe limitato del manifest e
registra il verdetto come memoria del pool, esattamente come registra il successo di un player.

Fetta di ricerca, sondata in live dalla nostra uscita oggi:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Canali ufficiali di broadcaster e studio (la piattaforma che pubblica i propri episodi) | La pagina del canale risponde `200` attraverso un redirect e porta 2,3 MB di markup con l'elenco incorporato come JSON (`ytInitialData`), quindi una lista è analizzabile senza browser. Una pagina di visione risponde `200` e non porta né un indirizzo media in chiaro né un bundle del player: l'indirizzo media viene calcolato in JavaScript, per dispositivo e per sessione. | **Respinto** — una lista analizzabile non è uno stream. Senza un browser nel backend l'indirizzo non si risolve, e questo servizio non diventa un browser (§4). |
| L'indice HTML del motore di ricerca (la rotta che il finder userebbe per cercare i gemelli di una famiglia) | L'endpoint HTML ha risposto `202` con 15 KB e nessun markup di risultati a un client semplice dalla nostra uscita; i risultati esistono solo dopo che il client esegue lo script del motore. | **Parcheggiato** — una rotta di scoperta che richiede un browser non può servire il finder. Il finder resta su catene di redirect e pagine renderizzate dal server. |
| Il nome canonico della famiglia mirror (la corsia gemella della seconda sorgente) | Riportato: oggi nessun nuovo front è apparso in una pagina renderizzata dal server. | **Parcheggiato** — invariato; il front della famiglia è compito del finder, non una costante |
| La corsia catalogo della community (la corsia promossa al passo 10) | Riportato: la condizione di ritorno scritta la scorsa sessione non è ancora soddisfatta; l'adapter e i suoi test restano nell'albero. | **Ancora disabilitata** — invariato |
| La seconda istanza pubblica della famiglia YouPHPTube (il gemello della prima sorgente) | Riportato: le risposte di ricerca non nominano ancora una seconda istanza, e la firma nel footer della famiglia non è un indice. | **Parcheggiato** — nulla di nuovo da sondare |

Nessun candidato è stato promosso, quindi lo slot di un adapter di questa sessione resta inutilizzato e
nessun generatore di pagina è cambiato.

## 2026-12-01 — la sessione in cui la rotta è stata detta anche al player

Il lavoro di roadmap di questa sessione è la riproduzione, ed è codice condiviso, quindi questa
pagina parla per ogni corsia: sul box resolve ha nominato un proxy del pool per un episodio del
giorno, l'add-on ha applicato quella rotta al proxy globale di Kodi, le playlist sono tornate
attraverso di essa — e poi il player non è riuscito ad aprire i media, `OpenDemuxStream - Error
creating demuxer`. Kodi usa due stack di rete per un solo flusso. Il suo strato HTTP legge le
impostazioni del proxy globale; il player è ffmpeg, che non le legge affatto e prende il proxy da
`http_proxy` nell'ambiente del processo. Ora quindi l'add-on prende in prestito la rotta in entrambi
i posti e li restituisce entrambi da un'unica istantanea: con le sole impostazioni l'episodio
falliva, con la stessa rotta anche nell'ambiente ha superato i trenta secondi a velocità 1, e un URL
nudo è tornato a fallire dopo che l'esecuzione successiva aveva restituito al box i propri valori.

**Corretto il 2026-12-03.** Quel prestito lato client è superato e non esiste più. Il contratto fa del
backend l'unico luogo in cui vive l'uscita (§9.2b): l'add-on non esegue proxy e non imposta
`http_proxy`, e una rotta che non si può riprodurre direttamente viene consegnata come metodo relay —
il client parla con `/v1/relay/{token}` e i byte li porta il nostro backend, attraverso un proxy di
terze parti o la VPN nel container quando la scala lo richiede (§9.2b.5, §11). Il rilievo qui sopra
resta come storia: è il motivo per cui oggi l'unica superficie media è il relay, non l'ambiente del
player.

Fetta di ricerca, sondata in live dalla nostra uscita oggi:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Il nome canonico della famiglia mirror (la corsia gemella della seconda sorgente) | Il nome con trattino della famiglia risponde `301` verso un front vivo che serve 875 KB di markup — ma quel front è un blog, e la rotta della corsia lì risponde `404` | **Parcheggiato** — stessa famiglia, piattaforma diversa: il finder può registrarlo come pista, mai come indirizzo della corsia; condividere il nome non è condividere la piattaforma |
| Il front parsabile della corsia del catalogo comunitario (promossa allo step 10) | Due query nuove oggi, in inglese e in coreano, cinque formulazioni, hanno nominato solo piattaforme ufficiali; nessuna risposta portava la corsia | **Ancora disattivata** — la condizione di ritorno scritta la scorsa sessione non è stata soddisfatta; adapter e test restano nell'albero |
| Le pagine-elenco comunitarie di siti di streaming coreani (la corsia indexer) | Una pagina che elenca cinque siti risponde a un client semplice e nomina marchi, ma manda i lettori a un motore di ricerca per ogni indirizzo | **Parcheggiato** — un elenco che non nomina host non può alimentare il finder, e gli indirizzi che nominerebbe ruotano comunque |
| Piattaforma coreana ufficiale sostenuta dalla pubblicità (la corsia con registrazione) | La rotta home risponde `302` a un client semplice dalla nostra uscita | **Parcheggiato** — portato avanti: nulla da parsare prima del cancello, e nessun resolver senza browser |
| La seconda istanza pubblica della famiglia YouPHPTube (il gemello della prima sorgente) | Le risposte di ricerca non nominano ancora una seconda istanza | **Parcheggiato** — portato avanti; nulla di nuovo da sondare |

Nessun candidato è stato promosso, quindi lo slot adapter della sessione resta inutilizzato e nessuna
pagina generata è stata toccata.

## 2026-12-01 — la sessione in cui una corsia è stata rifiutata per non rispondere nulla

Il lavoro di roadmap di questa sessione è la regola che decide da quale front di una famiglia una
corsia può essere servita, e quella regola è condivisa, quindi questa pagina parla per ogni corsia:
sul box, la corsia del catalogo comunitario — quella promossa al passo 10 della roadmap — ha fallito
in live, `no series cards on the korean-drama listing`, e ha fallito rumorosamente, che è ciò per cui
esiste. Il parser non ha colpe: i suoi test offline sulle pagine in codice passano ancora, e la
corsia rispondeva in live nella sessione che l'ha promossa. Ciò che si è mosso è l'indirizzo. Oggi la
famiglia risponde su due front allo stesso percorso: uno serve la corsia con le sue card —
venticinque, il markup che il parser dell'adapter legge lì — e l'altro risponde a ogni percorso con la
stessa shell, e sul percorso della corsia stessa risponde un `302` alla sua home. La regola accettava
qualunque pagina che *menzionasse* il nome della corsia — e una pagina porta quel nome nel proprio
URL, ed è così che la shell è stata presa per la corsia. La regola ora chiede lo slug della corsia
**e** il markup che il parser dell'adapter legge lì, e i test riproducono ogni risposta in codice, così
entrambe le forme sono testate offline e una shell non può più passare per un elenco. Una regola più
severa da sola, però, non avrebbe guarito la corsia: l'indirizzo era già ricordato, quindi ora anche
un elenco che risponde *senza* la corsia lo ritira — un frontend che serve HTTP 200 e nessuna card è un
frontend spostato, non un guasto. L'indirizzo ritirato resta nello stesso file SQLite come indizio,
riprovato con una richiesta viva prima di ogni ricerca sul web: un frontend morto non viene mai servito
come corrente e un motore di ricerca che ci rifiuta non può abbattere una sorgente che risponde
ancora.

Fetta di ricerca, sondata dal vivo dalla nostra uscita oggi:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Il front parsabile della corsia del catalogo comunitario (la corsia promossa al passo 10) | Il percorso della corsia risponde `200` e 127 KB, e 25 delle sue card vengono parsate dal codice dell'adapter stesso — oggi, in live, dalla nostra uscita | **Non indirizzabile** — il front è vivo e parsabile, ma nessuna risposta di ricerca che questo servizio possa leggere lo nomina, quindi il finder non lo raggiunge; la corsia resta disattivata nella configurazione dello stack finché una la nomina, e il suo adapter e i suoi test restano nell'albero |
| Il secondo front della stessa piattaforma (quello che risponde con shell) | Lo stesso percorso risponde con un redirect alla home di quel front — oggi un `301`, un `302` quando la corsia fu promossa — e ciò che serve porta il nome della corsia in un link e nulla che il parser legga | **Parcheggiato** — un front che ha bisogno di un browser per dare un elenco è un'eccezione documentata, e questo backend resta `python:3.12-slim`; resta un indizio per il finder, mai la risposta |
| Indici di metadati della comunità per contenuti coreani (la corsia messa in onda/catalogo) | Il percorso di navigazione ha risposto `200` oggi — sette volte la dimensione di una pagina gate | **Parcheggiato** — portato avanti, per la ragione che ha sempre avuto: sono solo metadati, nessun resolver proprio, nessuno slot di polling; che la raggiungibilità migliori non cambia quello |
| Catalogo comunitario con una pagina di indice pubblica (la corsia indice-drama) | `403` oggi, la pagina gate, come nelle ultime due sessioni | **Parcheggiato** — portato avanti; «raggiungibile per il backend» fallisce ancora |
| Piattaforma pan-asiatica app-first (quella che le partenze dai cataloghi hanno rimodellato) | Il percorso app risponde `404` a un client qualunque oggi, ed è la shell dell'app | **Parcheggiato** — portato avanti; il gate di registrazione sta, e un resolver senza browser resta la domanda che lo spike non sa rispondere |
| L'istanza di riferimento della famiglia della prima sorgente (la corsia gemella) | Nessuna risposta DNS dalla nostra rete | **Parcheggiato** — portato avanti; non c'è ancora una seconda istanza pubblica da sondare |

Nessun candidato è stato promosso, quindi nessun adapter è stato costruito e la fetta-di-un-adapter
della sessione non è usata; ciò che è stato costruito è la regola di verifica stessa, sulle sue
risposte registrate: i test riproducono in codice le due risposte della corsia qui sopra (host
sostituiti dai segnaposto, card e conteggi intatti), insieme alla risposta di ricerca che nominava
entrambi i front.

Provare la regola era la metà facile; la seconda metà è quella onesta. Respinta la shell, il finder è
andato a cercare il front vero della corsia e non l'ha trovato. I motori che questo servizio può
interrogare senza chiave hanno risposto con shell, gemelli morti e blog sosia, e le liste di indirizzi
che puntano linkano un host che non risolve più; le stesse query in una dozzina d'altri motori,
provate a mano, hanno risposto `403`, shell vuote o nulla. Brave, l'unico endpoint che indicizza
davvero questa famiglia, ha rifiutato il nostro indirizzo con `429` per tutta la sessione. Chieste in
cinque formulazioni ai due motori che hanno risposto, nessuna risposta ha nominato il front che serve
la corsia — mentre quel front rispondeva al nostro adapter con le sue 25 card per tutto il tempo. Una
corsia non può restare viva in un servizio che non sa indirizzarla, quindi la corsia del catalogo
comunitario è **disattivata nella configurazione dello stack**, e questa pagina è dove sta scritta la
sua condizione di ritorno: torna attiva appena una risposta di ricerca nomina un front che onora il
suo percorso korean-drama — esattamente il controllo che la regola ora esegue. Nulla è stato cancellato
per renderlo vero: l'adapter e i suoi test restano nell'albero, e il poller
semplicemente non la chiede più.

Quello che è uscito dalla corsa è un servizio che lo dice invece di fallire: `/v1/health` ora riporta
una corsia senza indirizzo come `degraded`, con le risposte tentate in `last_error`, invece di
trasformare l'intero endpoint in un `500` — il deploy di questa sessione era bloccato sull'healthcheck
proprio da quel `500`, finché non è stato corretto. La corsa sul box — tre corsie ancora alimentate, i
punti sul box Kodi lasciati aperti dalla sessione passata e l'auto-aggiornamento di questa release — è
riportata in cima al changelog.

## 2026-12-01 — la sessione in cui al client è stato detto il proxy

Il lavoro di roadmap di questa sessione cambia la forma della riproduzione per ogni corsia che ha
bisogno di un'uscita in una regione che risponde: resolve ora **nomina il proxy** — indirizzo, porta,
tipo — accanto all'indirizzo della sorgente stessa, e il client applica le impostazioni proxy di Kodi
al momento della riproduzione e le rimette com'erano alla corsa successiva. Il servizio non porta
alcun byte: un flusso o viene consegnato con l'indirizzo della sorgente stessa o viene consegnato con
il proxy che il player deve usare. Il client riporta l'esito tramite `POST /v1/proxy_outcome`, così la
pool continua a imparare quale proxy funziona per quale host anche quando i byte non passano da noi.

Le prove sono registrate qui.
In sintesi, su 72 candidati delle liste di scoperta distribuite, chiesti due volte: come vero proxy
forward **15 hanno risposto**, come URL nel percorso **1** — e quello ha rifiutato la forma proxy;
nessun candidato ha risposto a entrambe. Un URL riproducibile che si limita a prefissare un proxy
pubblico non è una cosa che i proxy pubblici fanno, quindi al client il proxy va **detto**. Lo stesso
giro registra il controllo dal vivo delle liste di scoperta dalla nostra uscita — tutte le liste
predefinite distribuite rispondono, e la lista testuale con la geografia e i due gemelli di famiglia
che non rispondono più sono scritti perché nessuno li aggiunga a memoria; le righe geonode per le
altre regioni che rispondono (CA, BR, IN) entrano nelle predefinite, perché l'insieme che risponde è
un fatto della rete, non di una lista.

**Corretto il 2026-12-03.** Quel prestito lato client è superato e non esiste più. Il contratto fa del
backend l'unico luogo in cui vive l'uscita (§9.2b): l'add-on non esegue proxy e non imposta
`http_proxy`, e una rotta che non si può riprodurre direttamente viene consegnata come metodo relay —
il client parla con `/v1/relay/{token}` e i byte li porta il nostro backend, attraverso un proxy di
terze parti o la VPN nel container quando la scala lo richiede (§9.2b.5, §11). Il rilievo qui sopra
resta come storia: è il motivo per cui oggi l'unica superficie media è il relay, non l'ambiente del
player.

Fetta di ricerca, sondata dal vivo dalla nostra uscita oggi:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Indicizzatori di metadati della comunità per contenuti coreani (la corsia airing/catalogo) | La corsia web risponde `403` a un client semplice dalla nostra rete (la pagina del gate, non l'indice), sia sulla rotta di navigazione sia su una ricerca coreana; la sua corsia API non risolve nemmeno da qui | **Parcheggiato** — ripreso dalla sessione che vide `HTTP 500` dalla stessa famiglia: il gate si sposta e il client semplice no. Comunque solo metadati: nessun resolver proprio, nessuno slot di polling |
| Catalogo della comunità con una pagina indice pubblica (la corsia drama-index) | Oggi `403` — stessa famiglia, stesso gate | **Parcheggiato** — ripreso; il requisito "raggiungibile dal backend" fallisce oggi come allora, e resta solo metadati |
| Piattaforma app-first panasiatica (quella che le partenze del catalogo hanno ridisegnato) | La rotta app risponde `302` con corpo vuoto; solo la radice risponde `200`, ed è la shell dell'app | **Parcheggiato** — ripreso; il gate di registrazione resta, e un resolver senza browser è ancora la domanda a cui lo spike non sa rispondere |
| L'istanza di riferimento della famiglia di piattaforma della prima sorgente (la corsia gemella) | L'host di riferimento non risolve più dalla nostra rete — nessuna risposta DNS | **Parcheggiato** — ripreso; non c'è una seconda istanza pubblica da sondare, e un secondo base URL dal vivo su quel modulo è più di una fetta di sessione |

Nessun candidato è stato promosso, quindi nessun adapter è stato costruito e la quota di un adapter
della sessione resta non usata. Due cose sono onestamente aperte, e sono entrambe nelle risposte registrate:
`Settings.SetSettingValue` sulle impostazioni proxy, e lo streaming attraverso un proxy pubblico
end-to-end, non sono state eseguite su una macchina reale — questa sessione non aveva una rotta SSH
dalla macchina di sviluppo — quindi si verificano sulla macchina prima che il passaggio di consegne
sia l'unico percorso.

## 2026-12-01 — la sessione dei nomi e della scoperta degli indirizzi

Il lavoro di roadmap di questa sessione cambia il modo in cui ogni corsia viene indirizzata. Due cose
sono uscite dall'albero: i nomi di scena presi in prestito (`primary`, `primary_b`, `secondary`) e ogni
variabile d'ambiente `*_BASE_URL`. Ora ogni adapter porta il nome della sorgente stessa — `dotoritv`,
`nunoo`, `dramacool`, `viki` — e trova da sé il proprio indirizzo sul web a runtime, quindi non c'è
nulla da riempire quando un frontend ruota (vedi
[Da dove viene l'indirizzo di una sorgente](configuration.md#da-dove-viene-lindirizzo-di-una-sorgente)).
Il database è stato migrato sul posto: un catalogo esistente conserva righe, serie e storico di polling.

La fetta di ricerca è andata sullo strumento stesso, perché un servizio che si scrapa i propri
indirizzi vive o muore di questo. Sondato dal vivo dalla nostra rete oggi:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| Il frontend della famiglia rotante, e le altre due corsie, riverificati attraverso la scoperta | Scoperta eseguita dal vivo con le regole distribuite per tutte e tre le corsie: l'istanza YouPHPTube ha risposto `200` su `/` con il footer della piattaforma, la famiglia rotante ha risposto `200` su `/all/program_list.php` con la sua griglia di navigazione, la corsia di catalogo ha dimostrato la sua pagina di genere coreana. Tutti e tre gli indirizzi sono usciti da una ricerca, nessuno dalla configurazione. Il frontend della famiglia si era spostato rispetto a quanto registrato la sessione precedente, che è esattamente il caso che una costante non sopravvive | **Coperto** — una piattaforma, un adapter; l'indirizzo si scopre a ogni finestra di richiesta e non viene mai memorizzato come un fatto |
| I motori di ricerca come strumento (Brave, Bing, Naver, Mojeek) | Interrogati dal vivo con lo user agent onesto: Brave risponde `429` su un indirizzo condiviso, Bing risponde `200` ma nasconde ogni URL di risultato dentro un proprio redirect in base64, Naver risponde `200` con una pagina di risultati coreana completa, Mojeek risponde `200` con una sfida JavaScript e nessun risultato. Un lettore ingenuo della pagina di Mojeek prende i link social del motore per candidati: è così che è fallita la prima esecuzione dal vivo | **Implementato** — tutti e quattro vengono interrogati in ordine, le risposte con redirect vengono decodificate, e un salto nelle pagine di risultato è ammesso: un elenco di indirizzi coreano nomina il frontend, una risposta di ricerca no |
| Un motore che risponderebbe bene con un browser | Google risponde `200` senza link di risultato dalla nostra rete; DuckDuckGo risponde `202` con una sfida | **Parcheggiato** — questo backend resta `python:3.12-slim` senza browser; un motore che ne ha bisogno non è uno strumento che possa avere |

Nessuna nuova sorgente è stata promossa questa sessione: la quota di un adapter è andata a rendere reale
l'indirizzamento delle corsie esistenti, che è la precondizione per aggiungere qualunque provider. Lo
stack non è stato ricontrollato sull'host Docker in questa sessione — l'immagine che porta questa
modifica è pubblicata dalla pipeline, e la tornata di accettazione della prossima sessione è dove viene
verificata sulla macchina.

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
| Una seconda istanza pubblica della piattaforma della sorgente dotoritv (gemello della famiglia di istanze) | Non ri-sondato: l'ultima ricerca di gemelli non ha fatto emergere una seconda istanza pubblica e non è comparso nulla di nuovo | **Parcheggiato** — riportato, motivo invariato; un secondo base URL vivo sul modulo `dotoritv` è più di una fetta di sessione |

Lo stack è stato ri-verificato dal vivo, perché è la stessa macchina con cui parla l'add-on: `/v1/health`
è verde con tre adapter attivi (`dotoritv`, `nunoo`, `dramacool`), ognuno con un `last_ok_at` nella
fascia di polling di oggi e tutti i breaker chiusi; 1543 elementi e 446 serie nell'unico file SQLite; il
media router attivo con pool 240 e nulla bandito. `/v1/new` sulle ultime 24 ore risponde 40 righe — 35
per dotoritv, 5 per la seconda, 0 per `dramacool`, che è il ritardo previsto per quella corsia e
non un guasto. Il resolve è stato rieseguito sulla riga più recente di dotoritv e nunoo:
restituisce l'indirizzo media del servizio stesso, e un client semplice che manda il token riceve `200`
con un manifest HLS reale (280 byte letti); la seconda restituisce il suo indirizzo al click attraverso
il media router, il cui prelievo di byte risponde `502` — bloccata come registra
[il suo spike report](spike-nunoo.md), invariata oggi. `dramacool` non è stata risolta in questa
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
| Una seconda istanza pubblica della piattaforma deldotoritv (candidato istanza-famiglia) | La ricerca del gemello è corsa in live dall'host Docker oggi e non ha trovato nessuna seconda istanza pubblica: le liste di istanze che rispondono, a un client semplice rispondono vuote o non rispondono | **Parcheggiato** — portato avanti; non c'è nulla da sondare finché un'istanza non si presenta, e la ragione della sessione precedente resta (un secondo base URL live sul modulo `dotoritv` è più della fetta di una sessione) |
| Canali ufficiali di emittenti/studi che pubblicano gli episodi da sé | Sondato in live oggi: ogni rotta della corsia di distribuzione risponde `302` — il cancello regionale di registrazione, dalla nostra uscita | **Parcheggiato** — portato avanti; un client HTTP semplice non supera il cancello, quindi il test «risolvibile in codice, senza browser» fallisce ancora per il backend |
| Un catalogo di contenuti coreani mantenuto dalla comunità, nuovo per questo registro | Sondato in live oggi: `HTTP 500` a un client semplice dall'host Docker — non raggiungibile per il backend, così com'è | **Parcheggiato** — oggi fallisce «risolvibile in codice, senza browser» e resta di soli metadati: nessun resolver proprio, nessuno slot di polling |
| Il frontend della famiglia delnunoo e la sua catena (riverifica) | Riverificato in live oggi: root del frontend `302` → corsia di navigazione `200` (41 KB serviti), pagina programma `200`; l'host di backend della piattaforma risponde a un client anonimo e stampa l'indirizzo media lato server — il campo nomina un indirizzo hls, e il commento dell'embed stesso dice che in realtà l'ottanta per cento è MP4 — mentre il CDN pull risponde `403` dalla nostra uscita e ffmpeg rifiuta | **Coperto** — una piattaforma, un adapter; lo stato di riproduzione bloccata è invariato, come riporta il suo report di spike |

La macchina è stata ricontrollata per quanto riguarda la salute — il codice condiviso non è stato
toccato. `/v1/health` è verde con tre adapter abilitati su slot di polling scaglionati. `/v1/new`
sulle ultime 24 ore risponde 35 righe per dotoritv e 2 per la seconda (timbrate entrambe oggi
secondo la regola a granularità di giorno); `dramacool` risponde 0, la sua riga più nuova è di ~17 ore
fa, coerente con il ritardo committato per quella corsia, quindi nessuna azione. Resolve sulle righe
più nuove: dotoritv restituisce l'indirizzo media del servizio stesso, che risponde `200` a un
client semplice quando gli mandi il token (il proxy copre quella corsia); nunoo restituisce
un indirizzo al click la cui lettura di byte `502` — nessuna rotta raggiunge l'edge, bloccata come
rapportato; `dramacool` risponde `501` con la sua ragione registrata. Il container non porta nessuna
directory di pagine salvate — solo il suo volume nome — quindi tutto quanto sopra è stato parsato in live,
ed è tutto il senso del test di accettazione 8.

Screenshot: l'asset nostro esistente resta, verificato pulito in questa sessione. Un capture nuovo della
nostra UI vuole una mano al pannello frontale del box — JSON-RPC sa fare lo screenshot ma non sa
camminare per la GUI fino all'add-on — e uno screenshot sintetico sarebbe peggio di niente.

## 2026-12-01 — la sessione della sorgente nunoo

Passo 9 della roadmap: la sorgente nunoo — il frontend rotante di una piattaforma
comunitaria coreana — ha avuto il suo spike e il suo adapter. La catena completa, le tre risposte
dello spike sono nel [rapporto di spike](spike-nunoo.md); questa voce registra solo
la fetta di ricerca attorno ad esso.

**Promossa e implementata (quella di questa sessione):** la sorgente nunoo stessa, come
pianificato. Il suo adapter (`nunoo`) legge in live corsie di navigazione, pagine programma,
embed del player e ricerca su HTTP semplice, e risolve l'indirizzo media dalla pagina embed al click.
La riproduzione è **bloccata** su questa rete ed è riportata come tale: il CDN pull della piattaforma
rifiuta la nostra uscita, le uscite del pool del proxy media sono rifiutate nelle regioni dei suoi
hint, un'uscita coreana su rete di hosting è rifiutata anch'essa (il rifiuto nomina il paese, KR), e
tre allestimenti di intestazioni non cambiano nulla. L'opzione scelta è scritta nella sezione (b) del
rapporto di spike: la corsia resta abilitata per navigazione, ricerca e feed delle novità,
`/v1/resolve` continua a coniare l'indirizzo al click, e la correzione è del passo del router media.

Candidati controllati in questa sessione:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| L'host di backend della piattaforma delnunoo, trattato come sorgente a sé (gemello di piattaforma) | È già il passo 3 della catena che l'adapter percorre: risponde a un client HTTP anonimo e stampa l'indirizzo media lato server. Una "sorgente" la cui lista si raggiunge solo attraverso una pagina programma è lo stesso database dietro i frontend rotanti | **Coperta** — una piattaforma, un adapter; il base URL di qualunque frontend della famiglia è configurazione, non un nuovo modulo |
| Un frontend rotante fratello della famiglia delnunoo (candidato famiglia-mirror) | La famiglia ruota spesso il dominio del frontend; il base URL dell'adapter è configurazione a runtime per progettazione, quindi qualunque frontend della famiglia che è su serve le stesse rotte e la stessa catena. Riverificato in live il 2026-12-01: griglia 200, pagina programma 200, embed che stampa l'indirizzo, edge media 403 dalla nostra uscita (riprodotto nei test) | **Coperto** — unirsi a questa famiglia significa cambiare il base URL configurato, non aggiungere un adapter; non matura uno slot di polling separato |
| Un'altra istanza pubblica della piattaforma deldotoritv (candidato istanza-famiglia) | Stessa piattaforma della sorgente dotoritv, quindi la stessa forma di richiesta: griglie di categorie renderizzate dal server, una pagina player che stampa l'indirizzo media, e la stessa politica CDN sul media edge. Nulla è stato sondato in questa sessione oltre a ciò che lo spike deldotoritv aveva già registrato | **Parcheggiato** — promuovere significherebbe un secondo base URL live sul modulo `dotoritv` (uno slot di registro e una decisione di budget di polling per la regola per-adapter), che è più della fetta-di-un-adapter di questa sessione; prossima sessione |
| Canali ufficiali di emittenti/studi che pubblicano gli episodi da sé | Pubblicano in una grande piattaforma video cui il backend non può soddisfare senza browser o senza stack DRM: non esiste un resolver browser-free per il backend, e il DRM resta client-side. Il box esegue già l'add-on di quella piattaforma per questi canali | **Parcheggiato** — fallisce il test «risolvibile in codice, senza browser» per il backend; la corsia resta servita sul box dall'add-on della piattaforma |
| Cataloghi e indici di contenuti coreani mantenuti dalla comunità | Rispondono ad anonimi e si parsano in codice, ma sono cataloghi: puntano a player che non controllano, quindi non c'è un URL di stream che il backend possa risolvere al click; una corsia così esiste già nel registro come `dramacool`, e quello slot se l'è guadagnato con un resolver vero | **Parcheggiato** — nessun percorso di riproduzione browser-free proprio; i sorgenti di soli metadati non maturano uno slot di polling |

Nessun altro candidato è stato promosso in questa sessione, quindi nulla d'altro è stato costruito:
la sorgente nunoo è l'adapter di questa sessione, e il resto della tabella è parcheggiato
con la ragione dichiarata, come dicono le regole del loop.

## Come si legge questo registro

- la voce più recente per prima; le voci sono datate per sessione;
- ogni affermazione ha bisogno di prove committate insieme a essa — una risposta di sondo, una rotta
  che ha risposto, una pagina riprodotta nei test;
- **implementare** significa: rapporto di spike → modulo adapter → pagine in codice → test dei parser
  → prove di accettazione 3, 4 e 8 eseguite;
- **parcheggiato** dice perché il candidato non può passare com'è, o cosa servirebbe;
- un base URL è sempre configurazione a runtime; il registro nomina piattaforme e ruoli, la macchina
  tiene gli hostname.
