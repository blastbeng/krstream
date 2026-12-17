# krstream

[English](README.md) · [한국어](README.ko.md) · Italiano

**Le guide e i tutorial vivono sul sito di documentazione: <https://blastbeng.github.io/krstream/>** —
avvio rapido, configurazione, installazione dell'add-on con l'[installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip),
auto-aggiornamento, risoluzione dei problemi e FAQ.

[![CI](https://github.com/blastbeng/krstream/actions/workflows/ci.yml/badge.svg)](https://github.com/blastbeng/krstream/actions/workflows/ci.yml)
[![Docs](https://github.com/blastbeng/krstream/actions/workflows/pages.yml/badge.svg)](https://blastbeng.github.io/krstream/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Servizi self-hosted che portano contenuti coreani dinamici dentro Kodi.

krstream è un piccolo backend che esegui sul tuo Docker host, più un add-on Kodi sottile. Il backend
interroga sorgenti terze della comunità per drama, varietà, notizie e film coreani, interpreta le
risposte live nel codice, salva ogni elemento con il momento in cui l'ha visto la prima volta e serve
un'API JSON. L'add-on chiama solo quell'API, quindi ciò che navighi è fresco quanto l'ultimo
polling — mai una playlist congelata al momento della build.

È anche un **relay**: quando uno stream non riesce a raggiungere la tua rete dalla sorgente, il
backend fabbrica una rotta — attraverso un proxy di terze parti provato, attraverso il client VPN che
esegue dentro il proprio container, o attraverso il proprio indirizzo. I media passano in memoria e
vengono dimenticati; nulla viene conservato.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

![Architettura: sorgenti terze live, un backend che indicizza e fa da relay, un client Kodi sottile](docs/assets/architecture.svg)

## Cosa fa

- **Live, non campionato.** Ogni adapter interroga la propria sorgente con un budget di 10–15 minuti,
  interpreta la pagina ricevuta e fa l'upsert del risultato. Una sorgente che cambia forma fallisce
  rumorosamente; nessuna pagina catturata viene mai servita come risposta.
- **Le categorie sono della sorgente.** L'elenco delle sezioni viene letto a ogni polling e riscritto
  in SQLite, quindi una categoria che la sorgente aggiunge, rinomina o elimina segue al refresh
  successivo senza modifiche al codice.
- **I metadati sono della sorgente.** Ogni elemento porta la sinossi che la sorgente pubblica e
  l'URL assoluto del suo poster. Nessun testo inventato, nessuna immagine segnaposto; quando una
  sorgente non ha immagine il poster è `null` e il client disegna la propria icona.
- **Una rotta al momento del clic.** `/v1/resolve` restituisce un elenco ordinato di modi di
  riprodurre, ciascuno già provato. L'add-on riproduce il primo e chiede il successivo in caso di
  errore — diretto, relay, proxy o VPN.
- **Il DRM resta in Kodi.** Il backend consegna manifest, URL della licenza e keysystem;
  `inputstream.adaptive` fa la decifratura. DRM e non-DRM prendono la stessa rotta e la stessa scala.
- **Nulla viene conservato.** Un file SQLite per il catalogo, un container, niente Redis, niente
  object storage, nessun file media, nessuna cache immagini e nessun endpoint immagini.

## Architettura

Due processi, un contratto:

- un **backend in container** (FastAPI + APScheduler + SQLite) che interroga, interpreta, salva e
  risolve;
- un **add-on Kodi sottile** che parla solo HTTP — solo libreria standard di Python, nessun parser,
  nessun proxy, nessuna VPN, nessun database locale.

Il backend non può spingere nulla dentro Kodi. L'add-on elenca esattamente ciò che riporta
`GET /v1/sources`, quindi una sorgente appena abilitata compare con il suo nome reale senza una
nuova release del client.

- **Adapter, un modulo ciascuno.** `dotoritv` e `nuunuu` sono le due sorgenti primarie — i nomi
  di famiglia che i menu mostrano, con accanto l'indirizzo del front che il finder risolve;
  `dramacool`, `viki` e `kiwidisk` completano l'insieme delle cinque al proprio livello. Il dominio
  front di una sorgente ruota, quindi il **finder degli URL** lo scopre a runtime e lo registra con
  provenienza e TTL — nessun hostname è configurazione.
- **Resolve è la scala.** Prima diretto, poi diretto con i metadati che lo stream richiede, poi il
  relay dal nostro indirizzo, poi il pool mondiale di proxy, poi la VPN nel container, poi trasporti
  alternativi o lo stesso titolo su un'altra sorgente abilitata.
- **Il pool di proxy è mondiale ed empirico.** I candidati vengono scoperti da liste pubbliche,
  provati sul nostro contenuto per host, classificati in base a ciò che ha funzionato per
  quell'esatto host e alla velocità sostenuta misurata attraverso di essi, messi in blacklist con un
  TTL e rimossi su prova — mai scelti per geografia
  presunta.
- **La VPN è solo nostra.** I client WireGuard e OpenVPN vivono nell'immagine del backend, il tunnel
  gira in un contesto privato con policy routing, solo i socket in uscita del relay lo usano, e un
  tunnel che cade interrompe lo stream invece di perdere dal nostro indirizzo. Le interfacce, le
  rotte e il resolver dell'host non vengono mai toccati.
- **L'accesso è imposto dal nostro codice.** Una chiave API autentica un client su ogni percorso; un
  nome utente e una password sono accettati solo da un peer privato o loopback su connessione
  diretta. Un percorso `/web` arrivato dall'ingresso pubblico riceve `404`, non da una regola del
  proxy. Un controllo fallito non cancella mai un'impostazione salvata.
- **La CI costruisce gli unici artefatti.** L'immagine del backend e il singolo
  `krstream-installer.zip` sono costruiti da GitHub Actions; lo zip è pubblicato nella Release e
  rispecchiato, stessi byte, nella directory Pages [`/repo/`](https://blastbeng.github.io/krstream/repo/).
  Non esiste un indice di repository Kodi e l'add-on si aggiorna da solo.

Leggi [Architettura](https://blastbeng.github.io/krstream/it/architecture/) per la mappa dei moduli
e lo schema del database.

## Instradamento dei media e scala di uscita

![La scala di uscita: diretto, diretto con metadati, relay, relay attraverso il pool, relay attraverso la VPN nel container, poi le alternative](docs/assets/egress-ladder.svg)

Un host dei media può rifiutare questa rete senza appello. È un ingresso della scala, non un verdetto:
il motore continua a salire finché uno stream non parte, per DRM e non-DRM allo stesso modo. Il
client riceve solo URL semplici — quello della sorgente, oppure una capacità relay di breve durata
(`/v1/relay/{token}`) che il backend recupera attraverso l'uscita scelta. Quando il primo metodo
muore sotto al player, l'add-on chiama `POST /v1/playback/failed` e riproduce il successivo senza
alcun popup. Solo una scala completamente esaurita risponde "nessuna rotta", con la traccia dei
tentativi.

Leggi [Instradamento dei media e pool di proxy](https://blastbeng.github.io/krstream/it/proxy-routing/)
per le forme dei metodi, le garanzie del relay e l'isolamento della VPN.

## Distribuzione

![Una build CI pubblica lo stesso installer nella Release e su Pages; dopo una installazione l'add-on si aggiorna da solo](docs/assets/distribution.svg)

- Un solo artefatto Kodi, `krstream-installer.zip`, costruito dalla CI e pubblicato due volte dalla
  stessa esecuzione: l'asset della [Release più recente](https://github.com/blastbeng/krstream/releases/latest)
  e il file semplice su <https://blastbeng.github.io/krstream/repo/krstream-installer.zip> con il suo
  `.sha256`. Stessi byte, entrambi si installano da *Installa da file zip* di Kodi.
- L'installer colloca l'add-on una volta e non installa mai più. Dopo, l'add-on si aggiorna da solo
  all'avvio di Kodi e all'avvio dell'add-on: valida lo zip pubblicato e sostituisce solo il proprio
  payload. Nessun repository è sottoscritto e l'add-on manager di Kodi non è mai il percorso di
  aggiornamento.
- Il backend esegue solo l'immagine CI: `ghcr.io/blastbeng/krstream-backend:latest`, scaricata da
  `scripts/deploy.sh`. Il box non compila mai.

## Schermata

![L'add-on krstream che elenca serie drama coreane in Kodi](docs/assets/kodi-series-ko.png)

Il nostro add-on su un box Kodi 21. Nessuna cattura di un sito o di un'app di terze parti viene mai
pubblicata.

## Avvio rapido

```sh
# sul Docker host, dentro la directory dello stack
git pull --ff-only
install -d -m 700 <secrets-dir>/krstream
install -m 600 .env.example <secrets-dir>/krstream/krstream.env
# modificalo: cambia KRSTREAM_ADMIN_PASSWORD, regola KRSTREAM_PORT e il resto
KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

`deploy.sh` scarica l'immagine pubblicata, applica le migrazioni, avvia lo stack, attende
`/v1/health` e il primo polling che deposita righe. Eseguito due volte lascia lo stesso stato e non
crea duplicati.

Poi installa l'add-on dallo zip, aprilo una volta e puntalo a `http://<host>:<port>`. La procedura
guidata del primo avvio chiede la lingua, l'indirizzo del backend e — facoltativamente — una chiave
API o un nome utente e una password solo LAN.

- [Avvio rapido](https://blastbeng.github.io/krstream/it/quick-start/) · [Installare l'add-on](https://blastbeng.github.io/krstream/it/install-addon/)
- [Configurazione](https://blastbeng.github.io/krstream/it/configuration/) · [Architettura](https://blastbeng.github.io/krstream/it/architecture/)
- [Sorgenti e adapter](https://blastbeng.github.io/krstream/it/sources/) · [Risoluzione dei problemi](https://blastbeng.github.io/krstream/it/troubleshooting/)
- [Installare con l'installer](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip) — un solo `krstream-installer.zip`; dopo, l'add-on si aggiorna da solo
- [Directory installer navigabile](https://blastbeng.github.io/krstream/repo/) — lo stesso zip, rispecchiato dalla Release; non è un repository Kodi
- Tutorial: [installare dallo zip](https://blastbeng.github.io/krstream/it/tutorials-install-from-zip/), [l'add-on si aggiorna da solo](https://blastbeng.github.io/krstream/it/self-update/), [i titoli coreani sullo schermo](https://blastbeng.github.io/krstream/it/tutorials-korean-title-rendering/), [quando la riproduzione diretta non funziona](https://blastbeng.github.io/krstream/it/tutorials-when-direct-playback-fails/)

## Stato di `main`

Questa tabella è lo stato onesto del repository, non una promessa su una release futura.

| Area | Stato |
| --- | --- |
| Backend, ciclo di polling, API `/v1`, SQLite, migrazioni | funzionante |
| `dotoritv` — primo primario | live: categorie, serie, episodi, ricerca, novità, descrizione + URL del poster, resolve attraverso la scala |
| `nuunuu` — secondo primario | live: stessa superficie, front scoperto a runtime |
| Relay, pool mondiale di proxy, VPN nel container | in piedi e coperti da test: `/v1/relay/{token}` con token di capacità e tetti, ranking del pool e blacklist, gradino WireGuard/OpenVPN dietro `NET_ADMIN` e `/dev/net/tun`. Il passaggio sul box della prossima sessione prova relay, pool e VPN end to end |
| Add-on Kodi, installer, auto-aggiornamento | funzionante: menu da `/v1/sources`, rendering dei metadati, fallback automatico, un solo zip CI |
| `viki` | abilitato per navigazione, ricerca e nuove uscite; i suoi stream sono protetti (FairPlay su HLS, PlayReady e Widevine su DASH) e la licenza viene rilasciata solo al client app del provider, quindi un elemento protetto risponde con il messaggio previsto "solo da sfogliare" |
| `dramacool` | adapter consegnato, disabilitato: i suoi front sono stati presi in ostaggio e nessuna query del finder restituisce un host che serva il markup che il parser legge, quindi abilitarlo mostrerebbe un menu vuoto |
| `kiwidisk` | indicizzatore live del catalogo attivo: categorie, browse, ricerca, sinossi e URL della locandina della sorgente; la riproduzione è bloccata dalla sessione autenticata a pagamento della sorgente e `resolve` risponde 501 nominando il blocco (un account dell'operatore, se presente, vive solo nel segreto sull'host) |

Il [report dello spike su dotoritv](docs/it/spike-dotoritv.md) e il [report dello spike su
nuunuu](docs/it/spike-nunoo.md) documentano la catena di richieste di ogni primario con le prove. Il
[registro dei provider](docs/it/providers.md) annota ogni candidato controllato e il suo verdetto.

## Struttura del repository

| Percorso | Contenuto |
| --- | --- |
| `backend/` | Servizio FastAPI, adapter, ciclo di polling, discovery, motore di uscita, database, test |
| `addon/` | Add-on Kodi e installer, impacchettati in uno zip dalla CI |
| `scripts/` | Script di deploy, release e igiene del repository |
| `docs/` | Sito di documentazione in inglese, coreano e italiano |

## Contribuire

Leggi prima [CONTRIBUTING.md](CONTRIBUTING.md). Le regole che contano: niente segreti, niente
indirizzi LAN, niente hostname nostri e niente percorsi personali in alcun file committato; niente
pagine catturate nell'albero — i test costruiscono i propri input nel codice; contributi sotto MIT.

## Sostieni questo progetto

krstream è un progetto nel tempo libero: niente pubblicità, niente telemetria, nessun livello a
pagamento. Se ha guadagnato un posto nella tua configurazione, una mancia una tantum paga il tempo
dietro la prossima correzione.

[![Sponsor su GitHub](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![Dona con PayPal](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

## Licenza

MIT per il nostro codice, vedi [LICENSE](LICENSE). Nessun catalogo, media, logo o marchio di terze
parti è incluso o collegato a caldo. Gli utenti sono responsabili dei diritti sui contenuti a cui
accedono.
