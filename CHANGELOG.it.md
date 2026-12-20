# Changelog

[English](CHANGELOG.md) · [한국어](CHANGELOG.ko.md) · Italiano

Tutte le modifiche rilevanti di questo progetto sono documentate in questo file.

Il formato segue [Keep a Changelog](https://keepachangelog.com/it/1.1.0/) e il progetto aderisce al
[Versionamento Semantico](https://semver.org/lang/it/).

## [0.37.23] - 2026-12-20

Una rotta consegnata deve essere provata, il tunnel deve imparare da un tarpit, e le alternative della sorgente entrano nella scala.

### Corretto

- **Stabilità del pool — si consegnano al player solo le rotte provate (§9.2b.1, §9.2b.2, §21.29).** Un resolve fresco poteva nominare un candidato del pool che nessuno aveva provato per quell'host, e il player spendeva i primi secondi su un 5XX prima che la scala raggiungesse una rotta funzionante. Il router consegna ora solo un proxy esplicito dell'operatore e le voci con un successo recente per quell'esatto host (prova più recente prima, ordine deterministico); la sonda al click può ancora provare una rotta adesso, e la memoria per host del pool nomina le altre. Una prova per host smentita da un fallimento esce subito dal hand-off.
- **Gradino relay-VPN — un tarpit e un rifiuto dell'host insegnano alla classifica (§9.2b.1, §9.2b.2).** Un tunnel che aveva completato l'handshake ma non trasportava byte non veniva mai annotato come fallito, quindi lo stesso endpoint restava primo a ogni click; il relay registra ora il fetch tunnellizzato fallito per quella coppia (endpoint, host). Il rifiuto di un host media viene ora registrato solo contro quell'endpoint per quell'host, mai come ban globale che toglie un'uscita funzionante dalla scala di ogni altra sorgente; la risposta nomina fino a cinque proposte tunnel ordinate così un'uscita funzionante resta raggiungibile.
- **Gradino (h) — trasporti alternativi offerti dalla sorgente (§9.2b.1, §9.3).** `ResolvedStream` può portare indirizzi media alternativi, e la scala offre ciascuno dopo il gradino VPN nell'ordine della sorgente: un'altra varietà di manifest (HLS/DASH), un'altra resa, un altro host mirror, un altro endpoint player, IPv6 o un altro nome TLS legittimo. Un solo percorso di codice per ogni tipo, nessun ramo DRM, nessun proxy fisso, nessun flag per sorgente; un'alternativa fallita viene riportata con la sua etichetta stabile e saltata la volta dopo. Gli adapter dotoritv e nunoo registrano gli altri edge/embed già visti durante il resolve.
- **Drift della documentazione (§2.2):** il registro dei provider in inglese, coreano e italiano si apre con lo stato attuale di tutti e cinque gli adapter — tutti abilitati, kiwidisk indicizzatore live con riproduzione bloccata dal cancello di login a pagamento (501), viki abilitato per browse/ricerca/novità e qualsiasi stream non protetto, DRM protetto rifiutato con il messaggio previsto; le vecchie voci datate restano come storia.
- **Indirizzi canonici (§1/§9.2/§17):** l'indirizzo API pubblicato di `viki` e l'ingresso canonico della piattaforma `kiwidisk` sono documentati come le due eccezioni di piattaforma fissa nelle pagine di configurazione e architettura (en/ko/it), e `spec_lint.py` esenta solo quelle righe di assegnazione della costante in quei due moduli. La proposta esatta di emendamento al contratto è registrata nell'audit di sessione, perché §9.2/§17 altrimenti vieta un base URL di terzi come default nel codice.
- **Gap di memoria:** un nuovo record di audit datato dichiara che entrambi gli store non avevano voci audit per le release 0.36.5–0.36.16 e che lo stato precedente va ri-derivato dall'albero e dai changelog, non dalla memoria.

### Test

- `backend/tests/test_relay.py` fissa l'annotazione del fallimento fetch del tarpit.
- `backend/tests/test_proxy_pool.py`, `backend/tests/test_proxy_router.py` e `backend/tests/test_api.py` fissano hand-off solo di rotte provate, ordine deterministico e alternative del gradino (h).
- `backend/tests/test_vpnsources.py` fissa che un rifiuto dell'host non banna l'endpoint globalmente.

## [0.37.22] - 2026-12-20

Una rotta il cui "successo" sono pochi byte di testo è una rotta fallita, non una prova.

### Corretto

- **Il `200 OK` di un proxy che intercetta non è più una rotta che ha trasportato media (§9.2b.1, §9.2b.3, §18).** Misurato dal vivo il 2026-12-20: un proxy gratuito che termina il TLS da sé risponde a un indirizzo media con `200 OK`, `Content-Type: text/plain`, tre byte (`OK`) — e il relay lo contava come successo, ricordava il proxy come rotta fissa per quell'host e lo proponeva per primo al click successivo, dove il player falliva su `OK`. Il relay e il suo percorso di ripresa trattano ora un `2xx` il cui corpo è una pagina HTML o JSON, o una piccola pagina di testo per un indirizzo media, come tentativo fallito: la rotta viene annotata come fallimento, la memoria per host del pool non viene avvelenata e il relay chiede la rotta successiva. Una playlist, un sottotitolo o una chiave serviti come `text/plain` restano media — lo dice il loro indirizzo.
- **Documentazione:** la pagina proxy-routing in inglese, coreano e italiano indica la regola.

### Test

- `backend/tests/test_relay.py` fissa la pagina del proxy, la playlist in testo semplice e la stessa regola sulla risposta del tunnel.

## [0.37.21] - 2026-12-20

La procedura guidata iniziale richiesta dal contratto, e le impostazioni dell'add-on che mancavano.

### Aggiunto

- **Procedura guidata al primo avvio (§11).** Su un'installazione nuova (nessun indirizzo del backend salvato) o con l'interruttore `reset_wizard` attivo, l'add-on si apre prima di qualsiasi menu: benvenuto, lingua (`auto`/`en`/`ko`/`it`, applicata subito), host e porta del backend (il default documentato `krstream.local:8787` oppure un base URL `https://` completo, senza percorso), poi un menu facoltativo (chiave API oppure nome utente e password con i qualificatori §16.2, TTL cache, auto-aggiornamento). La connessione viene verificata prima di concludere; un errore nomina cosa è fallito, conserva ogni campo come digitato e si può riprovare. Parte una volta sola e spegne l'interruttore di reset; riaperta, precompila ogni valore salvato. <!-- secret-check: allow -->
- **Impostazioni dell'add-on (§11):** `source_filter` (in Canali e nei menu compaiono solo le sorgenti indicate; vuoto mostra tutte quelle attive riportate dal backend), `device_id` (etichetta di questo box nel cursore novità; cambiarla azzera il cursore), `verbose_logging` (righe di debug in `kodi.log`, sempre oscurate), `reset_wizard`.
- **Documentazione e stringhe:** riferimento impostazioni, quick start, pagine di installazione e navigazione in inglese, coreano e italiano descrivono la procedura e le nuove impostazioni; nuovi id stringa in `en_gb`, `it_it` e `ko_kr`.

### Test

- `addon/tests/test_wizard.py` e `addon/tests/test_plugin_settings.py` coprono il flusso della procedura, la regola no-blank, la precompilazione, l'interruttore di reset, il filtro sorgenti, il cursore per dispositivo e il log dettagliato.

## [0.37.20] - 2026-12-20

La risposta di resolve porta la traccia dei tentativi che il contratto API nomina.

### Aggiunto

- **`trace.attempts` su ogni risposta di resolve (§9.3, §9.2b.1).** `POST /v1/resolve` e `POST /v1/playback/failed` ora rispondono con `trace: {attempts: [...]}`: i modi che il player ha già dichiarato morti per questo clic, in ordine, ridotti al gradino a cui appartenevano (e al paese d'uscita per un tunnel), senza alcun indirizzo di rotta o token (§9.2b.8). Un clic nuovo risponde con una lista vuota; un clic salvato porta i tentativi che hanno portato all'altra sorgente; la risposta esaurita restituisce la traccia completa accanto al verdetto della sorgente. Tre test di regressione fissano la forma.
- **Documentazione:** la pagina di proxy-routing in inglese, coreano e italiano mostra `trace` nell'esempio della risposta e spiega cosa porta.

## [0.37.19] - 2026-12-19

La risposta di un click esaurito nomina il verdetto della sorgente senza esporre un indirizzo di rotta.

### Corretto

- **Le risposte di rifiuto ripuliscono gli indirizzi di rotta (§9.2b.8, §9.2b.9).** `POST /v1/playback/failed` e il `503` di `POST /v1/resolve` potevano rimandare al client il verdetto di rotta registrato dal router — per esempio `pool <address>: HTTP 403 the source's own CDN says ...`. Ora entrambe le risposte passano il motivo attraverso lo stesso ripulitore di indirizzi usato da `/v1/stats` e dalla riga di log: un IPv4 o un `hostname:port` di proxy diventano `<route>`, mentre restano le parole della sorgente. Test di regressione fissano entrambe le risposte.
- **Documentazione:** la pagina di proxy-routing in inglese, coreano e italiano afferma che il rifiuto restituito al client segue la stessa regola senza indirizzi di `/v1/stats` e del log del backend.

## [0.37.18] - 2026-12-19

L'adapter nuunoo chiede la pagina embed dell'host del player con il Referer del front stesso: l'embed risponde per header e nomina la pull zone viva solo se interrogato così.

### Corretto

- **L'hop embed di nuunoo porta il Referer del front (§9.2b, §18).** Misurato live il 2026-12-19: lo stesso embed del player nominava una pull zone sospesa senza referer e il pool vivo con il referer del front. `NunooAdapter.resolve` ora manda `Referer: <front>/` sulla richiesta embed e su ogni ritentativo, derivato dall'indirizzo che il finder ha risolto in quel momento, mai una costante; un test di regressione fissa l'header.
- **Documentazione:** il report dello spike nuunoo in inglese, coreano e italiano registra l'embed condizionato dall'header e la risposta di zona sospesa del CDN misurata in questa data. Entrambe le pull zone hanno risposto con la pagina del CDN "domain suspended or not configured" dalla nostra uscita e attraverso proxy e uscite VPN nel container di diversi paesi — un'interruzione della sorgente riportata nel gate, non una rotta che la ladder possa fabbricare finché il CDN della sorgente non torna.

## [0.37.17] - 2026-12-19

Health risponde mentre il finder sta ancora cercando un front, e una pagina oltre la fine di un archivio non manda più il finder a cercare né apre il breaker.

### Corretto

- **Health e breaker leggono l'indirizzo ricordato e non avviano mai una ricerca di discovery sul web (§9.2, §16.5).** `Poller.breaker_state` usava `adapter.base_url`, che chiedeva un front al finder quando nessuno era ricordato: mentre dramacool veniva scoperto, `/v1/health` aspettava quella ricerca e l'healthcheck del container andava in timeout. Ora legge l'indirizzo già noto (`SourceAdapter.known_base_url`); un front sconosciuto viene riportato senza breaker.
- **Un errore client semplice è una risposta di un host sano, non un front trasferito (§15.5).** Una risposta 4xx diversa da 401/403/429 — per esempio un `?page=N` di WordPress oltre l'ultima pagina — veniva contata come fallimento del breaker e ritirava l'host ricordato, così ogni pagina più profonda avviava un altro ciclo di discovery. `FetchError` ora porta lo stato; solo 5xx/401/403/429/errori di rete contano per il breaker e ritirano il front, mentre l'adapter riporta comunque l'errore. Due test di regressione fissano il percorso di health e i due lati della regola di ritiro.
- **Documentazione:** la pagina di architettura in inglese, coreano e italiano ora descrive il comportamento di health/breaker e cosa il client HTTP conta come fallimento dell'host.

## [0.37.16] - 2026-12-19

dramacool lascia una selezione parcheggiata: la corsia del catalogo comunitario è attiva e legge dal vivo categorie WordPress, elenchi, ricerca, sinossi, URL della locandina, tracce dei sottotitoli e la catena del player della sorgente, risolvendo attraverso la scala.

### Aggiunto

- **dramacool è un adapter live attivo (§0B.3, §9.2, §9.2a, §20 passo 15).** Lo spike live del 2026-12-19 ha dimostrato che il front corrente della famiglia serve una lista di categorie REST di WordPress e un feed di post (un post per episodio, con `slug`, `link`, `date_gmt` e `title.rendered`), pagine di dettaglio serie a `/drama-detail/<series-slug>/` con la sinossi della sorgente sotto `Description:` e un URL di locandina in `og:image` / nell'immagine di copertina, e un endpoint di ricerca live. L'adapter vive in `backend/krstream/adapters/dramacool.py`; i suoi test usano solo letterali inline. La regola di discovery ora prova il front live con i marcatori `wp-json`, `category/korean-drama` e `drama-detail`.
- **La riproduzione segue la catena del player della sorgente attraverso la scala (§9.2b, §18).** La pagina episodio nomina l'iframe del player; la pagina embed porta il JSON `player-payload` che nomina il proprio endpoint sorgente; quell'endpoint risponde con l'URL HLS e le tracce dei sottotitoli. Embed, endpoint sorgente, host dei media e sottotitoli richiedono il Referer che la sorgente stessa nomina; il client HTTP ha guadagnato header opzionali per richiesta (bypassando la cache per le risposte condizionate dagli header), e l'adapter passa il Referer accettato al client e alla scala. Un `503` ritentabile ("source may be busy") viene ritentato un numero limitato di volte prima che l'adapter segnali l'episodio non disponibile.
- **Metadati per elemento (§9.2a).** Sinossi e locandina sono estratte dalla pagina di dettaglio della serie; la pagina di dettaglio di un film persiste gli stessi metadati sulla sua riga; la ricerca apre, dentro un budget limitato, le prime poche serie distinte per locandina e sinossi. Le locandine delle serie vengono propagate agli endpoint di elenco, così `/v1/news`, `/v1/series`, episodi e ricerca portano l'URL dell'artwork della sorgente.
- **I polling ripetuti restano stabili (§15.5).** Il `payload_hash` di un elemento è calcolato sui metadati uniti e le etichette di tempo relativo della sorgente restano etichette invece di suggerimenti di pubblicazione, così un identico secondo polling non crea duplicati e non segnala aggiornamenti spuri.

### Cambiato

- **L'insieme attivo predefinito ora include dramacool.** `DEFAULT_ADAPTERS` è `dotoritv,nunoo,dramacool,viki,kiwidisk`, così un nuovo deploy lo elenca in `/v1/sources` e nei Canali dell'add-on col suo nome reale senza modifica sul host; `KRSTREAM_ADAPTERS` resta una lista facoltativa di restringimento.
- **La documentazione in inglese, coreano e italiano** ora descrive dramacool come corsia live attiva del catalogo comunitario, includendo la voce del registro sorgenti per il nuovo spike del 2026-12-19, il riferimento di configurazione, l'architettura e le tabelle di stato.

## [0.37.15] - 2026-12-19

L'ingresso pubblico viene nominato senza la porta HTTPS predefinita, così gli indirizzi relay consegnati a un client remoto non portano un `:443` ridondante.

### Corretto

- **Una porta predefinita riportata dal reverse proxy non viene più scritta negli URL assoluti (§16.3).** Quando un proxy fidato inoltrava `X-Forwarded-Proto: https` con `X-Forwarded-Port: 443`, l'ingresso veniva costruito come `https://<name>:443` e ogni base relay consegnata dal backend portava quella porta. Ora `Caller.entry_point` omette la porta predefinita dello schema (443 per https, 80 per http) e conserva una porta non predefinita; due test fissano entrambi i lati.

## [0.37.14] - 2026-12-19

Il servizio in background esegue subito il codice appena installato da un aggiornamento automatico all'avvio di Kodi, invece di tenere la versione precedente fino al riavvio successivo.

### Corretto

- **Il servizio di riproduzione ricarica i moduli dell'add-on dopo un aggiornamento installato (§11).** Il servizio parte al login di Kodi prima di qualsiasi menu: quando il controllo della release sostituisce i file dell'add-on, i moduli già importati restano alla versione precedente per il resto della sessione Kodi mentre il plugin e i menu usano già quella nuova. Dopo un aggiornamento installato il servizio rimuove i moduli dell'add-on da `sys.modules` e reimporta il servizio dall'albero appena scritto, poi esegue l'inseguitore di riproduzione di quella versione. Una ricarica che fallisce viene registrata nel log e il servizio già caricato continua a funzionare. Quattro test fissano la ricarica, la sua assenza senza aggiornamento e la caduta su errore.
- **Documentazione:** la pagina dell'auto-aggiornamento in inglese, coreano e italiano ora dice che dopo un aggiornamento all'avvio il servizio esegue subito i moduli appena scritti, e l'esempio di log mostra la riga `playback service running`.

## [0.37.13] - 2026-12-18

Una rotta che Kodi non è riuscito ad aprire non chiude più il passaggio in silenzio: il servizio chiede al backend il modo successivo di riproduzione come per un flusso esaurito.

### Corretto

- **Una rotta rifiutata sulla soglia da Kodi è una rotta morta, non un annullamento dell'utente (§11, §9.2b.1).** Quando una rotta consegnata non si apre prima di qualsiasi fotogramma (misurato sul box: una rotta relay il cui URL ha risposto HTTP 428), Kodi chiude il player e solleva il callback stopped senza errore; il servizio leggeva quello stop prima del primo fotogramma come annullamento dell'utente e cancellava la nota di passaggio, così `/v1/playback/failed` non veniva mai chiamato e il gradino successivo della scala non veniva mai offerto. Un passaggio che non ha mai mostrato un fotogramma e il cui player si è chiuso viene ora sostituito come un flusso esaurito, mentre uno stop dopo un fotogramma resta la decisione dell'utente. Un test di regressione fissa l'apertura rifiutata.
- **Documentazione:** la pagina di avvio rapido in inglese, coreano e italiano non dice più che l'installazione non ha un dominio pubblico; ora nomina l'ingresso HTTPS opzionale dietro reverse proxy e che lì la chiave API è la credenziale per internet (la password solo LAN/VPN resta come documentato).

## [0.37.12] - 2026-12-18

Una rotta che finisce sulla soglia non viene più presa per un annullamento dell'apertura da parte dell'utente: il servizio chiede al backend il modo successivo di riproduzione invece di abbandonare silenziosamente la riproduzione.

### Corretto

- **Un flusso che finisce prima del primo fotogramma è una rotta morta, non uno stop dell'utente (§11, §9.2b.1).** Quando il servizio aveva consegnato una rotta sostitutiva e il player di Kodi ha segnalato la fine di quel flusso prima di qualsiasi fotogramma (misurato sul box: una risposta relay-proxy esaurita sei secondi dopo l'apertura), il servizio ha letto il callback ended come un annullamento dell'utente e ha cancellato la nota di passaggio. Lo spettatore restava con il player fermo e `/v1/playback/failed` non veniva mai chiamato. Un flusso che finisce prima di un fotogramma ora è trattato come una rotta che non ha riprodotto: il modo successivo viene dimostrato e consegnato, mentre uno stop dell'utente (callback stopped prima di un fotogramma) chiude ancora in silenzio il passaggio. Un test di regressione fissa entrambi i lati.

## [0.37.11] - 2026-12-18

Un lungo elenco di episodi non ricostruisce più la pagina del programma per ogni episodio: il poll di nunoo analizza ogni pagina del programma una sola volta, così il poll finisce in pochi secondi e smette di affamare l'API.

### Corretto

- **La sinossi della pagina si legge una volta per pagina del programma, non una volta per episodio (§9.2a, §15.5).** `parse_episodes` chiamava `parse_description(html)` dentro il ciclo sulle righe degli episodi, quindi un programma di lunga durata (centinaia di episodi su una pagina) ri-analizzava l'intero documento per ogni voce. Il backfill dei metadati percorre fino a 120 pagine per poll, lasciando un thread di poll a piena CPU per minuti e rallentando ogni risposta dell'API (`/v1/news` impiegava 20–56 s durante un poll). Ora `parse_program` costruisce l'albero una sola volta e legge da lì sia la sinossi della pagina sia ogni episodio, e `enrich` usa la stessa singola analisi. Misurato su una pagina live di 612 episodi (650.218 byte): una analisi richiede 0,10 s invece di decine di secondi. Due test di regressione fissano una sola analisi del documento per pagina.

## [0.37.10] - 2026-12-18

Il gradino relay-VPN non uccide più un tunnel funzionante per un'opzione spinta non fatale, e un tentativo fallito non lascia client OpenVPN né profili temporanei nel container.

### Corretto

- **Un'opzione spinta che OpenVPN registra come errore non è un tunnel morto (§9.2b.4).** Con `--route-nopull`, un server che spinge `dhcp-option` o `redirect-gateway` fa scrivere a OpenVPN `Options error: ... ([PUSH-OPTIONS])` e completa comunque l'handshake. Quella riga era trattata come fatale, così un profilo funzionante veniva riportato come `tunnel did not come up`. Ora solo `Exiting due to fatal error`, `AUTH_FAILED` e un dispositivo TUN/TAP non apribile interrompono subito l'attesa, insieme al controllo di vita del pidfile.
- **Un demone avviato da un tentativo fallito viene fermato e i suoi file rimossi (§9.2b.4, §9.2b.7).** Il pidfile di OpenVPN era registrato solo dopo il successo dei comandi di rotta e regola, quindi un errore nella finestra di attesa, nella rotta o nella regola lasciava il demone vivo con un log cancellato nella `/tmp` da 16 MB del container finché il filesystem si riempiva. Ora il pidfile è registrato appena parte il demone; la pulizia lo ferma (SIGTERM, poi SIGKILL entro un'attesa limitata, verificati con pidfile e command line in `/proc`), rimuove i file pid e log e cancella l'intera directory privata del profilo anche quando una scrittura fallita ha lasciato un file.
- **La diagnostica del tunnel sopravvive a una `/tmp` piena (§9.2b.9).** Il dettaglio di un `OSError` include ora il messaggio di sistema (per esempio `No space left on device`) e non solo la classe dell'eccezione; OpenVPN gira a verbosità 1, così un tunnel stabile scrive meno righe sulla piccola tmpfs.
- **Documenti:** i documenti della scala di uscita in inglese, coreano e italiano ora dicono che un'opzione spinta rifiutata da OpenVPN non è fatale e che la pulizia rimuove il demone e il profilo temporaneo.

## [0.37.9] - 2026-12-18

Il gradino relay-VPN ora raggiunge e mantiene un tunnel funzionante: gli endpoint classificati rispettano il protocollo e vengono controllati sulla prontezza, un'uscita fallita è ricordata per host, la profondità predefinita del clic raggiunge i modi VPN dopo un piano proxy completo e la prima richiesta nel tunnel riceve un proprio budget.

### Corretto

- **La scala raggiunge i modi relay-VPN dopo un piano proxy completo (§9.2b.1, §9.2b.4).** `KRSTREAM_LADDER_DEPTH` era dodici mentre un clic può portare dieci rotte proxy prima del gradino VPN, quindi l'ultimo endpoint del tunnel veniva tagliato. Il valore predefinito è ora sedici (`KRSTREAM_LADDER_DEPTH`) e gli endpoint VPN ordinati vengono offerti dopo il pool.
- **Un endpoint VPN UDP non viene più scartato da una sonda TCP (§9.2b.2, §9.2b.3, §9.2b.4).** La verifica di raggiungibilità sondava il remoto via TCP anche quando il profilo OpenVPN parlava UDP (il predefinito quando `proto` manca), rifiutando uscite funzionanti prima dell'handshake. Ora solo i profili TCP vengono controllati col socket; UDP è lasciato a OpenVPN.
- **Un tunnel conta solo quando OpenVPN dichiara di essere pronto (§9.2b.4, §9.2b.9).** L'attesa legge il log di OpenVPN e richiede `Initialization Sequence Completed` più l'interfaccia, e fallisce subito su errori fatali, di opzioni o di autenticazione invece di consumare l'intera finestra di avvio. Il log viene eliminato con il tunnel.
- **Un dial bloccato su un tunnel fallito viene registrato per endpoint e host media (§9.2b.2, §9.2b.4).** Il relay passa ora l'host al dial bloccato, così un'uscita irraggiungibile scende per quell'host invece di essere proposta di nuovo per prima al clic successivo; un endpoint fallito di recente perde anche priorità nella classifica del pool per 30 minuti.
- **La prima richiesta attraverso un tunnel riceve un budget da tunnel (§9.2b.5, §9.2b.6).** I fetch VPN usano ora fino a 8 s per tentativo e un budget di apertura di 12 s invece dei 4 s e 9 s del proxy, trasformando meno spesso una lenta uscita gratuita nel metodo successivo e restando sotto la finestra di prova di Kodi.
- **Documentazione:** il documento della scala di uscita in inglese, coreano e italiano ora riporta il valore predefinito di sedici rotte e le regole di raggiungibilità, prontezza e budget della VPN.

## [0.37.8] - 2026-12-18

La riproduzione non si ferma più da sola a metà stream: la capability del relay sopravvive a un film lungo, il corpo aperto riceve il timeout di streaming, un corpo ripreso mantiene le intestazioni e una risposta intera che dichiara i byte range viene letta su due connessioni.

### Corretto

- **Uno stream lungo mantiene la capability del relay (§9.2b.5, §11).** Il token del relay aveva una finestra di emissione fissa, quindi un film più lungo falliva alla successiva richiesta di manifest o segmento e si fermava. Ora ogni richiesta che usa un token vivo ne sposta la scadenza in avanti; un token inattivo scade al suo orario originale.
- **Il corpo upstream del relay non eredita più il timeout breve dell'apertura (§9.2b.5).** Le intestazioni sono limitate perché una rotta morta rifiuti in fretta, ma lo stesso socket teneva quel timeout di pochi secondi mentre arrivava il corpo, trasformando una pausa normale tra pacchetti in un abort a metà stream. Una volta aperta la rotta, il corpo riceve il timeout di streaming.
- **Un corpo ripreso mantiene le intestazioni del grant (§9.2b.5).** Quando un proxy moriva a metà segmento e il relay chiedeva alla rotta successiva dallo stesso offset, inviava le intestazioni della richiesta del client invece di `Referer`/user-agent/cookie del grant; ora la rotta successiva riceve gli stessi metadati necessari allo stream.
- **Una grande risposta intera che dichiara i byte range viene letta a finestre come una 206 (§9.2b.5).** Il fan-out a due connessioni scattava solo su `206`; una sorgente che rispondeva l'intero oggetto con `200` e `Accept-Ranges: bytes` restava su una sola connessione limitata e affamava. Ora viene letta a finestre ranged in ordine di oggetto, nello stesso budget per host.
- **Uno stream che ha segnalato la diretta affamata riceve comunque il gradino del relay (§9.2b.1).** Il filtro dei fallimenti toglieva `direct` dal piano prima che il relay controllasse se la nostra uscita rispondeva, quindi il relay spariva con la diretta fallita. Ora la nostra uscita si giudica dal piano non filtrato e il relay viene offerto subito dopo.
- **La scoperta VPN non abbatte più il tunnel tra due segmenti HLS (§9.2b.4, §9.2b.6).** Il controllo di occupazione contava solo un corpo relay attivo, che va inattivo tra un segmento e l'altro. Ora un uso recente del tunnel lo protegge per una finestra di grazia, mentre uno stream davvero attivo tiene ancora il suo slot.
- **L'add-on dà alla rotta relay di ricambio il proprio budget di prova (§11).** La prova di ricambio usava un timeout fisso di 8 s anche per i metodi relay; ora usa la finestra più lunga del metodo, così una rotta relay lenta ma funzionante non viene dichiarata morta.

## [0.37.7] - 2026-12-17

kiwidisk ha lasciato lo stato di stub: ora legge il catalogo pubblico live (navigazione, browse, ricerca, sinossi e URL della locandina della sorgente) come adapter attivo, e riporta con chiarezza tramite `resolve` il proprio cancello di riproduzione login/a pagamento invece di inventare un URL.

### Aggiunto

- **kiwidisk è un indicizzatore live attivo (§0B.4, §9.2, §9.2a, §20 passo 17).** Lo spike live del 2026-12-17 ha provato cosa il servizio pubblico serve a un client HTTP anonimo: i sottomenu TV e film renderizzati dal server su `/content/today` diventano le categorie senza nulla di hardcoded; le schede di browse e ricerca portano titolo, marcatore episodio, data e URL della locandina; la pagina di visualizzazione stampa la sinossi della sorgente dentro `intro-content`, e la locandina è l'URL dell'artwork che l'host della sorgente serve senza Referer né cookie, quindi è hotlinkabile e viene passata a Kodi assoluta e così com'è. L'adapter vive in `backend/krstream/adapters/kiwidisk.py`; i suoi test usano solo letterali inline.
- **La riproduzione è riportata bloccata dal cancello della sorgente stessa (§0B.4, §18).** Il player si apre con una POST a `/content/downplay_check`; in anonimo risponde `{"code":-2,"msg":"로그인이 필요합니다."}` (login richiesto) e un indirizzo media viene rilasciato solo con una seconda POST dentro una sessione autenticata a pagamento. Poiché l'adapter emette solo GET e un relay, proxy o VPN cambia solo l'origine della richiesta, `POST /v1/resolve` risponde 501 nominando il blocco login/a pagamento — mai un URL inventato e mai una risposta vuota silenziosa. Le credenziali dell'account, se un operatore possiede un account a pagamento, vivono solo nel segreto sull'host (`KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD`, mode 600).

### Cambiato

- **L'insieme attivo predefinito ora include kiwidisk.** `DEFAULT_ADAPTERS` è `dotoritv,nunoo,viki,kiwidisk`, quindi un deploy nuovo lo elenca in `/v1/sources` e nei Canali dell'add-on col suo nome reale senza modifiche all'host; `KRSTREAM_ADAPTERS` resta una lista opzionale di restringimento. Le etichette di categoria coreane dalla navigazione live si classificano nel menu TV in `models.py`.
- **La documentazione in inglese, coreano e italiano** descrive ora kiwidisk come indicizzatore live del catalogo attivo con il blocco di riproduzione onesto, inclusa la voce del registro delle sorgenti, la configurazione, l'architettura, le FAQ e il troubleshooting.

## [0.37.6] - 2026-12-15

La risposta di salute rileggeva l'intero catalogo a ogni sonda, il log stampava quale proxy portava uno stream, e la nota di passaggio teneva su disco le credenziali del clic.

### Corretto

- **I contatori del catalogo dietro `/v1/health` si rispondono da un indice (§9.2b.8, §9.2).** Il
  raggruppamento per sorgente su ogni elemento è la base della risposta di salute, e `items` non aveva
  un indice per farlo: misurato sulla macchina 0,51 s su 65k righe, su un host il cui carico sta intorno
  a 3 per gli altri stack di casa. Un indice coprente su `(source, series_id)` riporta gli stessi numeri
  in 0,18 s, e la sonda dell'immagine ora lascia spazio a un host caricato — tre fallimenti di fila
  restano richiesti, ma una singola risposta lenta non fa più uccidere dal watchdog dell'host un backend
  che sta rispondendo bene, né finisce a referto come riavvio.
- **Il log e il messaggio nominano il gradino, mai l'uscita (§11, §9.2b.8, §13.3).** `kodi.log`
  stampava l'etichetta che il servizio conia per distinguere una rotta dalla successiva, quindi si
  poteva leggere `relay-proxy:sticky <indirizzo>` — un indirizzo proxy è dato di runtime (§13.3), e un
  log è un file che gli utenti incollano in una discussione di supporto. L'add-on ora riduce
  l'etichetta al suo tipo (`direct`, `relay`, `relay-proxy:pool`, `relay-vpn:KR`) sia nel log sia nel
  messaggio "ogni rotta ha fallito"; l'etichetta riferita al servizio resta invariata, quindi una rotta
  morta è ancora contata come morta.
- **La nota di passaggio tiene solo ciò che il servizio legge (§9.2b.5, §13.1).** La nota scritta tra
  il plugin e il suo servizio conteneva l'intero metodo dietro una rotta — un token di relay, la base
  del relay, le intestazioni della sorgente e un cookie di sessione — in un file leggibile da tutti,
  dove sopravviveva al clic a cui apparteneva. Ora porta l'elemento, l'indirizzo consegnato a Kodi, il
  nome della rotta e quelli già morti, si scrive leggibile dal solo proprietario, e una nota nuova
  sostituisce la vecchia atomicamente come prima.

## [0.37.5] - 2026-12-15

Una chiamata che arrivava dall'ingresso pubblico veniva ancora trattata come traffico LAN quando il proxy nominava un indirizzo di casa, e questo apriva l'interfaccia web e la credenziale a password a internet.

### Sicurezza

- **Una richiesta arrivata dal proxy nominato è pubblica, qualunque indirizzo nomini la sua catena
  (§16.2, §16.4).** La regola di provenienza leggeva l'ultimo indirizzo di `X-Forwarded-For` e
  concedeva i diritti LAN quando era privato. Attraverso il proxy dell'operatore è sempre così per un
  client di casa — e per un client pubblico il cui indirizzo NAT il proxy accoda, la regola poteva
  essere guidata allo stesso modo. Misurato dal vivo: `/v1/health` dal nome pubblico riportava
  `proxied: true` e `public: false`, `/web/login` rispondeva `200` con un form, e una password sarebbe
  stata accettata. La regola ora decide sul percorso di arrivo: il proxy è la porta internet, quindi
  tutto ciò che inoltra è pubblico, e i diritti LAN/VPN vengono solo da una connessione diretta privata
  o loopback — che è ciò che "una connessione diretta" ha sempre significato. I due test che avevano
  codificato il vecchio comportamento come attesa ora affermano l'opposto, e il riferimento di
  configurazione lo dice nelle tre lingue.

### Corretto

- **La pagina player di Viki si chiede al client web, non all'API (§14).** Vedi 0.37.4: il percorso
  della pagina era unito alla base dell'API risolta dal finder, quindi un clic rispondeva `502` invece
  del `501` progettato.

## [0.37.4] - 2026-12-15

La pagina player veniva chiesta all'host dell'API, che risponde 400: ora la corsia nomina la pagina dove vive davvero.

### Corretto

- **La pagina player di Viki si legge dal client web, non dall'API (§14, §9.2b.1).** La base
  dell'adapter è l'API da cui arriva il catalogo, e il percorso della pagina veniva unito a quella, così
  ogni clic rispondeva `502` (l'host dell'API rifiuta un percorso di pagina con `400`) invece del rifiuto
  progettato. Ora la pagina è risolta sull'indirizzo del client web; il clic su un episodio raggiunge la
  pagina, legge lo stream che incorpora, trova la protezione e risponde lo stesso `501` progettato
  introdotto dalla release precedente. Il test di regressione fissa ora l'host della pagina a quello del
  client web e verifica che non sia la base del finder, così l'errore non può tornare come attesa.

## [0.37.3] - 2026-12-15

Una corsia che non sapeva dire cosa proteggesse i suoi stream ora lo dice, perché la pagina player della sorgente risponde cosa riprodurrebbe e lo stream stesso nomina il suo key system.

### Modificato

- **La corsia di consultazione risolve attraverso la pagina player della sorgente (§9.2b.1, §14).** La
  pagina che un episodio ha sul client web del provider incorpora lo stream che riprodurrebbe, con le
  sequenze JSON protette, insieme alle tracce di sottotitoli che porta con sé; una richiesta, della
  stessa forma che il resto della corsia già fa, letta a ogni clic e mai salvata. L'adapter risponde
  quello stream con il `Referer` e l'`Origin` della pagina, e consegna le tracce di sottotitoli al
  client come dati (§11, sottotitoli).
- **Uno stream protetto viene rifiutato nominando la protezione (§10.3, §14.3, §13.2b.4).** `resolve`
  rispondeva `501` dicendo che la riproduzione "resta con l'add-on comunitario sul box" — un'affermazione
  che questo progetto non ha mai fatto e che la sorgente non sostiene. Ora si legge il manifest (master,
  poi la sua prima variante): l'HLS porta `METHOD=SAMPLE-AES` con la consegna chiavi di Apple, cioè
  FairPlay, e il manifest DASH dello stesso provider nomina PlayReady e Widevine. I segmenti sono
  cifrati, e l'indirizzo della licenza viene rilasciato solo a una richiesta firmata con la coppia del
  client app del provider, che nessuna superficie browser pubblica. Nessun gradino della scala cambia se
  una firma possa essere prodotta, e questo servizio non tiene chiavi, quindi il rifiuto nomina la
  protezione invece di fingere. Le prove e la decisione sono nel registro delle sorgenti.
- **L'add-on mostra uno stato previsto per quella risposta.** Un `501` da `/v1/resolve` è ora la stringa
  `#30121` in en/ko/it ("solo da sfogliare…") invece dell'errore HTTP generico che porta un numero di
  stato grezzo.

### Corretto

- **Deriva documentale nelle pagine della corsia stessa (§2.2, §2.5).** Le sezioni viki descrivevano
  ancora un segreto sull'host (`VIKI_APP_ID`) come primo posto da cui poteva venire l'identificativo
  client, mentre il codice non ha una via per l'operatore (§13.2b.4), e dicevano ancora che la
  riproduzione "resta fuori da questo progetto". Entrambe sono corrette nelle tre lingue, e la lettura
  della sorgente è registrata nel registro delle sorgenti.

## [0.37.2] - 2026-12-11

Un player che dice di riprodurre mentre il suo orologio segna ancora zero sta aprendo, non è fermo, così un indice CDN lento non costa più la rotta che avrebbe riprodotto.

### Corretto

- **L'orologio dello stallo parte con l'immagine, non con `isPlaying()` (§9.2b.1, §11, §18).** Misurato
  sul box: Kodi rispondeva `isPlaying` `true` circa due secondi dopo `VideoPlayer::OpenFile` mentre
  `ffmpeg` impiegava una trentina di secondi a leggere l'indice MP4 del CDN — header `HTTP 206` in
  `0.2 s`, primo fotogramma a `28 s`. Il servizio contava quell'apertura come posizione ferma,
  scambiava la rotta diretta a `25 s`, e lo scambio stesso chiudeva il player: Kodi registrava
  `Open - Error, could not open file` per la rotta appena uccisa, e la catena di rotte relay e proxy
  che seguiva non riproduceva mai. Una rotta la cui posizione non si è mossa è ora giudicata solo
  dalla finestra di avvio (`90 s`, motivo `route did not play`); le finestre di stallo e di
  denutrizione valgono dopo che un'immagine è davvero avanzata. Un orologio a zero che non parte mai
  viene comunque sostituito — dalla finestra pensata per un'apertura, non da quella per uno stream
  morto.

## [0.37.1] - 2026-12-11

Il pool di proxy non tace più dopo una buona giornata, così una rotta morta durante la notte smette di occupare il posto che spetterebbe a una viva.

### Corretto

- **Una prova ora scade (§9.2b.2, §9.2b.3, §9.2b.4).** Il ciclo di scoperta interrogava solo i
  candidati che non avevano mai risposto una volta, quindi sul box un pool di `240` indirizzi con
  `167` classificati come usabili non ricontrollava **nulla**: `checked: 0` a ogni ciclo, `retired: 0`
  per quattordici ore, e ogni candidato che aveva avuto successo una volta conservava il premio di
  quel successo molto dopo che l'indirizzo era sparito. Ora il pool ricontrolla un candidato il cui
  ultimo successo è più vecchio di `KRSTREAM_PROXY_REVERIFY_HOURS` (sei ore per impostazione
  predefinita) — dal più vecchio, dentro il lotto che un ciclo paga già — così le rotte morte
  tornano sul percorso ban/ritiro/eliminazione invece di essere consegnate a un clic. Un successo
  compra ancora la finestra; un fallimento no: una rotta che oggi rifiuta viene interrogata di nuovo
  al ciclo successivo, non lasciata in pace per sei ore sulla forza di ieri.
- **Il pool VPN segue la stessa regola.** Aveva lo stesso filtro (`successes == 0`), e con `23` dei
  `24` endpoint scoperti già provati almeno una volta non ne avrebbe mai più avviato nessuno — una
  corsia incapace di riprendersi da una sola notte storta. Una regola sola, scritta una volta e usata
  da entrambi i pool.

## [0.37.0] - 2026-12-09

Un edge che limita la banda non affama più uno stream che ha bisogno di più di una connessione, e una riga senza descrizione della sorgente non se ne inventa più una.

### Aggiunto

- **Il relay legge un oggetto su due connessioni upstream quando una non basta (§9.2b.5, §9.2b.6, §18).** Misurato sul box: l'edge media di un primario rispondeva a una singola connessione a
  `204.567 B/s` (`1,63 Mbit/s`) mentre lo stream dichiara `1.710.286 bit/s`, e consentiva esattamente
  due richieste ranged concorrenti — le altre tornavano `428`. Un player si fermava quindi dopo
  pochi secondi, mentre un decoder più lento del tempo reale sembrava "riprodurre". Ora il relay
  apre una seconda connessione ranged per lo stesso oggetto, tiene le finestre in ordine di
  oggetto e consegna al player un corpo continuo: solo in memoria, finestre limitate, nulla scritto
  su disco. Il fetch aggiuntivo viene dallo stesso budget per host upstream, così un secondo
  spettatore perde il fan-out e non lo stream; un edge occupato viene ritentato invece di far
  fallire la rotta; un manifest, un oggetto piccolo e un tunnel mantengono la connessione singola.

### Corretto

- **Nessuna descrizione pubblicata significa nessun plot (§9.2a.1, §9.2a.4, §11).** L'add-on
  riempiva un plot vuoto con il contesto del menu — il titolo della serie, l'indizio di
  pubblicazione, le altre sorgenti che portano lo stesso elemento — cioè una descrizione fabbricata
  dove la sorgente non ne pubblicava alcuna. Ora il plot porta il testo della sorgente e nient'altro,
  vuoto quando la sorgente tace; il contesto passa alla seconda riga, dove la riga già mostra la
  sua sorgente.

## [0.36.22] - 2026-12-09

Un front che inoltra le proprie pagine verso un altro dominio non viene più scambiato per la sorgente attiva, così la rotazione della famiglia viene seguita invece di lasciare la corsia ferma.

### Corretto

- **Un front che reindirizza non è l'host che serve oggi (§4.1, §4.3, §9).** Misurato sul box:
  il front di un primario ha consegnato ogni percorso — la griglia di navigazione e ogni pagina di
  programma — a un altro dominio della stessa famiglia con un `301`, e la pagina di programma è
  tornata come la home di quel dominio. Il finder continuava comunque a provare il vecchio front,
  perché il marker che cerca veniva letto dalla *destinazione del redirect*: l'indirizzo restava
  fresco per sei ore, `/v1/news` smetteva di portare la sorgente e `/v1/resolve` rispondeva "the
  page carries no player embed". La prova della pagina ora legge l'indirizzo da cui la risposta è
  arrivata davvero: quando una sonda atterra su un altro host che porta il marker della
  piattaforma, quell'host è la sorgente. Il nuovo dominio serve la pagina di programma — verificato
  dal vivo, HTTP `200`.
- **L'adapter chiede all'host che ha risposto (§9.2b, §18).** Ogni pagina che un adapter legge è
  anche un rapporto su dove vive la sorgente: quando un front inoltra una pagina a un altro host,
  il finder lo prova e lo tiene, e lo stesso percorso viene letto lì una volta, così il poll, la
  navigazione e il clic seguono il trasferimento dentro la richiesta invece di fallire fino al
  ciclo successivo. Un redirect verso un estraneo (un dominio di consenso o pubblicitario) non
  porta il marker, non viene adottato e lascia la corsia sul suo front.

## [0.36.21] - 2026-12-09

La stessa correzione della 0.36.20 — una rotta lenta ma funzionante non si auto-esclude più dalla scala — con la formattazione che la CI richiede. La 0.36.20 non è mai stata rilasciata: la CI ha rifiutato l'albero al controllo di formattazione.

### Corretto

- **Solo formattazione.** Nessun cambiamento di comportamento; le voci sotto descrivono il contenuto che questa release porta.

## [0.36.20] - 2026-12-09

Una rotta lenta ma funzionante non si auto-esclude più dalla scala, e la pazienza del clic ora corrisponde a quella che un proxy gratuito che trasporta i nostri media richiede davvero.

### Corretto

- **Il nostro orologio non è la risposta della rotta (§9.2b.2, §9.2b.1, §18).** Misurato sul box:
  l'unico indirizzo con prova contro `e6.dotoritv.com` aveva trentadue successi, ha risposto a una
  playlist master in 7,9 s e alla variante in 9,9 s — e due sonde al clic, ognuna contando un timeout
  di sei secondi come uno strike, gli hanno imposto un ban per host di venti minuti. Il clic riceveva
  poi otto indirizzi che nessuno aveva controllato e moriva su otto 502 mentre la rotta funzionante
  restava nel pool. Un tentativo che esaurisce il *nostro* tempo ora conta nei controlli e nel
  rapporto ma mai nei fallimenti consecutivi, quindi non bandisce mai la rotta né la memoria dell'host;
  un rifiuto, un reset o un nome che non risolve continuano a contare.
- **Il budget del passaggio corrisponde alla rotta (§9.2b.2).** Un proxy gratuito che trasporta i
  media di dotoritv impiega otto-dieci secondi al primo byte, quindi la sonda da otto secondi non
  dimostrava nulla. La sonda di passaggio e i salti di conferma ora hanno dodici secondi, la finestra
  totale del clic è passata da 35 s a 40 s, e il timeout della sonda è un'impostazione propria
  (`KRSTREAM_PROXY_ATTEMPT_TIMEOUT_SECONDS`, predefinito 12) invece di prendere in prestito i sei
  secondi della sonda di scoperta.

## [0.36.19] - 2026-12-09

I secondi che Kodi passa ad aprire uno stream non contano più contro la rotta, così una rotta che funziona non viene sostituita mezzo secondo dopo il suo primo fotogramma.

### Corretto

- **L'apertura non è lo stream (§9.2b.1, §4.6).** Misurato sul box: un clic su una primaria ha aperto
  la sua rotta diretta, Kodi ha bufferizzato per ventisei secondi, e il tick che per la prima volta
  ha visto il player in riproduzione è arrivato con un orologio negativo mentre la finestra di stallo
  era già stata spesa dal buffering. Il servizio ha dichiarato morta la rotta mezzo secondo dopo il
  suo primo fotogramma, ha consegnato al player una rotta relay, quella rotta ha risposto 502 e il
  film non è mai partito. L'orologio di stallo e la finestra di fame ora partono dal primo tick che
  riporta riproduzione; un orologio che resta sconosciuto *dopo* l'immagine è ancora una rotta
  ferma, così uno stream morto non può nascondersi dietro la nuova tolleranza.

## [0.36.18] - 2026-12-07

Un gradino morto costa secondi, uno stream che muore a metà segmento prosegue sulla rotta successiva, e un avvio lento non è più scambiato per un gradino che muore di fame.

### Corretto

- **Un gradino che non sa rispondere viene rifiutato dentro la finestra del player (§9.2b.1, §9.2b.6).** Sul
  box, un clic la cui intera scala rifiutava percorreva i suoi dodici gradini in diversi minuti: il budget
  di apertura del relay (16 s) era più lungo dei dodici secondi che l'add-on concede a una rotta per
  provarsi, quindi ogni gradino morto tornava come una rotta non ancora rifiutata. Ora un tentativo ha
  quattro secondi e due tentativi stanno in nove — sotto la prova del client — così una scala esaurita
  costa secondi e il gradino successivo viene chiesto mentre l'utente sta ancora aspettando.
- **Un corpo che si ferma tra due blocchi prosegue invece di chiudere lo stream (§9.2b.1, §9.2b.5).**
  Misurato: un proxy gratuito è morto dopo ~20 s di una rotta che stava riproducendo, e il relay ha chiuso
  la risposta del player benché la scala avesse ancora rotte. Ora il relay conta i byte già consegnati e
  richiede lo stesso upstream da quell'offset sulla rotta successiva — una lettura a intervallo, con un
  200 rigiocato portato allo stesso offset — così lo stream del player non riparte mai; la rotta che muore
  viene registrata contro l'host, e una concessione tunnel non viene mai ripresa altrove perché il suo
  kill-switch vieta di uscire da un altro indirizzo (`MAX_STREAM_RESUMES` limita il cammino).
- **Un avvio lento non è fame (§11).** Il servizio di riproduzione apriva la finestra del media consegnato
  all'apertura, quindi una rotta in proxy che impiegava venti secondi per il primo fotogramma veniva
  dichiarata affamata al quarantesimo secondo — il log diceva "19.9 s di immagine in 40 s" mentre lo
  stream andava a velocità reale — e veniva sostituita. Ora la finestra parte con l'immagine, quindi viene
  sostituita solo una rotta che striscia davvero.

## [0.36.17] - 2026-12-07

Il client continua a percorrere la scala finché è il backend a chiuderla, così anche da Kodi si
raggiunge l'ultimo gradino.

### Corretto

- **La catena di sostituzioni non si ferma più a sei (§9.2b.1, §11).** Sul box, una sorgente il cui host
  dei media rifiutava ogni uscita produceva rotte che riproducevano per un momento e poi si fermavano; il
  servizio di riproduzione chiudeva il clic dopo sei sostituzioni mentre `/v1/playback/failed` rispondeva
  ancora con rotte provate, così un titolo che quella sorgente porta falliva sul client dietro un backend
  la cui scala non era esaurita. Ora il servizio si ferma solo sul verdetto di esaurimento del backend o
  su una risposta che non porta alcuna rotta non ancora rifiutata; il contatore delle sostituzioni resta
  una diagnostica, e `MAX_ROUTES` è una guardia contro una risposta rotta, molto sopra la profondità di
  un clic più i carrier che un salvataggio può aprire. Anche il budget di prova per sostituzione, che
  interrompeva il cammino a 24 secondi, è sparito per la stessa ragione; ogni rotta resta provata con la
  breve richiesta a intervallo prima che il player sia invitato ad aprirla.

## [0.36.16] - 2026-12-07

La scala sale invece di far ruotare il pool, così il suo ultimo gradino può portare un clic.

### Corretto

- **Un clic ha una profondità (§9.2b.1).** Su una corsia il cui host dei media rifiuta ogni uscita — la
  pull zone del provider che risponde con la propria pagina di sospensione — `/v1/playback/failed`
  continuava a passare al player un nuovo indirizzo del pool non provato: tre metodi, poi otto, poi
  sette, nessuno riproducibile. È una risposta ripetuta, non un'escalation, e impediva di chiedere mai
  il gradino (i) — lo stesso titolo su un'altra sorgente attiva — così un titolo che solo quella
  sorgente porta poteva aspettare per sempre e un titolo con un gemello non raggiungeva mai chi lo
  porta. Un clic riceve ora al massimo `KRSTREAM_LADDER_DEPTH` rotte distinte (predefinito 12, `0` per
  nessun limite), contate dalle rotte già dichiarate morte per quell'elemento; oltre quella soglia la
  risposta passa alla sorgente che porta il titolo, poi alla traccia di ciò che è stato provato. La
  profondità appartiene al clic e alla breve finestra di memoria delle rotte, non al pool: il clic
  successivo riparte dalla scala intera.
- **Documentazione:** la profondità della scala è documentata in [instradamento dei
  media](docs/it/proxy-routing.md), la misura della sospensione nuunuu e la descrizione vuota di
  dotoritv in [sorgenti](docs/it/sources.md), in en/ko/it; `.env.example` porta la nuova opzione.

## [0.36.15] - 2026-12-07

Le nuove prove della scala sono avvolte come la pipeline si aspetta, quindi `ci` è di nuovo verde.

### Corretto

- **`ci` passa sui test di diagnosi.** I due test aggiunti in 0.36.13 e 0.36.14 erano spezzati come si
  legge il file, e `ruff format --check` lo rifiuta — `ruff check` da solo non diceva nulla, così il
  rosso è comparso solo nella pipeline, sullo stesso commit da cui è uscita la Release 0.36.13. Ora
  l'a capo segue il formatter; formattazione, lint, suite unitarie e dei parser, spec-lint e i
  controlli di lingua e versione passano insieme.

## [0.36.14] - 2026-12-07

Il verdetto della scala esaurita tiene le parole e perde l'indirizzo.

### Corretto

- **`/v1/stats` non porta mai l'indirizzo di una rotta (§9.2b.8).** Il blocco `exhausted` aggiunto in
  0.36.13 conservava la formulazione del router per il gradino che aveva risposto — `pool
  203.0.113.9:8080: HTTP 403 …` — e quella formulazione contiene l'indirizzo del proxy. Ora la
  diagnosi tiene la risposta della sorgente e sostituisce ogni indirizzo con `<route>`: l'operatore
  legge "HTTP 403 the source's own CDN says its domain is suspended" senza sapere quale uscita l'ha
  detto, sia nei contatori sia nella riga di log.

## [0.36.13] - 2026-12-07

Una scala esaurita lascia una diagnosi, e una rotta appena fallita non torna per prima.

### Corretto

- **Un click esaurito lascia una prova (§9.2b.9).** Un click la cui scala si esauriva non lasciava
  altro che un corpo di rifiuto che il player butta via: il log dell'operatore non diceva nulla, e
  l'unica traccia del *perché* l'ultimo gradino avesse fallito — un 403, un timeout, un'origine con il
  CDN spento — spariva con la risposta. Ora `/v1/stats` espone un blocco `exhausted`: quanti click si
  sono esauriti, un contatore per ogni gradino provato e l'ultimo con sorgente, elemento, host del
  media, quanti modi sono stati provati, i gradini a cui appartenevano e la risposta della sorgente
  stessa. Il log scrive la stessa riga una volta per ogni click esaurito. Un gradino è una classe, mai
  un indirizzo, e nessun token compare (§9.2b.8): `direct`, `relay`, `relay-proxy:pool`,
  `relay-vpn:KR`.
- **Un proxy che il nostro stesso fetch ha appena visto fallire perde il posto di rotta fissa
  (§9.2b.2).** "Provato per questo host" ora significa provato *e non smentito da allora*. Un proxy
  che aveva portato uno stream e poi risposto `502` a metà restava la rotta consegnata per prima, così
  il click successivo pagava i suoi secondi di apertura su una rotta che il backend aveva già visto
  fallire. Resta un candidato che il pool ordina — semplicemente non è più la rotta fissa finché un
  successo non sostituisce il fallimento, e un buon fetch basta.

## [0.36.12] - 2026-12-07

Una pagina del CDN viene nominata, mai trattata come la fine della scala.

### Corretto

- **Una pagina "domain suspended" non ferma più la scala.** Quando un edge dei media rispondeva con
  la propria pagina "Domain suspended or not configured", il router la registrava come un fatto
  dell'account e saltava ogni rung restante per quell'host — pool, relay e VPN compresi — così un
  click rispondeva `503` dopo una sola richiesta. Quella pagina non è la stessa risposta da ogni
  regione: lo stesso host può servire un paese e far atterrare un altro su quella pagina, ed è
  esattamente ciò per cui esiste la scala di egress (§9.2b). La pagina resta nominata nel verdetto e
  nel rifiuto del click, ma la scala continua a salire — diretto, relay, pool, VPN, poi lo stesso
  titolo su un'altra sorgente abilitata — e solo una scala esaurita dichiara l'host bloccato (§18).
  Nessuna rotta viene ricordata come "la sorgente è spenta": il click successivo richiede di nuovo,
  perché una sorgente che riaccende i suoi media è raggiungibile senza riavviare nulla.

## [0.36.11] - 2026-12-07

Una pagina del catalogo non ha più bisogno di un file system temporaneo che il container non ha.

### Corretto

- **Ordinare il catalogo non muore più su una directory temporanea piena.** Il servizio gira da una
  radice in sola lettura con un tmpfs volutamente minuscolo su `/tmp` (§15.4). Quando il catalogo l'ha
  superato, `/v1/series` rispondeva `500` con `database or disk is full` mentre la stessa query
  eseguita direttamente funzionava ancora: SQLite aveva versato l'ordinamento raggruppato in `/tmp`,
  dove non restava spazio. Ora gli alberi temporanei stanno in memoria (`PRAGMA temp_store = MEMORY`),
  così nessun menu dipende da un file system temporaneo che questa distribuzione non fornisce. La
  scala, il relay e il routing dei media restano intatti, e nessun byte di media è mai stato coinvolto.

## [0.36.10] - 2026-12-07

Il pool dei tunnel conserva le regioni, e l'uscita di una concessione è l'uscita che il relay diala.

### Corretto

- **Un pool pieno smette di essere il pool di una sola regione.** Il limite teneva gli endpoint che
  rispondevano prima — Giappone e Corea per la nostra uscita — così un host multimediale che rifiuta
  quelle regioni non aveva alcun tunnel, benché il catalogo elencasse uscite nelle regioni che serve.
  Ora, a pool pieno, un endpoint di un paese non ancora presente sostituisce il peggiore del paese più
  rappresentato; un endpoint già provato per uno dei nostri host non viene mai sostituito.
- **Un tunnel rimasto da un click precedente non vale più come uscita promessa.** Una concessione che
  nomina un endpoint viene dialata dal relay anche quando un altro tunnel è in piedi, così l'uscita
  riportata nella risposta è quella che porta i byte; una concessione che non ne nomina nessuno (un
  profilo dell'operatore, o un tunnel già in piedi quando nulla poteva essere classificato) usa quello
  che c'è.

## [0.36.9] - 2026-12-07

Il gradino del tunnel è un pool di uscite, non un tunnel solo, e ciò che un'uscita rifiutata ha
insegnato classifica la successiva.

### Corretto

- **Ogni endpoint classificato è un modo di riproduzione a sé.** Un host multimediale risponde a
  un'uscita del tunnel in certi paesi e la rifiuta in altri, quindi un solo modo `relay-vpn` era un
  tiro di dado: la prima uscita rappresentava tutto il gradino e, quando veniva rifiutata, al player
  non restava nulla. Ora ogni candidato che il pool ha classificato per l'host cliccato è un modo
  proprio, nell'ordine del pool, con il paese da cui esce come dato `egress` — l'indirizzo resta nella
  capability e l'etichetta è il paese più un digest.
- **La concessione diala l'endpoint che ha promesso.** Il relay non prende più il tunnel che capita di
  essere in piedi: diala esattamente l'endpoint che la sua capability ha nominato, così l'uscita
  riportata nella risposta è l'uscita che porta i byte.
- **Un'uscita rifiutata insegna al pool, per host.** Un 403 dell'host multimediale attraverso un tunnel
  è la stessa lezione di una dialata morta: viene registrato su quella coppia (endpoint, host), viene
  restituita la risposta della sorgente invece di un errore inventato, e la risposta successiva
  classifica prima un paese dove l'host risponde.

## [0.36.8] - 2026-12-07

Un candidato che non riesce a salire non consuma più l'intera finestra, e la stretta di mano non
prende più il tempo dello stream.

### Corretto

- **Un candidato morto lascia il resto della finestra al successivo.** L'avvio del tunnel era limitato
  dall'intero budget del click, così il primo candidato in classifica — raggiungibile via socket ma
  mai capace di completare la stretta di mano — consumava ogni secondo e rispondeva "nessun tunnel"
  anche quando il successivo sarebbe salito in cinque. Ora ogni candidato ha la propria porzione, la
  scala salta quello che non ce la fa, e ciò che un click ha imparato su un endpoint lo fa scendere
  nella classifica del pool per il click successivo.
- **Il primo segmento non paga la stretta di mano.** La finestra upstream del relay iniziava prima che
  il tunnel fosse composto, lasciando al fetch dei media solo il tempo che la stretta non aveva
  consumato. Ora inizia quando il tunnel trasporta.

## [0.36.7] - 2026-12-07

Un endpoint che non c'è non consuma più la finestra destinata a uno che c'è.

### Corretto

- **Un endpoint VPN morto viene saltato prima della stretta di mano, non dopo la finestra.** Il pool
  ordina i candidati secondo ciò che ha dimostrato, e un candidato non dimostrato è un'ipotesi: uno il
  cui indirizzo non risponde a un socket spendeva l'intera finestra di avvio del player su un client
  che non poteva salire, e il gradino del tunnel falliva anche quando il candidato successivo avrebbe
  funzionato. Ora ogni profilo scoperto fa provare prima, a poco costo, l'indirizzo e la porta che
  pubblica, e chi rifiuta viene saltato dentro la stessa finestra; un profilo di cui non si legge la
  riga remote viene comunque tentato, perché il client può conoscere una forma che il parser no.

## [0.36.6] - 2026-12-07

Il tunnel si apre quando il player chiede lo stream, non mentre si scrive la risposta.

### Corretto

- **Il gradino VPN non spende più la risposta del click in una stretta di mano.** Anche con un
  dispositivo che il client accetta di aprire, un endpoint pubblico impiega circa cinque secondi a
  salire: l'intera finestra che un click può spendere prima di indicare il primo metodo. Un tentativo
  durante la risposta non entrava quindi mai nel tempo, e l'ultimo gradino restava sempre assente. Ora
  la risposta nomina il gradino in base ai profili che il servizio possiede, e il relay apre il tunnel
  per il primo segmento, dentro la finestra di avvio del player e dietro il kill-switch; un gradino
  senza alcun profilo da comporre resta assente invece di comparire come errore.

## [0.36.5] - 2026-12-07

L'ultima via attorno a un rifiuto regionale ora si apre invece di scadere.

### Corretto

- **Il tunnel che la scala avvia è uno che il client accetta di aprire.** Il servizio sceglie il nome
  della propria interfaccia di rete, e il client VPN deduce il tipo di dispositivo solo da un nome che
  inizia con ``tun`` o ``tap``. ``krstream-vpn`` non inizia con nessuno dei due, quindi il client
  rifiutava di aprirla e ogni tentativo consumava tutta la finestra di avvio prima di dichiarare
  nessun tunnel: il gradino che sa costruire una rotta quando nessun proxy risponde non veniva mai
  offerto, e il pool non riusciva a dimostrare un solo endpoint. Ora il tentativo dichiara
  esplicitamente il tipo di dispositivo, l'interfaccia si apre con l'indirizzo che il suo endpoint
  assegna, e solo le richieste di relay marcate la usano.

## [0.36.4] - 2026-12-07

Un programma è una serie sola, comunque la sorgente spazi il titolo.

### Corretto

- **La spaziatura non spezza più un titolo in due.** I nomi dei programmi coreani arrivano al servizio
  sia con sia senza lo spazio che l'emittente stampa, quindi ``아는 형님`` e ``아는형님`` venivano
  indicizzati come due serie con gli episodi divisi fra loro: lo stesso programma compariva due volte
  in Notizie, Canali e Ricerca, e ogni copia teneva una parte della serie. Ora una serie si identifica
  senza gli spazi (il titolo mostrato resta il testo della sorgente, intatto) e il clic che risolve un
  titolo confronta allo stesso modo, così la scelta fra sorgenti non offre più un doppione della
  sorgente in cui l'utente si trova già. Le righe esistenti vengono riconciliate una volta all'avvio:
  le righe che rispondono alla stessa identità confluiscono nella più vecchia, i metadati che una riga
  portava restano e i suoi episodi passano alla riga conservata. Il passaggio è idempotente — rieseguirlo
  non cambia nulla.

## [0.36.3] - 2026-12-07

Il requisito di streaming del deployment è scritto dove un operatore lo cerca.

### Corretto

- **Il reverse proxy deve inoltrare `/v1/relay` senza buffer, e ora la documentazione lo dice.** Il
  servizio consegna al player un indirizzo di capacità la cui risposta resta aperta per tutta la
  riproduzione e arriva a blocchi; un proxy lasciato ai valori predefiniti la bufferizza. Il servizio
  non può cambiarlo dal suo lato, quindi il requisito — buffering della risposta disattivato, nessun
  file temporaneo, timeout di lettura e invio ampi, nessun limite alla dimensione della risposta — è
  ora indicato nel riferimento di configurazione in inglese, coreano e italiano, insieme al
  promemoria che resta un semplice pass-through e mai una regola di sicurezza.

## [0.36.2] - 2026-12-07

Una sorgente il cui CDN dichiara il dominio spento ora raggiunge il vettore al primo clic.

### Corretto

- **La sospensione si legge una volta, non una per rotta.** La sonda del clic legge la pagina
  ``domain suspended or not configured`` della sorgente prima che venga offerta qualsiasi rotta; la
  risposta però nominava comunque il relay e il pool, così il lettore spendeva la finestra di avvio
  su otto rotte che potevano solo leggere la stessa pagina. Una sospensione appena vista dalla sonda
  ora chiude subito la scala della sorgente e il clic riceve lo stesso titolo da un'altra sorgente
  abilitata, senza rotte da far fallire prima.

## [0.36.1] - 2026-12-07

L'ultimo gradino ora trova la sorgente che riesce davvero a riprodurre un titolo, non il suo guscio
vuoto.

### Corretto

- **Un vettore è una serie con qualcosa da riprodurre.** Quando una sorgente rinomina un programma,
  i suoi episodi passano alla nuova riga di serie e quella vecchia resta vuota. L'elenco
  inter-sorgente e l'ultimo gradino della scala leggevano prima quella riga vuota, quindi «dove
  altro è questo titolo?» offriva una serie che non apre niente, e un clic la cui sorgente non
  riusciva a riprodurlo veniva rifiutato anche se un'altra sorgente abilitata portava proprio quel
  programma con i suoi episodi. Ora si offre solo una serie con episodi, e quando una sorgente
  tiene un titolo con due grafie viene nominata la riga che porta i media.
- **Il guscio vuoto viene rimosso.** Quando l'ultimo episodio di una serie passa alla riga sotto cui
  la sorgente lo archivia ora, la riga di serie abbandonata viene cancellata invece di accumularsi;
  torna, con contenuto, se la sorgente rinomina di nuovo il programma.

## [0.36.0] - 2026-12-07

Un clic che la sua sorgente non riesce a riprodurre riceve ora lo stesso titolo da un'altra sorgente
abilitata, invece di un messaggio.

### Aggiunto

- **L'ultimo gradino della scala esiste davvero.** Quando i modi di riprodurre di una sorgente sono
  esauriti — una CDN con il dominio spento non si ripara con nessun proxy o tunnel — il servizio
  cerca la stessa serie su un'altra sorgente abilitata e risponde allo stesso clic con l'episodio
  corrispondente: lo stesso numero di episodio quando entrambe lo numerano, altrimenti quello uscito
  lo stesso giorno, altrimenti il più recente di quella serie. La risposta nomina la sorgente che
  riproduce, l'add-on dice «riproduzione da …» e continua dalla prima rotta di quella sorgente. Un
  clic già salvato una volta non torna mai alla sorgente che ha fallito, così due corsie morte non
  possono rimbalzarsi.

## [0.35.3] - 2026-12-07

La finestra del tunnel di un click ora limita ogni comando del dial, non solo le pause tra un
endpoint e l'altro.

### Corretto

- **L'intera sequenza di avvio sta nella finestra del click.** Il budget era controllato solo prima
  di ogni endpoint, così un avvio poteva comunque eseguire più comandi al timeout pieno e un click a
  cui erano stati dati pochi secondi attendeva minuti per una risposta che non avrebbe mai dovuto
  attendere. Ogni comando di avvio riceve ora ciò che resta della finestra, e una finestra esaurita
  ferma il dial dov'è; il teardown mantiene un breve limite fisso così ciò che era a metà viene
  comunque rimosso.

## [0.35.2] - 2026-12-07

Una prova del tunnel in background non blocca più il servizio mentre gira.

### Corretto

- **Health e il click leggono un'istantanea invece del lock del dial.** L'egress VPN teneva un solo
  lock per l'intero dial — fino al timeout di avvio per ogni endpoint — così `/v1/health` mancava il
  controllo da cinque secondi e `/v1/resolve` poteva attendere minuti dietro un ciclo di discovery che
  sondava endpoint morti. Lo stato del tunnel è ora un'istantanea sotto la propria guardia, mai tenuta
  attraverso un comando, un socket o una scansione del filesystem, mentre un secondo lock serializza
  avvii e arresti.
- **Il rung tunnel di un click ora ha una finestra.** Portare su un tunnel per un click può attendere
  dietro un dial in corso e spendere tempo di dial solo entro pochi secondi; un tunnel che non ci sta
  è un rung assente da quella risposta, mai una richiesta trattenuta, e il ciclo in background prova un
  endpoint per il click successivo.
- **Un tunnel caduto tra la resolve e il primo segmento viene rialzato una volta**, entro la finestra
  di avvio del player e per quel media host, invece di consegnare al player un rung morto.

## [0.35.1] - 2026-12-07

La cronologia che la griglia porta nel percorso della copertina ora vale anche per il catalogo
indicizzato prima che la si leggesse, quindi lo scaffale è ordinato correttamente fin dal primo
avvio.

### Corretto

- **Le righe salvate prima che `posted_at` esistesse prendono il mese dall'URL del poster che già
  contengono.** Il valore è derivato dal bucket di upload nel percorso salvato — nessuna rete,
  nessun fatto nuovo — così serie ed episodi sono ordinati per uscita fin dal primo avvio invece di
  seguire la camminata finché ogni pagina non viene riletta. Una riga che ha già un valore non viene
  mai toccata, e un percorso che non nomina un mese reale resta senza.

## [0.35.0] - 2026-12-07

I cataloghi di entrambe le primarie vengono camminati fino al loro archivio, e una corsia la cui
griglia non stampa una data di uscita viene ordinata con la cronologia che la sua stessa pagina porta.

### Corretto

- **Un archivio profondo ora viene raggiunto.** Il budget di pagine di un polling si spende su una
  sola corsia finché quella corsia non finisce, invece di una pagina su ogni corsia, e la posizione di
  ogni corsia — cursore, ultima pagina misurata, scostamento di rango, scadenza dello sweep — è
  salvata accanto al catalogo, così un riavvio o un deploy riprende la camminata invece di ricominciare
  dalla pagina 2. Una corsia profonda centinaia di pagine avanzava meno di una pagina per polling e il
  suo catalogo più profondo non veniva mai letto.
- **L'intera serie di un programma è in elenco.** La pagina programma viene letta una volta per la
  sinossi e per gli episodi, e una voce il cui titolo non porta una data (`제14회`) resta col numero
  che la sorgente stessa le dà invece di essere scartata — un programma di quattordici episodi non
  appare più come una voce sola.
- **Serie ed episodi sono ordinati per uscita, dal più recente.** Dove la griglia non stampa una data,
  il mese che il percorso della copertina della sorgente nomina (`/uploads/movie/YYMM/`) vale come
  cronologia; solo un elemento che non ha né l'una né l'altro ricade sull'istante in cui è stato visto
  per la prima volta. Gli episodi nello stesso mese si ordinano per il numero stampato.

### Cambiato

- La passata dei metadati e la camminata profonda condividono una lettura per pagina programma, quindi
  il catalogo si riempie con richieste che il polling faceva già.
- Una serie rimasta senza righe dopo che la sua lista episodi è stata raggruppata sotto la card non è
  più in elenco.

## [0.34.4] - 2026-12-06

Un edge media il cui dominio è spento ora fa fallire un clic in circa un secondo invece di percorrere
il pool per minuti.

### Corretto

- **Un dominio CDN morto non costa più l'intera scala a un clic.** Quando l'edge media della sorgente
  risponde con la propria pagina "domain suspended or not configured", il verdetto resta memorizzato
  per quell'host per qualche minuto, il pool non viene setacciato (ogni indirizzo leggerebbe la stessa
  pagina), non viene inventata alcuna via di riproduzione e `/v1/resolve` rifiuta subito con quel
  motivo nel dettaglio.
- **Un tentativo non può più durare più del budget della richiesta.** Il timeout di ogni rotta è
  limitato a quanto resta della scadenza del chiamante, così un host che non risponde fallisce
  subito invece di trasformare un clic nella somma dei timeout di tutte le rotte.

## [0.34.3] - 2026-12-06

Un edge media che ha spento il proprio dominio viene riportato come un fatto della sorgente, non
come un pool che non ha trovato nulla.

### Modificato

- **Un dominio CDN sospeso si legge per quello che è.** Quando l'host media della sorgente risponde
  con la pagina dell'edge "domain suspended or not configured", il rifiuto del clic riporta quel
  verdetto. Nessun proxy, relay o tunnel può cambiare una sospensione a livello di account, e
  l'operatore ora distingue una corsia bloccata da una sorgente il cui account media è spento
  (§9.2b.9). Ogni altra risposta si comporta come prima.

## [0.34.2] - 2026-12-06

Il feed delle novità conserva la cronologia di uscita ora che viene letto anche l'archivio profondo:
una riga che la sorgente ha datato non finisce mai sotto una che non lo è.

### Corretto

- **Un archivio letto oggi sembrava l'uscita di oggi.** `/v1/news` ordinava per ora di pubblicazione
  e ripiegava sull'istante di scoperta quando la sorgente non ne pubblicava una. Era innocuo finché
  si interrogava solo la pagina 1; dopo la camminata paginata, una sorgente la cui griglia non porta
  date (nuunuu) ha portato nel feed migliaia di vecchi programmi, tutti timbrati con il momento in cui
  la camminata li ha raggiunti. Ora una riga datata supera sempre una non datata, le righe non datate
  seguono ordinate per scoperta, e la prima pagina mostra di nuovo l'uscita più recente. Nulla viene
  nascosto: le righe non datate restano raggiungibili paginando.

## [0.34.1] - 2026-12-06

Una sezione vuota non sembra più un front trasferito, quindi una sorgente che pubblica corsie vuote
smette di rimandare il finder sul web a ogni polling.

### Corretto

- **Una sola corsia vuota ritirava l'indirizzo.** La navigazione di dotoritv elenca sezioni che al
  momento non portano schede (`auto`, `education`, `kids`, `etc`), e una pagina che risponde senza
  schede veniva presa come prova che il front si era spostato: quattro nuove scoperte per polling,
  ognuna una ricerca web, in competizione con il budget del polling. Ora un singolo elenco vuoto
  viene registrato come fallimento di quella corsia; l'indirizzo viene ritirato solo da un polling in
  cui **tutte** le corsie sono tornate senza schede mentre le pagine rispondevano ancora — che è
  l'aspetto reale di un front che serve una shell. Un fetch fallito ritira il front subito, come
  prima.

## [0.34.0] - 2026-12-06

Le griglie di navigazione vengono lette oltre la prima pagina, così entrambe le sorgenti primarie
portano l'intero catalogo invece della sola fetta più recente, e ogni elenco è ordinato per cronologia
di uscita, dal più recente.

### Corretto

- **La scoperta si fermava alla pagina 1 di ogni corsia.** Le categorie di dotoritv sono griglie di
  180 schede che continuano su `?page=N`, e gli elenchi di nuunuu impaginano 30 programmi alla volta,
  ma il poller scaricava solo la prima pagina: è per questo che l'add-on mostrava meno elementi e serie
  di quante le sorgenti ne contengano. Ora un adapter dichiara se le sue griglie sono paginate e
  quante pagine in più un polling può chiedere. La pagina 1 di ogni corsia viene letta comunque a ogni
  polling, e le pagine più profonde vengono percorse attraverso i polling, a rotazione tra le categorie
  e riprendendo da dove si era fermato il polling precedente. La camminata finisce su una pagina vuota,
  su una prima scheda ripetuta (la sorgente ha troncato la richiesta) o dopo due fallimenti
  consecutivi, poi riparte dalla pagina 2 qualche ora dopo: nel frattempo la pagina 1 tiene esatta la
  freschezza. Il cursore vive in memoria e gli upsert sono idempotenti,
  quindi un riavvio ricomincia semplicemente a camminare senza duplicare righe; una pagina profonda
  fallita non viene mai addebitata alla corsia che ha risposto alla pagina 1.
- **Gli elenchi erano ordinati per scoperta, non per uscita.** `/v1/news`, `/v1/new`, `/v1/search`,
  una lista episodi e `/v1/series` ordinano ora dal più recente, con l'id di riga come spareggio; un
  polling scrive un solo istante, quindi gli elementi trovati insieme conservano l'ordine della
  sorgente. Una serie è datata dal suo episodio più recente, mai dall'ultimo polling che l'ha toccata.

### Cambiato

- **La corsia universale `all` non può rietichettare una serie già classificata.** Una serie che una
  corsia di sezione ha già collocato in una sezione mantiene la categoria anche quando la corsia
  universale la rivede in un altro blocco, così l'ordine dei polling non sposta lo stesso programma da
  una categoria all'altra.

## [0.33.0] - 2026-12-06

Il gradino VPN ora ha un pool proprio: endpoint scoperti a runtime dai cataloghi pubblici, provati sul
nostro contenuto e ordinati con la stessa regola del pool dei proxy, invece di un gradino che funzionava
solo quando l'operatore aveva messo un profilo nella directory dei segreti.

### Aggiunto

- **Il pool degli endpoint scoperti.** La migrazione `0013` aggiunge `vpn_endpoints` e `vpn_hosts`. Un
  endpoint è una riga con il suo protocollo, il paese da cui esce, il profilo client che il suo
  pubblicatore serve a qualunque browser, la provenienza e l'istante dell'ultima prova: dati di
  runtime nel database dell'host, come un hostname scoperto, mai un valore nell'albero. Un profilo che
  chiede un account non viene ammesso: quella credenziale è la corsia dell'operatore.
- **Un ciclo di scoperta lo riempie.** Legge ogni catalogo configurato (una GET per ciclo), decodifica
  le righe, ammette ciò che è nuovo e ne prova alcuni **uno alla volta**, chiudendo il tunnel prima di
  tornare. La prova è la stessa piccola richiesta di intervallo sul nostro contenuto che usa il pool
  dei proxy, così i due pool sono giudicati con lo stesso metro, e la velocità misurata resta con il
  successo. Gira su un intervallo proprio dentro il budget dei poll, ha `--vpn-discover-once` per una
  singola esecuzione, e riporta tramite `/v1/stats` e `/v1/health` solo contatori — dimensione del
  pool, utilizzabili, paesi, quanti hanno portato il nostro contenuto — mai un endpoint, un profilo o
  una chiave.
- **L'ordinamento, per host.** Un endpoint scoperto si sceglie con l'unica regola del pool: prima chi
  ha già portato questo host dei media, poi un paese in cui l'host risponde, poi il più veloce e meno
  carico. I profili dell'operatore sono sempre provati prima di uno scoperto, e un profilo scoperto
  viene scritto in un file privato (mode 600, in una directory 700) solo per la durata del dial e
  rimosso insieme alla directory subito dopo.

### Modificato

- **Il tunnel di un click si sceglie per l'host di cui si tratta.** `ensure()` ora riceve l'host dei
  media, così viene provato l'endpoint che ha già portato *quell'* host invece del primo disponibile.
  Un tunnel già in piedi viene sostituito solo quando il pool ha la prova che un altro endpoint ha
  portato proprio quell'host; un profilo dell'operatore non viene mai messo in discussione.
- **Entrambi i cicli di scoperta conservano la velocità misurata dalla prova.** Il ciclo dei proxy
  misurava la velocità che una rotta teneva e la buttava via; ora viaggia con il successo, come già
  avviene per l'ordinamento del pool stesso.
- **Un pool di proxy pieno può di nuovo ammettere un candidato nuovo.** Al limite ora può espellere
  una voce che ha solo risposto al tracer neutro — nessuna prova per host, nulla di imparato — mentre
  una voce che ha portato il nostro contenuto non è mai la vittima. Una riga per host scritta solo da
  fallimenti non prova nulla e non protegge nulla.

### Corretto

- **Una prova di scoperta non strappa mai il tunnel sotto uno stream.** Il ciclo ora vede se una
  riproduzione in relay occupa uno slot e, in quel caso, lascia stare il tunnel e tiene gli endpoint
  per il passaggio successivo: un click vale più di una prova, e lo stream non viene interrotto per un
  controllo in background.

## [0.32.2] - 2026-12-05

Le due primarie ora si chiamano con i nomi che il contratto elenca. Non è stato rinominato null'altro:
solo l'etichetta che il client mostra.

### Modificato

- **Il registro chiama le due primarie `dotoritv` e `nuunuu`.** I nomi mostrati sono quelli elencati
  dal §9.1; il front su cui ogni sorgente risponde oggi continua a viaggiare nel campo indirizzo
  accanto all'etichetta, così una rotazione resta visibile senza rinominare la riga. L'add-on non
  hardcodia etichette e non tiene un elenco di provider, quindi Canali, Novità, Ricerca e la finestra
  di scelta della fonte leggono `dotoritv` e `nuunuu` senza alcuna modifica lato client: disegnano
  quello che riporta `/v1/sources`. Slug interni, identificatori dei test e nomi dei file dei report
  di spike restano invariati.

## [0.32.1] - 2026-12-05

Le due regole di accesso ora lasciano una traccia nel log, che è ciò che il progetto ha sempre detto
che avrebbero lasciato.

### Corretto

- **Il rifiuto dato dall'ingresso pubblico è registrato, senza segreti.** Regola per entrambi i casi
  — un percorso `/web` arrivato attraverso l'ingresso pubblico riceve `404`, e un nome utente con
  password arrivato lì viene rifiutato prima ancora di toccare il segreto — nominava il motivo nella
  risposta e muoveva un contatore di health, ma nel log non scriveva nulla, perché l'API non li
  registrava e il log degli accessi è spento per impostazione predefinita. Ora ogni rifiuto scrive
  una riga che nomina il percorso e il motivo, mai un credential o un account.

## [0.32.0] - 2026-12-05

Il pool ricorda l'unica cosa che un player chiede davvero a un proxy — la velocità che ha sostenuto —
e la usa per ordinare i candidati, così la rotta affidata a uno stream è una che lo può alimentare.

### Aggiunto

- **La velocità misurata di un candidato è memorizzata.** `proxies.capacity_bps` (migrazione `0012`)
  conserva l'ultima velocità sostenuta misurata attraverso ogni indirizzo: la dimensione che il
  progetto ha sempre elencato per il pool e che lo schema non aveva. L'ordine resta quello del
  progetto — prima la rotta provata per quell'host, poi un paese che risponde, poi velocità e latenza
  — con la velocità ora nel suo rango, invece di essere misurata e scartata.

### Cambiato

- **La prova al momento del clic tiene per sé il suo verdetto.** Una rotta consegna un pezzo reale di
  stream: deve aver tenuto il passo mentre arrivava, nella lettura completa come in una risposta che
  finisce prima. La prova misurava già quella velocità e buttava il numero: era così che un proxy che
  risponde a una sonda con un burst e poi rallentava restava primo in classifica e affamava il player
  dopo un minuto. Ora ciò che viene misurato decide la prova, e viaggia fino al pool insieme al
  successo.
- **Le colonne del pool vengono scritte davvero.** `save_proxies` ora scrive `scheme` (aggiunto in
  `0011`) e `capacity_bps` (qui): un candidato solo-SOCKS tornava dal database dialato come HTTP, e un
  riavvio perdeva la velocità che una prova aveva misurato. Scoperto con l'indirizzo, conservato con
  esso.

### Corretto

- **Una rotta che è solo rapida a rispondere non è una rotta.** Sulla macchina di prova il playback di
  dotoritv arrivava a un candidato che non aveva mai consegnato più di un burst, e l'immagine si
  congelava entro un minuto; i candidati che sostengono il tempo reale erano già nel pool, solo non
  ricordati. Ora il primo metodo nominato per un host è scelto tenendo conto della loro velocità
  misurata.

## [0.31.9] - 2026-12-04

La directory dell'installer torna a mostrare l'elenco nelle tre lingue del progetto, e la pagina dei
provider si chiama per quello che è: un registro delle sorgenti.

### Ripristinato

- **`/repo/`, `/ko/repo/` e `/it/repo/`.** Ogni elenco stampa la versione della release, lo sha256 e il
  link diretto dello stesso zip (contratto §7.12, §7.15). La versione si legge dal manifest dentro lo
  zip, quindi la directory contiene ancora solo lo zip, il suo checksum e le pagine di elenco: nessun
  `addons.xml`, nessun secondo zip, nessuna versione archiviata. `/repo/` resta l'indirizzo di
  installazione — lo zip sta accanto all'elenco inglese, e le altre due pagine collegano il file e sé
  stesse.

### Cambiato

- **La pagina dei provider è un registro delle sorgenti, non un ciclo di ricerca.** Dice che l'insieme
  è chiuso alle cinque sorgenti previste dal contratto e che una voce datata è la ripetizione della
  misura di una di esse; le voci più vecchie restano come storia di come l'insieme è stato scelto
  (§0A.4, §23).
- **Il registro degli adapter timbra ogni adapter spedito.** All'avvio scrive il flag con cui ogni
  adapter è spedito nella sua riga di registro, così una riga lasciata da una corsa in cui la corsia
  girava ancora non può leggersi come abilitata (§9.2). Le risposte dell'API non cambiano.

### Non cambiato

- **dramacool resta parcheggiata.** Rimisurata dal Docker host il 2026-12-04: un front della famiglia
  serve il catalogo, ma il suo player risponde `No source found` con un `sslv3 alert handshake failure`
  a monte per ogni serie campionata, quindi la corsia non può riprodurre da qui e resta `enabled=False`
  finché il player non restituisce una sorgente (§18, passo 15).

## [0.31.8] - 2026-12-04

Le due fonti primarie si chiamano come le chiama il progetto: `dotoritv.com` e `nooo42.tv`, con
accanto l'indirizzo che il finder ha risolto. Un'etichetta corta di famiglia davanti a un front che
ruota fa sembrare la fonte rinominata quando il dominio si sposta; il nome pubblico no.

### Changed

- **Il nome pubblico di una fonte, ovunque.** `/v1/sources`, Novità, Ricerca, Canali e la finestra
  di scelta della fonte mostrano `dotoritv.com` e `nooo42.tv` invece degli slug abbreviati. Il
  dominio del front resta nel campo indirizzo, così una rotazione è visibile senza rinominare una
  riga, e l'add-on continua a disegnare ciò che il backend dichiara — nessuna etichetta propria.

## [0.31.7] - 2026-12-04

Un clic su nooo42 che poteva offrire solo proxy morti mentre lo stesso elemento andava in onda una
pagina dopo: il player lo sceglie la pagina del programma, quindi un player la cui media non esiste
più viene sostituito chiedendo di nuovo la pagina — e un clic senza più rotte chiede alla sorgente
un altro player prima di essere rifiutato.

### Corretto

- **Un player morto viene sostituito, non ripetuto.** La piattaforma nomina un player diverso a ogni
  caricamento della pagina del programma, e uno di essi punta regolarmente a una pull zone sospesa.
  L'adapter richiedeva lo stesso embed, ottenendo lo stesso indirizzo morto; ora richiede di nuovo la
  pagina del programma, verifica la media che ogni player nomina e tiene il primo indirizzo che
  risponde, con un limite di tre player per clic.
- **La scala sale a un altro player prima di arrendersi.** Quando ogni rotta per l'indirizzo in mano
  è esaurita, l'elemento viene richiesto di nuovo alla sorgente; un indirizzo media diverso è il
  gradino (h) — un altro endpoint player dello stesso elemento — e viene verificato come ogni altra
  via di riproduzione. Il clic viene rifiutato solo dopo.

## [0.31.6] - 2026-12-04

Un clic che mostrava "Riproduzione non riuscita" sopra uno stream che partiva un attimo dopo, uno
stop che riapriva il film dal primo minuto, e sorgenti ancora nominate col dominio su cui
rispondevano.

### Modificato

- **Le sorgenti si nominano per famiglia, non per front.** Canali, Novità, Ricerca e la schermata di
  stato elencano i due primari come `dotoritv` e `nooo42`. L'indirizzo che il finder risolve oggi
  viaggia accanto al nome, così una rotazione resta visibile senza rinominare la riga.

### Corretto

- **Il clic risponde a Kodi entro la pazienza di Kodi.** Una rotta viene ancora provata prima di
  arrivare al player, ma la prova gira con un budget di dodici secondi e ciò che resta quando
  scade viene consegnato non provato: un plugin ancora intento a sondare quando Kodi rinunciava
  era la finestra "Riproduzione non riuscita" sopra uno stream che partiva pochi secondi dopo.
- **Un relay lento non è una rotta morta.** Una prova che va in timeout non conta più come rifiuto —
  solo uno stato rifiutato, una connessione rifiutata o una pagina d'errore lo sono — e le rotte in
  relay hanno una finestra più lunga di una diretta, perché un relay può spendere il proprio budget
  prima del primo byte.
- **Lo stop resta uno stop.** Una callback di stop che arriva insieme a un errore di chiusura è la
  decisione dell'utente, non un guasto della rotta: la riproduzione non viene riaperta alle sue
  spalle; e il verdetto precedente del player viene azzerato a ogni nuova rotta consegnata, così il
  flusso successivo non viene più letto come un'apertura morta e non riparte dal primo minuto.
- **Un messaggio invece di un ciclo di finestre.** Ogni rotta sostitutiva viene provata prima che il
  player la apra, la catena di sostituzioni è limitata a sei, e la nota di consegna viene seguita
  solo finché il player tiene davvero il nostro elemento. Una rotta morta ora non costa finestre, e
  una scala esaurita costa un solo messaggio che nomina ciò che è stato provato.
- **Il punto di ripresa sopravvive a una catena di sostituzioni**, così una rotta rimpiazzata
  continua dove la vecchia si è fermata invece di ricominciare il film.

## [0.31.5] - 2026-12-04

Una riproduzione che non partiva perché un proxy gratuito aveva smesso di rispondere, e una riga di
menu che contava fino a uno. Ora il relay rifiuta una rotta bloccata prima che il player ci rinunci,
e un titolo presente su una sola altra fonte nomina quella fonte invece di dire "1 altre fonti".

### Corretto

- **Una rotta in relay bloccata viene rifiutata prima che Kodi ci rinunci.** Un player abbandona un
  URL che non risponde entro venti secondi, mentre il relay ne aspettava trenta un proxy gratuito
  morto: l'utente vedeva una riproduzione fallita invece della rotta successiva. Ogni tentativo
  upstream ha ora un budget breve e l'apertura intera una scadenza sotto quella del player, così una
  rotta bloccata diventa un rifiuto rapido che l'add-on legge come "metodo successivo".
- **Una sola fonte viene nominata, non contata.** Una riga il cui titolo è presente anche su un'altra
  fonte ora dice "Anche su <fonte>" quando è una sola, e tiene il conteggio per più di una, in
  inglese, coreano e italiano.

## [0.31.4] - 2026-12-04

Uno stream HLS in relay si apriva in Kodi e non partiva mai: il player chiedeva il manifest come
intervallo di byte, il relay inoltrava la richiesta e un edge che lega la sessione alla playlist
rispondeva 403. Ora il relay scarica la playlist intera e tiene l'intervallo per i segmenti, dove
serve.

### Corretto

- **Un manifest in relay viene scaricato intero.** Il demuxer di Kodi manda `Range: bytes=0-` sul
  manifest; inoltrarlo faceva rifiutare alla sorgente una playlist che altrimenti serve. I segmenti
  conservano l'intervallo del client, quindi la ricerca e le letture progressive non cambiano.

## [0.31.3] - 2026-12-04

I menu ricostruiti nella 0.31.2 erano organizzati bene ma sul box si leggevano male: la skin
predefinita sostituiva ogni riga col solo titolo, quindi la sorgente, il numero di sezioni e la data
che questa sessione aveva messo nella seconda riga discreta non arrivavano mai allo schermo. Ora è
corretto, e la schermata dice quello che sa.

### Corretto

- **Il contesto è di nuovo visibile.** Kodi disegna il titolo del tag video al posto dell'etichetta
  della lista nel momento in cui il tag viene assegnato: una seconda riga impostata sulla voce andava
  persa e ogni riga si leggeva col solo titolo. La riga composta — titolo più il suo contesto più
  tenue — ora viaggia come titolo stesso, in colore attenuato, ed è stata verificata sul box con la
  skin predefinita.
- **Una sola sezione è "1 categoria".** I conteggi dicono "1 categoria" e "1 episodio", non
  "1 categorie" e "1 episodi".

### Aggiunto

- **Cerca di nuovo.** La schermata dei risultati si apre con la riga Cerca di nuovo: una ricerca non
  lascia mai l'utente senza il modo di scriverne un'altra.

### Cambiato

- **Impostazioni nell'ordine che conta.** Prima Connessione, poi Autenticazione. I due metodi ora
  dichiarano la loro portata dove si scelgono — chiave API, LAN e internet; nome utente e password,
  solo LAN — e il campo del metodo spiega dove ciascuno è accettato, nelle tre lingue.

## [0.31.2] - 2026-12-04

I menu sono ricostruiti intorno a ciò che chi guarda vuole per primo — il contenuto — e ogni schermata
dice cos'è senza un prefisso incollato al titolo. Dietro, la scala dei media ha imparato la metà
protocollo di una rotta: gran parte del pool gratuito parla SOCKS, e finora solo un proxy HTTP poteva
portare un byte.

### Cambiato

- **Un menu che parte dal contenuto.** La prima schermata è Novità, Film e Serie TV, con Canali,
  Cerca e Impostazioni dopo. Film e Serie TV compaiono solo mentre una sorgente abilitata elenca quel
  tipo, letto dalle sezioni vive delle sorgenti: nessuna porta apre una stanza vuota.
- **Una seconda riga più discreta al posto del prefisso.** Una riga che ha bisogno di contesto — la
  sorgente da cui viene, quante sezioni ha una sorgente, quanti episodi ha una serie — lo porta su una
  seconda riga. I titoli restano esattamente quelli pubblicati dalla sorgente e una schermata
  aggregata resta leggibile.
- **Le categorie fra sorgenti sono raggruppate.** Da un menu aggregato la schermata è una riga per
  sorgente col numero di sezioni, e sceglierla apre la lista di quella sorgente, invece di tutte le
  sezioni in un'unica lista piatta. Dentro una sorgente le sezioni sono elencate direttamente: un clic
  risparmiato.
- **Le righe provider dentro un tipo tengono il loro menu.** Scegliere un provider sotto Film, Serie TV
  o una vista aggregata apre ora le sue viste Aggiunti di recente · Categorie · Popolari, invece di
  saltare subito a un elenco.
- **Una sorgente grande si sfoglia a pagine.** Gli elenchi di serie e film finiscono con una riga
  Pagina successiva dopo una pagina piena, e il backend li ordina in modo stabile, così una pagina non
  ripete ciò che la precedente ha già mostrato.
- **Un film non è un episodio.** La seconda riga mostra il conteggio degli episodi solo quando sono più
  di uno, e un anno in coda al titolo della sorgente viene mostrato come anno invece di restare nel nome.

### Corretto

- **`/v1/series` accetta `offset`.** Il contratto dell'API elenca la paginazione; l'endpoint la
  ignorava, quindi la pagina successiva dell'add-on non poteva essere chiesta. L'ordine ha ora un
  criterio stabile.
- **Un proxy SOCKS è una rotta.** I candidati del pool vengono contattati nel protocollo che la loro
  lista pubblica — SOCKS5, SOCKS4/4a, HTTP CONNECT — da un connettore dentro il container, e il
  protocollo è memorizzato con l'indirizzo (nuova migrazione) invece di contattare ogni candidato come
  proxy HTTP e non ricevere nulla. Relay e router portano lo schema da un capo all'altro; una rotta
  SOCKS la consuma il relay e non viene mai consegnata alle impostazioni proxy del player, che parlano
  solo HTTP.

## [0.31.1] - 2026-12-04

Una rotta che fallisce è ora una rotta che il player smette di chiedere. Il clic su dotoritv che diceva
«impossibile riprodurre» e partiva solo mezzo minuto dopo era l'incontro di due difetti: il player
riportava ogni rotta relay con lo stesso nome, così il backend non sapeva quale fosse morta, e il primo
modo consegnato era il nostro egress, che quell'host media rifiuta.

### Corretto

- **Una rotta morta viene nominata per quello che è.** Il player ripeteva «relay-proxy» per ogni rotta
  proxy invece dell'etichetta generata dal backend: il backend non poteva contarne nessuna come provata
  e riconsegnava la stessa ogni dieci secondi. Ora l'etichetta torna intatta, la scala avanza e il ciclo
  di tentativi finisce all'ultimo gradino con il messaggio previsto.
- **Il nostro relay non viene offerto a un host che ha rifiutato questa rete.** La sonda registra già il
  rifiuto per host; la risposta di resolve ora lo rispetta invece di spendere la finestra di avvio del
  player su un 403 garantito prima che la rotta proxy funzionante abbia il suo turno.
- **I limiti del relay corrispondono a come legge un player HLS.** Totale 6, per client 4, per host a
  monte 4: un player apre la variante e più segmenti insieme, e il vecchio 2 per client rifiutava le
  sue letture sane, che il demuxer segnalava come stream morto.

## [0.31.0] - 2026-12-04

La riproduzione si ferma solo quando la ferma l'utente, e i menu ora si spiegano da soli: ogni riga
ha un'icona e una riga di contesto, ogni livello ripete la stessa struttura, e nessuna schermata è
una lista vuota senza una via d'uscita.

### Aggiunto

- **Un menu disegnato con le proprie icone.** Notizie, Canali, Ricerca e Impostazioni, le sorgenti, i
  tipi, le tre viste, le categorie, il filtro, la pagina successiva e la riga di retry hanno tutti
  un'immagine inclusa nel pacchetto: la navigazione si legge a colpo d'occhio prima ancora delle
  etichette. Gli elementi del catalogo tengono la propria arte — o nessuna — perché una locandina è
  l'URL della sorgente e mai una nostra immagine.
- **Uno stato vuoto progettato.** Una categoria, una lista di serie, una lista di episodi o una
  query senza risultati mostrano ora il motivo sulla schermata, nella lingua scelta, con una riga
  **Riprova** che riapre esattamente quella schermata. Un backend irraggiungibile e una credenziale
  rifiutata continuano a indicare l'impostazione da controllare e a lasciare ogni valore come
  digitato.
- **Una riga di descrizione su ogni riga di navigazione**, così la prima schermata dice dove porta
  ogni porta invece di chiedere a chi arriva di indovinare.

### Cambiato

- **Una sola struttura dall'alto in basso.** Canali apre con la voce aggregata, poi ogni sorgente
  abilitata col suo nome reale, poi lo stato delle fonti in sola lettura; un tipo apre con le sue tre
  viste e, nell'aggregato, una riga per provider; una riga globale chiede da quale sorgente
  riprodurre e dice, per ciascuna, se riprodurrà l'elemento o aprirà la lista episodi di quella
  sorgente.
- **Il filtro "novità dall'ultima visita" è reversibile.** Mentre è attivo la stessa prima riga
  diventa **Mostra tutto il feed** e riporta all'elenco completo: il feed filtrato non è più una
  schermata a senso unico.
- **Le righe dello stato delle fonti si leggono, non si cliccano.** Non rimandano più a se stesse,
  così una riga di stato non può riaprire la stessa schermata né essere consegnata al player come
  stream vuoto.

### Corretto

- **Un proxy morto non chiude più lo stream.** Quando la rotta sotto una riproduzione attiva smetteva
  di rispondere, il relay consegnava al player un `502` e Kodi mostrava il suo errore di
  riproduzione. Ora il relay chiede alla stessa scala un'altra rotta prima di rispondere — un
  segmento esce dal proxy successivo (o dal percorso diretto, o dal tunnel) e il player non vede il
  guasto. La rotta che ha risposto diventa la rotta del grant, quindi i segmenti seguenti saltano
  quella morta, e la risposta vera della sorgente (un `404` reale) passa comunque intatta.
- **Lo stop è definitivo.** Una volta che un fotogramma è stato sullo schermo, un player che si
  chiude è l'utente che preme stop o lo stream che finisce. Il servizio leggeva ogni player chiuso
  come una rotta morta e apriva la successiva: è per questo che un film fermato ripartiva dal minuto
  zero. Ora solo il callback di errore merita una sostituzione; una pausa è ancora riconosciuta
  perché il player continua a tenere l'elemento.
- **Una sostituzione riprende da dove si era fermata la vecchia rotta.** Quando una rotta fallisce
  davvero sotto il player, la successiva viene aperta e portata alla posizione raggiunta: il cambio
  di rotta non è più visibile come una ripartenza.
- **Un orologio fermo è una rotta morta.** Dopo l'avvio, un player che non riporta alcuna posizione è
  uno stream perso; la sorveglianza sostituisce ora invece di azzerare il timer all'infinito, che è
  ciò che lasciava congelato sullo schermo uno stream bloccato su un `502`.
- **La sonda del clic rifiuta ciò che rifiuterebbe il player.** Un timeout, uno stato rifiutato o un
  `200` che è in realtà una pagina HTML/JSON d'errore non vengono più consegnati a Kodi come se
  fossero media, così la finestra "impossibile riprodurre" viene evitata dove l'add-on può ancora
  scegliere un'altra via.

## [0.30.9] - 2026-12-03

Una rotta che Kodi non riesce ad aprire viene ora sostituita come una rotta che si ferma: un relay o
un proxy che rifiuta lo stream sulla soglia non lascia più il player fermo dietro a una rotellina.

### Corretto

- **Un'apertura fallita è un verdetto, non una pausa.** Dopo che Kodi ha rifiutato una URL del relay,
  l'oggetto player restava vivo e continuava a rispondere velocità 0 — che la sorveglianza leggeva
  come pausa, quindi non veniva mai chiesta la via successiva. Prima del primo fotogramma non si può
  mettere in pausa: la scorciatoia della pausa vale ora solo dopo che lo stream ha davvero riprodotto.
- **L'elenco dei player nomina un'apertura morta in venti secondi.** `Player.GetActivePlayers` è
  vuoto quando Kodi non ha potuto aprire l'elemento, e mostra un player mentre lo stream sta ancora
  caricando: il servizio lo usa per sostituire una rotta che non è mai salita invece di aspettare
  tutta la finestra di avvio. Una rotta che sta ancora aprendo resta dov'è.
- **La pagina di troubleshooting lo dice in tutte e tre le lingue.**

## [0.30.8] - 2026-12-03

Il secondo primario riproduce di nuovo: la lista di referer ammessi della CDN media è per pull zone,
e l'adapter ora prova quale delle due la zona accetta invece di dare per scontata quella del player.

### Corretto

- **Il referer di nunoo lo decide l'edge, non un'assunzione.** Ogni pull zone della CDN ammette la
  propria origine, mentre l'host del player è accettato da alcune zone e rifiutato con `403` da
  altre: il referer che l'adapter derivava dalla pagina del player era sbagliato per metà del pool e
  ogni candidato relay rispondeva `403`. Resolve presenta ora prima l'origine media, ripiega
  sull'origine del player quando la sonda la rifiuta, ed entrambe sono lette da ciò che la sorgente
  ha stampato in quel clic.
- **Il report dello spike lo dice nelle tre lingue.** (b) registra che la lista è per pull zone, con
  le due zone misurate il 2026-12-03.

## [0.30.7] - 2026-12-03

Uno slot del relay torna disponibile anche quando il client se ne va mentre l'upstream si sta
ancora aprendo, così un proxy lento non può più bloccare ogni gradino successivo dietro "relay
busy".

### Corretto

- **Lo slot di concorrenza del relay viene rilasciato in caso di cancellazione.** Un player che
  rinunciava mentre il relay stava ancora aprendo l'upstream lasciava il lease contato, e raggiunto
  il tetto per host ogni candidato successivo rispondeva `429 relay busy`: una sonda scaduta
  sembrava un pool morto. Ora il task rilascia lo slot a ogni interruzione e la risposta in streaming
  porta un task di completamento che lo rilascia alla disconnessione; rilasciare due volte è un
  no-op (§9.2b.6).

## [0.30.6] - 2026-12-03

Un riferimento del relay ora termina come il percorso upstream, così il player riconosce il
segmento, e un volume dati esistente viene consegnato all'utente di runtime prima dell'avvio.

### Corretto

- **I segmenti HLS serviti da `/v1/relay` sono accettati da ffmpeg e inputstream.adaptive.** Il
  sotto-percorso codificato non aveva estensione e il demuxer HLS di ffmpeg rispondeva `… is not in
  allowed_extensions` per ogni segmento, facendo sembrare morta una corsia relay. Ora il
  riferimento aggiunge il suffisso del percorso upstream (`.ts`, `.m4s`, `.mp4`, `.m3u8`, `.vtt`,
  `.key`, …), che il relay rimuove prima di decodificare; base64url non contiene punti, quindi i due
  non si confondono mai. Anche i riferimenti a licenze DRM e sottotitoli seguono la stessa regola
  (`test_a_relay_reference_keeps_the_suffix_the_player_needs`).
- **`scripts/deploy.sh` consegna un volume dati esistente all'utente di runtime.** Il runtime è root
  con tutte le capability rimosse tranne `NET_ADMIN`, quindi non può scrivere un volume posseduto
  dall'uid con cui girava l'immagine precedente; il database si apriva in sola lettura e il
  container si riavviava. Un container helper usa-e-getta sul nostro volume corregge la proprietà a
  ogni deploy, e un volume nuovo è già di root.

### Verificato

- Suite backend 403 passati, suite add-on 182 passati, `ruff` pulito, `spec-lint` pulito, controllo
  segreti pulito, controllo documenti trilingue pulito, versione 0.30.6 in 6 punti.

## [0.30.5] - 2026-12-03

La scala è ora un motore di relay: i media possono uscire da questo servizio con il suo indirizzo,
attraverso un proxy di terzi dimostrato o il client VPN dentro il container, e il client riceve solo
una capability di breve durata.

### Aggiunto

- **`/v1/relay/{token}` — l'unica superficie media (§9.2b).** Una resolve conia un token
  imprevedibile, legato a un elemento, un metodo e un client, che scade in pochi minuti; il relay
  trasmette con supporto Range, blocchi da 64 KiB e nessuna scrittura su disco, riscrive ogni URI di
  segmento, chiave, mappa di inizializzazione e sottotitolo HLS/DASH verso i propri sotto-percorsi,
  inoltra le richieste di licenza byte per byte, passa lo stato della sorgente e interrompe
  l'upstream quando il client si disconnette. Tetti rigidi su flussi totali, per client e per host
  rispondono `503` invece di accodare, e il client passa al gradino successivo.
- **Il gradino VPN nel container (§9.2b.4).** L'immagine include i client WireGuard e OpenVPN; il
  backend possiede un tunnel alla volta in un contesto policy-routed (`SO_MARK`), solo i socket
  upstream del relay lo attraversano, un tunnel caduto interrompe lo stream invece di fare leak, e
  le interfacce, le rotte e il resolver dell'host non vengono mai toccati. `docker-compose.yml`
  concede esattamente `cap_add: NET_ADMIN` e `devices: /dev/net/tun`, nient'altro.
- **Scala ordinata in `/v1/resolve` e `/v1/playback/failed`:** diretto → diretto con metadati →
  relay dal nostro indirizzo → relay attraverso un proxy del pool dimostrato → relay attraverso la
  VPN, con la traccia dei tentativi consegnata al client e health/stats che espone disponibilità e
  contatori dei gradini, mai un endpoint o un token.

### Cambiato

- **L'add-on non porta codice proxy né VPN.** Il modulo proxy lato client è stato rimosso; ogni
  rotta non diretta è una capability del relay, così un host di segmenti bloccato viene raggiunto
  esattamente come un manifest bloccato e il client resta solo-stdlib.
- Documentazione, README (en/ko/it), `.env.example`, diagrammi di architettura e scala descrivono
  ora il backend come directory *e* relay, spiegano l'isolamento della VPN e dicono chiaramente che
  nulla viene conservato.

### Verificato

- Suite backend 402 passati, suite add-on 182 passati, `ruff` pulito, `spec-lint` pulito (incluse le
  nuove regole relay/VPN), controllo segreti pulito, controllo documenti trilingue pulito, versione
  0.30.5 in 6 punti, `mkdocs build --strict` pulito.

## [0.30.4] - 2026-12-03

Il rifiuto dell'origine resta ricordato anche quando un proxy consegna la playlist e poi perde il
segmento: una corsia bloccata continua a dire chi l'ha rifiutata.

### Corretto

- **`/v1/resolve` non perde più il verdetto della sorgente quando una rotta del pool risponde a metà.**
  Un proxy gratuito che restituisce la playlist e poi fallisce il segmento lasciava nessuna rotta *e*
  nessun rifiuto registrato, così il `503` tornava alla frase generica. La risposta dell'origine viene
  ora registrata appena l'origine la dà, e solo l'origine che risponde di nuovo la cancella
  (`test_the_origins_refusal_survives_a_proxy_that_answers_only_the_playlist`,
  `test_a_pool_route_that_answers_does_not_erase_the_origins_refusal`).
- **Nome del test corretto nella voce 0.30.3**, allineato al test esistente.

### Verificato

- Suite backend 376 superati, suite add-on 200 superati, `ruff` pulito, `spec-lint` pulito, controllo
  segreti pulito. Verificato sulla macchina di test nella stessa sessione della gate di `0.30.3`.

## [0.30.3] - 2026-12-03

Un clic che non trova nulla da riprodurre dice perché, con le parole della sorgente, e l'identità del
proxy è documentata dove si configura.

### Modifiche

- **Il `503` di `/v1/resolve` riporta il rifiuto dato dalla sorgente.** Quando l'ultima sonda non ha
  trovato una rotta, la risposta porta il verdetto dell'origine (`direct: HTTP 403`,
  `direct: timeout`) invece di una frase generica: una corsia media che la CDN non serve si distingue
  così da un pool che non ha ancora trovato una rotta. Coperto da
  `test_a_refusal_is_remembered_as_the_sources_own_answer`,
  `test_a_pool_route_that_answers_does_not_erase_the_origins_refusal` e
  `test_a_refusal_the_source_gave_is_named_in_the_clicks_answer`.
- **La documentazione di configurazione descrive il reverse proxy com'è (en/ko/it).** Il terminatore
  TLS opzionale è documentato come puro pass-through, e la regola del peer Docker è scritta: un proxy
  che arriva sulla porta pubblicata appare come il gateway del bridge, quindi i suoi header inoltrati
  vengono ignorati e la richiesta è pubblica finché il proxy non è collegato alla rete del backend e
  nominato in `KRSTREAM_TRUSTED_PROXIES` (§16.3). Il troubleshooting spiega il rifiuto nel `503`.
- **Verificato sul box di test:** l'auto-aggiornamento ha portato l'add-on da 0.29.9 a 0.30.2
  all'avvio di Kodi, l'add-on ha sfogliato News (52 elementi) dal backend live, `/web` è rimasto `200`
  sulla LAN e `404` dall'ingresso pubblico, e `/v1/health` attraverso il proxy ha riportato
  `proxied: true` su `https`.

### Limite noto

- **In questa data la riproduzione da questa rete è bloccata dalle CDN delle sorgenti.** Entrambe le
  primarie elencano dal vivo e risolvono ai propri indirizzi media, ma `e1..e9.dotoritv.com`
  rispondono `403` (Nimble) e `noonoo-e128.b-cdn.net` risponde `403` (Bunny) a questa uscita, ai
  fetcher pubblici e a un'uscita di hosting coreana; il pool di proxy gratuiti non ha potuto
  trasportare nessuna delle due. È il caso della corsia bloccata di `§18`/`§21`, registrato con
  evidenza nella memoria del progetto, non un resolve verde.

## [0.30.2] - 2026-12-03

Il riempimento delle descrizioni segue l'ordine in cui l'utente legge: il feed e la cima di una
categoria vengono descritti prima dell'archivio.

### Cambiato

- **La coda degli elementi senza descrizione è ordinata dal più recente.** Una sorgente la cui
  griglia non stampa sinossi riempie il catalogo dalle pagine programma; la coda ora si ordina per
  l'elemento più recente di ogni serie, così News e la cima di ogni categoria sono descritti al primo
  ciclo invece che da uno spareggio dentro tutto il catalogo.
- **Il riempimento per ciclo è 120 invece di 20,** sempre limitato e sempre una pagina per elemento
  che non ne ha: il catalogo si riempie in pochi cicli e un polling normale non chiede alla sorgente
  alcuna pagina programma (§15.5). Coperto da
  `test_the_newest_element_is_described_first`.

## [0.30.1] - 2026-12-03

Entrambe le sorgenti primarie tornano a riprodurre da questa rete, e un click chiede alla sorgente la
chiave che può usare adesso.

### Corretto

- **dotoritv: la chiave di navigazione si legge al momento del click, e la rotta del player porta
  `&T=1`.** La chiave salvata dal polling è legata alla sessione: la pagina del player rispondeva 200
  senza nominare alcun media. Resolve ora rilegge la griglia della categoria dell'elemento una volta
  al click e prende l'ancora con lo stesso id video, poi richiede la pagina del player — senza cache,
  al massimo tre volte — perché la pagina nomina a ogni richiesta uno di diversi edge equivalenti: un
  edge morto costa un tentativo, non l'elemento. La chiave salvata resta il ripiego per un elemento
  che la griglia non elenca più.
- **nunoo: l'allowlist dell'edge media è l'origine della pagina embed.** Il referer si deriva
  dall'URL embed appena letto, mai da una costante, così l'edge che serve il file accetta la richiesta
  e una rotazione dell'host embed si segue da sola. A un edge sospeso si risponde richiedendo di nuovo
  la pagina embed.
- **`/v1/stats` etichetta una sorgente in base a se il processo la costruisce,** non a un contatore
  salvato, così le righe di una corsia non interrogata non possono essere lette come live (§9.2).

### Cambiato

- **I due rapporti di spike delle primarie registrano ciò che il gate ha corretto** — la chiave legata
  alla sessione e l'edge per richiesta per dotoritv, il referer sull'origine embed e l'edge sospeso per
  nunoo — in inglese, coreano e italiano.

## [0.30.0] - 2026-12-03

Ogni elemento porta la descrizione e l'indirizzo dell'immagine che la sua sorgente pubblica, e le due
regole di accesso da cui dipende l'ingresso pubblico sono decise dal backend stesso.

### Aggiunto

- **Descrizione e poster di ogni elemento (§9.2a).** `/v1/news`, `/v1/series`, una lista episodi,
  `/v1/new` e `/v1/search` restituiscono ora `description` — la sinossi che la pagina della sorgente
  pubblica, letta dalla pagina che l'adapter già scarica — e `poster`, l'URL assoluto dell'immagine che
  la pagina usa. Una sorgente che non pubblica né l'una né l'altra restituisce `""` e `null`; nulla
  viene generato, tradotto o sostituito dal titolo. L'add-on mostra la descrizione come trama della
  riga e il poster come art, e lascia l'icona di Kodi quando non c'è. Il backend conserva indirizzi,
  mai byte: nessun file immagine, nessuna cache, nessun endpoint di immagini. La migrazione
  `0010_item_metadata.sql` aggiunge `series.description`, `series.metadata_at` e `items.description`.
- **La sinossi si legge dalla sorgente dove la porta solo la pagina del programma.** La griglia di
  navigazione della corsia NunooTV non stampa sinossi, quindi il suo `describe()` legge
  `og:description` dalla pagina e il poller riempie un numero limitato di elementi per ciclo — venti
  per impostazione predefinita — registrando ogni risposta, compreso "questa pagina non ne ha", così
  un programma non viene richiesto di nuovo a ogni polling.
- **Le regole di accesso le applica il backend (§16.2, §16.4).** Una chiave API è accettata su ogni
  percorso. Nome utente e password sono accettati solo da un peer privato o loopback su connessione
  diretta, e una richiesta arrivata dall'ingresso pubblico è rifiutata prima che il segreto sia
  verificato, con un messaggio che nomina la chiave API. Un percorso `/web` raggiunto dall'ingresso
  pubblico riceve `404` da un controllo che gira prima di ogni handler: nessun form, nessun redirect,
  nessun cookie. `/v1/health` riporta il punto d'ingresso su cui è arrivata la richiesta e, solo come
  contatori, quante password e quante richieste `/web` le due regole hanno rifiutato.

### Cambiato

- **Gli header inoltrati sono creduti solo dai peer di `KRSTREAM_TRUSTED_PROXIES`.** Un proxy nominato
  che non inoltra l'indirizzo del client produce ora una richiesta pubblica e non LAN: un'origine
  sconosciuta non ottiene mai diritti LAN. Anche le pagine che stampano un indirizzo per l'utente lo
  derivano dalla stessa decisione, quindi un header inoltrato non fidato non può più cambiare ciò che
  l'interfaccia dice.
- **L'identificativo client di Viki non ha un percorso per l'operatore.** La corsia legge la coppia dal
  client pubblico del fornitore e la prova con una richiesta firmata; una variabile del host o un file
  di segreti con quel nome vengono ignorati, così nulla della coppia può stare in `.env`, in un file
  compose o in un'impostazione (§13.2b.4).
- **Il host Docker non compila mai.** `docker-compose.yml` non ha una sezione `build` e
  `scripts/deploy.sh` scarica soltanto l'immagine pubblicata; `--skip-build` ora significa "non
  scaricare".

### Corretto

- **Un proxy fidato che dimentica `X-Forwarded-For` non trasforma più i suoi client in chiamanti LAN.**
  La richiesta conta come proxata e la sua origine è sconosciuta, quindi pubblica. Coperto da
  `test_a_trusted_proxy_that_forgets_the_client_header_buys_no_lan_rights`.
- **Un `X-Forwarded-For` falsificato non può più allargare la regola LAN.** L'indirizzo creduto è
  l'ultimo che la catena nomina e che non è uno dei nostri proxy: un proxy accoda il client che ha
  visto a ciò che il client ha inviato, quindi un chiamante internet che pre-riempie un indirizzo
  privato resta letto come l'indirizzo pubblico che il proxy ha accodato.
- **Un header `Host` IPv6 viene stampato correttamente** invece di essere spezzato al primo due punti.

## [0.29.9] - 2026-12-03

Health risponde anche quando una corsia ha provato il proprio identificativo client.

### Corretto

- **`GET /v1/health` non fallisce più quando una credenziale è stata provata.** Il report legge
  `credentials[].error` per decidere se segnare il servizio come degradato; una credenziale provata
  non porta quella chiave, e la lettura sollevava un'eccezione invece di rispondere. Il difetto era
  rimasto invisibile finché la corsia Viki era spenta, perché nessuna credenziale veniva riportata.
  Trovato sul box di test durante il deploy della 0.29.8, corretto con un test di regressione che
  esercita il percorso ordinario: `test_health_answers_when_a_lane_proved_its_own_client_id`.

## [0.29.8] - 2026-12-03

La corsia Viki entra nella build predefinita, senza alcun segreto sul host.

### Aggiunto

- **`viki` è attiva per impostazione predefinita**, accanto ai due primari: `KRSTREAM_ADAPTERS` ora
  vale `dotoritv,nunoo,viki`. Browse, ricerca e feed novità funzionano subito, e la corsia compare in
  `Channels` con il proprio nome appena arriva il primo polling.

### Cambiato

- **L'identificativo client di Viki si legge dal provider, non si configura.** La corsia legge gli
  identificativi che il client web pubblico del provider pubblica, ne prova ognuno con una richiesta
  API reale e mette in cache il primo accettato in SQLite con provenienza e TTL di 12 ore.
  `VIKI_APP_ID` (o un file `viki_app_id` nella directory dei segreti) vince ancora quando un
  operatore lo imposta; se nessun identificativo viene accettato la corsia si dichiara degradata in
  `/v1/health` con il motivo. Nessun valore è compilato nell'immagine e nessuno va in `.env`.
- **Una query in coreano senza risultati risponde con una lista vuota, non con un errore**: il
  percorso di ricerca di Viki tratta la risposta vuota del provider come un risultato, così il client
  mostra "nessun risultato" invece di un guasto.

### Note

- `dramacool` e `kiwidisk` si possono ancora nominare in `KRSTREAM_ADAPTERS`, ma entrambe si
  registrano disabilitate e non inviano richieste: rimisurate il 2026-12-03, le fronti pubbliche di
  dramacool rispondono come gusci e nessuna ricerca pubblica ne prova una utilizzabile dal finder,
  mentre kiwidisk è un tier a pagamento senza nulla dietro. Le prove sono in
  `docs/it/providers.md` e `docs/it/sources.md`.

## [0.29.7] - 2026-12-03

Ogni avviso dell'add-on porta il volto dell'add-on.

### Modificato

- **Tutte le notifiche dell'add-on portano l'`icon.png` spedito**, non solo quella
  dell'auto-aggiornamento: errori di menu, risultato vuoto, ricerca annullata, backend
  irraggiungibile — ognuna mostra l'immagine accanto ad `addon.xml` invece dell'icona informativa
  generica della skin. A deciderlo è un unico helper, letto dalla directory dell'add-on in
  esecuzione; l'icona informativa di Kodi resta solo per quando quell'immagine manca.

## [0.29.6] - 2026-12-03

La notifica di aggiornamento si riconosce come krstream, non come un messaggio di sistema generico.

### Modificato

- **La notifica dell'auto-aggiornamento porta l'icona dell'add-on.** Mostra l'`icon.png` spedito —
  la stessa immagine che Kodi usa per krstream — invece dell'icona informativa generica della skin,
  così la riga che dice quale versione sta girando si identifica a colpo d'occhio. Il percorso è
  letto dalla directory dell'add-on in esecuzione; solo se quell'immagine manca la notifica torna
  all'icona informativa di Kodi, e una notifica rifiutata non annulla mai un'installazione.

## [0.29.5] - 2026-12-03

L'add-on non si aggiorna più in silenzio: dice quale versione sta girando.

### Aggiunto

- **Una notifica dopo ogni auto-aggiornamento: `krstream aggiornato alla versione X.Y.Z`.** La
  mostra l'installazione stessa, quindi compare con qualunque trigger abbia fatto il controllo —
  l'avvio di Kodi tramite il servizio dell'add-on, o il menu dell'add-on — e mai due volte. Il testo
  è localizzato come il resto del client: vince la lingua impostata, `auto` segue la lingua di Kodi,
  e una lingua di Kodi che non spediamo legge in inglese. Una notifica che Kodi rifiuta viene
  registrata nel log e non annulla mai un'installazione già riuscita.

## [0.29.4] - 2026-12-03

La regola dell'edge media è stata misurata invece che presunta, e ora entrambi i primari riproducono
da questa rete: uno in diretta, uno attraverso una rotta del pool provata.

### Corretto

- **L'edge media del secondo primario viene servito, non rifiutato.** Misurato sul box di test il
  2026-12-03 contro il CDN in live: nessun referer → `403`, l'host del player come referer → `403`,
  l'origine dell'edge stesso come referer → `200 video/mp4` (425.766.194 byte). Resolve ora deriva
  quel referer dall'indirizzo che la sorgente ha stampato — mai una costante — e lo consegna al
  player e alla sonda del router, così l'elemento riproduce senza cookie, senza sessione e senza
  proxy. `ffmpeg` ne ha riprodotto 30,04 s in tempo reale, in diretta (722 frame). La lettura
  precedente di "blocco regionale" veniva dal paese nominato dentro il rifiuto; era sbagliata, e il
  rapporto di spike è corretto in questo stesso commit.
- **Il pool di proxy ora prova i proxy che ammette.** Le liste di proxy sono molto più lunghe del
  pool, e ogni ciclo sfrattava candidati mai interrogati, così nessuno arrivava mai a una prova. Un
  candidato mai interrogato non è più la vittima dello sfratto e le ammissioni del ciclo vengono
  verificate per prime: il pool ora accumula rotte che hanno davvero servito i nostri media. Sul box
  di test il primo primario ha poi riprodotto 30,02 s attraverso un proxy del pool provato (900
  frame).
- **Un indirizzo media che non risponde viene richiesto di nuovo**, un numero limitato di volte,
  perché la piattaforma del secondo primario nomina a caso uno di più edge equivalenti.

## [0.29.3] - 2026-12-03

La sonda del clic ha ora un budget, così un rifiuto onesto arriva mentre il player lo sta ancora
aspettando.

### Corretto

- **La sonda del clic non consuma più tutto il timeout del player.** Misurato sul box di test con
  0.29.2: un rifiuto richiedeva 30-37 s e il più lento 54 s, contro i 60 s di attesa dell'add-on,
  quindi in una giornata più lenta sarebbe comparso "backend irraggiungibile" invece di "nessuna
  rotta adesso". La scala e la sweep condividono ora un budget di 35 secondi
  (`HANDOFF_TOTAL_SECONDS`), e ciò che non provano entro quel tempo è un rifiuto.

## [0.29.2] - 2026-12-03

Un clic riceve una rotta provata, oppure un rifiuto onesto — mai un elenco di indirizzi che il
servizio ha appena fallito a provare.

### Corretto

- **Una rotta morta non viene più indicata come modo per riprodurre.** Osservato sul box di test il
  2026-12-03: i media edge delle sorgenti primarie rifiutavano questa rete in diretta e tutti e otto
  gli indirizzi del pool nominati da `/v1/resolve` erano già morti, così il player aspettava otto
  timeout prima di mostrare lo stesso errore. Quando la sonda del clic non prova nulla, `/v1/resolve`
  risponde ora `503` con `Retry-After: 60`, e la scoperta del pool continua a cercare una rotta in
  background. Una rotta che ha risposto viene comunque indicata per prima, esattamente come prima.

## [0.29.1] - 2026-12-03

Una rotta che si blocca non costa più il click, e le due sorgenti primarie partono per impostazione predefinita.

### Corretto

- **Un rifiuto il cui corpo non arriva è una rotta fallita, non una richiesta fallita.** Quando una rotta
  media rispondeva con uno stato di errore e poi andava in timeout mentre inviava il corpo, l'errore
  usciva dal router: `/v1/resolve` rispondeva `500` invece di passare alla rotta successiva. La lettura
  del corpo ora fa parte del verdetto della rotta, quindi un proxy lento o che gocciola viene contato e
  la scala continua. Un test di regressione lo tiene fermo: una rotta che risponde `503` con un corpo che
  si blocca, e la rotta successiva che porta lo stream.
- **Una riproduzione fallita su una rotta viene ritentata sulla successiva.** Osservato sul box di test
  il 2026-12-03: il primo resolve ha incontrato un proxy del pool che si bloccava e ha risposto `500`; il
  tentativo successivo, attraverso la rotta seguente, ha risposto `200`.

### Cambiato

- **Entrambe le corsie primarie partono per impostazione predefinita.** `KRSTREAM_ADAPTERS` ora vale
  `dotoritv,nunoo` per default, e `.env.example` lo dice. Prima il default documentato abilitava solo
  `dotoritv`, quindi un'installazione nuova perdeva una delle due sorgenti di prima classe. `viki` resta
  una corsia secondaria opzionale e si registra degradata finché sul host non c'è una credenziale client.

## [0.29.0] - 2026-12-03

`krstream-installer.zip` installa krstream: uno zip, un add-on.

### Cambiato

- **L'artefatto è l'add-on.** `krstream-installer.zip` contiene ora esattamente un albero
  `plugin.video.krstream` con il manifest dell'add-on, quindi **Installa da file zip** installa
  krstream: una voce nell'elenco degli add-on, nessun secondo add-on, nulla da scaricare. L'add-on
  temporaneo `plugin.video.krstream.installer` della 0.28.0 non c'è più, con il suo bootstrap e il suo
  flag "installato una volta".
- **Aprire l'add-on è aprire l'add-on.** Non c'è più un passaggio di consegna né una voce installer da
  aprire, quindi non può più capitare che l'installer apra una finestra vuota.
- **`/repo/` è una cartella di file.** Contiene `krstream-installer.zip`, il suo `.sha256` e un solo
  indice di directory — nome, ultima modifica, dimensione — dove il nome del file è il link. Il testo
  descrittivo, la riga "Link diretto" e le copie `/ko/repo/` e `/it/repo/` sono spariti.

### Corretto

- **L'installazione su Windows** non deve più sostituire una cartella che Kodi ha già caricato: lo zip
  installa l'add-on nella propria cartella vuota, l'unico passo che Windows rifiutava.

## [0.28.0] - 2026-12-03

L'installer si installa su Windows, e la cartella navigabile è soltanto una cartella.

### Modificato

- **L'installer è un add-on con un id proprio** (`plugin.video.krstream.installer`). Kodi lo
  installa nella sua cartella, quindi installare `krstream-installer.zip` non deve più sostituire la
  cartella di un add-on `plugin.video.krstream` in esecuzione — il passo che Windows rifiuta quando
  quei file sono caricati. L'add-on incluso viene scritto accanto all'installer, in
  `plugin.video.krstream`, che è anche la cartella in cui scrive l'updater dell'add-on.
- **`/repo/` è una semplice cartella di file.** Contiene `krstream-installer.zip`, il suo `.sha256`
  e una pagina in stile autoindex — nome, ultima modifica, dimensione — dove il nome del file è il
  link. Il testo discorsivo, la riga separata "Link diretto" e le copie `/ko/repo/` e `/it/repo/`
  non ci sono più.
- **Lo zip è un normale albero di cartelle:** una voce esplicita per ogni cartella e attributi
  MS-DOS, così Kodi su Windows e gli estrattori desktop aprono lo stesso albero che Kodi legge
  altrove.
- **Gli installer pubblicati prima di questa versione restano leggibili.** L'updater accetta sia il
  vecchio sia il nuovo id, quindi un add-on 0.27 già installato può aggiornarsi da una release 0.28.

### Corretto

- Aprire l'installer dopo che ha già fatto il suo lavoro passa il clic all'add-on vero, invece di
  disegnare il menu del payload con l'id dell'installer.

## [0.27.4] - 2026-12-03

L'add-on può aggiornarsi dal sito della documentazione quando GitHub non risponde.

### Aggiunto

- **Lo specchio dell'installer è un vero ripiego per l'updater.** Quando l'asset della Release non
  è leggibile, l'add-on scarica da `https://blastbeng.github.io/krstream/repo/` il
  `krstream-installer.zip` identico byte per byte e il suo `.sha256`, e li valida esattamente come
  prima. Un pacchetto che arriva ma non supera la validazione non viene ritentato dallo specchio:
  stessi byte, stessa risposta.
- **Pagine di elenco localizzate della cartella installer.** `/repo/` ora ha le controparti coreana e
  italiana in `/ko/repo/` e `/it/repo/`, e ogni pagina mostra la versione della release, lo sha256 e
  il link diretto.

### Corretto

- **La cartella navigabile non pubblica più `version.txt`.** Può contenere solo lo zip, il suo
  `.sha256` e le pagine di elenco; la versione è stampata sulle pagine e resta un asset della Release
  per il controllo aggiornamenti.

## [0.27.3] - 2026-12-02

L'unico zip dell'installer si raggiunge anche dal browser di file di Kodi.

### Aggiunto

- **Una cartella navigabile per l'installer sul sito della documentazione:**
  `https://blastbeng.github.io/krstream/repo/`. **Installa da file zip** di Kodi sa percorrere una
  cartella HTTPS, quindi `krstream-installer.zip`, il suo `.sha256` e `version.txt` vengono copiati lì
  dalla Release più recente — dopo la verifica del checksum — sotto una pagina di link. I byte su Pages
  sono i byte della Release: niente viene ricostruito e niente viene firmato due volte.
- Il workflow di Pages parte anche alla pubblicazione di una Release, così la cartella segue ogni
  release senza passi manuali.

### Cambiato

- **Modifica alla specifica (§7.4, §11, §17, §23).** Pages può ospitare l'unico artefatto Kodi come
  cartella navigabile da cui Kodi installa. Pages continua a non pubblicare indice di repository Kodi,
  né `addons.xml`, né un secondo zip, né un percorso di aggiornamento: l'add-on si aggiorna dalla
  Release GitHub e nella cartella non c'è nulla a cui Kodi si iscriva. Motivo: l'artefatto deve essere
  installabile dal browser di file di Kodi a un indirizzo stabile, e questa è l'unica posizione HTTP
  che pubblichiamo; copiare il file costruito dalla CI mantiene un solo artefatto e una sola build.
- Le pagine di installazione spiegano la cartella in inglese, coreano e italiano, inclusa la sorgente
  nel gestore file e il fatto che gli aggiornamenti arrivano sempre dall'updater dell'add-on.

## [0.27.2] - 2026-12-02

Una rotta che Kodi non riesce ad aprire viene sostituita in secondi, non dopo un minuto e mezzo.

### Corretto

- **Una rotta consegnata dal servizio stesso che non parte passa subito alla successiva.** Kodi chiude
  il player al demuxer in meno di un secondo, ma il servizio aspettava tutta la finestra di avvio di 90
  secondi prima di chiedere il metodo successivo: con le rotte del pool morte, un clic passava minuti
  a percorrerle. Ora un arresto del player senza un solo fotogramma vale come verdetto di quella rotta
  dopo pochi secondi, e il verdetto del player viene azzerato prima di consegnare la rotta successiva,
  così il fallimento di una non viene letto contro l'altra.
- Un test di regressione copre la sequenza: la prima rotta morta viene sostituita, e una sostituta che
  non si apre viene sostituita di nuovo senza aspettare la finestra di avvio.

## [0.27.1] - 2026-12-02

Un player che Kodi chiude da solo è una rotta morta, non l'utente che esce.

### Corretto

- **Una rotta che non riesce ad aprire il media passa ora alla successiva.** Kodi chiude subito il
  player quando il demuxer non parte (`OpenDemuxStream - Error creating demuxer`), e il servizio lo
  leggeva come un arresto voluto: il passaggio veniva dimenticato e lo stream finiva in silenzio. Ora
  un arresto vale come scelta dell'utente solo se prima l'immagine si è mossa, quindi il client chiede
  `/v1/playback/failed` per il metodo successivo e, quando tutti falliscono, dice quali rotte ha
  provato.
- Un test di regressione copre il caso: un passaggio il cui player si chiude prima che arrivi una
  posizione viene sostituito, mai scartato.

## [0.27.0] - 2026-12-02

L'installer porta dentro di sé l'add-on invece di scaricarlo, e la release pubblica quel solo file.

### Modificato

- **`krstream-installer.zip` ora include il payload `plugin.video.krstream` della stessa versione.**
  L'installer resta un add-on Kodi con lo stesso id di krstream, e l'add-on completo viaggia dentro di
  esso in `resources/payload/`, quindi installarlo non scarica nulla dalla rete.
- **L'installer installa una volta e poi non fa più nulla.** Al primo avvio valida il manifest incluso
  (stesso id, stessa versione), rifiuta le voci dello zip che uscirebbero dalla cartella dell'add-on,
  scrive il payload al suo posto, elimina il bytecode vecchio, chiede a Kodi di rileggere gli add-on
  locali e abilita l'add-on. Un flag persistente rende ogni avvio successivo un no-op.
- **L'auto-aggiornamento scarica l'installer della release ed estrae solo il payload.** Verifica
  ancora lo sha256 pubblicato e richiede che il manifest incluso si chiami krstream con una versione
  strettamente più nuova; l'installer non viene mai installato sopra l'add-on.
- **Pages non pubblica né zip né sorgente file.** Il sito è solo documentazione; l'add-on si scarica
  dall'asset della Release `krstream-installer.zip` e si installa con **Installa da file zip** di Kodi.
- **La Release allega esattamente un artefatto Kodi:** `krstream-installer.zip`, il suo `.sha256` e
  `version.txt`. Lo zip versionato dell'add-on e il suo alias `plugin.video.krstream.zip` non ci sono
  più.
- `spec_lint.py` ora fallisce su un secondo artefatto Kodi, su una sorgente zip in Pages e su un job di
  release che non costruisce l'installer, così questa forma non può tornare a divergere.
- La documentazione en/ko/it descrive l'installazione inclusa, l'auto-aggiornamento del solo payload e
  il percorso di download solo dalla Release.

## [0.26.0] - 2026-12-02

Un solo installer zip, e un add-on che si aggiorna all'avvio di Kodi e a ogni apertura.

### Modificato

- **Il percorso Pages `/repo` pubblica esattamente un file: `krstream-installer.zip`.** È un piccolo
  add-on bootstrap con lo stesso id di krstream; alla prima esecuzione scarica la release corrente
  dalla release GitHub più recente, ne verifica lo sha256 e sostituisce se stesso con l'add-on
  completo.
- **L'add-on controlla la release pubblicata più recente all'avvio di Kodi e ogni volta che si apre
  il menu principale.** Il servizio parte a `login|startup`, quindi l'avvio di Kodi è coperto senza
  aprire l'add-on; il menu rilancia lo stesso controllo a ogni apertura. Il limite di sei ore è
  sparito.
- `version.txt`, `plugin.video.krstream.zip` e `plugin.video.krstream.zip.sha256` si leggono da
  `releases/latest/download`: nessuna chiamata API e nessun token.
- Ogni release allega lo zip versionato, un alias `plugin.video.krstream.zip` identico byte per byte,
  entrambi i checksum, `version.txt` e `krstream-installer.zip`; li costruisce tutti la CI.
- Un controllo fallito finisce solo nel log; la notifica appare solo quando un aggiornamento è stato
  davvero installato. Il bootstrap mostra un messaggio quando GitHub non è raggiungibile.
- La documentazione en/ko/it sostituisce "installare dal repository" con "installare con
  l'installer"; la pagina dell'auto-aggiornamento descrive i nuovi controlli e i modi di fallire.

### Rimosso

- `addon/repository.krstream`, `scripts/build_kodi_repo.py`, la generazione di `addons.xml` / `.md5` /
  `.gz` e i test del repository. Un dispositivo che ha ancora il vecchio repository add-on deve
  disinstallarlo una volta, come spiega la pagina dell'installer.

## [0.25.8] - 2026-12-02

Un limite di frequenza è una risposta, non un intoppo: il client smette di chiedere appena un host
dice "rallenta".

### Corretto

- **HTTP 429 non viene più ritentato nella stessa chiamata.** Il client trattava il limite di
  frequenza come un guasto transitorio e richiedeva due volte con una pausa breve; ogni tentativo
  riarmava il rifiuto e lasciava l'endpoint di ricerca vuoto per le richieste successive: è
  esattamente così che il finder ha perso l'indirizzo dei primari mentre l'indirizzo stesso
  rispondeva. Ora un 429 torna subito al chiamante e conta sul breaker per host, così la richiesta
  successiva aspetta invece di bruciare il budget.

## [0.25.7] - 2026-12-02

Un frontend che ha fallito una volta viene ritirato, non cancellato: una ricerca rifiutata non può
più abbattere una sorgente viva.

### Corretto

- **Un fetch fallito non cancella più l'unico indizio verso una sorgente.** La catena di scoperta
  eliminava l'indirizzo ricordato a ogni fetch fallito, quindi il poll successivo dipendeva da una
  ricerca sul web. Quando i motori di ricerca limitavano il nostro indirizzo (HTTP 429), una sorgente
  che rispondeva ancora diventava irraggiungibile finché i motori non si riprendevano. Ora un fetch
  fallito **ritira** l'indirizzo: la riga resta in `source_hosts` come indizio, la richiesta
  successiva la riprova con una sola richiesta alla pagina viva prima di ogni ricerca, e solo un
  indizio che non regge più manda il resolver di nuovo sul web.
- I menu "Tutte le fonti" e per sorgente dell'add-on restano invariati; nessun rilascio client è
  necessario.

### Cambiato

- `/v1/health` riporta l'origine di un indirizzo come `discovered`, `database`, `lead` o `platform`.
  Un `lead` è un frontend ritirato che sta per essere riprovato, mai un indirizzo vivo.

## [0.25.6] - 2026-12-02

Canali parte ora da una voce aggregata, e un menu aperto da una sorgente resta dentro quella sorgente.

### Cambiato

- **Canali è `Tutte le fonti · una riga per sorgente · Stato delle fonti`.** La voce aggregata apre
  gli stessi tipi e le stesse viste su ogni sorgente abilitata; ogni riga di sorgente apre il menu di
  quella sorgente. Lo stato degli adapter passa da dietro le Impostazioni all'ultima riga di Canali,
  dove inizia la diagnosi, con l'ultimo errore in più.
- **Un menu per sorgente non offre più gli altri provider.** Dentro `dotoritv.com` le viste sono
  quelle di `dotoritv.com`; le righe dei provider compaiono solo sotto la voce aggregata, dove un
  provider può essere scelto. `Aggiunti di recente`, `Categorie` e `Popolari` portano con sé la
  sorgente.
- **Un titolo presente in più sorgenti compare una volta sola in un elenco misto.** Due righe che
  aprirebbero la stessa scelta della sorgente (stesso titolo, stesso insieme di sorgenti) diventano
  una riga sola.
- Le righe degli episodi prendono il titolo dalla serie che la scelta ha portato con sé, non
  dall'episodio cliccato, e la riga unica di un film non ripete più il proprio titolo.
- Una sorgente che il servizio non alimenta più tiene le sue righe nel catalogo ma viene filtrata da
  Notizie, Ricerca, serie, categorie e dall'elenco "trovato anche su": un menu non offre mai una
  rotta che il servizio non sa risolvere.

### Corretto

- Una serie o un episodio che il catalogo non ha più (HTTP 404) viene riportato come risultato
  vuoto, non come guasto del backend, e una ricerca annullata non apre più una schermata vuota
  dietro la tastiera.

## [0.25.5] - 2026-12-02

Il proxy preso in prestito dalle impostazioni di Kodi torna al suo posto quando la riproduzione
finisce, qualunque cosa l'abbia conclusa.

### Corretto

- **Un proxy preso in prestito non resta più come proxy globale del box.** Il passaggio prende in
  prestito le impostazioni del proxy HTTP di Kodi per lo stream, e venivano restituite solo al
  successivo avvio di Kodi: dopo uno stop dell'utente, un fallback esaurito o uno stream finito,
  tutto il resto del box continuava a uscire attraverso una rotta appena fallita. Ora il servizio le
  ripristina nel momento in cui dimentica il passaggio, e lo snapshot salvato rende il ripristino
  esatto.

## [0.25.4] - 2026-12-02

Il pool prova una rotta su un pezzo reale dello stream, quindi un proxy che limita la banda dopo pochi
kilobyte non viene più passato al player.

### Corretto

- **Un proxy che risponde e poi sgocciola non viene più provato.** La sonda al clic leggeva quattro
  kilobyte della risposta, che ogni proxy limitato riesce a consegnare; ora legge fino a **256 KB** del
  media attraverso la stessa rotta e richiede almeno **128 KB**, oppure un corpo che si chiude da solo
  a **32 KB/s** — la velocità sotto la quale non si riproduce nulla. Una rotta che non riesce a
  sostenere uno stream non viene mai indicata al player.
- Il timeout per tentativo della scansione sale a sei secondi perché una prova reale ci stia dentro, e
  ogni prova fallita viene comunque contata contro il pool.

## [0.25.3] - 2026-12-02

Una rotta che non porta mai su l'immagine viene ora sostituita, invece di lasciare l'utente davanti a
una rotella e a niente da guardare.

### Corretto

- **Un proxy che non inizia mai a consegnare viene sostituito.** Kodi tiene aperto il player mentre
  bufferizza e riporta "non sta riproducendo" finché audio e video non partono davvero; il servizio
  lo leggeva come fine della riproduzione e scartava la sua nota, quindi una rotta che non saliva mai
  lasciava l'utente fermo senza che nessuno la controllasse. Un player aperto ma che non riproduce per
  **10 secondi** è ora una rotta morta: il modo successivo di riprodurre viene richiesto e passato al
  player.
- **Un player che si chiude da solo molto prima della fine è una rotta morta**, non uno stop
  dell'utente; solo una chiusura arrivata subito dopo che l'immagine si è mossa resta com'è, come
  decisione dell'utente.

## [0.25.2] - 2026-12-02

Una rotta che lascia arrivare solo un filo di immagine viene ora riconosciuta per quello che è — un
proxy che limita la banda — e sostituita, invece di lasciare l'utente con uno stream che arranca.

### Corretto

- **Un proxy che limita la banda dopo un po' non viene più tenuto.** Il servizio di riproduzione
  giudicava una rotta solo dal blocco dell'immagine, quindi un proxy che teneva su il player
  consegnando un secondo di video ogni pochi secondi restava al suo posto per tutto l'episodio. Ora
  una rotta deve consegnare almeno metà del tempo reale su una **finestra di 40 secondi**; una rotta
  affamata viene sostituita esattamente come una morta, riportata al backend e contata contro il
  pool, e il modo successivo di riprodurre viene passato al player.
- **Una pausa non è una rotta morta.** Il servizio legge la velocità del player e smette di misurare
  mentre lo stream è in pausa; la finestra riparte quando la riproduzione riprende.
- Il verdetto di fame viene registrato con i numeri che lo sostengono (`route delivered 2.0s of
  picture in 40s`), così una rotta lenta si riconosce in `kodi.log` senza indovinare.

## [0.25.1] - 2026-12-02

Un clic aspetta quanto serve al backend per provare un percorso, così uno stream riproducibile non
si perde più per un timeout del client.

### Corretto

- **Un clic non fallisce più con "unreachable: timed out" mentre il backend sta ancora provando il
  percorso.** L'add-on smetteva di attendere dopo 15 secondi, ma rispondere a un clic richiede più
  tempo: il backend sonda lo stream direttamente e, quando non c'è un percorso provato, scansiona il
  pool. Ora l'attesa predefinita è di 60 secondi, e un valore più breve è una scelta deliberata, non
  un bug.
- **Una lettura di elenco senza alcuna risposta viene ritentata una volta**, così una connessione
  caduta non svuota un menu; un clic non viene mai ritentato, perché il player ha già il modo
  successivo di riprodurre.

### Aggiunto

- `request_timeout` e `request_retries` nelle impostazioni dell'add-on, con testo di aiuto in
  inglese, coreano e italiano, documentati nel riferimento di configurazione e nella guida
  all'installazione.

## [0.25.0] - 2026-12-02

Il clic riceve la risposta che Kodi aspetta, e un flusso che smette di portare l'immagine viene
riparato dal servizio dell'add-on.

### Corretto

- **La finestra "Riproduzione non riuscita" sopra un video che sta suonando non c'è più.** L'add-on
  avviava il player da solo e non rispondeva alla richiesta di Kodi, che segnalava l'elemento come
  fallito e disegnava il dialogo sopra il video; premendo OK il flusso si fermava. Ora la consegna
  risponde con `setResolvedUrl`, che è la risposta che Kodi ha chiesto.
- **Una rotta che smette di portare il flusso a metà riproduzione viene sostituita senza avvisi.**
  Kodi ferma lo script del plugin appena l'elemento è risolto, quindi l'add-on include un servizio
  in background (`xbmc.service`) che segue la riproduzione: una posizione ferma per 25 secondi, o un
  flusso che finisce molto prima della sua fine, è una rotta morta. Il servizio chiede al backend il
  modo successivo di riprodurre e lo consegna al player; uno stop chiesto dall'utente resta com'è.
- **Un indirizzo morto non torna con un altro nome.** Il modo successivo era escluso solo per
  etichetta, quindi lo stesso proxy poteva ripresentarsi con un'altra etichetta e il fallback
  girava a vuoto. Ora gli indirizzi segnalati sono esclusi anche per indirizzo.
- Una rotta che non parte mai viene sostituita dal servizio dopo la finestra di avvio.

### Cambiato

- La costruzione dell'elemento di riproduzione (header, proprietà DRM, sottotitoli) vive in
  `krstream.playback`, così plugin e servizio consegnano a Kodi lo stesso identico elemento.

## [0.24.4] - 2026-12-02

La durata firmata di un indirizzo della vecchia galleria si legge dove l'edge la mette davvero.

### Corretto

- La 0.24.3 annunciava un `expires_at` per gli indirizzi media firmati, ma cercava `validminutes`
  nell'URL in chiaro, mentre l'edge lo codifica dentro `wmsAuthSign`. Ora il parametro viene decodificato
  e un indirizzo firmato riporta il minuto in cui smette di funzionare invece di `expires_at: null`.

## [0.24.3] - 2026-12-02

Un terzo del catalogo `dotoritv` torna riproducibile: le vecchie sezioni a galleria collegano la
propria pagina video invece di consegnare una chiave di navigazione.

### Corretto

- Una card senza `data-target` veniva salvata con la pagina `/video/` e ogni resolve rispondeva
  `has no navigation key` — 300 righe salvate, tutte le 180 voci create dall'ultimo polling. Ora il
  parser conserva la pagina che la card collega, `play_path` risolve quella pagina al clic per una
  voce simile, e la pagina del player è letta com'è (la sorgente media è renderizzata dal server).
  Solo una voce senza né chiave né pagina viene rifiutata.
- Un indirizzo media firmato dall'edge (`wmsAuthSign=…&validminutes=20`) ora riporta la scadenza in
  `expires_at`, così al client non arriva una via che smette di funzionare in silenzio.

## [0.24.2] - 2026-12-02

`deploy.sh` non può più avviare lo stack sui valori predefiniti per errore.

### Corretto

- Quando esisteva solo il `./.env` generato, lo script lo leggeva come file dei segreti, scriveva una
  configurazione che puntava a se stessa e avviava il container senza le variabili dell'operatore (un
  adapter invece di due, nessun indirizzo dell'host). Ora segue il percorso che il file generato
  nomina, e rifiuta con un messaggio chiaro quando quel percorso riporta a se stesso.

## [0.24.1] - 2026-12-02

`deploy.sh` accetta il percorso del registro che la release ora nomina.

### Corretto

- La guardia sul riferimento dell'immagine usava una classe di caratteri che busybox ash legge in
  modo diverso, quindi `ghcr.io/blastbeng/krstream-backend:latest` veniva rifiutato come "non è un
  nome di immagine con un tag" sull'host mentre lo stesso controllo passava in bash. Ora il trattino
  è in fondo alla classe, le due shell concordano, e la guardia è provata sia sul percorso del
  registro sia su un pin con digest.

## [0.24.0] - 2026-12-02

Il gate di build che il contratto richiede ora esiste, l'immagine è pubblicata nel registro che il
contratto nomina e nessuna registrazione di sessione vive nell'albero.

### Aggiunto

- `scripts/spec_lint.py`, collegato alla CI come job `spec-lint` autonomo. Fa fallire la build su un
  indirizzo per sorgente nella configurazione, un indirizzo di terzi compilato in un adapter, un
  elenco di categorie scritto a mano, un ramo DRM in listato/parsing/storage/routing, una risposta
  catturata o un documento di sessione nell'albero, una pubblicazione dell'immagine con un solo tag o
  fuori da GHCR, uno stack che non esegue `:latest`, un import dell'add-on fuori dalla libreria
  standard e un adapter attivo senza voce di spike o di ricerca.

### Cambiato

- L'immagine del backend è pubblicata su `ghcr.io/blastbeng/krstream-backend`, il registro che il
  contratto nomina, con il `GITHUB_TOKEN` del workflow stesso; le credenziali Docker Hub lasciano il
  repository. Una release pubblica comunque esattamente `:<version>` e `:latest` da una sola build,
  lo stesso digest.
- `.env.example` non fissa più lo user agent a una versione vecchia; senza valore il servizio invia
  la propria.
- Una release allega lo zip dell'add-on, il suo sha256 e l'indice del repository Kodi, e le sue note
  nominano l'immagine, il tag di versione, `latest` e il digest pubblicato dalla CI.

### Rimosso

- I documenti di audit di sessione versionati sotto `docs/en|ko|it/notes/`. Il contratto tiene ogni
  registrazione di sessione nella memoria del progetto, mai nel repository.

### Corretto

- La corsia `dramacool` parte parcheggiata: una corsia che elenca ma non riproduce, il cui feed non
  portava righe nella finestra di polling, è lavoro incompiuto. Il modulo e i suoi test restano
  nell'albero e parte quando un operatore lo nomina.

## [0.23.2] - 2026-12-02

Ogni immagine pubblicata porta ora esattamente i due tag che la politica di release nomina.

### Cambiato

- Il workflow dell'immagine pubblica `:<version>` e `:latest` da una sola build, lo stesso digest, e
  rifiuta di pubblicare altro: i vecchi tag mobili `{major}.{minor}` e `{major}` non esistono più, e
  la guardia fa fallire il job se l'elenco dei tag dovesse crescere.
- Un push sul branch predefinito compila l'immagine e non pubblica nulla. Pubblica solo un tag di
  versione (o un dispatch esplicito), così `latest` può essere soltanto la release più recente e mai
  un commit qualsiasi.

## [0.23.1] - 2026-12-02

L'interfaccia web mostra l'indirizzo su cui è stata raggiunta e funziona dietro un reverse proxy.

### Aggiunto

- `KRSTREAM_PUBLIC_URL`: l'indirizzo che i client digitano quando un reverse proxy risponde al posto
  del backend (solo schema e host). Vuoto — il valore predefinito — continua a derivarlo dalla
  richiesta.
- Le pagine di accesso e registrazione mostrano l'indirizzo su cui sono state aperte, così chi arriva
  da LAN, VPN o nome proxato copia nell'add-on l'indirizzo che funziona davvero.

### Cambiato

- L'"indirizzo del backend" nella dashboard rispetta `X-Forwarded-Proto`, `X-Forwarded-Host`,
  `X-Forwarded-Port` e l'header standard `Forwarded`: un proxy TLS pubblica `https://…` invece
  dell'`http://…` interno al container.
- La risoluzione dei problemi guadagna una sezione per raggiungere l'interfaccia da un altro
  dispositivo: i percorsi locale, LAN, VPN e reverse proxy, il controllo `curl` che separa un problema
  di instradamento da uno del servizio, e il caso `AllowedIPs` della VPN in cui un indirizzo LAN
  smette di rispondere.

## [0.23.0] - 2026-12-02

Ora ogni client si autentica. Il token bearer condiviso e l'eccezione LAN sono spariti: l'unico modo
per entrare è un account con una chiave API oppure nome utente e password, e una piccola interfaccia
web crea e approva quegli account.

### Aggiunto

- **Un'interfaccia web di registrazione e approvazione** su `/web`: accesso, registrazione, i valori
  che serve al box Kodi, creazione o revoca della chiave API, cambio password e — per gli
  amministratori — approvazione, disabilitazione, riabilitazione ed eliminazione degli account. Le
  pagine sono stringhe renderizzate dal server, senza JavaScript, senza motore di template e senza
  nuove dipendenze; le sessioni sono cookie HttpOnly/SameSite e ogni form che cambia stato porta un
  token CSRF a doppio invio.
- **Due metodi di autenticazione su ogni rotta `/v1`, health inclusa:** chiave API (`X-Api-Key` o
  `Authorization: Bearer`) e HTTP Basic (`username:password`). Entrambi risolvono allo stesso account
  e allo stesso stato di approvazione.
- **Un primo amministratore creato una volta dall'ambiente dell'host** (`KRSTREAM_ADMIN_USERNAME`,
  `KRSTREAM_ADMIN_PASSWORD`, default `admin`/`admin`); gli avvii successivi non riscrivono un account
  esistente.
- Migrazione `0008_users.sql`: account, chiavi API opzionali per account e sessioni del browser.

### Cambiato

- `KRSTREAM_API_TOKEN` e `KRSTREAM_LAN_OPEN_ACCESS` non vengono più letti. Un indirizzo privato non è
  una credenziale: client LAN, VPN e internet si autenticano allo stesso modo. `deploy.sh` e l'health
  check del container usano l'amministratore di bootstrap.
- Le impostazioni dell'add-on hanno una sezione **Autenticazione**: metodo, chiave API, nome utente,
  password. La chiave viaggia come `X-Api-Key`, la password come HTTP Basic. Un vecchio `api_token`
  della 0.22 viene letto una volta come ripiego di migrazione.
- Documentazione in inglese, coreano e italiano: una nuova pagina account e ogni riferimento di
  configurazione, avvio rapido, installazione e troubleshooting aggiornato al modello ad account.

### Sicurezza

- Le password sono derivate con PBKDF2-HMAC-SHA256 e salt per account; le chiavi API sono digest
  SHA-256 mostrati una sola volta. Gli account in attesa, disabilitati o eliminati sono rifiutati con
  un motivo `403` esplicito, senza rivelare se la password fosse corretta.

## [0.22.1] - 2026-12-02

Tre correzioni emerse mentre i menu della 0.22.0 giravano sul box: come il selettore fra provider
riconosce un titolo, cosa il report di salute chiama guasto, e una corsia parcheggiata finché la sua
credenziale non esiste.

### Corretto

- **Un anno nel titolo non nasconde più l'altra sorgente.** Il selettore confrontava i titoli alla
  lettera, quindi "파이널 테이블 (2026)" di `nooo42.tv` e "파이널 테이블" di `dotoritv.com` erano due
  show e la riga non portava alcuna voce `also_on`. Ora i titoli si confrontano con `match_key()`:
  maiuscole, spaziatura e un anno finale si piegano; un anno che è tutto il nome resta, e una stagione
  diversa resta uno show diverso. È solo un confronto: l'id con cui una serie è salvata non si muove.
- **`/v1/health` riporta la corsia, non ogni pagina che ha attraversato.** Una sorgente che serviva
  quindici sezioni e ne rispondeva sette con una griglia vuota veniva riportata `degraded`, e il suo
  front veniva dimenticato sette volte a ogni poll. Ora un poll che ha servito almeno una sezione è una
  corsia sana: le pagine fallite restano nel risultato del poll e nel log, e solo un poll che non ha
  servito nulla viene registrato come errore della corsia.

### Cambiato

- **La corsia `viki` resta spenta finché l'host non porta il suo identificatore del client.** Nessun
  identificatore è committato (§13), quindi la corsia chiede `VIKI_APP_ID` all'host e si dichiara
  degradata finché manca; sul box di test è disattivata
  (`KRSTREAM_ADAPTERS=dotoritv,nunoo`) con il motivo nella nota di sessione, come vuole il §21.3,
  invece di restare attiva mentre non può servire. Impostando `VIKI_APP_ID` e rimettendo `viki` in
  `KRSTREAM_ADAPTERS` si riattiva.

## [0.22.0] - 2026-12-02

I menu erano ancora un elenco piatto di tutto ciò che il servizio sa fare, e le sezioni che elencavano
erano quelle con cui gli adapter erano stati scritti. Entrambe erano derive dalla specifica: il
contratto chiede quattro porte e categorie che siano ciò che la sorgente pubblica oggi. Questa release
consegna il passo 13 della roadmap — la navigazione del §11 da capo a fondo — e chiude due perdite
trovate mentre si faceva l'audit dell'albero per quel lavoro.

### Aggiunto

- **Le quattro porte.** L'add-on si apre su **Notizie · Canali · Ricerca · Impostazioni** e nient'altro.
  `Canali` elenca le sorgenti col nome che il backend riporta; ognuna apre **Tutto · Film · Serie TV ·
  qualsiasi altra sezione che la sorgente espone dal vivo**, e Film e Serie TV aprono **Aggiunti di
  recente · Categorie · Popolari · una riga per provider**, così la vista aggregata e quella per
  provider stanno sullo stesso livello. `Stato delle sorgenti` è l'ultima riga di `Canali` e porta la
  salute del backend.
- **Scegliere la sorgente.** Un titolo preso da Notizie, Ricerca o una vista aggregata mostra prima le
  sorgenti che lo hanno, una riga per sorgente col nome reale; sceglierne una risolve solo la rotta di
  quella sorgente. Dentro una vista per provider la sorgente è già scelta, quindi il clic riproduce.
- `/v1/news`, `/v1/series` e `/v1/search` annotano ogni riga con `also_on`: le altre sorgenti che
  elencano lo stesso titolo, con l'id della serie da aprire lì. `/v1/categories` raggruppa le sezioni
  vive per sorgente; `/v1/series` accetta `kind=` e `sort=`.
- `KRSTREAM_LAN_OPEN_ACCESS` (default `true`): un chiamante che raggiunge il servizio direttamente da un
  indirizzo di casa (loopback, `10/8`, `172.16/12`, `192.168/16`, IPv6 unique-local) non ha bisogno di
  token, che è ciò che il box Kodi in salotto ha sempre richiesto. Una chiamata con `X-Forwarded-For`,
  `X-Real-IP` o `Forwarded` non è mai trattata come locale — dietro un reverse proxy ogni chiamante
  sembra privato — e un indirizzo pubblico ha ancora bisogno del token. Mettilo a `false` per chiedere
  il token a tutti.

### Cambiato

- **Le categorie si leggono dal vivo a ogni poll**, dalla navigazione della sorgente stessa, in una
  nuova tabella `categories` riscritta ogni volta: una sezione aggiunta compare, una rinominata cambia
  nome, una tolta smette di essere offerta, senza modifiche al codice e senza una release del client.
  Quando la lettura viva fallisce, l'ultima lista salvata continua a servire il catalogo e l'errore
  viene riportato.
- L'interfaccia degli adapter è cresciuta con `fetch_categories()`, `lanes()` e `listing_path(Category)`,
  così una sorgente le cui sezioni sono una pagina e una le cui sezioni sono corsie API fisse usano lo
  stesso percorso.

### Sicurezza

- Le costanti client di Viki committate come default dell'adapter non sono più nell'albero. La corsia
  interroga `krstream.credentials` a runtime: prima il segreto sull'host (`VIKI_APP_ID` o un file
  `viki_app_id` nella directory dei segreti), poi un valore letto dal client pubblico vivo del provider
  e provato con una richiesta firmata, in cache in SQLite con TTL e provenienza; con nessuno dei due la
  corsia si dichiara degradata in `/v1/health` invece di firmare con un valore compilato. La
  documentazione nelle tre lingue è stata riscritta di conseguenza.

### Corretto

- La pagina di architettura descriveva un contratto degli adapter e un database di tre tabelle che il
  codice non aveva più; l'interfaccia, l'elenco delle tabelle e la descrizione del poll ora
  corrispondono all'albero.
- Un container con `KRSTREAM_API_TOKEN` più corto di sedici caratteri rifiuta di avviarsi con `exit 2`
  e si riavvia all'infinito. Il rifiuto è corretto — il token modificato dall'operatore era di sei
  caratteri — e questa release è stata verificata su uno stack con un token nuovo di 48 caratteri nel
  file dei segreti sull'host, permessi 600.

## [0.21.13] - 2026-12-02

Chiudendo sul box l'audit della 0.21.12 è emerso che Kodi teneva un proxy di terzi che l'add-on credeva
di aver restituito. Kodi salva le impostazioni `network.*` solo quando si spegne, quindi una sessione
finita mentre uno stream prendeva in prestito la rotta l'ha scritta su disco, e la sessione successiva
ha scambiato quella rotta in prestito per il valore del box e l'ha ripristinata fedelmente. Ora il
ripristino rilegge ogni impostazione e, se Kodi non l'ha presa, lascia il debito sul file: una rotta non
viene mai dichiarata restituita mentre è ancora in vigore.

### Corretto

- `KodiProxy.restore()` verifica con una rilettura ognuna delle quattro impostazioni; se Kodi tiene il
  valore preso in prestito l'istantanea resta, la corsa successiva riprova e il log dice quale
  impostazione è bloccata invece di dichiarare il box ripristinato.
- `KodiProxy.apply()` fa la stessa rilettura prima di prestare la rotta al player: una scrittura che
  Kodi accetta e scarta non è un prestito, e nemmeno l'ambiente resta puntato a una rotta.

## [0.21.12] - 2026-12-02

Lo script di deploy accettava solo `<image>:<tag>`, quindi il digest che la release nomina non poteva
essere ciò che l'host eseguiva: l'operatore fissava un tag e sperava che puntasse ancora all'artefatto
della CI. Ora accetta anche `<image>@sha256:<digest>` e rifiuta un digest che non sia sessantaquattro
caratteri esadecimali. `shellcheck` lo controlla nella CI, come la pipeline ha sempre dichiarato.

### Fixed

- `scripts/deploy.sh` accetta un riferimento con digest per `KRSTREAM_IMAGE`, così il container
  distribuito può essere l'artefatto esatto pubblicato da una release; un digest malformato fallisce
  prima di qualsiasi pull, e `--build` rifiuta ancora un digest perché una build locale non può
  produrne uno.
- `ci.yml` esegue `shellcheck` sullo script di deploy, come elenca §8; l'unico rilievo informativo è
  annotato sulla sua riga.

## [0.21.11] - 2026-12-02

Verificando la 0.21.10 sul box, l'edge media della sorgente rispondeva al diretto con `403` mentre la
risposta offriva ancora il diretto per secondo e la memoria dei rifiuti del router restava vuota. Il
motivo stava sotto la scala: il client HTTP solleva un'eccezione sui `4xx`, quindi il trasporto
riportava un rifiuto come errore di trasporto e il router non vedeva mai lo stato. Ora un rifiuto è
una risposta — `403`/`451` arrivano alla scala, il diretto è saltato per quell'host per quindici
minuti, e una rotta è nominata una volta sola anche quando il piano portava lo stesso indirizzo sotto
un'altra etichetta.

### Fixed

- Il trasporto predefinito di `mediaproxy` restituisce una `MediaResponse` per una risposta `4xx`/`5xx`
  invece di sollevare, così l'apprendimento dei rifiuti (403/451) del router gira davvero. Un errore di
  connessione resta un `MediaProxyError`.
- `ways_to_play()` nomina la rotta provata una volta sola: il piano non ripete più lo stesso indirizzo
  sotto una seconda etichetta, quindi la lista di fallback non offre al player due volte lo stesso modo
  che fallisce.

### Verified

- Offline: suite backend 290 passati, suite add-on 128 passati, `ruff check` e `ruff format` puliti,
  controllo versione, controllo delle tre lingue e build strict della documentazione verdi.

## [0.21.10] - 2026-12-02

Verificando la 0.21.9 sul box è emerso il buco che il cambio "prima la prova" non aveva chiuso:
resolve nominava ancora il diretto per primo per una sorgente il cui edge media presenta un
certificato che questo box non sa verificare, e la risposta non portava alcun blocco `tls`, quindi
l'add-on rifiutava ogni metodo mentre un proxy del pool trasportava il manifest. Ora ciò che il probe
apprende cambia la risposta, non solo il pool: il diretto provato rifiutato non viene nominato, un
allentamento di certificato provato viaggia con ogni metodo, e la rotta che ha appena risposto è il
primo modo di riprodurre.

### Fixed

- `ways_to_play()` sonda tramite `ProxyRouter.handoff()` prima di costruire il piano, così un 403
  provato toglie il diretto per la finestra di rifiuto e un allentamento di certificato provato
  finisce nel `tls` di ogni metodo — che l'add-on traduce già in `verifypeer=false` per il player.
- `ProxyRouter` ricorda la rotta provata per `PROVEN_SECONDS` (due minuti) e la elimina quando il
  player segnala fallito lo stesso indirizzo, così sfogliare una serie non sonda a ogni clic e una
  rotta appena morta non viene nominata di nuovo.

### Verified

- Offline: suite backend 288 passati, suite add-on 128 passati, `ruff check` e `ruff format` puliti,
  controllo versione, controllo delle tre lingue e build strict della documentazione verdi.

## [0.21.9] - 2026-12-02

Il primo proxy che viene indicato a un client è uno che questo servizio ha appena provato. Sulla
macchina, resolve ha indicato un proxy il cui ultimo successo per quell'host veniva da una sessione
precedente: nel frattempo era morto, e il clic ha pagato l'intero timeout del player prima che si
provasse il metodo successivo. Ora la memoria di un host vale quindici minuti; oltre, il passaggio di
consegne spende un solo probe limitato a otto secondi del manifest lungo la scala, registra il verdetto
esattamente come registra quello del player e indica la rotta che ha risposto.

### Fixed

- `ProxyRouter.handoff()` sostituisce la supposizione non provata: il diretto e il proxy dell'operatore
  si indicano così come sono, una rotta sticky solo con un successo negli ultimi quindici minuti,
  qualsiasi altra solo dopo che un probe l'ha provata. Un host il cui probe non ha provato nulla è
  risparmiato da un altro probe per due minuti, ed è la scoperta in background a riempirgli il pool.
- `ProxyPool.sticky()` accetta una finestra `max_age_seconds`, quindi una prova di un'ora fa non viene
  più riportata come rotta viva.

### Added

- `scripts/bump_version.py` scrive la versione nei quattro posti tecnici, e
  `scripts/check_versions.py` — eseguito dalla CI — fallisce quando i due manifest, i due
  `__init__.py`, i tre changelog o il tag di release non concordano. `scripts/check_docs.py`, anch'esso
  eseguito dalla CI, fallisce quando un documento non ha la controparte coreana e italiana. Entrambe
  le regole hanno ora il job che descrivono.

### Verified

- Offline: suite backend 285 passati, suite add-on 128 passati, `ruff check` e `ruff format` puliti,
  controllo versione verde su sette posti, documentazione costruita in modalità strict.

## [0.21.8] - 2026-12-02

La sorveglianza che decide se una rotta consegnata ha riprodotto è più lunga. Misurato sulla
macchina, uno stream attraverso un proxy si apre in dieci-venti secondi; la finestra di cinque
secondi dichiarava morta una rotta che funzionava, chiedeva la successiva e riportava come fallito il
proxy buono. Ora aspetta venti secondi, quindi una rotta che riproduce viene riportata come tale.

### Fixed

- `PLAYBACK_WATCH_SECONDS` vale 20 s, con la misura che lo giustifica nel commento della costante e
  un test che la tiene a quindici o più.

### Verified

- Offline: suite backend 281 passati, suite add-on 128 passati, ruff, controllo segreti e build
  della documentazione puliti, versione 0.21.8 in tutti e quattro i posti.

## [0.21.7] - 2026-12-02

Il `Player.play` di Kodi vuole l'indirizzo e, accanto, l'elemento della lista. Passargli solo
l'elemento sollevava `TypeError: Failed to convert to input type to either a std::string or a
p.PlayList` e il clic finiva lì; ora l'add-on passa entrambi, quindi la rotta scelta parte davvero.

### Fixed

- La riproduzione avviata dall'add-on chiama `player.play(item.getPath(), item)`; l'indirizzo porta
  le intestazioni date al metodo, l'elemento porta le proprietà DRM quando ci sono.

### Verified

- Offline: suite backend 281 passati, suite add-on 127 passati, ruff, controllo segreti e build
  della documentazione puliti, versione 0.21.7 in tutti e quattro i posti.

## [0.21.6] - 2026-12-02

Una rotta viene interrogata prima di consegnarla al player. Una richiesta range da 2 KB, con le
stesse intestazioni e attraverso lo stesso proxy indicato dalla risposta, intercetta la sorgente che
rifiuta questa rete: il clic passa al metodo successivo invece di aprire uno stream che muore.
Inoltre la riproduzione parte dall'add-on stesso: Kodi chiude il processo di un plugin appena un
elemento risolto fallisce, e uno script terminato non può consegnare la rotta successiva.

### Added

- `probe.py` nell'add-on: una piccola richiesta per rotta, consapevole del proxy e del certificato
  rilassato che il servizio riporta, fatta prima di coinvolgere il player. Un rifiuto fa passare
  oltre; una risposta lenta non è un rifiuto.

### Changed

- L'add-on avvia la riproduzione tramite il player di Kodi invece di risolvere l'elemento per lui,
  così lo script resta vivo per la sorveglianza e il fallback. `setResolvedUrl` resta per un Kodi
  senza oggetto player.

### Verified

- Offline: suite backend 281 passati, suite add-on 127 passati, ruff, controllo segreti e build
  della documentazione puliti, versione 0.21.6 in tutti e quattro i posti.

## [0.21.5] - 2026-12-02

Una via diretta che la sorgente rifiuta non chiude più il clic: l'add-on osserva anche quel tentativo
e passa al metodo successivo. Dove il servizio ha provato che un host media presenta un certificato
che questa macchina non accetta, la risposta di resolve lo dice e il player salta solo quel controllo.
Una versione che non parte ora spiega il perché a schermo invece di lasciare solo un traceback nel log.

### Added

- `tls: {"verify": false}` su un metodo di resolve quando le prove non hanno potuto verificare il
  certificato di quell'host media; l'add-on passa a Kodi `verifypeer=false` solo per quell'indirizzo.
- Il punto d'ingresso spiega un errore d'avvio in una finestra (en/ko/it) che nomina l'indirizzo della
  release corrente, poi esce: una versione che fallisce durante l'import non arriva al suo aggiornatore.

### Fixed

- Un metodo diretto che non parte ora passa alla via successiva invece di chiudere il clic; solo le
  vie nominate dal servizio vengono riportate al pool.
- Il guasto Windows `cannot import name 'UTC'` è nella risoluzione dei problemi (en/ko/it) con la
  reinstallazione manuale una tantum che richiede, perché le versioni colpite non si aggiornano da sole.

### Verified

- Offline: suite backend 281 passati, suite add-on 116 passati, ruff, controllo segreti e build della
  documentazione puliti, versione 0.21.5 in tutti e quattro i posti.

## [0.21.4] - 2026-12-02

Il menu News ora mostra ciò che il nome promette. "Ultime novità" elenca i media più recenti di ogni
provider, una pagina alla volta, e "Novità dall'ultima visita" è una voce separata guidata dal cursore
salvato: guardare gli ultimi arrivi non si nasconde più dietro il filtro. Una pagina che non è
l'ultima termina con una riga "Pagina successiva" che porta l'offset.

### Added

- Due voci News — "Ultime novità" (tutto il catalogo, dal più recente, paginato) e "Novità dall'ultima
  visita" (il filtro a cursore) — con stringhe in en/ko/it e una riga per la pagina successiva.

### Changed

- L'elenco degli ultimi arrivi non si restringe più con il cursore; il filtro ha la sua azione, ed
  entrambi fanno avanzare il cursore.

### Fixed

- L'add-on importava `datetime.UTC`, che il Python incluso in Kodi su Windows non ha: il plugin
  falliva all'import con `cannot import name 'UTC'` prima di mostrare qualsiasi menu. Ora ogni modulo
  dell'add-on usa `timezone.utc`, e un test tiene `datetime.UTC` fuori dal runtime.
- La cartella del repository Kodi pubblicata porta `icon.png` accanto a ogni zip. Kodi risolve
  l'`<icon>` nominata dal manifest proprio lì: senza il file era un 404 nel log e una tile vuota
  nell'elenco del repository.

### Verified

- Offline: suite backend 279 passati, suite add-on 113 passati, ruff e documentazione puliti, versione
  0.21.4.

## [0.21.3] - 2026-12-02

Il servizio ora risponde alle due domande che il contratto nomina. `GET /v1/news` percorre i media più
recenti di ogni provider una pagina alla volta e raggruppa la pagina per sorgente; `GET /v1/sources`
nomina le sorgenti abilitate con l'indirizzo su cui rispondono adesso e la loro origine. La voce News
dell'add-on legge `/v1/news` — il cursore salvato la trasforma ancora in "nuovo dall'ultima visita" — e
il nome visibile di una sorgente arriva dal backend invece che da un'etichetta scritta nel client.

### Added

- `GET /v1/news?limit=&offset=&since=` — i media più recenti di ogni provider, dal più recente,
  paginati, con `items` piatto e `sources` raggruppate sotto il nome che il backend riporta.
- `GET /v1/sources` — le sorgenti abilitate con il nome reale, l'indirizzo su cui rispondono e
  l'origine (`primary` / `research` / `api`).
- Ogni adapter dichiara `display_name` e `origin`; `/v1/health` li riporta insieme all'indirizzo che
  già elencava.

### Changed

- Il menu News dell'add-on chiama `/v1/news`, e la prima visita mostra il catalogo più recente invece
  di una finestra vuota; il cursore restringe lo stesso feed.

### Verified

- Offline, sulla macchina di sviluppo: suite backend 279 passati, suite add-on 110 passati, `ruff
  check` e `ruff format --check` puliti, `mkdocs build --strict` pulito,
  `scripts/check_no_secrets.py --all` pulito, versione 0.21.3 coerente tra `addon.xml`, l'add-on del
  repository e i due `__init__.py`.

## [0.21.2] - 2026-12-02

L'ultimo modo in cui questo servizio poteva trasportare media non c'è più. La modalità che rispondeva
a un client con un indirizzo del servizio stesso, l'endpoint `/v1/media` dietro di essa e
l'interruttore di instradamento per sorgente sono rimossi: un resolve ora nomina solo l'indirizzo della
sorgente più la rotta che può raggiungerlo, e il modulo che prima rilanciava i byte è il trasporto
delle sonde che la scala delle rotte richiede. L'add-on Kodi smette anche di richiedere
`script.module.requests`: parla HTTP con la libreria standard, così un'installazione da zip su un Kodi
pulito non ha bisogno di alcun modulo di terze parti. Un player la cui rotta muore non si ferma più al
primo rifiuto: prende la via successiva che il servizio ha nominato, ne chiede un'altra quando la
risposta non ne aveva più, e dice cosa ha provato solo quando non resta nulla da provare.

### Added

- `POST /v1/playback/failed` risponde con la via successiva per lo stesso elemento, dopo che il
  player ha dichiarato morta la rotta ricevuta, e dice `exhausted` con l'elenco dei tentativi quando
  non ne resta nessuna.
- `/v1/resolve` porta un elenco ordinato `methods` — una sola forma per DRM e non-DRM — e ripete il
  primo metodo in cima per un client non ancora aggiornato.
- L'add-on segue quell'elenco: la rotta successiva va al player senza richieste, un tentativo
  successivo chiede a `playback/failed` ciò che la risposta non elencava, e l'unico messaggio d'errore
  nomina ogni rotta provata, in en/ko/it.
- `backend/tests/pages.py` costruisce le pagine su cui i parser sono testati, così la CI resta offline
  senza una sola pagina salvata nell'albero.

### Changed

- La scala delle rotte è costruita per ogni corsia abilitata; quale sorgente abbia bisogno di un proxy
  lo decidono le sonde, mai un'impostazione per sorgente (`KRSTREAM_MEDIA_PROXY_SOURCES` non esiste
  più).
- Il client HTTP dell'add-on e il fetch dell'auto-aggiornamento usano `urllib` attraverso un piccolo
  trasporto, senza moduli esterni da installare; `addon.xml` non dichiara dipendenze obbligatorie oltre
  a `xbmc.python`.
- `docs/*/architecture.md`, `configuration.md`, `proxy-routing.md`, `troubleshooting.md`, le FAQ, i due
  rapporti di spike e il registro di ricerca descrivono il trasporto di sole sonde, i metodi ordinati e
  il fallback, nelle tre lingue.

### Removed

- `/v1/media`, la riscrittura dei manifest e il passthrough dei byte dietro di esso, e
  `KRSTREAM_MEDIA_PROXY_MODE`. Un servizio che non deve essere un proxy non ha più un interruttore che
  lo rende tale.
- `script.module.requests` dalle dipendenze dell'add-on.
- Ogni cattura salvata e la directory `fixtures/`: ciò che le pagine dimostravano è registrato nei
  rapporti di spike e nel registro di ricerca, e riprodotto in codice dai test.

### Verified

- Offline, sulla macchina di sviluppo: suite backend 276 passati, suite add-on 110 passati, `ruff
  check` e `ruff format --check` puliti, `mkdocs build --strict` pulito,
  `scripts/check_no_secrets.py --all` pulito, versione 0.21.2 coerente tra `addon.xml`, l'add-on del
  repository e il backend.
- L'audit della sessione per questa release — clausole verificate, scostamenti trovati, punti ancora
  aperti — è tenuto nella memoria semantica del progetto, non come file nell'albero, e la prova di
  accettazione sul box Kodi ne è il primo punto aperto.

## [0.21.1] - 2026-12-01

Una rotta era stata nominata, applicata, e i media ancora non si aprivano: Kodi usa due stack di rete
per un solo flusso, e solo uno dei due era stato informato di dove andare. Il suo strato HTTP legge le
impostazioni del proxy globale — è così che le playlist sono tornate attraverso il proxy nominato da
resolve — mentre il player è ffmpeg, che quelle impostazioni le ignora e legge `http_proxy`
dall'ambiente del processo. Ora l'add-on prende in prestito la rotta in entrambi i posti e restituisce
entrambi dalla stessa istantanea: è questo che sul box trasforma una corsia che risolve in una che
riproduce.

### Fixed

- Anche al player viene detta la rotta. `kodiproxy` scrive `http_proxy` e `https_proxy` per il processo
  accanto alle quattro impostazioni del proxy globale di Kodi, fotografa l'ambiente come fotografa le
  impostazioni, e restituisce entrambi — una variabile che non c'era torna a non esserci — alla
  successiva esecuzione dell'add-on.
- Il client API dell'add-on e il fetch del catalogo di self-update ignorano la rotta presa in prestito
  (`trust_env = False`), così il proxy di uno stream non diventa la rotta con cui il client naviga o si
  aggiorna.

### Changed

- `docs/*/configuration.md`, `docs/*/troubleshooting.md` e il tutorial di riproduzione, in tutte e tre
  le lingue, descrivono i due stack, indicano `http_proxy` come ciò che il player legge, e
  riportano la coppia diagnostica che identifica il caso: un resolve che nomina una rotta seguito da
  `OpenDemuxStream - Error creating demuxer`.

### Verified

- Box, Kodi 21.3, add-on 0.21.1 installato dallo zip: un episodio `dotoritv` del giorno (`미스틱`,
  `a497782`) è stato risolto su un proxy del pool, consegnato al player con quella rotta, e riprodotto —
  demuxer creato, thread video e audio attivi, `speed` 1 con la posizione che avanza per 24 s di
  riproduzione misurata ben oltre il primo minuto.
- Box, l'altro lato della stessa misura: lo stesso URL media riprodotto da solo fallisce con
  `OpenDemuxStream - Error creating demuxer`, e lo stesso indirizzo risponde `403` a un client semplice
  dal box e `200` attraverso il proxy nominato da resolve.
- Box, ripristino: dopo l'esecuzione successiva dell'add-on le impostazioni di Kodi si rileggono
  `false` / `""` / `8080`, l'istantanea sparisce dal profilo, e l'URL nudo torna a fallire — non è
  rimasto nulla in prestito.
- Box, menu non toccati dalla correzione: `Sources` elenca le tre corsie attive, e la categoria di una
  sorgente elenca 185 serie con i titoli coreani resi da Kodi.

## [0.21.0] - 2026-12-01

Una corsia è stata rifiutata perché non rispondeva a nulla di ciò che dichiarava di rispondere, e la
regola che la rifiuta è ora la stessa con cui ogni corsia si prova: un front è la sorgente solo quando la
pagina porta il markup che l'adapter vi parsa, mai perché stampa il nome della corsia. Il front della
corsia sopravvive alla regola più severa; la shell scambiata per esso no.

Resta la metà onesta del lavoro. Respinta la shell, il finder è andato a cercare il front vero e non l'ha
trovato: i motori interrogabili senza chiave hanno risposto con shell, gemelli morti e blog sosia, e
Brave — l'unico endpoint che indicizza davvero questa famiglia — ha rifiutato il nostro indirizzo con
`429` per tutta la sessione. Il front, intanto, rispondeva al nostro adapter con le sue 25 card. Una
corsia non può restare viva in un servizio che non sa indirizzarla, quindi la corsia del catalogo
comunitario è **disattivata nella configurazione dello stack**, con la condizione di ritorno scritta nel
log di ricerca: torna attiva appena una risposta di ricerca nomina un front che onora il suo percorso
korean-drama. Nulla è stato cancellato — adapter, catture e test restano nell'albero.

### Fixed

- Un marcatore di scoperta deve provare il contenuto, non il nome della corsia. Un front che risponde a
  ogni percorso con la stessa shell porta lo slug della corsia nel proprio URL, quindi lo slug da solo non
  poteva mai distinguere un elenco da una shell; la regola della corsia comunitaria chiede ora la corsia
  **e** il markup delle card che l'adapter vi parsa. Entrambe le risposte sono committate sanificate come
  fixture, così le due forme si provano offline.
- Un elenco che risponde *senza* la corsia ora dimentica il front, come fa un fetch fallito: un front che
  serve `200` e nessuna card è un front spostato, non un guasto. Dimenticare elimina anche la riga
  ricordata nel file SQLite, così un riavvio non può restituire il front morto.
- `/v1/health` non diventa più un `500` quando una corsia non ha ancora un indirizzo: la riporta come
  `degraded`, con le risposte tentate in `last_error`, e l'healthcheck resta onesto invece di bloccare
  ogni deploy.

### Changed

- La corsia del catalogo comunitario è disattivata nello stack distribuito (`KRSTREAM_ADAPTERS`); adapter,
  fixture e test del parser restano, e `docs/*/providers.md` registra le prove del verdetto e la
  condizione che la riattiva.

### Verified

- Box, tre corsie ancora alimentate: `/v1/new` ha restituito episodi del giorno per `dotoritv` (caricato
  nel pomeriggio stesso), `nunoo` e `viki` — test di accettazione 3 per ogni corsia attiva.
- Box, test di accettazione 8: con le fixture committate rinominate fuori portata, tutte e tre le corsie
  hanno interrogato in live dentro il container (660 / 60 / 121 elementi visti, zero errori), e l'immagine
  non contiene fixture, quindi a runtime non c'è nulla da leggere lì.
- Box, Kodi 21.3: `Settings.SetSettingValue` risponde `true` e si rilegge per `network.usehttpproxy`,
  `network.httpproxyserver`, `network.httpproxyport` e `network.httpproxytype` — il meccanismo che
  `kodiproxy` prende in prestito — e i valori del box sono stati ripristinati dopo la prova.
- Box, rotta di riproduzione: `/v1/resolve` ha nominato un proxy del pool per un episodio `dotoritv` del
  giorno, l'host media ha rifiutato il client semplice con `403` e ha risposto `200` con un manifest reale
  attraverso il proxy nominato, dall'host Docker.

## [0.20.0] - 2026-12-01

Il servizio ha smesso di trasportare i media. `POST /v1/resolve` risponde ora con l'indirizzo della
sorgente e, accanto, la rotta proxy che lo raggiunge; il player scarica il flusso da sé attraverso
quella rotta, così una riproduzione costa a krstream una piccola richiesta invece di un'intera sessione
di segmenti. Il vecchio comportamento resta come `KRSTREAM_MEDIA_PROXY_MODE=service`, per un client a
cui non si può indicare un proxy.

Il cambiamento l'ha imposto una misura, non una preferenza: a 72 proxy pubblici delle liste distribuite
sono state chieste due cose, e un URL riproducibile che prefissa un proxy — `http://<proxy>/<source
url>` — ha risposto una volta su 72, mentre le stesse rotte usate come veri proxy inoltranti hanno
risposto 15 volte. Non esiste un URL che trasporti il proxy per il player, quindi al player va detto il
proxy. La matrice è committata come `fixtures/media/2026-12-01/proxy-form-matrix.txt`.

### Added

- `proxy` e `via` nel payload di `/v1/resolve`: `proxy` è `{host, port, type}` per una corsia proxata e
  `null` altrimenti, `via` dice quale rotta è stata scelta (`direct`, `proxy:sticky`, `proxy:static`,
  `proxy:pool`, `service`).
- `ProxyRouter.named_route()`: la rotta da consegnare a un client — prima la sticky, poi il proxy
  dell'operatore, poi il miglior candidato del pool — con `Route.hint()` nella forma attesa dal client.
- `POST /v1/proxy_outcome` (`{host, proxy, ok, source?, reason?}`): il verdetto del player su una rotta.
  Alimenta la stessa memoria del pool usata dalla scala, quindi una rotta riferita come funzionante
  diventa sticky per quell'host e una riferita come fallita pesa contro di essa. Un indirizzo che il
  servizio non ha mai nominato riceve `recorded: false` e non viene aggiunto sulla parola di un client.
- `KRSTREAM_MEDIA_PROXY_MODE` (`client` di default, `service` per il percorso trasportato), validato
  all'avvio.
- Quattro liste proxy di default in più, ognuna verificata dal vivo prima di entrare: la lista in chiaro
  TheSpeedX e le righe geonode `CA`, `BR` e `IN`, che portano i default spediti a nove endpoint.
- Il modulo `krstream/kodiproxy.py` dell'add-on: prende in prestito il proxy HTTP globale di Kodi per il
  clic, conserva il primo snapshot della sessione e restituisce al dispositivo le sue impostazioni al
  successivo avvio dell'add-on. Kodi 21 non ha un proxy per singolo flusso, quindi quello globale è
  l'unico posto dove nominare una rotta.
- Un booleano `use_proxy` nell'add-on, attivo di default, per una casa che preferisce riprodurre sempre
  in diretto. Stringhe in `en`/`ko`/`it`.
- L'add-on riferisce l'esito della rotta ricevuta (`ok` se il player è partito entro la finestra di
  osservazione, un fallimento con motivo altrimenti), così il pool impara senza che i media passino qui.
- `272` test backend e `94` test add-on, inclusi il payload del passaggio, la rotta sticky che un secondo
  passaggio nomina, il fallback in modalità service, il report anonimizzato, le impostazioni Kodi prese
  in prestito e la loro restituzione, e le liste proxy di default.

### Changed

- `ResolvedStream` porta `proxy` e `via`; nel passaggio l'indirizzo della sorgente non viene riscritto e
  nessuna credenziale viene aggiunta al payload.
- `docs/en|ko|it/proxy-routing.md` e `configuration.md` descrivono il passaggio, l'interruttore di modo
  e il report dell'esito invece di un servizio che scarica sempre i media.
- `.env.example` usa `KRSTREAM_MEDIA_PROXY_SOURCES=dotoritv` nel suo esempio (diceva ancora `primary`,
  un nome che il codice non conosce più).

### Verified

- `272` test backend e `94` test add-on passano; `ruff check` e `ruff format --check` puliti; la
  scansione dei dati privati sull'albero è pulita.
- Ogni lista proxy di default ha risposto dalla nostra rete quando è stata aggiunta; le tre che durante
  la verifica davano 404 o 403 (due mirror raw e una versione di proxyscrape) non sono state aggiunte.
- Non verificato su una macchina Kodi in questa sessione: `Settings.SetSettingValue` è stato controllato
  sulla forma del payload e sull'harness, e lo streaming end-to-end attraverso un proxy pubblico da Kodi
  non è stato eseguito — non c'era una via SSH verso l'host Docker. Il controllo sui dispositivi
  LibreELEC e Android è nella prossima esecuzione di accettazione.

## [0.19.0] - 2026-12-01

Nessun indirizzo di sorgente è più configurazione. Ogni variabile `*_BASE_URL` è uscita dal servizio —
`KRSTREAM_DOTORITV_BASE_URL`, `KRSTREAM_NUNOO_BASE_URL`, `KRSTREAM_DRAMACOOL_BASE_URL`,
`KRSTREAM_VIKI_BASE_URL`, `KRSTREAM_KIWIDISK_BASE_URL` — e ogni adapter trova ora da sé il proprio
indirizzo sul web pubblico a runtime, come farebbe uno spettatore: un frontend che ruota non è un guasto
e un nuovo frontend non richiede né modifiche né riavvii. Al loro posto c'è
`KRSTREAM_SOURCE_HOST_TTL_MINUTES`, che dice per quanto un indirizzo provato resta credibile (sei ore per
default, quindici minuti il minimo).

Le sorgenti si chiamano anche con il proprio nome. I nomi di scena presi in prestito sono spariti da
codice, database, ambiente e documenti: `dotoritv` (la corsia YouPHPTube), `nunoo` (la famiglia mirror
rotante), `dramacool` (la corsia di catalogo), `viki` (solo consultazione e ricerca) e `kiwidisk`
(parcheggiato). La migrazione `0004_rename_sources.sql` rinomina sul posto, quindi un catalogo esistente
conserva righe, serie, timestamp di prima apparizione e storico di polling invece di essere ri-pollato.

La scoperta stessa è stata sondata dal vivo dalla nostra rete prima di fidarsene, e i sondaggi l'hanno
cambiata. Brave risponde `429` su un indirizzo condiviso, Bing risponde `200` ma nasconde ogni URL di
risultato dentro un proprio redirect in base64, Naver risponde `200` con una pagina di risultati coreana
completa, Mojeek risponde `200` con una sfida JavaScript i cui soli link sono i suoi account social: è
così che la prima esecuzione dal vivo ha prodotto candidati spazzatura. Ora la ricerca interroga in
ordine quattro motori senza chiave, decodifica le risposte avvolte in redirect, ammette un salto nelle
pagine di risultato (un elenco di indirizzi coreano nomina il frontend, una risposta di ricerca no), e
non ripete a ogni polling una ricerca che non ha trovato nulla.

### Aggiunto

- `krstream/discovery.py`: una regola per corsia — le query da eseguire e il marcatore che dimostra un
  candidato (il footer YouPHPTube su `/`, la griglia di navigazione su `/all/program_list.php`, la pagina
  di genere coreana) — ranking dei candidati con il nome della famiglia per primo, una blocklist di host
  che non sono mai una sorgente, la prova scaricando il percorso di sonda prima in HTTPS poi in HTTP, un
  salto nelle pagine di risultato migliori, la decodifica dei redirect in base64, un backoff per corsia
  dopo una ricerca a vuoto, e l'indirizzo provato ricordato nel database.
- Migrazione `0005_source_hosts.sql`: la tabella `source_hosts`, così un riavvio riusa l'indirizzo già
  provato invece di pagare un'altra ricerca.
- `/v1/health` riporta `sources`: per corsia, l'indirizzo in uso, da dove viene (`discovery`, `database`
  o `platform`), quando è stato provato l'ultima volta, le query e la sonda della sua regola, più le
  statistiche di scoperta. Non avvia mai una ricerca: un health check resta economico e offline.
- `KRSTREAM_SOURCE_HOST_TTL_MINUTES`, minimo `15`, default `360`.
- `backend/tests/test_discovery.py`: ranking, rifiuto del marcatore, impersonatori, il ripiego su HTTP, la
  cache e la sua scadenza, il riuso dopo un riavvio, l'invalidazione, le ricerche rifiutate, la decodifica
  dei redirect, il salto e il suo budget, e il backoff dopo una ricerca a vuoto.
- Due test su `/v1/health` che fissano il nuovo payload `sources`: una corsia mai indirizzata, una
  indirizzata oggi dalla scoperta, una riletta dal file.

### Cambiato

- `SourceAdapter.base_url` è una proprietà sopra un resolver di host invece di una stringa memorizzata;
  `platform_url` segna le due corsie con un solo indirizzo canonico (l'API Viki, lo stub kiwidisk
  parcheggiato). Un fetch fallito dimentica il frontend, quindi la richiesta successiva riscopre.
- Moduli adapter, fixture, test, voci di registro, righe del database e ogni pagina di documentazione
  portano i nomi propri delle sorgenti.
- I report di spike sono `docs/en/spike-dotoritv.md` e `docs/en/spike-nunoo.md` (e le controparti
  `ko`/`it`), con la navigazione aggiornata.

### Rimosso

- Ogni impostazione `*_BASE_URL`, dal servizio, da `.env.example`, da `scripts/deploy.sh`, dalla CI e dai
  documenti. L'avvio non rifiuta più di partire perché un adapter non ha un indirizzo: un indirizzo che
  non si riesce a scoprire viene riportato su `/v1/health` e ritentato, non indovinato.

### Verificato

- `262` test backend e `79` test dell'add-on passano; `ruff check` e `ruff format --check` puliti; la
  scansione dei dati privati sull'albero è pulita.
- Scoperta eseguita dal vivo dalla nostra rete con le regole distribuite: tutte e tre le corsie hanno
  dimostrato un frontend — l'istanza YouPHPTube su `/`, la famiglia rotante su `/all/program_list.php`, la
  corsia di catalogo sulla sua pagina coreana — ogni indirizzo uscito da una ricerca e nessuno dalla
  configurazione. Il frontend della famiglia si era spostato rispetto a quanto registrato la sessione
  precedente.
- Non verificato sull'host Docker in questa sessione: l'immagine che porta questa modifica è pubblicata
  dalla pipeline, e la tornata di accettazione della prossima sessione è dove lo stack viene ricontrollato.

## [0.18.1] - 2026-12-01

La schermata delle impostazioni torna anche su un'installazione nuova. La 0.18.0 spediva
`resources/settings.xml` con le categorie direttamente sotto `<settings version="2">`, `type="text"`,
`default` come attributo e `format="url"` sul controllo di modifica. Kodi 21 legge un file di
impostazioni come `section` → `category` → `group` → `setting`, conosce solo
`boolean`/`integer`/`number`/`string` come tipi di add-on, accetta
`string`/`integer`/`number`/`ip`/`md5`/`urlencoded` come formato di modifica e prende il default da un
elemento `<default>`; un'impostazione che non riesce a leggere viene scartata senza fermarsi, quindi
l'add-on non caricava nessuna impostazione: niente schermata Impostazioni e ogni lettura registrava
`requested setting (backend_url) was not found`. Con la sezione e impostazioni leggibili, un'installazione
nuova dello zip pubblicato, su Kodi 21.3 del box di destinazione — nessun file di impostazioni in
`userdata/addon_data/plugin.video.krstream/` — apre la finestra delle impostazioni: quattro schede, il
campo del backend, il campo del token mascherato, i due contatori ai loro default e l'elenco delle lingue
con le sue quattro opzioni. Senza nulla configurato l'add-on elenca il menu e segnala che l'indirizzo non è
impostato, e un file di impostazioni scritto nel formato di Kodi viene riletto come categorie reali e una
ricerca in coreano, senza avvisi di lettura nel log. Scrivere nella finestra delle impostazioni è un
percorso interno di Kodi, che JSON-RPC non raggiunge (il suo testo arriva a una tastiera che l'add-on apre
da sé, dove l'input coreano è arrivato), quindi è la forma del file che il nuovo test garantisce.

Il percorso del repository pubblicato torna navigabile. GitHub Pages risponde `405` a `PROPFIND`,
quindi Kodi leggeva `/repo/index.html` come un indice di directory in stile Apache e teneva solo i link
il cui testo è uguale alla destinazione; la pagina però collegava i nomi dei file a
`<add-on>/<zip>`, così ogni voce veniva scartata e la sorgente sembrava vuota su Android e Android TV.
Ora l'elenco ha un link per voce, le cartelle con lo slash finale e una pagina con la stessa forma
dentro ogni cartella di add-on. Verificato su Kodi 21.3 del box di destinazione, leggendo la pagina
pubblicata: la sorgente elenca le due cartelle di add-on più `addons.xml` e `addons.xml.md5`, e ogni
cartella elenca il proprio zip.

### Corretto

- `resources/settings.xml` nella forma che Kodi 21 legge: una `<section>` con le quattro categorie, un
  `<level>` e un elemento `<default>` per impostazione, `type="string"` dove diceva `text`,
  `format="string"` sui controlli di modifica, e `backend_url` / `api_token` con default vuoto e
  `<allowempty>true</allowempty>` così un'installazione nuova apre la schermata delle impostazioni invece
  di non caricare nulla in silenzio.
- `addon/tests/test_settings_xml.py`: il file è ora tenuto alle regole di Kodi — sezioni per prime, id
  unici, un tipo e un formato di controllo noti per ogni impostazione, un elemento `<default>` del tipo
  giusto, etichette numeriche presenti in tutti e tre i cataloghi e ogni id letto dal codice dichiarato qui.
- `configuration.md` e `troubleshooting.md` in tutte e tre le lingue: la tabella delle impostazioni elenca
  gli id che esistono (`page_size`, `self_update`, non i due mai spediti) e la tabella dei problemi nomina
  il sintomo senza schermata, la causa e la release che lo corregge.
- `scripts/build_kodi_repo.py`: l'indice del repository è costruito secondo la regola che applica il
  lettore di directory di Kodi (testo uguale alla destinazione, cartelle con `/` finale), ogni cartella
  di add-on ha la propria pagina di elenco e una ricostruzione nella stessa albero elimina lo zip della
  release precedente invece di lasciarlo accanto a quello nuovo.
- `addon/tests/test_kodi_repo.py`: l'indice è ora verificato con una copia delle regole di Kodi — la
  radice elenca esattamente le due cartelle di add-on più `addons.xml` e `addons.xml.md5`, ogni cartella
  elenca esattamente il proprio zip — accanto al test esistente che ogni link punta a un file reale.
- `install-from-repository.md` in tutte e tre le lingue: la sorgente va aggiunta come **<Nessuno>** con
  l'indirizzo completo che termina con `/`, che è ciò a cui Kodi incolla ogni link — senza la sbarra
  compaiono le stesse quattro voci ma nessuna si apre; la sezione problemi nomina i sintomi (niente
  elencato, nessuna cartella di add-on, cartelle che non si aprono, box che mostra ancora la pagina
  vecchia) e la soluzione.
- `addon/tests/conftest.py`: la risposta al controllo di aggiornamento dell'avvio viene ora
  dall'harness, quindi un test che percorre un menu non chiede al repository pubblicato qual è la
  versione corrente e non la scompatta nell'albero di lavoro. La suite dà gli stessi 79 risultati sia
  con la rete aperta sia chiusa.

## [0.18.0] - 2026-12-01

L'add-on si aggiorna da solo all'avvio. Tutto quanto segue è stato misurato su Kodi 21.3 del box di
destinazione durante lo spike di questa sessione — comprese le parti dell'installer di Kodi che da un
plugin non funzionano — quindi il meccanismo è quello che il box ha mostrato, non quello che la
documentazione promette.

### Aggiunto

- `selfupdate`: quando l'add-on viene aperto e il catalogo pubblicato elenca una versione più recente,
  scarica quello zip via HTTPS, sostituisce i propri file, elimina il bytecode vecchio e chiede a Kodi di
  rileggere gli add-on locali; il Kodi in esecuzione riporta la nuova versione circa un secondo dopo. Al
  massimo una richiesta ogni sei ore, nessuna finestra, nessuna impostazione di Kodi toccata, una notifica
  in caso di successo. Un pacchetto che non supera la verifica (un percorso fuori dall'add-on, l'albero di
  un altro add-on, una versione diversa da quella del catalogo) viene rifiutato, e i file già sostituiti
  vengono ripristinati se una scrittura fallisce. Il controllo gira dopo che il menu è disegnato, quindi
  non può mai costare un menu; un errore finisce nel log e non viene ritentato per sei ore.
- Una nuova categoria **Aggiornamenti** con `self_update` (attivo di default) e le stringhe 30044-30048
  in inglese, coreano e italiano.
- `docs/{en,ko,it}/self-update.md`: cosa fa la via, le misure che la sostengono, cosa non fa, come
  disattivarla e le righe di log che lascia.
- La voce di ricerca provider della sessione nelle tre lingue: tre corsie candidate sondate dal vivo
  dalla nostra rete con l'evidenza, tutte parcheggiate con il motivo, e lo stack in esecuzione
  ri-verificato (health, conteggi di novità a 24 ore, un resolve per primaria). Nessun candidato
  promosso, quindi nessun adapter costruito.

### Modificato

- `install-from-repository.md` nelle tre lingue dice quali aggiornamenti arrivano da soli e quali
  dipendono ancora dall'updater di Kodi, e rimanda alla nuova pagina.

## [0.17.0] - 2026-12-01

Le due cose chieste a questa sessione: dove sponsorizzare il progetto, e un'impostazione di lingua
tutta dell'add-on.

### Aggiunto

- Link di sponsorizzazione: `.github/FUNDING.yml` per il posto che GitHub offre comunque, e una
  sezione "Sostieni il progetto" nei tre README e nelle tre pagine di presentazione del sito, verso
  la pagina sponsor GitHub e PayPal; anche le icone nel piè di pagina puntano agli stessi due.
- L'add-on parla la propria lingua: un'impostazione `language` (default `auto`) in una nuova
  categoria Interfaccia. `auto` segue la lingua dell'interfaccia di Kodi e `en`, `ko`, `it` la
  fissano; una lingua di Kodi fuori dalle tre incluse legge in inglese, e lo stesso fa qualsiasi voce
  che un catalogo non contiene. La schermata delle impostazioni la disegna Kodi, nella lingua di
  Kodi; tutto ciò che l'add-on disegna (menu, etichette, finestre, notifiche) segue
  l'impostazione. Testato, regola inclusa.

## [0.16.0] - 2026-12-01

Passo 12 della roadmap: profondità della documentazione — i tutorial che le guide di configurazione
promettevano, in tre lingue, e la seconda voce del registro di ricerca. Il codice non è stato toccato,
quindi i test di accettazione ri-eseguiti oggi sono riletture della macchina viva, riportate come misurato.

### Aggiunto

- Tutorial in inglese, coreano e italiano (`docs/{en,ko,it}/`), una pagina ciascuno per lingua e un
  gruppo di navigazione per lingua sul sito della documentazione: installare l'add-on dallo zip e
  puntarlo al servizio, i titoli coreani sullo schermo, la riproduzione attraverso il servizio.
- `scripts/kodi-skin-font.sh` ha finalmente una casa in prosa: la pagina sui font spiega cosa fa lo
  script, perché il set full-Unicode dello skin è la soluzione, e perché un font solo-hangul o un file
  OpenType non lo sono.
- La seconda voce del registro di ricerca dei provider (`docs/{en,ko,it}/providers.md`): la ricerca del
  gemello istanza-famiglia che oggi non ha trovato nulla, il candidato dei canali ufficiali ri-sondato
  in live (ogni rotta risponde `302` — il cancello regionale di registrazione dalla nostra uscita), il
  candidato catalogo community ri-sondato in live (`HTTP 500` a un client semplice), e la catena della
  famiglia della seconda primaria rimisurata (navigazione `200`, pagina programma `200`, l'embed stampa
  l'indirizzo media lato server, il CDN pull `403` dalla nostra uscita). Nulla promosso, quindi nulla
  costruito, come dicono le regole del loop.

### Cambiato

- Il manifest dell'add-on e il manifest del repository viaggiano sulla versione della release, come fanno
  dalla prima release che ha spedito uno zip — quindi lo zip allegato a questa release porta il suo nome.
- Una riga di risoluzione dei problemi per lingua, per la sfumatura misurata sulla macchina viva: quando
  una corsia passa dal servizio, l'indirizzo che `/v1/resolve` restituisce è l'indirizzo `/v1` del
  servizio stesso, dietro lo stesso token condiviso del resto dell'API — l'add-on lo manda; un `curl`
  digitato a mano deve ricordarselo.

### Verificato

- Vivo sull'host Docker, codice condiviso intatto: `/v1/health` verde con tre adapter abilitati su slot
  di polling scaglionati; `/v1/new` sulle ultime 24 ore risponde 35 righe per la prima primaria e 2 per
  la seconda (timbrate entrambe oggi secondo la regola a granularità di giorno); `dramacool` risponde
  0 — la sua riga più nuova è di ~17 ore fa, coerente con il ritardo committato per quella corsia,
  quindi nessuna azione.
- Resolve sulle righe più nuove: la prima primaria restituisce l'indirizzo media del servizio stesso, che
  risponde `200` a un client HTTP semplice quando gli mandi il token (il proxy copre quella corsia); la
  seconda primaria restituisce un indirizzo al click la cui lettura di byte `502` — nessuna rotta
  raggiunge l'edge, bloccata come riportato; `dramacool` risponde `501` con la sua ragione registrata.
- Il container non porta nessuna directory di fixture — solo il suo volume nome — quindi tutto ciò che
  ha risposto oggi è stato parsato in live (lo spirito del test di accettazione 8).
- `mkdocs build --strict` pulito, scan segreti pulito (179 file), `ruff` pulito; 237 test backend e 43
  test add-on verdi offline.
- Lo screenshot resta il nostro, verificato a vista in questa sessione. La pipeline di capture del box
  funziona — gli screenshot JSON-RPC atterrano dove devono — ma non si può camminare per la GUI fino
  all'add-on da remoto, quindi nessun capture sintetico viene pubblicato.

## [0.15.0] - 2026-12-01

La seconda sorgente primaria entra nel servizio come corsia di prima classe. È stata sondata da zero
— elenco, lista episodi, ricerca, player, riproduzione dalla nostra rete — prima che qualsiasi codice
ne dipendesse, e le risposte sono nel suo report dello spike; anche il ciclo di ricerca che l'ha
inquadrata è scritto da qualche parte.

### Aggiunto

- Adapter `nunoo` (`backend/krstream/adapters/nunoo.py`): pagine di navigazione e categorie,
  liste di episodi, ricerca — incluso l'input coreano — e feed novità, interpretati dal vivo da HTML
  renderizzato dal server. Il dominio frontend appartiene a una famiglia che lo ruota spesso, quindi
  il base URL è configurazione a runtime (`KRSTREAM_NUNOO_BASE_URL`) e l'host di backend della
  piattaforma si impara dalle pagine stesse. La sorgente risponde a un client anonimo: nessun
  account, nessun cookie, nessuna chiave.
- La riproduzione è **riportata come bloccata** su questa rete, con le misure e l'opzione scelta nel
  rapporto di spike: il CDN pull della piattaforma rifiuta la nostra uscita e anche le uscite del pool
  del router media, compresa un'uscita coreana su rete di hosting, quindi nessuna rotta raggiungibile
  porta lo stream. La corsia resta abilitata per navigazione, ricerca e feed delle novità, e il
  resolver continua a rispondere al click — nulla è cotto alla build.
- Timbri a granularità di giorno: la sorgente scrive date complete nei titoli e l'adapter le legge
  come mezzanotte UTC — il feed novità le tratta con questa onestà.
- Fixture sanificate committate (`fixtures/nunoo/2026-12-01/`) e tredici test di parser che
  girano offline in CI su di esse.
- Il report dello spike sulla seconda sorgente primaria in inglese, coreano e italiano
  (`docs/{en,ko,it}/spike-provider-b.md`), e le prime voci del registro di ricerca dei provider
  (`docs/{en,ko,it}/providers.md`): i candidati controllati in questa sessione, le prove per ognuno e
  i verdetti — l'host di backend della piattaforma e il frontend sorella della famiglia sono coperti
  da questo stesso adapter, mentre il gemello di istanza della prima primaria e gli indici
  comunitari sono parcheggiati con un motivo.

### Cambiato

- Il registro degli adapter pubblica cinque corsie: `dotoritv`, `nunoo`, `viki`, `dramacool` e
  lo stub `kiwidisk` disabilitato. Accendere `nunoo` su un host è una riga di env — il suo
  base URL — e la voce `KRSTREAM_MEDIA_PROXY_SOURCES` esistente copre già i suoi media.
- README e sito di documentazione nelle tre lingue disegnano la seconda sorgente nello schema e la
  elencano nelle tabelle; la numerazione della roadmap ora segue la realtà (9 è questa release,
  secondary → 10, kiwidisk → 11, documentazione → 12, il media router → 13).

## [0.14.1] - 2026-12-01

Il router di 0.14.0 rispondeva alla rete, non al certificato dell'edge media: una richiesta poteva
percorrere tutte le rotte e tornare con `502 no route carried the stream` mentre il dettaglio diceva
`certificate has expired` su ognuna, e il pool pagava fallimenti che nessun proxy aveva causato. Questa
release rende la scala più economica, onesta sui certificati e attenta all'unica rotta a cui una
sessione media è legata.

### Aggiunto

- `KRSTREAM_MEDIA_TLS_VERIFY` (`auto` per default): la corsia media ha una politica dei certificati
  propria. `auto` verifica prima, e quando una rotta fallisce *per il certificato* non addebita nulla a
  quel proxy, ricorda l'host come TLS-rilassato per sei ore e riavvia la scala una volta senza verifica.
  `strict` non rilassa mai e riporta il fallimento; `off` non verifica mai. API e richieste di catalogo
  verificano sempre: qui si parla solo di traffico media.
  (`backend/krstream/mediaproxy.py`, `backend/krstream/proxyrouter.py`, `backend/krstream/config.py`)
- `KRSTREAM_PROXY_PARALLEL` (default 3, 1–8): il pool ora si interroga in finestre parallele. Diretto, il
  proxy dell'operatore e la rotta fissa restano una alla volta, in ordine, così una richiesta sana costa
  ancora un solo tentativo; solo i candidati del pool corrono, dal meglio classificato, e la prima
  risposta chiude la finestra. I tentativi perdenti vengono chiusi, non abbandonati, e non pesano.
- Un **ritentativo della rotta fissa**: la rotta che possiede una sessione media ha un secondo tentativo
  prima di essere abbandonata, e quel tentativo non pesa su di essa.

### Corretto

- Una sessione media legata a un solo indirizzo d'uscita continuava a fallire su ogni segmento dopo un
  singolo stallo: il segmento veniva chiesto a uscite che non avevano mai aperto quella sessione e
  rispondevano `403`. Il ritentativo della rotta fissa tiene la sessione sulla rotta che la possiede.
- Una rotta fallita per certificato veniva contata come proxy morto: il pool poteva svuotarsi per un
  problema che nessun proxy aveva causato.
- Un intero passaggio TLS poteva consumare la scadenza della richiesta, così il passaggio rilassato non
  girava mai. Ora ogni passaggio ha il proprio budget e un fallimento di certificato riavvia subito la
  scala.

### Verificato

- Dal vivo sull'host Docker, distribuito con `./scripts/deploy.sh --no-pull --build`: pool di 240 proxy
  utilizzabili, 0 bannati; `/v1/resolve` restituisce l'indirizzo `/v1/media/...` del servizio; playlist
  master e chunk a `200`; **6/6 segmenti** e **10/10 ripetizioni** sulla stessa sessione; e `ffmpeg -t
  20` decodifica 600 frame attraverso il passthrough (test di accettazione 4).
- Blacklist dell'operatore, dal vivo: un indirizzo in `KRSTREAM_PROXY_BLACKLIST` è stato tolto dal pool
  (`usable` 240 → 239, rotte fisse azzerate) e lo stesso episodio, risolto di nuovo, ha suonato per 20 s
  in ffmpeg su un'altra rotta.
- `deploy.sh` eseguito due volte sullo stesso host: la seconda non applica migrazioni, ricrea solo ciò
  che è cambiato e arriva allo stesso stato (test di accettazione 1).
- 224 test backend e 43 test add-on verdi offline, `ruff` pulito, scansione dei segreti pulita, `mkdocs
  build --strict` pulito; la suite ora copre il ritentativo per certificato, gli host rilassati
  ricordati, `strict` e `off`, la corsa parallela (vince la risposta meglio classificata, l'altra viene
  chiusa), l'ordine con `parallel=1` e il ritentativo della rotta fissa.

## [0.14.0] - 2026-11-30

Passo 12 della roadmap: il router media. Una corsia che elenca ma non riproduce non è lavoro finito,
e l'edge media primario risponde ad alcune regioni e ne rifiuta altre. Questa release aggiunge il
meccanismo che rende raggiungibile da questa rete ogni flusso diretto: una scala di rotte davanti al
passthrough e un pool di proxy pubblici che il servizio scopre, verifica, ordina, banna, mette in
blacklist e cancella da solo. Nulla è fissato al momento della build; un proxy è un candidato a
runtime, non una costante di configurazione.

### Aggiunto

- `backend/krstream/proxypool.py`: candidati e reputazione — per proxy e per (proxy, host). Il ranking
  preferisce un proxy che ha già funzionato per l'host, poi un'uscita in una regione che risponde, poi
  record e latenza. La rimozione è graduata: un ban breve finché fallisce, un ritiro quando non risponde
  mai, una voce di blacklist con TTL (24 ore di default) così una lista non può riammetterlo a ogni
  ciclo, e cancellazione solo su evidenza — una voce ritirata da più di sei ore, oppure sei verifiche
  con tasso di successo pari o sotto il 10 % e nessuna risposta per due giorni. Un proxy che ha
  funzionato stamattina e fallisce nel pomeriggio viene bannato, non cancellato.
- `backend/krstream/proxysources.py`: il ciclo di scoperta. Cinque liste pubbliche senza chiave per
  default, forme plain e JSON, una guardia SSRF che ammette solo IPv4 instradabili e porte reali, e
  verifica concorrente tramite un endpoint neutro che riporta il paese d'uscita del proxy. Una lista
  che è giù abbassa il bilancio del ciclo; non ferma mai il polling né l'API.
- `backend/krstream/proxyrouter.py`: la scala — diretto, il proxy statico dell'operatore, la rotta
  fissa per l'host, poi il pool ordinato — con una scadenza per richiesta, un tetto ai tentativi, un
  insieme di esclusione per richiesta così nessuna rotta è provata due volte, e un `502` esplicito con
  l'elenco dei tentativi quando nulla risponde.
- `backend/krstream/migrations/0002_proxies.sql`, `0003_proxy_blacklist.sql`: il pool, la memoria per
  host, lo stato della scoperta e la blacklist, additive e idempotenti come ogni altra migrazione.
- `backend/tests/test_proxy_pool.py`, `test_proxy_sources.py`, `test_proxy_router.py`: 38 test offline
  su trasporti iniettati e indirizzi di documentazione, compresi TTL, blacklist dell'operatore,
  giudizio di morte, fallback della scala e fallimento esplicito.
- `docs/en/proxy-routing.md` e le traduzioni coreana e italiana: quali proxy sono utilizzabili
  (misurato, non assunto), da dove arrivano, come vengono rimossi, ogni variabile e una tabella di
  risoluzione dei problemi. La pagina è nella navigazione del sito in tutte e tre le lingue.
- `fixtures/media/2026-11-30/proxy-answer.txt`: evidenza sanificata — il `403` diretto, lo stesso URL
  via proxy `200`, le cinque liste e le verifiche seguite (nessun cookie, nessun account).

### Cambiato

- `backend/krstream/config.py`: `KRSTREAM_MEDIA_ROUTER`, cadenza di scoperta, URL delle liste,
  dimensione del pool, lotto di verifica, URL e timeout della sonda, budget di tentativi e scadenza,
  soglie di ban, TTL della blacklist e `KRSTREAM_PROXY_BLACKLIST` — tutti opzionali, tutti validati
  all'avvio.
- `backend/krstream/mediaproxy.py`, `api.py`, `__main__.py`: il passthrough delega al router quando
  esiste, `/v1/health` e `/v1/stats` riportano il pool (utilizzabili, bannati, in blacklist, stato
  della scoperta), e un job `proxy-discovery` pianificato esegue il ciclo; `--discover-once` ne esegue
  uno a mano.
- `backend/krstream/db.py`, `storage.py`: persistenza di proxy, memoria per host, scoperta e blacklist
  dietro la stessa singola connessione e lo stesso lock.

### Verificato

- 213 test backend passano offline; `ruff check` e `ruff format --check` sono puliti.
- Sulla macchina di sviluppo un ciclo reale ha letto le cinque liste (circa 1 700 candidati distinti),
  verificato un lotto e tenuto il pool al tetto di 240; una richiesta media reale ha restituito
  `HTTP 200` con corpo `#EXTM3U` attraverso il pool dopo che il tentativo diretto era stato rifiutato
  con `403`.
- Il passthrough continua a non gestire DRM, a non fare cache e a non servire un file salvato al posto
  di un flusso.

## [0.13.0] - 2026-11-30

Passo 10 della roadmap: kiwidisk. La corsia resta parcheggiata, ed è quello che doveva essere; questa
release non cambia nulla per chi non la nomina. Anche qui non è stato aggiunto un file statico, ma
codice. Ciò che arriva è l'interfaccia adapter implementata da un modulo, uno stub che legge le due
variabili di credenziali nominate dalla configurazione, e un rifiuto detto ad alta voce invece di una
lista vuota che sembra un risultato. Non è venduto come funzionante, e non lo sarà senza un account
dell'operatore.

### Aggiunto

- `backend/krstream/adapters/kiwidisk.py`: la corsia. Non fa alcuna richiesta — il fetch iniettato è
  memorizzato e mai chiamato — si avvia disabilitata, e ogni funzionalità che l'API può chiedere dà la
  stessa risposta semplice. L'unico metodo che risponde è il lettore di credenziali, e risponde *a
  proposito* delle credenziali: quali variabili sono impostate, mai cosa contengono.
- `backend/tests/test_kiwidisk_adapter.py`: 9 test, tutti offline — completezza dell'interfaccia,
  appartenenza al registro, l'insieme predefinito senza di essa, tutti i rifiuti, un polling che non
  chiede nulla alla rete, credenziali lette dall'ambiente e riferite senza i loro valori.

### Cambiato

- `backend/krstream/adapters/__init__.py`, `backend/krstream/config.py`: la corsia è nel registro e in
  `KNOWN_ADAPTERS`, quindi si può nominare; l'insieme di build predefinito ora sono gli adapter che
  partono abilitati, quindi quella parcheggiata viene costruita solo se qualcuno la chiede; avviarla
  chiedendo `KRSTREAM_KIWIDISK_BASE_URL`, come ogni altra corsia chiede il proprio indirizzo.
- `backend/krstream/__main__.py`, `backend/krstream/poller.py`: l'avvio registra ogni adapter con il
  proprio flag `enabled`, programma solo quelli abilitati, e il ciclo di polling salta un adapter
  disabilitato — così una corsia nominata di proposito è registrata disabilitata, non è programmata, e
  si riporta in `/v1/health` come non in esecuzione.
- `backend/tests/test_adapters.py`, `backend/tests/test_config.py`: il registro ora conosce quattro
  corsie e tiene quella parcheggiata fuori dall'insieme predefinito; il test dell'adapter sconosciuto è
  passato a un nome che è davvero sconosciuto; le variabili di credenziali hanno un test loro.
- Documentazione in inglese, coreano e italiano: le pagine delle sorgenti dicono in un paragrafo cosa
  lo stub fa e cosa non fa, le pagine di configurazione dicono che le variabili di credenziali sono
  lette e che nulla esce dalla macchina con loro, e i tre README segnano il passo 10 come fatto.
- Versione a 0.13.0 in backend, add-on, add-on del repository e modello d'ambiente.

### Verificato

- 167 test del backend e 43 test dell'add-on passano, tutti offline; i nuovi coprono il registro,
  l'insieme predefinito, i rifiuti, un polling che non tocca la rete, la lettura delle credenziali
  dall'ambiente e una password che non arriva mai a una riga di log.
- `ruff check` e `ruff format --check` sono puliti; la scansione dei secret copre 144 file;
  `mkdocs build --strict` costruisce; `scripts/build_addon.py` impacchetta lo zip 0.13.0.
- Nulla dello stack in esecuzione è cambiato per una configurazione che non nomina la corsia: lo stub è
  costruito solo quando un operatore lo chiede, e il suo comportamento è stato verificato offline.
- Non eseguito in questa sessione: la riproduzione Kodi sulle due macchine. La corsia non ha
  riproduzione, e l'add-on lo dice.

## [0.12.0] - 2026-11-30

Tutti gli stream dell'add-on avevano lo stesso sintomo su questa rete: la navigazione funzionava, la
riproduzione veniva rifiutata nell'istante in cui il player chiedeva il media. La causa è l'host media
della sorgente primaria, che risponde ad alcune regioni e rifiuta le altre: il medesimo indirizzo media
è servito a un client HTTP semplice in Nord America, Brasile e India ed è rifiutato dall'Europa e dalla
maggior parte dell'Asia, qualunque cosa il client invii. Questa release aggiunge il proxy media — le due
righe di ambiente dell'operatore — perché un flusso diretto e non-DRM possa essere instradato attraverso
un indirizzo cui l'host media risponde, e con quella prova chiude le tre domande dello spike.

### Aggiunto

- `backend/krstream/mediaproxy.py`: la corsia media. La richiesta esce da un proxy `http(s)` che
  l'operatore configura, portando lo user agent onesto e gli header che il player della sorgente stessa
  invia (la sua pagina player come `Referer`, il sito come `Origin`); una playlist di ritorno viene
  riscritta perché ogni indirizzo al suo interno — righe di segmento, attributi `URI="…"`, indirizzi
  assoluti — punti a questo servizio; i range di byte passano intatti. Non è un proxy aperto: serve solo
  indirizzi media che questo servizio ha coniato lui, ricordati dal momento del resolve.
- `POST /v1/resolve` ora risponde con il proprio indirizzo (`GET|HEAD /v1/media/<host>/<path>`) per una
  corsia che l'operatore nomina, quindi all'add-on non serve alcun cambiamento: passa già gli header del
  payload al player, e lì viene aggiunto `Authorization: Bearer <token>` così il player può autenticarsi
  in ritorno.
- `.env.example`: `KRSTREAM_MEDIA_PROXY_URL` e `KRSTREAM_MEDIA_PROXY_SOURCES`, solo segnaposto e
  commenti, entrambi non impostati di default — lasciati vuoti, non cambiano nulla per chiunque.
- `fixtures/dotoritv/2026-11-29/media-geo-matrix.txt` e `playlist.m3u8`: lo stesso indirizzo media chiesto
  a molte reti contemporaneamente — un registro di osservazioni e un input di test, non una fonte di
  verità.
- `backend/tests/test_media_proxy.py`: 30 test, tutti offline — indirizzi, riscrittura, allowlist degli
  header, config che accetta e che rifiuta, identificazione onesta attraverso il proxy, payload di
  resolve con e senza proxy, streaming, range, HEAD, un 403 che resta 403, un proxy morto, un host mai
  coniato.
- `addon/tests/test_plugin.py`: la prova che all'add-on non serviva alcun cambiamento — un indirizzo
  proxato viene riprodotto dal backend con il token che ha chiesto.

### Modificato

- `backend/krstream/config.py`: le due variabili, una allowlist di schemi (`http`/`https`), niente
  SOCKS, nessun valore segnaposto, e un proxy che nomina una corsia non abilitata ferma l'avvio.
- Documentazione in inglese, coreano e italiano: la guida alla configurazione aggiunge una sezione Proxy
  media e il nuovo endpoint; le pagine delle sorgenti e il report dello spike dichiarano la politica di
  regione e cosa significa; le pagine di troubleshooting aggiungono il caso "la navigazione funziona, la
  riproduzione fallisce subito"; le pagine di architettura nominano il modulo e ribadiscono il confine —
  i flussi diretti sono l'unica cosa che questo servizio fa proxy, il DRM mai.

### Verificato

- 154 test del backend e 43 dell'add-on passano, tutti offline; `ruff check` e `ruff format --check` sono
  puliti; la scansione dei segretti copre 142 file; `mkdocs build --strict` costruisce.
- Vivo sul Docker host, codice rsyncato da questo commit, `deploy.sh --build` eseguito due volte: la
  seconda esecuzione è convergente allo stesso stato senza righe duplicate, `/v1/health` verde.
- Vivo, sul Docker host e sulla macchina di sviluppo, l'indirizzo media recuperato dalla nostra uscita:
  rifiutato su ogni nodo edge e su entrambi i percorsi DNS provati. Vivo, lo stesso indirizzo chiesto da
  reti consentite risponde 200 con la playlist — Nord America, Brasile, India — e rifiutato da Europa,
  gran parte dell'Asia e il paese del contenuto stesso.
- Il percorso del proxy end to end è dimostrato contro un upstream simulato nei test (attraverso il
  proxy, riscritto, con range, protetto); su questa rete le uniche uscite disponibili oggi stanno in
  regioni rifiutate, quindi l'ultimo miglio — un'uscita in una regione cui viene risposto — è
  dell'operatore, e nulla in questa release funziona senza di esso.

## [0.11.0] - 2026-11-30

Passo 9 della roadmap: la corsia secondaria è un adapter vivo, non un piano. La sorgente scelta è un sito
comunitario che ospita contenuti coreani all'estero e che risponde a un client HTTP semplice e anonimo:
nessun account tuo, nessun cookie, nessuna chiave. Quindi browse, ricerca e feed novità sono tutti letti
dal vivo. Le catture committate in `fixtures/secondary/` sono input per i test: a runtime il servizio
parla con la sorgente stessa.

### Aggiunto

- `backend/krstream/adapters/secondary.py`: la corsia. La sorgente risponde in due forme, e l'adapter usa
  ciascuna solo dove è la porta documentata: le pagine per il browser sono HTML renderizzato dal server
  (lane di generi, pagine serie, pagine episodi), l'API sua è JSON (il suo feed, la sua tassonomia, la sua
  ricerca). Il nome di una serie viene cercato nella tassonomia della sorgente stessa, una richiesta per i
  termini che una risposta indica. La griglia di navigazione non porta nessuna data, quindi nessuna riga
  ne inventa una: le righe che il feed novità può datare in valore assoluto sono quelle che il feed della
  sorgente timbra. Una risposta la cui forma è cambiata solleva, e `POST /v1/resolve` risponde 501: una
  pagina episodio non porta un URL media, il contenitore del player è vuoto e il bundle che lo riempie è
  JavaScript offuscato.
- `fixtures/secondary/2026-11-30/` e il suo README: sette catture (griglia, feed, tassonomia, una ricerca
  latina, una in coreano, una pagina serie, una pagina episodio) più l'asset che la sorgente rifiuta,
  sanificate: host della sorgente, host del CDN, id di tracciamento e il nome del marchio della sorgente
  sono sostituiti, e nessun byte committato contiene qualcosa di legato a una sessione.
- `backend/tests/test_secondary_adapter.py`: 21 test, tutti offline: indirizzamento, griglia, feed JSON,
  ricerca nella tassonomia, blocco episodi, una sola identità attraverso due risposte, ricerca in latino e
  in coreano, i due rifiuti a gran voce, il ciclo di polling senza duplicati e l'API end to end.

### Modificato

- `backend/krstream/adapters/__init__.py`, `backend/krstream/config.py`, `.env.example`: la corsia è
  registrata, `KNOWN_ADAPTERS` è `dotoritv`, `viki`, `dramacool`, e attivarla richiede
  `KRSTREAM_DRAMACOOL_BASE_URL`, documentato solo con un segnaposto.
- `backend/tests/test_adapters.py`, `backend/tests/test_config.py`, `backend/tests/conftest.py`: il
  registro ora conosce tre corsie, la nuova variabile ha i suoi due casi di configurazione, e le catture
  hanno fixture proprie.
- Documentazione: le tre pagine delle sorgenti dicono cosa fa questa corsia, cosa rifiuta e perché; le tre
  pagine di configurazione documentano la nuova variabile; i tre README e le tre pagine indice segnano il
  passo 9 come fatto.
- La versione è 0.11.0 per il backend, l'add-on e il repository: una release porta un numero solo.

### Verificato

- Live, sulla macchina Docker via SSH e sulla box di sviluppo, con le catture committate rinominate
  così che nulla potesse essere letto da esse: la griglia di navigazione ha interpretato 25 righe dal
  vivo, il suo feed JSON ne ha interpretate 40 dal vivo, la ricerca nella tassonomia ha nominato la
  serie indicata da una riga, una query latina è tornata dalla sorgente con 20 risultati e quella in
  coreano con una lista vuota onesta, e `resolve` ha rifiutato a gran voce: il parser legge la sorgente,
  non il file.
- Sulla macchina stessa, `deploy.sh` eseguito tre volte: il primo polling ha riempito SQLite e il secondo
  e il terzo non hanno aggiunto nulla, `/v1/health` è rimasto verde con entrambe le corsie che
  segnalano un circuito chiuso, e `/v1/new` e `/v1/search` hanno risposto dal database esattamente come
  documentato, con `resolve` a 501.
- Porte offline, eseguite separatamente e verdi: `pytest backend/tests` (124), `pytest addon/tests`
  (42), `ruff check`, `ruff format --check`, la scansione segreti (138 file),
  `mkdocs build --strict`, e l'estrattore del changelog su questa sezione.
- Non esercitato in questa sessione: la riproduzione su Kodi sulle due macchine. Questa corsia non ha
  riproduzione, e l'add-on lo mostra com'è.

## [0.10.0] - 2026-11-30

L'immagine si pubblica, non la si costruisce a mano. Un workflow costruisce l'immagine del backend e la
spinge, e lo stack sul Docker host esegue quell'immagine pubblicata: ciò che gira è ciò che la pipeline ha
prodotto, quindi una modifica alla sorgente ricostruisce tutto e un file fatto a mano non è mai la verità.

### Aggiunto

- `.github/workflows/image.yml`: l'unico workflow che pubblica un'immagine container. Un push sul branch
  predefinito pubblica il tag mobile `latest`; un tag di versione pubblica `v0.10.0`, `0.10.0`, `0.10` e
  `0` e sposta lì anche `latest`; una esecuzione manuale può ricostruire qualunque commit. Una build
  rifiuta di pubblicare quando il tag non corrisponde alla versione che il codice dichiara; il login usa i
  secret del repository `DOCKERHUB_USERNAME` e `DOCKERHUB_TOKEN`, e nessuna credenziale finisce in un file
  committato. Sono pubblicati sia `linux/amd64` sia `linux/arm64`, con la cache dei layer del runner.

### Modificato

- `docker-compose.yml`: il servizio esegue l'immagine pubblicata `blastbeng/krstream:latest`;
  `KRSTREAM_IMAGE` fissa una versione, e la sezione `build:` resta per una build locale su richiesta.
- `scripts/deploy.sh`: di default fa pull dell'immagine pubblicata, con `--build` la costruisce in locale e
  con `--skip-build` usa quella che l'host ha già. `KRSTREAM_IMAGE` viene validata e, se l'operatore l'ha
  impostata, scritta nel `.env` locale dello stack, così l'unità systemd legge lo stesso riferimento dello
  script.
- `.github/workflows/ci.yml`: il job di build ha un nome che dice cosa fa: costruisce e prova offline, non
  pubblica.
- Documentazione: i tre avvio rapido, le tre pagine di configurazione, le tre di contributing, i tre README
  e i tre indici del sito dicono da dove arriva l'immagine, e `.env.example` documenta `KRSTREAM_IMAGE` con
  un segnaposto soltanto.
- La versione è 0.10.0 per backend, add-on e repository: una release porta un numero solo.

### Verificato

- Offline: `pytest backend/tests` (100) e `pytest addon/tests` (42) eseguiti separatamente e verdi;
  `ruff check` e `ruff format --check` puliti; la scansione dei secret (127 file) pulita;
  `mkdocs build --strict` pulito; `sh -n` e `bash -n` su `scripts/deploy.sh` puliti;
  `docker compose config` risolve il servizio sull'immagine pubblicata.
- Live su GitHub dopo il push, fuori dalla CI come sempre: il workflow ha costruito l'immagine sul commit
  spinto, il guard ha confrontato il tag con la versione nel codice e il tag mobile è stato pubblicato.
- Sul Docker host: `deploy.sh` ha scaricato l'immagine pubblicata, il container esegue il tag pubblicato,
  l'health endpoint è verde e una seconda esecuzione ha lasciato lo stesso stato.
- Non provato in questa sessione: la riproduzione su Kodi sulle due macchine. Nell'add-on non è cambiato
  niente se non il numero di versione.

## [0.9.0] - 2026-11-30

Passo 8 della roadmap: la corsia Viki è codice che gira, non un piano. L'adapter chiede in diretta
all'API pubblica di terze parti — quattro corsie di browse, una ricerca che accetta input in coreano e il
feed novità — e rifiuta la riproduzione in modo esplicito, perché su quella sorgente la riproduzione resta
all'add-on comunitario già sul box. Le catture committate in questa release sono input per i test: a
runtime il servizio parla con l'API vera.

### Aggiunto

- `backend/krstream/adapters/viki.py`: l'adapter `viki`. Quattro corsie di browse — drama, varietà, film
  e l'ordine "recenti" che l'API dà da sola — servite dall'endpoint di ricerca, perché è quello che
  risponde a un client anonimo; un parser JSON che legge un corpo già in memoria, così si può testare
  offline; e i valori pubblici del client pubblicati nel sorgente dell'add-on comunitario, trattati per
  quello che sono: identificatori del client, non credenziali utente, e non segreti.
- Firma: `HMAC-SHA1(secret, "<path>?<sorted query>&t=<timestamp>")`, con `t` e la firma mandati nella query
  string, perché l'HTTP client condiviso che riceve questo adapter non aggiunge header. Il 2026-11-30 l'API
  ha restituito lo stesso payload con la firma giusta, con una firma messa a caso di proposito e senza
  firma: quindi la corsia firma perché lo schema pubblicato lo dice, ma non dipende dall'essere verificata.
- `fixtures/viki/2026-11-30/`: sei catture sanificate — quattro risposte di browse (una è lo stesso endpoint
  chiesto in coreano), l'ordine recenti e gli episodi di una serie — con gli host sostituiti da nomi nella
  zona riservata `.invalid`, titoli e descrizioni sostituiti da segnaposto, autori e generi rinominati, e
  nessun dato di sessione di alcun tipo. `fixtures/viki/README.md` documenta ogni cattura, la
  sanificazione e quanti elementi il parser deve leggere da ciascuna.
- `backend/tests/test_viki_adapter.py`: venti test offline — uguaglianza della firma, una query in coreano
  che arriva alla stringa firmata con la codifica percentuale, la preferenza di lingua dei titoli, la
  normalizzazione completa di una cattura, le righe non servibili che non vengono offerte, gli episodi
  nominati dal contenitore, l'ordine recenti conservato, le richieste live verificate con un fetcher che
  registra, la riproduzione rifiutata e un cambio di forma segnalato in modo esplicito.

### Modificato

- Il registro ora pubblica due adapter (`dotoritv`, `viki`); `config.py` accetta `viki` per nome e
  richiede `KRSTREAM_VIKI_BASE_URL` quando è attivo, così l'host reale resta fuori dal repository, e
  `.env.example` documenta la nuova variabile solo con un segnaposto.
- Un resolve su questa corsia risponde 501 dall'inizio alla fine: l'adapter rifiuta di risolvere, l'API
  collega quel rifiuto al 501, e un test verifica la risposta invece di un risultato vuoto silenzioso.
- La versione è 0.9.0 per il backend, l'add-on e il repository: una release porta un solo numero.
- Documentazione sincronizzata nelle tre lingue — sorgenti, configurazione, architettura, tabelle della
  roadmap, risoluzione problemi e i tre README — inclusa la nota onesta che l'id client pubblico vive nel
  modulo dell'adapter e non nel file dei segreti.

### Verificato

- Offline: `pytest backend/tests` (100) e `pytest addon/tests` (42) eseguiti separatamente e verdi;
  `ruff check` e `ruff format --check` puliti; scansione segreti (126 file) pulita;
  `mkdocs build --strict` pulito.
- Dal vivo da questa rete il 2026-11-30, fuori dalla CI come sempre: gli endpoint di browse rispondono a un
  client anonimo, la firma non viene controllata, `sort=` è ignorato su entrambi gli endpoint e una query
  scritta in coreano ottiene risposta.
- Non eseguito in questa sessione: lo stack sul Docker host con la corsia attiva, che richiede il base URL
  dell'operatore nel file d'ambiente. Nessuna modifica all'add-on era necessaria: il client sottile
  raggruppa già per sorgente, quindi un secondo adapter è una modifica di configurazione.

## [0.8.0] - 2026-11-30

Il percorso `/krstream/repo` delle Pages è ora un repository di add-on per Kodi: da lì Kodi può
installare l'add-on e controllare da solo se esiste una versione più recente. Nel repository non finiscono
binari: la cartella la genera la CI dagli stessi sorgenti su cui girano i test, e la pubblicano le Pages,
quindi contiene sempre ciò che c'è su `main`.

### Aggiunto

- `scripts/build_kodi_repo.py`: un generatore deterministico e offline — impacchetta entrambi gli add-on,
  scrive il catalogo `addons.xml` con il suo `.md5` (Kodi non accetta un repository che non può
  verificare), mette ogni zip in `<addon-id>/<id>-<version>.zip` e genera la pagina di link `index.html`,
  perché le Pages non mostrano l'elenco di una cartella. Due esecuzioni sullo stesso input danno output
  identico byte per byte: timestamp degli zip fissi, voci in ordine ordinato.
- `addon/repository.krstream/addon.xml`: l'add-on repository — Kodi elenca altri add-on solo se un add-on
  repository punta `<info>`, `<checksum>` e `<datadir zip="true">` al percorso pubblicato. Una sorgente
  normale installa uno zip, ma non propone mai di aggiornarlo.
- `addon/tests/test_kodi_repo.py`: sei test offline — i due add-on devono essere sulla stessa release, il
  layout e gli asset dichiarati devono corrispondere, il file di checksum deve essere l'md5 del catalogo,
  il catalogo deve essere ordinato per id, gli URL del manifesto devono essere il percorso pubblicato e
  ogni link della pagina generata deve puntare a un file scritto dal generatore. I test dell'add-on sono
  42 in tutto.
- `docs/en/install-from-repository.md` (+ `docs/ko/`, `docs/it/`): una guida nelle tre lingue — aggiungere
  la sorgente, installare da lì, consentire gli aggiornamenti automatici, e cosa controllare quando il
  repository risponde vuoto.

### Modificato

- La versione è 0.8.0 per il backend, l'add-on e gli zip, così una release porta un solo numero.
- `.github/workflows/pages.yml`: costruisce `site/repo/` con il generatore subito prima di caricare
  l'artefatto delle Pages e verifica il checksum contro il catalogo durante la costruzione.
- Collegamenti incrociati nelle tre lingue: le pagine di installazione e avvio rapido, la FAQ e i README
  ora puntano alla guida del repository.
- I tre README iniziano ora con un link semplice al sito della documentazione, così le guide si trovano al
  primo schermo.

### Verificato

- Offline: due esecuzioni del generatore identiche byte per byte; `pytest addon/tests` (42) e
  `pytest backend/tests` (77) eseguiti separatamente e verdi; `ruff check` e `ruff format --check` puliti;
  scansione dei segreti (117 file) pulita; `mkdocs build --strict` pulito.
- Su GitHub: `ci` e `pages` verdi sul commit spinto; `addons.xml` pubblicato, il suo `.md5`, gli zip e la
  pagina dei link recuperati via HTTPS, checksum corrispondente.
- Sul box Kodi reale: `repository.krstream` installato dallo zip pubblicato, e controllo degli
  aggiornamenti fatto come lo fa il box — catalogo preso via HTTPS, md5 verificato sul checksum
  pubblicato, `plugin.video.krstream` elencato a 0.8.0 contro lo 0.7.0 installato lì, quindi l'aggiornamento
  viene offerto; entrambi gli zip si scaricano dal percorso delle Pages. Non ripetuto: l'installazione
  dell'add-on attraverso il menu di Kodi, che è un'operazione a schermo.

## [0.7.0] - 2026-11-30

Passo 7 della roadmap: la ricerca, il cursore del feed delle novità e le stringhe in tre lingue. Il feed
delle novità ora segue ciò che la sorgente ha pubblicato, non ciò che il poller ha notato per primo.

### Modificato

- `backend/krstream/db.py`: `list_new()` confronta il cursore con l'ora di pubblicazione che il parser legge
  dalla sorgente e ordina per quella, così il feed comincia con ciò che la sorgente stessa chiama nuovo.
  `first_seen_at` resta il registro della scoperta com'era. Un elemento la cui ora di pubblicazione il
  parser non riusciva a leggere viene salvato ma resta fuori dal feed; i menu che possono mostrarlo —
  categorie, serie, ricerca — lo mostrano comunque.
- La versione è 0.7.0 per backend, add-on e zip, così un rilascio porta un solo numero; i test che la
  asseriscono ora la leggono dal pacchetto invece di ripeterla.

### Aggiunto

- `addon/tests/test_package.py`: due controlli offline — le stringhe dell'add-on esistono in en/ko/it con lo
  stesso insieme di `msgctxt` in tutti e tre, l'inglese come lingua sorgente, coreano e italiano tradotti
  del tutto, la maggior parte delle stringhe coreane con Hangul; e ogni pagina di documentazione inglese
  ha le gemelle coreana e italiana con il selettore di lingua.
- `docs/en/spike-primary-source.md` (+ `docs/ko/`, `docs/it/`): le prove sulla ricerca in una tabella e
  l'evidenza del browser headless — la sorgente risponde a una query di testo solo a un browser, quindi
  `/v1/search` risponde dal catalogo memorizzato, che è il polling in esecuzione a riempire.
- La stessa formulazione nei README e nella documentazione (en/ko/it): con cosa confronta il feed delle
  novità e perché la ricerca risponde dal catalogo.

### Verificato

- Offline: `ruff check`, `ruff format --check`, la scansione dei segreti (111 file) e entrambe le suite —
  77 test backend, 36 test add-on, nessun socket aperto; `mkdocs build --strict` è pulito.
- Sul vero host Docker: `scripts/deploy.sh` eseguito due volte lascia lo stesso stato — 660 elementi,
  296 serie, migrazioni "already up to date", nessun duplicato, nessun passaggio manuale. `/v1/health` è
  verde, il contatore è chiuso, il ciclo di polling gira.
- Sulla vera macchina, attraverso l'API: un cursore di 24 h fa risponde 44 elementi, l'ultimo pubblicato
  17 h fa, senza piano a pagamento; il cursore di default di una settimana risponde 200, ordinati per ora di
  pubblicazione; un cursore messo a oggi risponde 0; l'input coreano in `/v1/search` (`테이블`) risponde
  ancora 12 elementi.
- Sul vero Kodi 21, attraverso lo zip 0.7.0 installato via JSON-RPC: le etichette del menu sono italiane fin
  che l'interfaccia è italiana e coreane dopo aver portato l'interfaccia in coreano, entrambe lette dalle
  stringhe dell'add-on stesso; il feed delle novità elenca gli elementi alla prima visita e risponde vuoto
  alla seconda, perché il cursore che l'add-on ha scritto è adesso; i titoli coreani si vedono attraverso
  l'add-on.

## [0.6.0] - 2026-11-30

Passo 6 della roadmap: la riproduzione. Un clic nell'add-on ora arriva al player. Un flusso diretto viene
passato con le condizioni che la sorgente richiede; una risposta DRM viene passata a
`inputstream.adaptive`, che la licenza se la chiede da sé. Nulla viene proxyato e nessun URL è fissato alla
costruzione.

### Aggiunto

- `resources/lib/krstream/plugin.py`: il ramo DRM. Il clic imposta ciò che serve a `inputstream.adaptive` —
  il tipo di manifest (lo decide il payload, l'estensione è il ripiego), il key system, la license key nel
  formato `<url licenza>|<headers>|R{SSM}|`, gli stream header — e spegne il content lookup perché il
  player prenda l'URL così com'è. Una risposta DRM senza indirizzo di licenza, o senza modo di capire che
  tipo di manifest sia, viene rifiutata con un messaggio esplicito invece di rompersi dentro il player.
- `resources/lib/krstream/plugin.py`: i sottotitoli elencati dal backend vengono allegati all'elemento
  riprodotto.
- `backend/krstream/adapters/primary.py`: `media_headers()` restituisce le condizioni che il player della
  sorgente stessa manda con l'URL del media — la pagina del player come `Referer`, il sito come `Origin`.
  Il codice non sostiene che queste condizioni cambino qualcosa per la nostra rete, dove il bordo media
  risponde `403`.
- `addon/tests/`: quattro nuovi test offline (34 in totale) sui rami diretto, DRM, DRM incompleto e
  sottotitoli; il test che asseriva un rifiuto per il DRM ora asserisce il rifiuto di una risposta DRM senza
  indirizzo di licenza.

### Modificato

- La stringa 30029 dice ciò che segnala davvero — una risposta DRM senza indirizzo di licenza — in en/ko/it;
  il testo vecchio diceva che l'add-on non può riprodurre DRM, il che non è più vero.
- Versione 0.6.0 per backend, add-on e zip, così un rilascio porta un solo numero.

### Verificato

- `ruff check`, `ruff format --check`, la scansione dei segreti e entrambe le suite passano offline: 76 test
  backend, 34 test add-on, nessun socket aperto. `scripts/build_addon.py` costruisce lo zip 0.6.0.
- Sul Docker host reale: `scripts/deploy.sh` eseguito due volte lascia lo stesso stato — migrazioni "già
  allineate", 660 elementi su 296 serie prima e dopo, nessun duplicato, nessun passaggio manuale.
- `/v1/health` è verde col ciclo di polling attivo, e le righe hanno superato la ricreazione del container.
- `/v1/new?since=<24 h fa>` risponde: `파이널 테이블` episodio 12, pubblicato 15 ore prima, senza piano a
  pagamento.
- Sul box Kodi 21 reale, attraverso l'add-on installato: la navigazione mostra etichette coreane e riproduci
  risolve il clic e registra nel log il passaggio (`resolve ok … direct`) con le condizioni allegate — il
  bordo media della sorgente poi risponde `403`, esattamente come documenta il report dello spike; da allora
  anche il certificato di un nodo del bordo è scaduto.
- Il player di Kodi su quel box ha riprodotto per oltre 30 s a velocità normale un flusso HTTPS raggiungibile
  direttamente, con la ricetta `url|Header=value` che questo add-on produce.
- Il passaggio DRM su questo box è coperto solo dai test offline: non c'è nessun CDM Widevine installato e
  nessun adapter restituisce ancora una risposta DRM (passo 8 della roadmap).

## [0.5.1] - 2026-11-30

Seguito del passo 5 della roadmap: icona dell'add-on, descrizione dell'add-on e font della skin.

### Modificato

- Icona dell'add-on: sostituita con un design coreano — un disco rosso coreano con una sillaba Hangul
  bianca su fondo scuro — verificata leggibile fino a 64 px.
- Riscritti in linguaggio utente il riepilogo e la descrizione dell'add-on in en/ko/it: cosa si può fare
  nei menu e il fatto che serve un backend krstream in esecuzione sulla rete locale.
- `scripts/kodi-hangul-font.sh` diventa `scripts/kodi-skin-font.sh` e, invece di installare un font,
  seleziona il fontset che Estuary offre già per i testi non latini: quello che nell'interfaccia si
  chiama "Basato su Arial" punta al font full-Unicode distribuito da Kodi, che disegna gli Hangul *e*
  la punteggiatura che manca alla build Noto Sans KR — la riga di ordinamento della skin separa i campi
  con `∙` (U+2219), ed era quello il rettangolo vuoto. `--remove-legacy-skin-copy` elimina la copia
  utente della skin lasciata dall'approccio precedente.
- Documenti en/ko/it: sezione sul font coreano riscritta attorno a quel fontset integrato; le note su
  `.ttf` e peso statico restano per chi installa un font a mano; screenshot del sito aggiornato con una
  cattura fatta sul box dopo la modifica.
- Versione 0.5.1 per add-on, backend e zip, così una release ha un solo numero.

Nient'altro cambia: menu, chiamate API e test sono quelli della 0.5.0.

## [0.5.0] - 2026-11-29

Passo 5 della roadmap: l'add-on Kodi. `plugin.video.krstream` è un client sottile per l'API `/v1` —
impostazioni, menu, elenchi dal vivo, ricerca e cursore delle novità — impacchettato in un unico zip
installabile su Kodi 21 per LibreELEC e Android. La riproduzione (prima diretta, poi passthrough DRM)
è il passo 6.

### Aggiunto

- `addon/plugin.video.krstream/`: metadati (`xbmc.python 3.0.0`, `script.module.requests`),
  impostazioni Kodi 21 (`backend_url`, `api_token`, `cache_ttl`, `page_size`), stringhe en_gb / ko_kr
  / it_it, icona e un `default.py` che mette `resources/lib` in `sys.path`.
- `resources/lib/krstream/api.py`: un client HTTP con cache TTL, un token che non finisce mai nei log
  e tipi di errore (`not-configured`, `unreachable`, `unauthorized`, `busy`, `http`, `bad-response`)
  mappati su messaggi localizzati.
- `resources/lib/krstream/plugin.py`: routing per feed novità, categorie, serie, episodi, ricerca,
  sorgenti, impostazioni e play. Gli stream `is_direct` passano a Kodi con le loro intestazioni; una
  risposta DRM viene rifiutata con un messaggio esplicito fino al passo 6.
- `resources/lib/krstream/state.py` e `views.py`: il cursore "novità dall'ultima visita" nel profilo
  dell'add-on e la mappatura pura delle righe, testabile senza Kodi.
- `addon/tests/`: 30 test offline con moduli `xbmc*` finti e un'API finta; nessun socket aperto.
- `scripts/build_addon.py`: zip deterministico (`dist/plugin.video.krstream-<version>.zip`) che
  rifiuta versioni discordanti e non include test né `__pycache__`.
- `scripts/kodi-hangul-font.sh`: correzione lato host per le etichette coreane, che Estuary disegna
  come rettangoli vuoti perché il suo Noto Sans non ha l'Hangul. Installa una copia utente della skin
  con Noto Sans KR mantenendo l'aspetto originale.
- CI: un job `addon` esegue i test, costruisce lo zip e lo carica come artifact; il workflow di
  release lo allega alla release.

### Modificato

- `scripts/deploy.sh` è POSIX `sh` perché l'host di destinazione ha busybox ash: trova Docker nei
  percorsi degli add-on LibreELEC, sopravvive a `stat` di busybox e scrive il `.env` locale dello
  stack che serve all'unit systemd per interpolare `KRSTREAM_ENV_FILE`.
- Il backend riporta la versione `0.5.0`, così API, add-on e zip condividono un solo numero.
- Documentazione, README e changelog in en/ko/it descrivono il flusso dell'add-on, la correzione del
  font lato host, la convenzione della directory di configurazione per stack e mostrano uno
  screenshot della nostra UI.

### Corretto

- I titoli coreani non dipendono più da un font pack installato: la correzione documentata è stata
  verificata su Kodi 21.3, inclusa la trappola per cui un font skin `.otf` viene aperto in silenzio e
  non disegna alcun glifo, mentre lo stesso carattere in `.ttf` funziona.

## [0.4.0] - 2026-11-29

Passo 4 della roadmap: il backend è un servizio in esecuzione. Un container interroga la sorgente
primaria ogni dodici minuti, salva ciò che trova in SQLite e serve l'API `/v1` documentata dietro un
unico token condiviso. L'add-on non c'è ancora: il prossimo passo è il 5.

### Aggiunto

- `backend/krstream/config.py`: ogni variabile d'ambiente viene letta e validata una volta. Token
  mancante, segnaposto, cadenza sotto i dieci minuti, adapter sconosciuto o adapter abilitato senza
  base URL fermano l'avvio con un errore che nomina la variabile.
- `backend/krstream/httpclient.py`: GET condizionale (`If-None-Match` / `If-Modified-Since`), cache
  TTL delle pagine, single-flight per URL, un retry con backoff, circuit breaker per host con cooldown
  che raddoppia e `User-Agent` onesto. Il transport è iniettabile, quindi i test non aprono socket.
- `backend/krstream/poller.py`: un job per adapter. Ogni categoria viene scaricata e upsertata; una
  categoria fallita viene registrata mentre quelle riuscite restano, e un adapter senza categorie
  riuscite non viene mai segnato come sano.
- `backend/krstream/storage.py`: una connessione SQLite dietro un lock, migrazioni all'avvio, WAL e un
  conteggio dei byte che include il write-ahead log.
- `backend/krstream/api.py`: `/v1/health` (aperto, nessun dato del catalogo), `/v1/categories`,
  `/v1/series`, `/v1/series/{id}/episodes`, `/v1/new?since=&source=`, `/v1/search?q=` con input
  coreano, `POST /v1/resolve` e `/v1/stats`, tutti dietro `Authorization: Bearer`. Il resolve
  risponde `502` se la sorgente fallisce e `503` con `Retry-After` se il breaker è aperto; le risposte
  riuscite restano in cache per `KRSTREAM_RESOLVE_CACHE_SECONDS`.
- `backend/krstream/__main__.py`: logging con URL oscurati, APScheduler con un job a intervallo per
  adapter (jitter 60 s, primo giro immediato) e uvicorn. Modalità `--migrate-only` e `--poll-once` per
  operatore e verifica.
- `backend/Dockerfile` (python:3.12-slim, uid 10001 non root), `docker-compose.yml` (volume nominato,
  `cap_drop: ALL`, `no-new-privileges`, tmpfs `/tmp`, rotazione dei log), `backend/requirements.txt`
  con pin e `backend/.dockerignore`.
- `scripts/deploy.sh`: pull → build → migrazioni → avvio → health → verifica del primo polling, con
  lock file, parsing `KEY=VALUE` che non esegue mai il file dei segreti, permessi 600 automatici su
  quel file, riavvio opzionale di `docker-compose@<name>.service`, nessun prompt e nessun passo
  distruttivo.
- Quaranta test offline in più (76 in totale): validazione della configurazione, cache e GET
  condizionale, retry, apertura e recupero del breaker, idempotenza del polling anche concorrente,
  fallimenti parziali e totali della sorgente, il controllo del token, ricerca coreana, cache del
  resolve e le modalità CLI.

### Cambiato

- `requirements-dev.txt` installa le versioni runtime fissate in `backend/requirements.txt`,
  uvicorn compreso, così i test locali e in CI usano le versioni che vengono distribuite.
- `.env.example` ora corrisponde al codice: `KRSTREAM_ADAPTERS=dotoritv`, timeout delle richieste e
  parametri del breaker, nessun commento in linea dopo i valori, variabili di deploy documentate.
- Il parser primary ignora le miniature segnaposto invece di salvarle come poster.
- `/v1/health` riporta `status: ok|degraded`; degraded significa un errore oscurato o un breaker
  aperto, e l'API continua a servire il catalogo salvato.
- README, sito di documentazione e tabelle di stato in inglese, coreano e italiano descrivono il passo
  4 come costruito e indicano il passo 5 come prossimo.

### Verificato

- `ruff check`, `ruff format --check` e `python -m pytest -q` passano (76 test) senza accesso alla rete.
- L'immagine è stata costruita con Docker 29 ed eseguita contro la sorgente primaria live: un polling ha
  salvato 660 elementi per 296 serie, `/v1/health` ha risposto `ok`, `/v1/stats` ha riportato
  `categories_ok: 5` e `--poll-once` ha riportato `new: 0` riapplicando le stesse righe.
- `/v1/new?since=<24 h fa>` ha restituito elementi, 44 righe salvate erano state pubblicate nelle ultime
  24 ore e la ricerca coreana di `테이블` ha restituito la serie live.
- `POST /v1/resolve` su un elemento live ha restituito l'URL HLS, lo ha messo in cache per il TTL
  configurato e non lo ha mai servito oltre `expires_at`. La riproduzione da questa rete è invariata:
  l'host dei media risponde `403` per il manifest sia a `curl` sia a `ffprobe`, come documenta il
  report dello spike.
- Riavviare il container sullo stesso volume ha conservato tutti i 660 elementi. Rendendo di proposito
  irraggiungibile l'indirizzo della sorgente, il polling è fallito, il breaker si è aperto,
  `/v1/health` ha risposto `degraded` e il processo ha continuato a servire le letture senza crash
  loop.
- `docker compose config` accetta il compose file committato con il percorso dei segreti iniettato e
  `scripts/deploy.sh` passa `bash -n`.

## [0.3.0] - 2026-11-29

Passo 3 della roadmap: il nucleo del backend. Esistono il contratto degli adapter, lo schema SQLite con
migrazioni additive e il parser della sorgente primaria, coperti da trentasei test offline. Non ci sono
ancora server HTTP, ciclo di polling né container: arrivano con il passo 4.

### Aggiunto

- `backend/krstream/`, un nucleo con sola libreria standard: `htmltree.py` (un piccolo albero HTML in
  sola lettura su `html.parser`), `models.py` (`ContentItem` e `ResolvedStream` normalizzati),
  `adapters/base.py` (il contratto `SourceAdapter` con `fetch` iniettata), `adapters/primary.py` (il
  parser e il percorso del player al momento del click) e `db.py` (persistenza).
- `backend/krstream/migrations/0001_initial.sql`, applicata in ordine di nome e registrata in
  `schema_migrations`: `series`, `items`, `adapters`, uniche su `(source, source_id)`.
  `first_seen_at` viene scritto una volta, `last_seen_at` a ogni polling, e vengono salvati sia
  l'orario relativo originale sia il valore assoluto che ne deriva.
- `backend/krstream/adapters/primary.py` legge la griglia renderizzata dal server (titolo, numero
  dell'episodio, miniatura, data, orario relativo di caricamento, canale), costruisce il percorso del
  player al click ed estrae l'URL del media dalla pagina del player. Se la pagina cambia forma solleva
  `SourceGone` invece di restituire una lista vuota.
- Trentasei test in `backend/tests/`: l'albero HTML, il parser della griglia sulla cattura committata,
  i titoli coreani, le varianti di orario relativo, la pagina del player, il registro degli adapter,
  l'idempotenza delle migrazioni, un polling ripetuto che non inserisce nulla, la query delle novità e
  un database che sopravvive alla chiusura e riapertura del file.

### Modificato

- Le catture committate in `fixtures/dotoritv/2026-11-29/` sono ora completamente sanificate: host e
  marchio della terza parte sono diventati `source.invalid` / "Primary Source", i nomi dei caricatori
  `channelNN`, e l'id analytics, l'account delle unit pubblicitarie e il nome del tema sono stati
  neutralizzati. Il README delle catture documenta ogni sostituzione.

### Verificato

- `ruff check`, `ruff format --check` e `python -m pytest -q` (36 test) passano, e
  `scripts/check_no_secrets.py --all` passa sull'albero di lavoro.
- Lo stesso parser è stato eseguito a mano sulle pagine di categoria reali dalla macchina di sviluppo:
  drama 180 elementi, variety 180, news 180, movie 60, golf 60, con 44 elementi marcati dello stesso
  giorno ("오늘"); una pagina player reale ha restituito l'URL della playlist HLS, come riportato nello
  spike. Nulla è stato servito da una cattura committata, ed è ciò che il nuovo test di regressione
  verifica.
- La riproduzione è invariata rispetto allo spike: l'host dei media rifiuta ancora questa rete per ogni
  percorso sotto il suo prefisso, quindi l'adapter primary resta su elenco e novità finché quel
  blocco non sarà spiegato.

## [0.2.0] - 2026-11-29

Passo 2 della roadmap: scheletro del repository, integrazione continua e sito di documentazione in tre
lingue. Ancora nessun codice a runtime: il backend arriva con il passo 3, il container e `deploy.sh` con il
passo 4, l'add-on con il passo 5.

### Aggiunto

- Scheletro del repository: `LICENSE` (MIT), `.editorconfig`, un `.gitignore` che esclude segreti, dati di
  runtime e output di build, `.env.example` con soli segnaposto, e la struttura `backend/`, `addon/`,
  `scripts/`, `fixtures/`, `docs/` a cui fa riferimento la roadmap.
- `README.md` in inglese (predefinito) più `README.ko.md` e `README.it.md`, ciascuno con diagramma
  dell'architettura, tabella di stato della roadmap, flusso di avvio rapido, tabella delle sorgenti e
  selettore di lingua.
- `CONTRIBUTING.md` in inglese, coreano e italiano, e la versione estesa in `docs/<lang>/contributing.md`.
- Sito di documentazione per GitHub Pages (`mkdocs.yml` più `requirements-docs.txt`), navigazione in
  inglese / coreano / italiano e undici pagine per lingua: panoramica, avvio rapido, installazione
  dell'add-on, configurazione, architettura, sorgenti e adapter, risoluzione dei problemi, domande
  frequenti, contribuire, licenza e il report dello spike del passo 1.
- Traduzioni di questo file in coreano e italiano (`CHANGELOG.ko.md`, `CHANGELOG.it.md`).
- GitHub Actions:
  - `ci.yml` — igiene del repository, `ruff check` e `ruff format --check`, test unitari e sulle fixture
    offline (saltati finché il backend non esiste), build della documentazione in modalità strict e build
    dell'immagine del backend che si attiva quando compare `backend/Dockerfile`;
  - `pages.yml` — costruisce il sito, rifiuta dati privati nell'artefatto pubblicato e distribuisce su
    GitHub Pages;
  - `release.yml` — release `workflow_dispatch` che estrae la sezione di `CHANGELOG.md` per la versione
    richiesta e impacchetta lo zip dell'add-on quando l'add-on esiste.
- `scripts/check_no_secrets.py`, un controllo senza dipendenze che fallisce su indirizzi IPv4 privati,
  percorsi home personali, hostname in stile LAN, assegnazioni simili a credenziali, formati di token noti
  e valori di cookie di sessione nei file pubblicati.
- `scripts/changelog_section.py`, usato dal workflow di release perché un tag non possa mai pubblicare una
  voce di changelog vuota.

### Verificato

- Il sito di documentazione viene costruito in modalità strict con la navigazione in inglese, coreano e
  italiano, e le pagine generate non contengono dati privati.
- `ruff check` e `ruff format --check` passano su ogni file Python del repository.
- Il controllo di igiene passa sull'intero albero di lavoro e, di proposito, fallisce su un file contenente
  un indirizzo IPv4 privato (provato e rimosso) e su un'assegnazione simile a credenziali (provata e
  rimossa).
- Ogni affermazione di roadmap nei README e sul sito è marcata fatto, prossimo o pianificato: nulla che non
  esista viene descritto come funzionante.

## [0.1.0] - 2026-11-29

Primo passo della roadmap: lo spike sulla sorgente primaria di terze parti. Solo documentazione, nessun
codice del servizio.

### Aggiunto

- Report dello spike sul resolver della sorgente primaria in inglese, coreano e italiano
  (`docs/en|ko|it/spike-primary-source.md`), con le prove per le tre domande aperte: se serve un login, se
  una sorgente è riproducibile da un client HTTP semplice e se l'URL porta token legati alla sessione o una
  scadenza.
- Fixture sanificate catturate dal vivo sul Docker host (`fixtures/dotoritv/2026-11-29/`): la griglia di
  categoria, la pagina video, la pagina del player che contiene l'URL del media e le intestazioni di rifiuto
  del CDN, più un README che descrive la cattura e la sanificazione.

### Risultati

- L'URL del media viene reso nella pagina del player dal server: non c'è una XHR delle sorgenti e non c'è un
  passo di login da replicare. Un `GET` sulla pagina del player è tutto il resolver.
- L'URL della playlist non ha query string, firma né scadenza, e nessun cookie viene inviato al media edge,
  quindi non c'è nulla di legato alla sessione da mantenere vivo sul backend.
- La riproduzione è rifiutata dal CDN per ogni percorso sotto `/A/`, sia per client semplici sia per un
  browser reale con lo stack pubblicitario raggiungibile, da questa rete. La corsia elenco funziona; la
  corsia di riproduzione di questa sorgente è bloccata sotto il livello dell'account.

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.18.1...HEAD
[0.18.1]: https://github.com/blastbeng/krstream/compare/v0.18.0...v0.18.1
[0.3.0]: https://github.com/blastbeng/krstream/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0
