# Tutorial: la riproduzione attraverso il servizio

Language: [English](../en/tutorials-playback-through-the-service.md) · [한국어](../ko/tutorials-playback-through-the-service.md) · [Italiano](tutorials-playback-through-the-service.md)

Di solito la riproduzione è diretta: premi play, l'add-on passa al player un indirizzo, e il player si
prende lo stream da sé. Questo tutorial parla dei casi in cui non è così, in parole povere: cos'è il
proxy media, quali corsie ne hanno bisogno su questa rete, e cosa cambi davvero. Il riferimento completo
è in [Routing dei media e pool di proxy](../it/proxy-routing.md).

## Perché alcuni stream hanno bisogno di un tramite

Navigazione e riproduzione rispondono da posti diversi. Le pagine di elenco di una sorgente possono
essere perfette con la tua rete, mentre il suo edge media — l'host che serve davvero il video — risponde
solo ad alcune regioni e rifiuta la tua, qualunque cosa il client mandi. Header, user agent, cookie e
forma TLS non cambiano nulla, e il DNS è identico per ogni macchina della LAN: la decisione si prende
all'host media, sull'indirizzo di chi chiede.

Quindi la soluzione non è discutere con l'host media: è far partire la richiesta da un posto a cui
l'host risponde, cioè da un proxy che funziona, e lasciare che il servizio porti lo stream fino al tuo
player. Nulla è in cache e nulla è cotto alla build: la risoluzione avviene al click, come sempre.

## Cosa cambi

Due impostazioni, entrambe sull'host del backend, mai in un file committato — questo progetto non
committa hostname:

| Variabile | Cos'è |
| --- | --- |
| `KRSTREAM_MEDIA_PROXY_URL` | l'indirizzo del proxy, un proxy `http(s)`, sul tuo host |
| `KRSTREAM_MEDIA_PROXY_SOURCES` | quali corsie abilitate hanno il media portato da lì; `all` le copre tutte |

Solo stream diretti. Il DRM è l'eccezione di progetto: per un titolo DRM il backend consegna
all'add-on manifest e URL della licence, `inputstream.adaptive` dentro Kodi fa il lavoro Widevine, e lo
stream non passa mai dal servizio. Il container non può eseguire Widevine, e non ci prova.

Quando una corsia usa un proxy, `/v1/resolve` restituisce l'**indirizzo della sorgente** più un oggetto
`proxy` che nomina la rotta, e il player scarica il flusso da sé attraverso quel proxy: i media non
passano mai da krstream. L'add-on applica la rotta per il clic in entrambi i posti in cui Kodi la tiene —
le impostazioni del proxy globale, e `http_proxy` per il player, che è ffmpeg e non legge le impostazioni
di Kodi — e rimette i valori del dispositivo al successivo avvio. Per provare a mano,
`curl -x http://<proxy-host>:<proxy-port>` sull'URL con gli header del payload, oppure riprodurlo con
`ffmpeg -http_proxy http://<proxy-host>:<proxy-port>`, fa lo stesso.

Con `KRSTREAM_MEDIA_PROXY_MODE=service`, o quando non c'è una rotta da nominare, il servizio scarica i
media da sé e restituisce l'**indirizzo del servizio stesso** più gli header da presentare. Una
conseguenza da sapere quando provi a mano: quell'indirizzo è un endpoint `/v1` dietro lo stesso token
condiviso del resto dell'API, quindi un `curl` semplice senza token prende un `401` — manda
`Authorization: Bearer <token>`, esattamente come il payload di resolve dice al tuo player di fare.

## Lo stato onesto di ogni corsia su questa rete

Misurato da questa rete, riscritto ogni volta che cambia — le prove complete sono nel report di spike di
ogni corsia e nel [registro di ricerca](../it/providers.md):

| Corsia | Percorso di riproduzione |
| --- | --- |
| `dotoritv` | attraverso il servizio: l'edge media rifiuta questa rete, e una regione che risponde non c'è |
| `nunoo` | **bloccata**, e riportata come tale: l'edge media rifiuta ogni rotta che questo servizio può raggiungere; navigazione, ricerca e feed novità funzionano, e il resolver continua a rispondere al click |
| `viki` | navigazione, ricerca e feed novità soltanto; la riproduzione resta nell'add-on Viki community sul box, DRM client-side |
| `dramacool` | nessuna riproduzione di progetto: un resolve risponde `501` con la ragione; navigazione, ricerca e "cosa c'è di nuovo" sono il suo lavoro |
| `kiwidisk` | stub parcheggiato — registrato, stub disabilitato, nessuna rete |

Una corsia che elenca ma non riproduce è lavoro finito a metà, e questo progetto lo dice ad alta voce
invece di lasciarla abilitata in silenzio.

## Poi guarda di nuovo

Premi play su qualcosa dalla prima corsia. Se parte, la scala sta facendo il suo lavoro. Se non parte,
[Risoluzione dei problemi](../it/troubleshooting.md) parte da `/v1/health` e scende giù, e un `502` del
servizio elenca cosa ha provato.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
