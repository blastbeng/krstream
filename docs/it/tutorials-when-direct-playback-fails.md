# Tutorial: quando la riproduzione diretta fallisce

Language: [English](../en/tutorials-when-direct-playback-fails.md) · [한국어](../ko/tutorials-when-direct-playback-fails.md) · [Italiano](tutorials-when-direct-playback-fails.md)

Quasi sempre la riproduzione è diretta: premi play, l'add-on consegna un indirizzo al player e il
player scarica lo stream da sé. Questo tutorial parla delle volte in cui non lo è, in parole semplici:
cos'è la scala, cosa fa il servizio quando l'edge media di una sorgente rifiuta la tua rete e cosa
cambi davvero. Il riferimento completo è
[Instradamento dei media, relay e scala di uscita](proxy-routing.md).

## Perché alcuni stream hanno bisogno di una rotta

Navigazione e riproduzione rispondono da posti diversi. Le pagine di elenco di una sorgente possono
gradire la tua rete mentre il suo edge media — l'host che serve davvero il video — risponde solo ad
alcune regioni e rifiuta la tua, qualunque cosa invii il client. Header, user agent, cookie e forma TLS
non cambiano nulla, e il DNS è identico per ogni macchina della LAN: la decisione è presa dall'host
media, sull'indirizzo di chi chiede.

Quindi la soluzione non è discutere con l'host media. È far arrivare la richiesta da un posto cui
l'host risponde, e tenere ogni pezzo dello stream su quello stesso percorso. Il backend è un relay:
preleva manifest e segmenti e li trasmette al player, dalla propria uscita, attraverso un proxy provato
dal pool, o attraverso la VPN che esegue nel proprio container. Niente viene memorizzato, niente viene
scritto su disco, e la rotta si sceglie al clic.

## Cosa consegna il servizio al player

`/v1/resolve` risponde con un elenco ordinato di modi per riprodurre. Il primo è l'indirizzo della
sorgente, diretto. I successivi sono capability del relay: URL a breve scadenza, legati a questo
elemento, a questo metodo e a questo client.

```json
{
  "kind": "relay",
  "url": "https://krstream.example.org/v1/relay/TOKEN",
  "headers": {},
  "relay_token": "TOKEN",
  "relay_base": "https://krstream.example.org/v1/relay/TOKEN",
  "via": "relay"
}
```

L'add-on consegna al player il primo modo; quando il player non parte chiama
`POST /v1/playback/failed`, prende il successivo senza avvisi e lo riproduce. Il relay riscrive il
manifest perché ogni segmento, chiave e sottotitolo torni attraverso la stessa rotta, e inoltra byte
per byte una richiesta di licenza quando è l'host della licenza a essere bloccato. Se ogni modo
fallisce, un solo messaggio nomina ciò che è stato tentato.

Per provare un relay a mano, apri l'`url` con gli header della risposta — il token è l'unica
credenziale, scade in pochi minuti ed è legato al client che ha fatto resolve. L'indirizzo della
sorgente non viene incollato da nessuna parte: lo tiene il relay.

## Cosa cambi

Niente per sorgente. Due cose sull'host del backend, mai in un file committato:

| Variabile | Cos'è |
| --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` (predefinito) tiene il pool di proxy e la scala del relay; `off` tiene ogni richiesta diretta |
| `KRSTREAM_MEDIA_PROXY_URL` | un proxy dell'operatore come candidato, mai una scorciatoia che salta la scala |

Il gradino VPN richiede invece un profilo: metti un `.conf` WireGuard o un `.ovpn` OpenVPN in
`<secrets>/vpn` (modo 600), oppure indica con `KRSTREAM_VPN_DIR` la directory che lo contiene. Senza
profilo il gradino si dichiara degradato e la scala ha un modo in meno; non inventa mai un tunnel.

Non c'è alcun interruttore per sorgente: l'instradamento lo decidono le prove, per ogni corsia. Il DRM
segue lo stesso percorso. L'unica differenza è che una risposta DRM porta anche l'oggetto `drm` —
keysystem e indirizzo della licenza — e `inputstream.adaptive` fa il lavoro Widevine in Kodi. Il
servizio non conserva, non preleva e non decifra mai una licenza.

## Poi guarda di nuovo

Lo stato di ogni corsia su questa rete è misurato e riscritto quando cambia — le prove complete sono nel
report dello spike di ogni corsia e nel [registro delle sorgenti](providers.md). Una corsia che elenca ma
non riproduce è lavoro incompiuto, e questo progetto lo dice apertamente invece di lasciarla abilitata
in silenzio.

Premi play su qualcosa della prima corsia. Se parte, la scala sta facendo il suo lavoro. Se non parte,
[Risoluzione dei problemi](troubleshooting.md) parte da `/v1/health` e scende: i contatori del relay, il
pool, lo stato del tunnel e la traccia di ciò che il resolve ha tentato.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
