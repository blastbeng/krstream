# Risoluzione dei problemi

Language: [English](../en/troubleshooting.md) · [한국어](../ko/troubleshooting.md) · [Italiano](troubleshooting.md)

Parti dal backend: se `/v1/health` non è verde, nulla in Kodi può funzionare.

```sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

| Sintomo | Causa probabile | Cosa fare |
| --- | --- | --- |
| Connessione rifiutata / timeout | Container non attivo, o porta non pubblicata sulla LAN | `docker compose ps`, stato dell'unità dello stack, mappatura delle porte nel compose |
| `401` su ogni chiamata `/v1` tranne health | Token assente o diverso da `KRSTREAM_API_TOKEN` | Invia `Authorization: Bearer <token>`; correggi l'impostazione dell'add-on o il file dei segreti |
| L'health è `status: degraded` | Almeno un adapter ha un `last_error` o un breaker aperto | Leggi il `last_error` oscurato: stato HTTP, errore di rete o di parsing. Un errore di parsing richiede di correggere l'adapter, non i dati. L'API continua a servire l'ultimo catalogo buono |
| `last_poll` vecchio di ore | Ciclo di polling non schedulato, o processo riavviato di continuo | `docker compose logs --tail=100`; cerca errori di avvio come un token mancante |
| Breaker `open` | Fallimenti ripetuti verso un host | Nulla da fare: dopo il cooldown passa a half-open e si chiude al primo successo. Se resta aperto, l'host ti sta bloccando |
| `/v1/resolve` risponde `503` con `Retry-After` | Il circuit breaker per host è aperto | Attendi il cooldown e riprova la riproduzione. Il servizio non consegna un URL che non riesce ad aggiornare |
| `/v1/new?since=` risponde `422` | Il cursore non è ISO-8601, o un `+` letterale in `+00:00` è stato decodificato come spazio | Fai la percent-encoding del cursore (`--data-urlencode` in curl), o invialo senza offset come `...Z` |
| `/v1/new` vuoto | Database vuoto, o nessuna novità dopo il cursore | `/v1/stats` per il numero di righe; il cursore del feed si può azzerare nelle impostazioni dell'add-on |
| `/v1/new` restituisce cose vecchie | Cursore azzerato o database ricreato | Controlla il volume: i dati devono sopravvivere a un riavvio dello stack |
| `/v1/resolve` restituisce errore | Sorgente che rifiuta, o host media che blocca la nostra rete | Vedi la sezione per adapter qui sotto |
| La riproduzione parte e si ferma | L'URL risolto è scaduto prima che il player lo usasse | Tieni breve la cache di resolve; l'add-on risolve a ogni riproduzione |
| La riproduzione si ferma subito su un flusso DRM | `inputstream.adaptive` è disabilitato, o sul box non c'è nessun CDM Widevine | Abilita l'add-on inputstream e lascia che `inputstreamhelper` scarichi il CDM; il backend passa il manifest e l'indirizzo della licenza e non proxya mai il DRM |
| Quadratini invece del coreano in Kodi | Un font pack ha sostituito il font predefinito | Ripristina il font predefinito di Kodi, o installa Noto con copertura Hangul |
| `Installa da zip` fallisce: dipendenza mancante | `script.module.requests` non installato | Installa prima quel modulo, poi lo zip dell'add-on |
| `deploy.sh` si ferma con `configuration error` | Una variabile obbligatoria manca, è troppo corta o è ancora l'esempio | Confronta il file dei segreti con `.env.example`; il messaggio nomina la variabile |
| `deploy.sh` non raggiunge l'unità dello stack | Mancano i diritti per `systemctl`, o il nome non è quello in `KRSTREAM_STACK_NAME` | Eseguilo con i diritti che l'host usa per quell'unità, o passa `--compose` |
| La riproduzione fallisce subito, la navigazione funziona | L'host dei media risponde ad alcune regioni e rifiuta la nostra, qualunque cosa il client invii | Imposta `KRSTREAM_MEDIA_PROXY_URL` + `KRSTREAM_MEDIA_PROXY_SOURCES` così i media passano dal servizio |
| L'indirizzo risolto risponde `401` se lo incolli in un browser o in un player nudo | Su una corsia proxy, l'indirizzo di `/v1/resolve` è l'indirizzo `/v1` del servizio stesso, dietro lo stesso token condiviso dell'API | Riproduci attraverso l'add-on — manda gli header che il payload di resolve gli consegna, `Authorization` incluso — oppure prova tu con `Authorization: Bearer <token>` |
| Il pool in `/v1/health` è vuoto per un po' | Il ciclo di scoperta non è ancora partito, o nessun elenco è raggiungibile da questa rete | `python -m krstream --discover-once` sull'host; gli elenchi e le regole sono nella pagina [Routing dei media e pool di proxy](proxy-routing.md) |
| Un proxy che sai funzionare non viene usato | È bannato, ritirato o in blacklist — una voce automatica fino alla scadenza del TTL, una dell'operatore finché è impostata | `/v1/stats` mostra pool, ban e blacklist; un indirizzo in blacklist torna candidato dopo il TTL (un giorno per default) |
| La riproduzione fallisce e il dettaglio del `502` dice `certificate has expired` | L'edge media presenta un certificato che questa macchina non accetta, deciso per singolo nodo d'uscita | `KRSTREAM_MEDIA_TLS_VERIFY=auto` (il default) ritenta quegli host senza verifica e li ricorda per sei ore; le tre modalità sono nella pagina [Routing dei media e pool di proxy](proxy-routing.md) |
| Un indirizzo morto continua a tornare | il TTL è scaduto e la lista lo pubblica ancora, esattamente come progettato | Se dà fastidio mettilo in `KRSTREAM_PROXY_BLACKLIST`, o abbassa `KRSTREAM_PROXY_BLACKLIST_MINUTES` |
| `deploy.sh` avvisa che non sono arrivati elementi | Il primo polling è fallito o la sorgente è vuota | `/v1/health` e `/v1/stats` spiegano perché; il polling successivo segue la cadenza configurata |
| L'add-on non ha la schermata **Impostazioni**, o l'indirizzo del servizio non si può inserire | La 0.18.0 spediva `settings.xml` in una forma che Kodi 21 non legge: Kodi non caricava nessuna impostazione e a schermo non diceva nulla | Aggiorna l'add-on alla 0.18.1 o successiva (si aggiorna da solo all'avvio); con il log di debug attivo il sintomo di prima è `requested setting (backend_url) was not found` |

## Verificare un deploy

`deploy.sh` è il percorso supportato e stampa cosa ha fatto. Per ripetere i suoi controlli a mano:

```sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
curl -s -H "Authorization: Bearer $TOKEN" http://<host>:<port>/v1/stats
docker compose run --rm --no-deps backend python -m krstream --poll-once
```

L'ultimo comando fa polling sincrono e stampa una riga JSON per adapter con `seen`, `new` e `updated`.
Eseguito due volte dentro la finestra di cache riporta `new: 0` e non inserisce nulla.

## La riproduzione fallisce subito mentre la navigazione funziona

Navigazione e riproduzione ricevono risposta da posti diversi. L'host dell'elenco risponde a questa
rete; l'host dei media risponde ad alcune regioni e ne rifiuta altre, e header, user agent, cookie, forma
TLS e persino gli header esatti che il player della sorgente stessa invia non cambiano nulla (la matrice
è in [`fixtures/dotoritv/2026-11-29/media-geo-matrix.txt`](https://github.com/blastbeng/krstream/blob/main/fixtures/dotoritv/2026-11-29/media-geo-matrix.txt),
e un rifiuto ha l'aspetto di [`edge-denied.txt`](https://github.com/blastbeng/krstream/blob/main/fixtures/dotoritv/2026-11-29/edge-denied.txt)). Il
meccanismo non è il DNS: ogni resolver dà le stesse risposte, quindi la decisione la prende l'host dei
media, guardando l'indirizzo di chi chiede.

La soluzione è dunque far arrivare la richiesta da un posto cui l'host dei media risponde. Metti un proxy
nel pool del servizio e nomina la corsia (o lascia che il router trovi e verifichi le rotte del pool),
poi riavvia:

```sh
KRSTREAM_MEDIA_PROXY_SOURCES=dotoritv
KRSTREAM_MEDIA_ROUTER=auto
```

`POST /v1/resolve` risponde allora con l'indirizzo della sorgente più il `proxy` che il player deve usare
(`"via": "proxy:sticky"`), e l'add-on prende in prestito quella rotta per il click. Kodi usa due stack di
rete per un solo flusso, quindi l'add-on scrive la rotta sia nelle impostazioni globali del proxy di Kodi
sia in `http_proxy` per il player; entrambe vengono restituite al successivo avvio dell'add-on.

Il sintomo del player che non riceve la rotta è in `kodi.log`:

```
[krstream 0.21.0] resolve ok for dotoritv (a497782) proxy:sticky
error <general>: OpenDemuxStream - Error creating demuxer
```

Quella coppia significa che la playlist è tornata attraverso la rotta e i media no: il player non aveva
un proxy. Controlla che l'add-on sia 0.21.0 o più recente (le versioni precedenti prendevano in prestito
solo le impostazioni di Kodi, che ffmpeg ignora), che l'impostazione `use_proxy` dell'add-on sia attiva e
che nel log ci sia la riga `proxy handed to the player: <host>:<port>`. Qui niente viene servito da una
cache: se la rotta non è in una regione cui viene risposto, la riproduzione fallisce, e lo dice forte.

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

**Viki.** Solo browse, ricerca e feed novità; la riproduzione non è implementata per scelta e un resolve
su questa corsia risponde 501. Se l'API inizia a rispondere `invalid app`, l'id client pubblico
incorporato nell'adapter è stato ruotato a monte: aggiornalo lì, come spiega
[Configurazione](configuration.md): è un id client pubblico, non un segreto, e non vive nel file dei
segreti.

**Kiwidisk.** Parcheggiato. Aspettati `disabled` nell'health finché un operatore non paga un tier e lo stub
non viene implementato: non è un bug.

## Quando segnali un problema

Includi: l'output di `/v1/health`, l'adapter coinvolto, l'endpoint e il codice di stato esatti, e le righe
di log oscurate attorno al guasto. Non incollare mai token, cookie, hostname o indirizzi LAN in una issue.
