# krstream

Language: [English](../en/index.md) · [한국어](../ko/index.md) · [Italiano](index.md)

Servizi self-hosted che portano contenuti coreani dinamici dentro Kodi.

krstream è un piccolo backend che esegui sul tuo Docker host più un add-on Kodi sottile. Il backend
interroga sorgenti terze della comunità per drama, varietà, notizie e film coreani, interpreta le
risposte live nel codice, salva ogni elemento con il timestamp in cui l'ha visto la prima volta e
serve un'API JSON. L'add-on non fa altro che chiamare quell'API, quindi ciò che mostra è fresco
quanto l'ultimo polling, mai una playlist congelata al momento della build.

È anche un relay: quando uno stream non riesce a raggiungere la tua rete dalla sorgente, il backend
fabbrica una rotta — attraverso un proxy di terze parti provato, attraverso il client VPN che esegue
dentro il proprio container, o attraverso il proprio indirizzo. I media passano in memoria e vengono
dimenticati; nulla viene conservato.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

![Architettura: sorgenti terze live, un backend che indicizza e fa da relay, un client Kodi sottile](../assets/architecture.svg)

## Perché esiste

La maggior parte degli add-on Kodi per contenuti coreani è o una playlist fatta a mano che marcisce,
o uno stack di automazione del browser che non può girare su un box TV. krstream tiene la parte
difficile su una macchina che può farla — un container che interroga, interpreta, salva e risolve — e
mantiene l'add-on abbastanza sottile da girare su LibreELEC e Android con la sola libreria standard
di Python.

## Cosa c'è dentro

| Pezzo | Cosa fa |
| --- | --- |
| Adapter delle sorgenti | Un modulo per sorgente. `dotoritv` e `nuunuu` sono i due primari (il nome di famiglia è quello che mostrano i menu; il front su cui rispondono oggi è dato di runtime del finder), live a runtime; `dramacool` è attivo come corsia del catalogo comunitario con categorie WordPress live, elenchi, ricerca, sinossi, URL della locandina e la catena del player della sorgente; `viki` è abilitato per navigazione, ricerca e nuove uscite; `kiwidisk` è attivo come indicizzatore live del catalogo e porta la sinossi e l'URL della locandina della sorgente mentre riporta con onestà il blocco di riproduzione login/a pagamento. Il dominio front di una sorgente viene scoperto a runtime, mai configurato. |
| Ciclo di polling | APScheduler, 10–15 minuti per adapter, GET condizionale, cache aggressiva, single-flight, backoff esponenziale, circuit breaker per host. |
| Storage | SQLite: `series`, `items` (con `first_seen_at`, `description`, `poster_url`), `categories`, `adapters`, `endpoints`, proxy e memoria delle rotte per host. Solo migrazioni additive. |
| API HTTP | `/v1/health`, `/v1/sources`, `/v1/categories`, `/v1/series`, `/v1/series/{id}/episodes`, `/v1/news`, `/v1/new`, `/v1/search`, `/v1/stats`, `POST /v1/resolve`, `POST /v1/playback/failed` e la superficie media `/v1/relay/{token}`. Una chiave API funziona su ogni percorso; nome utente e password solo da LAN/VPN; `/web` non è mai pubblico. |
| Resolver | Chiamato al clic: restituisce un elenco ordinato di modi di riprodurre, ciascuno provato — diretto, relay, relay attraverso il pool, relay attraverso la VPN nel container. Mai un URL cotto al momento della build. |
| Add-on Kodi | Quattro porte: Novità · Canali · Ricerca · Impostazioni. Canali naviga le sezioni live di ogni sorgente, aggregate e per provider; un titolo trovato da più sorgenti chiede da quale riprodurlo. Riproduce URL diretti e URL relay allo stesso modo, e ripiega sul metodo successivo senza popup. |

## Come si riproduce un clic

`POST /v1/resolve` risponde con un elenco, non con un singolo URL. L'add-on riproduce il primo
metodo; quando muore sotto al player chiama `POST /v1/playback/failed` e riproduce il successivo.
Ogni rotta non diretta è un sotto-percorso relay recuperato dal backend, quindi l'add-on non esegue
proxy né VPN. Solo una scala completamente esaurita risponde "nessuna rotta", con la traccia dei
tentativi.

Leggi [Instradamento dei media e pool di proxy](proxy-routing.md) per le forme dei metodi e le regole
di isolamento.

## Stato

Questa tabella è lo stato onesto di `main`, non una promessa su una release futura.

| Area | Stato |
| --- | --- |
| Backend, ciclo di polling, API `/v1`, SQLite, migrazioni | funzionante |
| `dotoritv` — primo primario | live: categorie, serie, episodi, ricerca, novità, descrizione + URL del poster, resolve attraverso la scala |
| `nuunuu` — secondo primario | live: stessa superficie, front scoperto a runtime |
| Relay, pool mondiale di proxy, VPN nel container | in piedi: token di capacità e tetti, ranking del pool e blacklist, gradino WireGuard/OpenVPN dietro `NET_ADMIN` e `/dev/net/tun` |
| Add-on Kodi, installer, auto-aggiornamento | funzionante: menu da `/v1/sources`, rendering dei metadati, fallback automatico, un solo zip CI |
| `viki` | abilitato per navigazione, ricerca e nuove uscite; i suoi stream sono protetti (FairPlay su HLS, PlayReady e Widevine su DASH) e la licenza viene rilasciata solo al client app del provider, quindi un elemento protetto risponde con il messaggio previsto "solo da sfogliare" |
| `dramacool` | corsia attiva del catalogo comunitario live: categorie, elenchi, ricerca, sinossi e URL della locandina, e una catena del player risolta al click con il referer della sorgente |
| `kiwidisk` | indicizzatore live del catalogo attivo: categorie, browse, ricerca, sinossi e URL della locandina dalla sorgente viva; la riproduzione è bloccata dalla sessione autenticata a pagamento della sorgente e `resolve` risponde 501 nominando il blocco (le credenziali dell'account, se presenti, vivono solo nel segreto sull'host) |

![L'add-on krstream che elenca serie drama coreane in Kodi](../assets/kodi-series-ko.png)

## Da dove iniziare

- [Avvio rapido](quick-start.md) — cosa eseguirai e come è disposto lo stack.
- [Installare l'add-on Kodi](install-addon.md) — da zip, poi punta al tuo backend.
- [I menu in Kodi](navigation.md) — le quattro porte, le viste per sorgente e come un titolo viene
  riprodotto dalla sorgente che scegli.
- [Configurazione](configuration.md) — ogni variabile d'ambiente e impostazione dell'add-on.
- [Architettura](architecture.md) — componenti, flusso dei dati, regole di cortesia verso le sorgenti.
- [Sorgenti e adapter](sources.md) — cosa offre ogni adapter e cosa non offre.
- [Risoluzione dei problemi](troubleshooting.md) e [Domande frequenti](faq.md) — quando qualcosa non è
  verde.

## Documenti del progetto

- [README](https://github.com/blastbeng/krstream/blob/main/README.it.md) ·
  [English](https://github.com/blastbeng/krstream#readme) ·
  [한국어](https://github.com/blastbeng/krstream/blob/main/README.ko.md)
- [CHANGELOG](https://github.com/blastbeng/krstream/blob/main/CHANGELOG.md)
- [Contribuire](contributing.md)
- [Licenza](license.md) — MIT per il nostro codice.

## Sostieni il progetto

krstream è un progetto per tempo libero: niente pubblicità, niente telemetria, niente piano a
pagamento. Se ha trovato un posto nel tuo setup, una piccola donazione una tantum ripaga il tempo
dietro la prossima correzione.

[![Sponsor su GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Dona con PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)
