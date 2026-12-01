# Tutorial: quando la riproduzione diretta non funziona

Language: [English](../en/tutorials-when-direct-playback-fails.md) · [한국어](../ko/tutorials-when-direct-playback-fails.md) · [Italiano](tutorials-when-direct-playback-fails.md)

Quasi sempre la riproduzione è diretta: premi play, l'add-on passa al player un indirizzo, e il player
scarica lo stream da solo. Questo tutorial parla dei casi in cui non lo è, in parole semplici: che cosa
è una rotta, che cosa fa il servizio quando il media edge di una sorgente rifiuta la tua rete, e che
cosa cambi davvero. Il riferimento completo è [Instradamento dei media e pool di proxy](proxy-routing.md).

## Perché alcuni stream hanno bisogno di una rotta

Navigazione e riproduzione rispondono da posti diversi. Le pagine di elenco di una sorgente possono
essere perfettamente felici della tua rete mentre il suo media edge — l'host che serve davvero il video —
risponde solo a certe regioni e rifiuta la tua, qualunque cosa invii il client. Header, user agent,
cookie e forma del TLS non cambiano nulla, e il DNS è identico per ogni macchina della LAN: la decisione
la prende il media host, sull'indirizzo di chi chiede.

La soluzione quindi non è discutere con il media host. È far partire la richiesta da un posto a cui
l'host risponde: un proxy di cui il servizio ha provato che sa trasportare i media di quella sorgente.
I byte vanno da quel proxy al tuo player. Il servizio non li trasporta, non riscrive una playlist e non
serve un segmento: trova rotte, le prova, e le nomina. Niente è in cache e niente è fissato al momento
della build — la rotta si sceglie al click, come sempre.

## Che cosa consegna il servizio al player

`/v1/resolve` risponde con un elenco ordinato di modi di riprodurre. Il primo è l'indirizzo della
sorgente stessa, diretto. Ognuno dei successivi è lo stesso indirizzo più un oggetto `proxy` che nomina
una rotta:

```json
{
  "kind": "proxy",
  "url": "<l'indirizzo della sorgente, invariato>",
  "headers": {"Referer": "<la pagina player della sorgente>"},
  "proxy": {"name": "pool 203.0.113.7:8080", "host": "203.0.113.7", "port": 8080, "type": "http"},
  "via": "proxy:pool"
}
```

L'add-on consegna al player il primo modo; se il player non parte prende il successivo senza chiedere
nulla e riporta al servizio la rotta morta, così il pool impara. Se falliscono tutti, un solo messaggio
dice che cosa è stato provato. Su Kodi 21 la rotta viene applicata per quel click in entrambi i posti
dove Kodi tiene un proxy — le impostazioni globali, e `http_proxy` per il player, che è ffmpeg e non
legge le impostazioni di Kodi — e i valori della scatola vengono rimessi al via successivo.

Per provare una rotta a mano, la stessa cosa è `curl -x http://203.0.113.7:8080` con gli header della
risposta, oppure `ffmpeg -http_proxy http://203.0.113.7:8080`. Nessun token serve: il media host vuole
gli header della sorgente, non quello della casa.

## Che cosa cambi

Niente per sorgente. Due impostazioni, entrambe sull'host del backend, mai in un file versionato:

| Variabile | Che cos'è |
| --- | --- |
| `KRSTREAM_MEDIA_ROUTER` | `auto` (predefinito) tiene il pool e ne offre le rotte; `off` lascia ogni richiesta diretta |
| `KRSTREAM_MEDIA_PROXY_URL` | il proxy dell'operatore, provato subito dopo il diretto quando è impostato, mai versionato |

Non esiste un interruttore per sorgente: l'instradamento lo decidono le sonde, uguale per ogni corsia.
Il DRM prende la stessa strada. L'unica differenza è che una risposta DRM porta anche l'oggetto `drm` —
keysystem e indirizzo della licenza — e `inputstream.adaptive` fa il lavoro Widevine dentro Kodi. Il
servizio non tiene né scarica mai una licenza.

## Lo stato onesto di ogni corsia su questa rete

Misurato da questa rete, riscritto ogni volta che cambia — l'evidenza completa è nel rapporto di spike
di ogni corsia e nel [registro di ricerca](providers.md):

| Corsia | Percorso di riproduzione |
| --- | --- |
| `dotoritv` | attraverso una rotta del pool: il media edge rifiuta questa rete, una regione che risponde no |
| `nunoo` | **bloccata**, e riportata come tale: il media edge rifiuta ogni rotta raggiungibile da questo servizio; navigazione, ricerca e feed delle novità funzionano, e il resolver continua a rispondere al click |
| `viki` | solo navigazione, ricerca e feed delle novità; la riproduzione resta nell'add-on Viki della comunità sulla scatola, DRM lato client |
| `dramacool` | nessuna riproduzione per progetto: un resolve risponde `501` con il motivo; navigazione, ricerca e feed delle novità sono il suo lavoro |
| `kiwidisk` | stub parcheggiato, disabilitato, nessuna rete |

Una corsia che elenca ma non sa riprodurre è lavoro incompiuto, e questo progetto lo dice ad alta voce
invece di lasciarla abilitata in silenzio.

## Poi guarda di nuovo

Premi play su qualcosa della prima corsia. Se parte, la scala sta facendo il suo lavoro. Se non parte,
[Risoluzione dei problemi](troubleshooting.md) comincia da `/v1/health` e scende, e un `502` del
servizio elenca che cosa ha provato.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
