# Instradamento dei media, relay e scala di uscita

Language: [English](../en/proxy-routing.md) · [한국어](../ko/proxy-routing.md) · [Italiano](proxy-routing.md)

Sfogliare una sorgente e riprodurla sono due reti diverse. Il catalogo e la pagina del player
rispondono a questa rete; un edge dei media può decidere, in base alla regione da cui arriva la
richiesta, di non servirla. Quel rifiuto non è un difetto dell'add-on né un problema di accesso: lo
stesso indirizzo, chiesto attraverso una rotta con uscita in una regione che risponde, restituisce la
playlist (le prove sono in `docs/en/spike-dotoritv.md`).

## Il backend è una directory e un relay

Il servizio indicizza contenuti pubblici e, quando uno stream non riesce a raggiungere il player dalla
rete del player, fabbrica un percorso. Può incanalare lui stesso i byte (player → backend → proxy o
uscita VPN → sorgente), oppure consegnare al player un indirizzo di terze parti quando è la rotta
funzionante più economica.

Cosa non fa mai:

- non memorizza media — nessun file, cache, segmento, registrazione o object storage;
- non transcodifica, non rimuxa e non riconfeziona nulla;
- non decifra: per un elemento DRM consegna manifest, indirizzo della licenza e keysystem, e
  `inputstream.adaptive` di Kodi fa lo scambio sul client;
- non trasporta immagini: una locandina è l'URL della sorgente, passato intatto.

I byte che passano dal servizio viaggiano in memoria a blocchi limitati e vengono dimenticati; un
client che si disconnette interrompe la richiesta a monte. Gli stream DRM e non DRM seguono lo stesso
percorso — un metodo DRM differisce solo per il blocco `drm`.

## La scala

`POST /v1/resolve` risponde con un **elenco ordinato di modi di riproduzione** (`methods`). L'add-on
riproduce il primo e chiede il successivo quando fallisce. La scala sale:

1. **diretto** — l'indirizzo della sorgente, esattamente come pubblicato;
2. **diretto con metadati** — Referer, user agent, cookie o token richiesti dallo stream;
3. **relay** — il player chiede `/v1/relay/<token>` e il backend raggiunge la sorgente dalla propria
   uscita;
4. **relay attraverso un proxy di terze parti** — il backend passa da un indirizzo provato dal pool;
5. **relay attraverso la VPN nel container** — il backend passa da un tunnel che avvia lui stesso.
   Un'uscita VPN risponde in certi paesi ed è rifiutata in altri, quindi il gradino non è un solo
   endpoint: ogni endpoint classificato dal pool è un modo di riproduzione a sé, con il paese da
   cui esce, e il player li percorre nell'ordine del pool. Un endpoint UDP è lasciato al suo handshake
   invece di essere rifiutato da una sonda TCP, un tunnel conta solo quando il client lo dichiara
   pronto e un'opzione spinta che il client registra come errore non è trattata come fatale, un'uscita
   appena fallita scende in classifica per un po', e la prima richiesta attraverso un tunnel riceve
   un budget più lungo di un proxy prima di essere dichiarata morta. Un tentativo fallito ferma il
   client che ha avviato e rimuove il profilo temporaneo;
6. **trasporti alternativi offerti dalla sorgente** — un altro flavour di manifest (HLS/DASH),
   un'altra resa, un altro host mirror o endpoint player, IPv6, un altro nome TLS legittimo. La
   sorgente li dichiara sullo stream risolto e la scala offre ciascuno come candidato relay/diretto
   dopo il gradino VPN, nell'ordine della sorgente, con un solo percorso di codice senza rami DRM,
   senza proxy fisso e senza flag per sorgente; un'alternativa fallita viene riportata con la sua
   etichetta stabile e saltata la volta dopo. La rotta concatenata VPN più proxy resta un passo di
   roadmap aperto;
7. **un'altra sorgente** — lo stesso titolo su un'altra sorgente abilitata. Quando i gradini di una
   sorgente sono esauriti, il servizio risponde allo stesso clic con l'episodio corrispondente di una
   sorgente che porta la serie (stesso numero di episodio, altrimenti lo stesso giorno di uscita,
   altrimenti il più recente di quella serie), riprodotto dalla scala di quella sorgente. La risposta
   nomina la sorgente che riproduce, l'add-on dice «riproduzione da …», e un clic già salvato non
   torna mai alla sorgente che ha fallito.

Un host che ha rifiutato una richiesta diretta non riceve più il diretto per un po'; un indirizzo che
il player ha dichiarato morto viene saltato per indirizzo, non solo per l'etichetta che portava.

**Un clic ha una profondità.** Il pool contiene centinaia di indirizzi, e un host che li rifiuta tutti
risponde al successivo con lo stesso `403` altrettanto in fretta: passare al player un indirizzo fresco
all'infinito è una risposta ripetuta, non un'escalation, e impediva di raggiungere mai l'ultimo gradino.
Un singolo clic riceve quindi al massimo sedici rotte distinte (`KRSTREAM_LADDER_DEPTH`, `0` per nessun
limite). La profondità conta le rotte distinte già dichiarate morte per quell'elemento, così una rotta
ripetuta dal player non la consuma due volte; oltre quella soglia il servizio chiede la sorgente
successiva per lo stesso titolo e, quando non c'è, risponde con la traccia di ciò che è stato provato.
La profondità appartiene al clic e alla breve finestra di memoria delle rotte, non al pool: un clic
successivo riparte dalla scala intera.

## Com'è fatto un metodo

```json
{
  "source": "dotoritv",
  "id": "a497548",
  "methods": [
    {"kind": "direct", "url": "https://media.example.invalid/playlist.m3u8", "headers": {"Referer": "https://source.example.invalid/"}, "via": "direct"},
    {"kind": "relay", "url": "https://krstream.example.org/v1/relay/TOKEN", "relay_token": "TOKEN", "relay_base": "https://krstream.example.org/v1/relay/TOKEN", "via": "relay"},
    {"kind": "relay-proxy", "url": "https://krstream.example.org/v1/relay/TOKEN2", "relay_token": "TOKEN2", "via": "relay-proxy:pool 203.0.113.7:8080"},
    {"kind": "relay-vpn", "url": "https://krstream.example.org/v1/relay/TOKEN3", "relay_token": "TOKEN3", "via": "relay-vpn:US:1a2b3c4d", "egress": {"country": "US", "asn": null}},
    {"kind": "relay-vpn", "url": "https://krstream.example.org/v1/relay/TOKEN4", "relay_token": "TOKEN4", "via": "relay-vpn:JP:5e6f7a8b", "egress": {"country": "JP", "asn": null}}
  ],
  "subtitles": [],
  "trace": {"attempts": []}
}
```

`trace.attempts` elenca, in ordine, i modi che il player ha già dichiarato morti per questo clic —
il gradino a cui apparteneva ciascuno e, per un tunnel, il paese d'uscita — senza alcun indirizzo di
rotta. Su un clic nuovo è vuoto e cresce a ogni `/v1/playback/failed`.

Il token di un metodo relay è una capability: a breve scadenza, legata a un elemento, un metodo e un
client, oscurata nei log, rifiutata se scaduta, riusata, estranea o assente. Una richiesta che usa un
token vivo ne sposta la scadenza in avanti, così uno stream più lungo della finestra del mint continua
a suonare; un token inattivo scade come prima. Il relay è l'unico
endpoint il cui corpo di risposta è media. Supporta le richieste range, riscrive ogni riferimento del
manifest — variante, segmento, chiave, mappa di inizializzazione, sottotitolo e indirizzo della licenza
DRM — verso un sotto-percorso del relay e trasmette i byte senza scriverne alcuno su disco.

L'add-on non esegue proxy né VPN di alcun tipo: ogni rotta non diretta è un sotto-percorso del relay,
così un host bloccato dei segmenti e un host bloccato del manifest si raggiungono allo stesso modo.

## Limiti di risorsa

Il box è piccolo, quindi il relay è limitato: stream simultanei totali (6 per impostazione predefinita),
per client (4) e per host a monte (4). Il valore per client non è una coda: un lettore HLS apre
legittimamente la variante e più segmenti insieme, e un limite più basso rifiuta le sue stesse letture. Uno stream oltre il limite riceve un rifiuto immediato che il
client trasforma in «metodo successivo», mai un'attesa senza fine. Nessun buffering su disco, nessuna
cache dei media, nessun pre-fetch.

## Il pool di proxy

Con `KRSTREAM_MEDIA_ROUTER=auto` il servizio legge liste pubbliche di proxy a intervalli, verifica i
candidati attraverso un endpoint neutro che rivela il paese di uscita, tiene ciò che risponde e
bandisce, mette in blacklist e infine elimina ciò che non risponde. Il pool è mondiale: l'uscita
coreana è un candidato fra tanti. La classifica è empirica e per (host della sorgente, protocollo):
prima un proxy che ha già servito quell'host, poi uno il cui paese/ASN ha risposto, poi latenza e
carico.

Una prova non è una promessa. Un indirizzo gratuito smette di rispondere senza mai fallire da noi,
quindi un candidato il cui ultimo successo è più vecchio di `KRSTREAM_PROXY_REVERIFY_HOURS` (sei ore
per impostazione predefinita) viene ricontrollato — dal più vecchio, dentro il lotto che un ciclo ha
già deciso di pagare — e un indirizzo che ha smesso di rispondere torna sul percorso
ban/ritiro/eliminazione invece di conservare il premio di un successo che nessuno vede più. La stessa
finestra vale per il pool VPN qui sotto: un pool pieno dei successi di ieri non deve diventare una
corsia che non avvia più alcun tunnel.

Ogni candidato viene contattato dal servizio stesso, nel protocollo che la sua lista pubblica — HTTP
CONNECT, SOCKS4/4a o SOCKS5 — perché un pool gratuito parla in gran parte SOCKS e un indirizzo
contattato col protocollo sbagliato non risponde nulla. Al player non viene mai chiesto di eseguirne
uno: una rotta SOCKS la consuma il relay dentro il container, e al player si può consegnare solo un
proxy HTTP semplice.

`KRSTREAM_MEDIA_PROXY_URL` aggiunge un proxy dell'operatore come candidato; non è mai una scorciatoia
che salta la scala, e non esiste alcun interruttore di instradamento per sorgente. Quale sorgente
richieda una rotta lo decidono le prove.

Ogni esito viene ricordato. Un successo rende quel proxy la rotta fissa per quell'host e migliora il
punteggio; un fallimento pesa contro, per host e globalmente, e toglie il posto di rotta fissa finché
quel proxy non riesce di nuovo per quell'host — una prova che il nostro stesso fetch ha appena smentito
non è una prova da consegnare per prima. Un `2xx` è un successo solo quando il corpo è media: un
indirizzo che risponde con una pagina HTML o JSON, o con pochi byte di testo semplice per un `.ts` o
`.mp4` (l'"OK" di un proxy che termina il TLS da sé), è una rotta fallita — non diventa la rotta fissa
per quell'host e il relay chiede la rotta successiva. Nessuno risponde → la richiesta di resolve lo
dice, con la traccia di ciò che è stato provato, invece di servire una pagina memorizzata.

## La VPN nel container

L'immagine include i client WireGuard e OpenVPN, e il backend li avvia e li ferma da sé. I profili sono
dell'operatore, dal segreto sull'host (`<secrets>/vpn`, oppure `KRSTREAM_VPN_DIR`), modo 600; nessun
endpoint, chiave o profilo viene mai committato o registrato. Senza profilo il gradino si dichiara
degradato e la scala ha semplicemente un modo in meno.

Il pool accanto viene riempito a runtime, esattamente come le liste di proxy qui sopra: un ciclo
programmato legge i cataloghi pubblici di endpoint gratuiti, decodifica il profilo client che ciascun
catalogo serve a un browser, e conserva solo le righe che si dialano senza account — una riga che
chiede un login resta alla corsia dell'operatore. Il profilo scoperto viene scritto nella directory
del container soltanto per il tempo della dialata, poi rimosso; restano come righe dello stesso
database l'endpoint, il suo paese e ciò che il servizio ha dimostrato, con TTL, provenienza e ultimo
controllo. Un endpoint è *funzionante* solo dopo che i nostri contenuti sono passati da lì, e la
registrazione avviene per host; la classifica è l'unica regola del pool: prima ciò che è stato provato
per questo host, poi un paese dove l'host risponde, poi il più veloce e meno caricato. I profili
dell'operatore sono dialati sempre prima di un endpoint scoperto, e il ciclo smonta il tunnel prima di
terminare. Al momento del click l'uscita si sceglie per l'host di cui si tratta, e ogni endpoint classificato
è nominato come un modo di riproduzione a sé: la risposta porta come dato il paese da cui esce,
mai l'indirizzo, e l'etichetta è il paese più un digest, che è ciò che il player rimanda quando
un modo non riproduce. Il relay diala esattamente l'endpoint che la sua capability ha nominato:
un tunnel di un altro paese cambierebbe in silenzio la rotta promessa al client. Ciò che ogni
fetch nel tunnel ha insegnato resta per (endpoint, host): i byte arrivati provano l'endpoint per
quell'host, e un rifiuto è la stessa lezione di una dialata morta, quindi la risposta successiva
classifica prima un altro paese. Un tunnel rimasto da un click precedente non vale mai come l'uscita
nominata da una grant: il relay diala l'endpoint che la sua risposta ha promesso, e solo una grant
che non ne ha nominato nessuno (un profilo dell'operatore, o un tunnel già in piedi quando nulla
poteva essere classificato) usa quello che c'è. Un profilo dell'operatore non viene mai messo in
discussione.

Il pool conserva i paesi, non solo i più vicini: quando è pieno, un endpoint di un paese che non ha
ancora sostituisce il peggiore del paese più rappresentato — un pool limitato dalla distanza sarebbe
un pool di una sola regione, e un host che rifiuta quella regione non avrebbe alcun gradino. Solo un
endpoint già provato per uno dei nostri host non viene mai sostituito.

Il tunnel è isolato per costruzione:

- vive nel namespace di rete del container — nessuna interfaccia, rotta, resolver, regola firewall o
  altro servizio dell'host viene toccato;
- non sostituisce la rotta predefinita: una tabella di routing dedicata più una regola `fwmark`
  trasportano solo i socket che il relay marca, così le richieste dirette e il listener in ingresso
  mantengono il percorso normale;
- quando il tunnel è giù, una richiesta marcata viene rifiutata invece di uscire dal nostro indirizzo —
  il kill-switch è un rifiuto, mai una fuga silenziosa;
- fermare il container elimina la regola e l'interfaccia create; nient'altro cambia.

Il container riceve esattamente `cap_add: NET_ADMIN` e `/dev/net/tun`: nessuna modalità privilegiata,
nessuna rete host, nessun PID host.

## Quando una rotta muore sotto il player

Una rotta può portare il manifest e poi esaurirsi. Il servizio dell'add-on segue la riproduzione —
posizione, distanza dalla fine, byte al secondo — e quando una rotta smette di portare lo stream
segnala `POST /v1/playback/failed` con il metodo provato. Il backend conta quella rotta contro il pool,
la ricorda per l'elemento e risponde con il modo successivo: nessun avviso, nessun dialogo di riprova.

Solo quando la scala è esaurita appare un messaggio, che nomina ciò che è stato provato. Uno stop
arrivato senza fine è una decisione dell'utente: non si riavvia nulla e non appare alcun dialogo.

## Cosa può osservare l'operatore

`/v1/health` e `/v1/stats` riportano, solo come contatori: quanti slot relay sono in uso e quanti byte
sono passati, la dimensione del pool per paese, bandi e blacklist, lo stato del tunnel (su/giù e il
tipo di client) e la memoria delle rotte per host. Non riportano mai un token, un indirizzo proxy, un
endpoint VPN o un profilo.

Quando un click non trova più nulla, la scala esaurita lascia una diagnosi invece di sparire: `/v1/stats`
espone un blocco `exhausted` con quanti click si sono esauriti, un contatore per ogni gradino provato e
l'ultimo — sorgente, elemento, host del media, quanti modi sono stati provati, i gradini a cui
appartenevano e la risposta della sorgente stessa (un 403, un timeout, un'origine sospesa). Il log del
backend scrive la stessa riga una volta per ogni click esaurito. Un gradino è una classe (`direct`,
`relay`, `relay-proxy:pool`, `relay-vpn:KR`), mai un indirizzo, e un token non compare mai. Il rifiuto
restituito al client segue la stessa regola: quando nulla può portare l'elemento nomina la risposta
della sorgente con ogni indirizzo di rotta sostituito da `<route>`.
