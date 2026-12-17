# Risoluzione dei problemi

Language: [English](../en/troubleshooting.md) · [한국어](../ko/troubleshooting.md) · [Italiano](troubleshooting.md)

Parti dal backend: se `/v1/health` non è verde, nulla in Kodi può funzionare.

```sh
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
```

| Sintomo | Causa probabile | Cosa fare |
| --- | --- | --- |
| Connessione rifiutata / timeout | Container non attivo, o porta non pubblicata sulla LAN | `docker compose ps`, stato dell'unità dello stack, mappatura delle porte nel compose |
| `401` su ogni chiamata `/v1` | Credenziale assente o chiave API/password errata | Invia `X-Api-Key: <key>` o HTTP Basic; crea o controlla la credenziale su `/web` del backend |
| L'health è `status: degraded` | Almeno un adapter ha un `last_error` o un breaker aperto | Leggi il `last_error` oscurato: stato HTTP, errore di rete o di parsing. Un errore di parsing richiede di correggere l'adapter, non i dati. L'API continua a servire l'ultimo catalogo buono |
| `last_poll` vecchio di ore | Ciclo di polling non schedulato, o processo riavviato di continuo | `docker compose logs --tail=100`; cerca errori di avvio come un amministratore di bootstrap non creato |
| Breaker `open` | Fallimenti ripetuti verso un host | Nulla da fare: dopo il cooldown passa a half-open e si chiude al primo successo. Se resta aperto, l'host ti sta bloccando |
| `/v1/resolve` risponde `503` con `Retry-After` | Il circuit breaker per host è aperto | Attendi il cooldown e riprova la riproduzione. Il servizio non consegna un URL che non riesce ad aggiornare |
| Lo stesso `503` riporta la risposta della sorgente, es. `(direct: HTTP 403)` | L'edge media della sorgente rifiuta questa rete e nessuna rotta del pool è stata provata | Non è un problema di catalogo o di credenziali: è una corsia media bloccata. Lascia che la scala continui a sondare — il relay e, come ultimo gradino, la VPN nel backend. Il rifiuto è la risposta dell'edge, non un database vuoto |
| Il `503` dice che la CDN della sorgente riporta il dominio sospeso o non configurato | Un edge dei media ha risposto con la propria pagina di atterraggio invece del file | La pagina è nominata così leggi cosa ha detto la sorgente, ma non è il verdetto: lo stesso host può servire una regione e rispondere quella pagina a un'altra, quindi la scala continua a salire — diretto, relay, pool, VPN, poi lo stesso titolo su un'altra sorgente abilitata — e solo una scala esaurita dichiara l'host bloccato. Un clic successivo richiede di nuovo, così una sorgente che riaccende i suoi media è raggiungibile senza riavviare nulla |
| `/v1/new?since=` risponde `422` | Il cursore non è ISO-8601, o un `+` letterale in `+00:00` è stato decodificato come spazio | Fai la percent-encoding del cursore (`--data-urlencode` in curl), o invialo senza offset come `...Z` |
| `/v1/new` vuoto | Database vuoto, o nessuna novità dopo il cursore | `/v1/stats` per il numero di righe; il cursore del feed si può azzerare nelle impostazioni dell'add-on |
| `/v1/new` restituisce cose vecchie | Cursore azzerato o database ricreato | Controlla il volume: i dati devono sopravvivere a un riavvio dello stack |
| `/v1/resolve` restituisce errore | Sorgente che rifiuta, o host media che blocca la nostra rete | Vedi la sezione per adapter qui sotto |
| La riproduzione parte e si ferma | L'URL risolto è scaduto prima che il player lo usasse | Tieni breve la cache di resolve; l'add-on risolve a ogni riproduzione |
| La riproduzione si ferma subito su un flusso DRM | `inputstream.adaptive` è disabilitato, o sul box non c'è nessun CDM Widevine | Abilita l'add-on inputstream e lascia che `inputstreamhelper` scarichi il CDM; il backend passa il manifest, l'indirizzo della licenza e il keysystem, e inoltra una richiesta di licenza solo quando il suo host è bloccato |
| Quadratini invece del coreano in Kodi | Un font pack ha sostituito il font predefinito | Ripristina il font predefinito di Kodi, o installa Noto con copertura Hangul |
| `Installa da zip` fallisce: dipendenza mancante | Una versione vecchia dell'add-on dichiarava `script.module.requests`; dalla 0.21.2 non dichiara più nulla | Reinstalla lo zip della release corrente: non serve alcun modulo esterno |
| Nell'elenco degli add-on compare una seconda voce, **krstream installer** | La release 0.28.0 ha distribuito un installer separato temporaneo | Disinstallala una volta (Add-on → I miei add-on → krstream installer → Disinstalla) e installa l'attuale `krstream-installer.zip`. Da questa release lo zip installa krstream e nient'altro |
| `Installa da zip` fallisce, o Kodi dice che l'add-on è già installato | Lo stesso add-on è presente e Kodi deve sostituirne la cartella; su Windows ciò fallisce se Kodi o un altro programma tiene aperti i suoi file | Disinstalla prima krstream, riavvia Kodi, poi reinstalla lo zip. Controlla anche che la cartella `addons` di Kodi sia scrivibile (un Kodi sotto `C:\Program Files` richiede i diritti, l'installazione portabile no) e che antivirus o OneDrive non la blocchino |
| `deploy.sh` si ferma con `configuration error` | Una variabile obbligatoria manca, è troppo corta o è ancora l'esempio | Confronta il file dei segreti con `.env.example`; il messaggio nomina la variabile |
| `deploy.sh` non raggiunge l'unità dello stack | Mancano i diritti per `systemctl`, o il nome non è quello in `KRSTREAM_STACK_NAME` | Eseguilo con i diritti che l'host usa per quell'unità, o passa `--compose` |
| La riproduzione fallisce subito, la navigazione funziona | L'host dei media risponde ad alcune regioni e rifiuta la nostra, qualunque cosa il client invii | Lascia `KRSTREAM_MEDIA_ROUTER=auto`: la scala fornisce diretto, relay, un proxy provato e la VPN nel container. Un profilo in `<secrets>/vpn` rende disponibile l'ultimo gradino; vedi [Routing dei media](proxy-routing.md) |
| L'indirizzo risolto risponde `401` se lo incolli in un browser o in un player nudo | La risposta di `/v1/resolve` porta gli header che l'host dei media si aspetta, e viaggiano solo con il client che li ha chiesti | Riproduci attraverso l'add-on — applica gli header che il payload di resolve gli consegna — invece di incollare l'indirizzo nudo |
| Il pool in `/v1/health` è vuoto per un po' | Il ciclo di scoperta non è ancora partito, o nessun elenco è raggiungibile da questa rete | `python -m krstream --discover-once` sull'host; gli elenchi e le regole sono nella pagina [Routing dei media](proxy-routing.md) |
| Un proxy che sai funzionare non viene usato | È bannato, ritirato o in blacklist — una voce automatica fino alla scadenza del TTL, una dell'operatore finché è impostata | `/v1/stats` mostra pool, ban e blacklist; un indirizzo in blacklist torna candidato dopo il TTL (un giorno per default) |
| La riproduzione fallisce e il dettaglio del `502` dice `certificate has expired` | L'edge media presenta un certificato che questa macchina non accetta, deciso per singolo nodo d'uscita | `KRSTREAM_MEDIA_TLS_VERIFY=auto` (il default) ritenta quegli host senza verifica e li ricorda per sei ore; le tre modalità sono nella pagina [Routing dei media](proxy-routing.md) |
| Un indirizzo morto continua a tornare | il TTL è scaduto e la lista lo pubblica ancora, esattamente come progettato | Se dà fastidio mettilo in `KRSTREAM_PROXY_BLACKLIST`, o abbassa `KRSTREAM_PROXY_BLACKLIST_MINUTES` |
| `deploy.sh` avvisa che non sono arrivati elementi | Il primo polling è fallito o la sorgente è vuota | `/v1/health` e `/v1/stats` spiegano perché; il polling successivo segue la cadenza configurata |
| L'add-on non ha la schermata **Impostazioni**, o l'indirizzo del servizio non si può inserire | La 0.18.0 spediva `settings.xml` in una forma che Kodi 21 non legge: Kodi non caricava nessuna impostazione e a schermo non diceva nulla | Aggiorna l'add-on alla 0.18.1 o successiva (si aggiorna da solo all'avvio); con il log di debug attivo il sintomo di prima è `requested setting (backend_url) was not found` |
| `ImportError: cannot import name 'UTC'`, o un traceback prima del primo menu | Una versione precedente alla 0.21.4 importava `datetime.UTC`, che il Python incluso in Kodi su Windows non ha | Installa la release corrente dalla [pagina dell'add-on](install-addon.md): una versione che fallisce durante l'import non arriva mai al proprio aggiornatore, quindi la prima reinstallazione è manuale — le versioni successive si aggiornano di nuovo da sole |

## Verificare un deploy

`deploy.sh` è il percorso supportato e stampa cosa ha fatto. Per ripetere i suoi controlli a mano:

```sh
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/stats
docker compose run --rm --no-deps backend python -m krstream --poll-once
```

L'ultimo comando fa polling sincrono e stampa una riga JSON per adapter con `seen`, `new` e `updated`.
Eseguito due volte dentro la finestra di cache riporta `new: 0` e non inserisce nulla.

## La porta risponde sull'host ma non da un'altra macchina

Sintomo: sull'host `curl http://127.0.0.1:8787/web/login` risponde `200`, mentre un'altra macchina
sulla LAN o dietro una VPN va in timeout — anche se altri servizi dello stesso host rispondono.

La porta pubblicata è di Docker, quindi i pacchetti di un'altra macchina attraversano la catena
`FORWARD` dell'host e le regole per bridge che Docker scrive per il container. Un host che ha
ricreato il container molte volte, o che porta regole `FORWARD` scritte a mano per un'interfaccia
VPN, può finire con un insieme di regole in cui il container risponde ancora sulla porta pubblicata
in loopback mentre i pacchetti da altrove vengono scartati senza risposta. Nel backend nulla guarda
l'indirizzo sorgente: l'API rifiuta una chiamata anonima con `401` da qualunque indirizzo, e le
pagine web rispondono a chiunque.

Controlla l'host, non il codice:

```sh
iptables -S FORWARD | head            # una policy DROP è normale; cerca DOCKER-FORWARD e DOCKER-BRIDGE
docker inspect -f '{{json .NetworkSettings.Ports}}' krstream-backend
KRSTREAM_ENV_FILE=<secrets-file> ./scripts/deploy.sh
```

Ricreare il container reinstalla le regole del bridge, e quella è la soluzione. Se l'host esegue
anche una VPN, consenti esplicitamente la sua interfaccia (`-A FORWARD -i <vpn-interface> -j ACCEPT`)
invece di allargare la policy. Dopo un cambiamento del genere, il test che conta è quello dall'altra
macchina:

```sh
curl -i -m 8 http://<host>:<port>/web/login     # attesi 200 e il modulo di accesso
```

## L'interfaccia web non si apre da un altro dispositivo

`/web/login` è l'unica pagina che risponde senza sessione; `/web` rimanda lì e `/v1/*` chiede una
credenziale. Quindi una richiesta che raggiunge il servizio riceve sempre una risposta — il modulo di
accesso o un `401` — mai un timeout del browser. Prova il percorso dal dispositivo che non si apre:

```sh
curl -i -m 8 http://<address>:<port>/web/login
```

- `200` con il modulo di accesso: il servizio è raggiungibile, quindi l'indirizzo digitato nel browser non era quello instradabile da quel dispositivo.
- `401` su `/v1/health` mentre `/web/login` risponde `200`: corretto, l'API rifiuta per progetto le chiamate anonime.
- Timeout o *connection refused*: l'indirizzo non è instradato da quel dispositivo; nel backend non c'è nulla da cambiare.

Quale indirizzo digitare dipende dal percorso, e la pagina di accesso mostra quello realmente usato:

| Sei | Digita |
| --- | --- |
| sullo stesso host | `http://127.0.0.1:<port>` |
| sulla LAN | l'indirizzo LAN dell'host, `http://<lan-ip>:<port>` |
| attraverso una VPN | l'indirizzo che la VPN dà all'host — quello del tunnel, non quello LAN, salvo che la VPN instradi la subnet LAN |
| attraverso un reverse proxy | il nome pubblico servito dal proxy, es. `https://krstream.example.org` |

Una VPN a tunnel completo che non trasporta la subnet LAN è la ragione abituale per cui un indirizzo
LAN smette di rispondere mentre il box è acceso: usa l'indirizzo del tunnel, o aggiungi la subnet LAN
agli `AllowedIPs` del profilo. L'indirizzo che apre `/web/login` è quello da incollare nell'add-on.

Dietro un reverse proxy conserva l'`Host` originale (`ProxyPreserveHost On`, `proxy_set_header Host
$host`) e invia `X-Forwarded-Proto`; se il proxy riscrive `Host`, fissa `KRSTREAM_PUBLIC_URL`
all'indirizzo pubblico così la dashboard distribuisce quello giusto. Il file compose pubblica la
porta su ogni interfaccia, quindi un problema di raggiungibilità solo in VPN è di instradamento, non
del servizio.

Esporre il backend su internet è una decisione dell'operatore: l'API rifiuta le chiamate anonime, ma
l'interfaccia web e tutti gli account stanno dietro quell'unica porta. Tienila chiusa sul router
finché non ti serve aperta.

## La riproduzione fallisce subito mentre la navigazione funziona

Navigazione e riproduzione ricevono risposta da posti diversi. L'host dell'elenco risponde a questa
rete; l'host dei media risponde ad alcune regioni e ne rifiuta altre, e header, user agent, cookie, forma
TLS e persino gli header esatti che il player della sorgente stessa invia non cambiano nulla (la matrice
delle uscite e un rifiuto di esempio sono nel
[report dello spike dotoritv](spike-dotoritv.md#risposto-da-una-rete-consentita-2026-11-30)). Il
meccanismo non è il DNS: ogni resolver dà le stesse risposte, quindi la decisione la prende l'host dei
media, guardando l'indirizzo di chi chiede.

La soluzione non sta nel player. Ogni gradino della scala vive nel backend (§9.2b): l'add-on consegna a
Kodi un solo URL e, quando non è l'indirizzo della sorgente, è un sotto-percorso relay
(`/v1/relay/{token}`) che il nostro backend recupera — direttamente, attraverso un proxy di terze parti
o attraverso la VPN nel container. L'add-on non esegue proxy, non scrive mai le impostazioni globali del
proxy di Kodi e non imposta `http_proxy`: un proxy rimasto lato client è un'impostazione di Kodi da
pulire, non di krstream.

`POST /v1/resolve` risponde un elenco ordinato di metodi; si usa il primo che può funzionare e il log lo
nomina:

```
[krstream <versione>] resolve ok for dotoritv (a497782) relay subs=0
```

`direct`, `relay`, `relay-proxy` e `relay-vpn` sono tutti esiti normali. Se un gradino non riesce a
uscire dal box il motore escala: una prima rotta rotta non è un fallimento, è la riga successiva
dell'elenco. Lascia il router sul suo default (`KRSTREAM_MEDIA_ROUTER=auto`);
`KRSTREAM_MEDIA_PROXY_URL` è un candidato per il pool del backend, mai qualcosa che si dice al player,
e il gradino VPN richiede un profilo nella cartella dei segreti (`<secrets>/vpn`,
`KRSTREAM_VPN_DIR`). Qui niente viene servito da una cache: se nessun gradino porta lo stream, la
riproduzione fallisce, e lo dice forte.

Quando il log dice

```
[krstream <versione>] route stopped after playing: relay
```

la rotta era in uso ed è morta sotto al player: l'add-on ha chiesto al servizio la via successiva e
l'ha passata, quindi non c'è nulla da fare. Un messaggio compare solo quando ogni via ha fallito, e
nomina quelle provate.

Una rotta che Kodi non è riuscito ad aprire del tutto — il player non compare mai e il log mostra un
`Failed with code` all'apertura — viene sostituita allo stesso modo, in circa venti secondi, senza
popup. Il servizio guarda l'elenco dei player di Kodi: dopo un'apertura fallita l'oggetto player
resta vivo e continua a dire velocità 0, indistinguibile da una pausa, quindi è l'elenco, non la
velocità, a testimoniare che non arriverà nulla.

## I titoli coreani appaiono come rettangoli vuoti

Kodi disegna le etichette con il font della skin, e `NotoSans-Regular.ttf` di Estuary non ha i glifi
Hangul; il language pack coreano aggiunge traduzioni, non un font. L'add-on non può aggirarlo, e
neanche Kodi 21 ha un fallback per singolo carattere: il font usato da un'etichetta deve coprire ogni
carattere che contiene.

Estuary offre già un fontset per i testi non latini: scegli quello che nell'interfaccia si chiama
**Basato su Arial** e riavvia Kodi. Punta al font full-Unicode che Kodi distribuisce, che disegna gli
Hangul e tutta la punteggiatura latina del font predefinito, separatori delle etichette della skin
compresi. Il percorso è **Impostazioni → Interfaccia → Skin → Caratteri**.

`scripts/kodi-skin-font.sh` fa la stessa selezione tramite il JSON-RPC di Kodi, così puoi applicarla
senza telecomando; eseguilo direttamente sulla macchina Kodi (su LibreELEC solo `/storage` è
scrivibile):

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-skin-font.sh
sh kodi-skin-font.sh --restart
```

Le credenziali JSON-RPC vengono lette sulla macchina al momento dell'esecuzione: non sono mai stampate
né committate. Rieseguire lo script è sicuro; se una configurazione precedente ha lasciato una copia
utente della skin in `<kodi-home>/addons/skin.estuary`, `--remove-legacy-skin-copy` la elimina e la
macchina torna alla skin integrata più questa impostazione.

Non puntare la skin a un font solo Hangul: il coreano inizia a rendersi e la punteggiatura si rompe
dall'altra parte, perché la riga di ordinamento separa i campi con `∙` (U+2219) e la build Noto Sans
KR non lo contiene, quindi il rettangolo vuoto si sposta semplicemente accanto a "Ordina per". Se
installi un font tuo, deve essere **TrueType (`.ttf`)** — Kodi 21 apre un `.otf` senza errori nei log e
poi non disegna più nulla — e una build **Regular statica (400)**, perché un font variabile viene
disegnato alla sua istanza di default, che per Noto Sans KR è Thin, e tutta l'interfaccia viene
sottilissima.

## Note per adapter

**Sorgente dotoritv.** Elenco, ricerca e feed novità funzionano. Un resolve può fallire perché l'host
media rifiuta la nostra rete su ogni percorso sotto il suo prefisso media: è una proprietà della sorgente
da questa rete, non un bug del resolver. Le prove sono nel [report dello spike](spike-dotoritv.md).
Le opzioni sono un'altra rete, oppure trattare questo adapter come solo elenco.

**Viki.** Browse, ricerca e feed novità funzionano dall'API; i suoi stream sono protetti (FairPlay su HLS,
PlayReady e Widevine su DASH) e la licenza viene rilasciata solo al client app firmato del provider,
quindi un elemento protetto risponde nominando la protezione e l'add-on mostra il messaggio previsto
"solo da sfogliare". L'identificativo client viene acquisito a runtime dal client web pubblico del
provider e validato con una richiesta firmata, messo in cache in SQLite con TTL; se `/v1/health`
riporta la corsia degradata, nessun file dell'operatore va modificato — la corsia si riapprovvigiona
da sola senza deploy.

**Kiwidisk.** Attivo. Il suo catalogo live — categorie, browse, ricerca, sinossi e URL della locandina
della sorgente — viene interrogato dalla sorgente pubblica. La riproduzione è bloccata dalla
sorgente stessa: il controllo anonimo del player risponde login richiesto e un indirizzo media viene
rilasciato solo in una sessione autenticata a pagamento, quindi `POST /v1/resolve` risponde 501
nominando quel blocco login/a pagamento. È il report onesto richiesto da §0B.4/§18, non un bug; le
credenziali dell'account, se un operatore ha un account a pagamento, vivono solo nel segreto
sull'host (`KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD`, mode 600).

## Quando segnali un problema

Includi: l'output di `/v1/health`, l'adapter coinvolto, l'endpoint e il codice di stato esatti, e le righe
di log oscurate attorno al guasto. Non incollare mai credenziali, cookie, hostname o indirizzi LAN in una issue.
