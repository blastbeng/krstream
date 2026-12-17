# Domande frequenti

Language: [English](../en/faq.md) · [한국어](../ko/faq.md) · [Italiano](faq.md)

**krstream ospita o fornisce contenuti?**
No. Legge pagine e API che sorgenti di terze parti servono già pubblicamente e passa a Kodi un URL
riproducibile. Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

**Serve un piano a pagamento?**
Non per il servizio, che è MIT e self-hosted. Le sorgenti sono un'altra cosa: l'adapter dotoritv funziona
in anonimo, il browse Viki usa credenziali client pubbliche, e la corsia kiwidisk è attiva come
indicizzatore live del catalogo (categorie, browse, ricerca, sinossi, URL della locandina) mentre la
sorgente stessa blocca la riproduzione dietro il proprio tier a pagamento con login — `resolve`
riporta quel blocco con onestà invece di inventare un URL, e un account, se ce l'hai, vive solo nel
segreto sull'host.

**Serve un account da qualche parte?**
No per le corsie esistenti oggi, e krstream non crea mai account automaticamente: i flussi di
registrazione che richiedono una sfida interattiva del browser sono fuori ambito.

**Serve un browser sul server?**
No. È esattamente il motivo per cui il lavoro sta in un backend: niente Chrome headless, niente Selenium,
niente Playwright nel container, e nemmeno un browser sul box TV.

**Perché l'add-on è così sottile?**
Kodi 21 esegue Python su LibreELEC e Android senza compilatore e con poche dipendenze. Interpretare pagine
di terzi lì sarebbe fragile e lento; l'add-on parla solo con il tuo backend.

**Quali versioni di Kodi sono supportate?**
Solo Kodi 21 "Omega", su LibreELEC x86_64 e Android. Le versioni precedenti hanno un Python e un'API
add-on diversi.

**Funziona fuori dalla mia LAN?**
L'installazione documentata è LAN/VPN. Un operatore può pubblicare l'API JSON su un solo nome HTTPS
tramite il proprio reverse proxy: allora la **chiave API** è la credenziale internet, mentre nome
utente + password e l'interfaccia web restano solo LAN/VPN. L'add-on non esegue proxy né VPN — lo fa la
scala di uscita del backend. Il progetto non possiede domini e non offre relay a terzi.

**Dove stanno i miei dati?**
In un file SQLite dentro il volume del container. Riavviare lo stack li conserva; ricreare il volume no.
Tutto si può ricostruire con un nuovo polling, perché le sorgenti sono la fonte di verità.

**Come funziona "novità dall'ultima visita"?**
L'add-on invia l'istante della visita precedente e `/v1/new?since=` riporta gli elementi la cui ora di
pubblicazione — il segno della sorgente stessa, letto da "4 시간 전", "ieri", "proprio ora" — è
successiva, dal più recente. Anche l'istante in cui abbiamo visto un elemento per la prima volta viene
salvato (`first_seen_at`), come registro di quando il database ne ha avuto notizia, ma non è più il
cursore: a un primo polling ogni elemento sarebbe "appena visto", e una clip pubblicata sei anni fa
verrebbe riferita come una novità. Un elemento di cui non si riesce a leggere l'ora di pubblicazione
viene salvato e resta fuori dal feed, che preferisce non indovinare.

**Perché non usare Sonarr, Radarr o TMDb qui?**
Sono strumenti di automazione della libreria, e TMDb è debole sui titoli coreani. krstream è un front end
di streaming: non scarica e non gestisce una libreria, e lo stack di automazione media sul tuo server resta
intatto.

**Perché SQLite e non Postgres o Redis?**
Il disco dell'host è stretto e il carico è di poche centinaia di righe ogni dieci minuti per un nucleo
familiare. Un file, nessun secondo servizio, nessun cache server.

**Perché l'adapter dotoritv non riproduce da alcune reti?**
Perché l'host media applica una politica di regione sull'indirizzo del client: da alcune reti lo stesso
indirizzo media risponde 200 e da altre risponde 403, client semplici e browser reali allo stesso modo, su
ogni percorso sotto il suo prefisso media. L'elenco funziona ovunque; la riproduzione segue la politica. Le
prove sono nel [report dello spike](spike-dotoritv.md), e la risposta è il
[routing dei media](configuration.md#routing-dei-media).

**La navigazione funziona ma la riproduzione fallisce subito: cosa imposto?**
Lascia `KRSTREAM_MEDIA_ROUTER=auto`: il servizio percorre la scala per te — diretto, relay dalla
propria uscita, relay attraverso un proxy provato dal pool, relay attraverso la VPN che esegue nel
proprio container. L'add-on riproduce il primo metodo e chiede il successivo quando fallisce.
`KRSTREAM_MEDIA_PROXY_URL` aggiunge un proxy come candidato, mai come scorciatoia. La navigazione parla
con la sorgente e funziona; la riproduzione è una decisione dell'host media, e la scala fabbrica una
rotta che quello accetta. Vedi la [guida alla configurazione](configuration.md#routing-dei-media).

**Devo trovarmi i proxy da solo?**
No. Il servizio legge alcuni elenchi pubblici a ciclo, verifica cosa trova e tiene ciò che risponde, in
tutto il mondo — un'uscita coreana è un candidato fra tanti, mai un'impostazione predefinita. Se il pool
non ha nulla che porti un host, l'ultimo gradino è una VPN che il backend esegue da sé, con i profili che
metti nel segreto sull'host. Non imposti nulla perché la scala funzioni; aggiungi elenchi o un indirizzo
da non usare solo quando hai un motivo. L'intero modello è in
[Instradamento dei media, relay e scala di uscita](proxy-routing.md).

**E il DRM?**
Resta in Kodi, in `inputstream.adaptive`. Il backend restituisce manifest, license URL e keysystem e non
decifra nulla. Quando è l'host della licenza a essere bloccato, il relay inoltra la richiesta di licenza
byte per byte — non interpreta mai una chiave e non ne conserva nessuna.

**Ci sono i sottotitoli?**
Quando la sorgente li offre, l'adapter li elenca con lingua e URL e l'add-on li passa al player. Nessuna
traduzione, nessuna archiviazione dei sottotitoli.

**Posso usarlo con più nuclei familiari?**
Gli account sono dimensionati per un nucleo familiare, ma ogni persona (e ogni box Kodi) può avere il
proprio account, la propria chiave API, stato di approvazione e revoca. Resta un solo catalogo e un solo
backend, non un servizio multi-tenant.

**Come funzionano gli aggiornamenti?**
Pull sull'host e `scripts/deploy.sh`. Le migrazioni sono additive, quindi un riavvio dopo l'aggiornamento
conserva il catalogo. Ogni release viene pubblicata con una voce di changelog per ogni passo della
roadmap.

**Kodi può aggiornare l'add-on da solo?**
Sì: installalo una volta con [l'installer](install-from-installer.md). Da allora l'add-on legge la
release pubblicata più recente all'avvio di Kodi e ogni volta che lo apri, verifica il checksum del
pacchetto e sostituisce i propri file senza finestre né riavvio.
