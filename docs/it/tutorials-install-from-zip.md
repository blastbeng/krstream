# Tutorial: installare l'add-on dallo zip

Language: [English](../en/tutorials-install-from-zip.md) · [한국어](../ko/tutorials-install-from-zip.md) · [Italiano](tutorials-install-from-zip.md)

Questo è il percorso completo dal pulsante di download a una lista sullo schermo, scritto per chi lo
fa per la prima volta. La versione di riferimento degli stessi passi è
[Installare l'add-on Kodi](../it/install-addon.md); qui si prende per mano, tutto qui.

## Cosa serve prima di iniziare

- Il backend già in esecuzione sulla tua rete, che risponde `http://<host>:<port>/v1/health` con JSON.
  Se non risponde ancora, fermati e finisci prima l'[avvio rapido](../it/quick-start.md).
- Kodi 21 "Omega" — su un box LibreELEC o su Android.
- Lo zip dell'add-on dalla [pagina delle release](https://github.com/blastbeng/krstream/releases):
  `plugin.video.krstream-<version>.zip`. CI lo costruisce dallo stesso commit su cui hanno girato i
  test.
- Il token API, che è il valore di `KRSTREAM_API_TOKEN` sull'host del backend. L'add-on non può
  indovinarlo, e il backend non risponde alle chiamate `/v1` senza.

## Installare

1. **Metti lo zip dove Kodi può leggerlo.** Su un box LibreELEC, un qualunque share che il box monta.
   Su Android, la cartella `Download` — il selettore file si apre in una vista sandboxata, quindi
   mettilo prima lì.
2. **Permetti a Kodi di leggere fuori dalle sue cartelle.** **Impostazioni → Sistema → Add-on**,
   attiva **Sorgenti sconosciute**. Kodi lo chiede una volta per installazione e poi se ne dimentica:
   normale.
3. **Installa lo zip.** **Add-on → Installa dallo zip**, scegli il file. Arriva la notifica quando è
   fatto. Se Kodi segnala `script.module.requests` mancante, installa prima quel modulo da un
   repository di add-on, poi rilancia l'installazione.
4. **Apri l'add-on.** **Add-on → Add-on programma → krstream**. I menu sono: Nuove dall'ultima visita,
   Categorie, Serie, Cerca, Sorgenti.

## Puntalo al backend

Apri **krstream → Configura** (l'ingranaggio accanto all'add-on) e compila questi campi:

| Campo | Cosa scrivere |
| --- | --- |
| Base URL del backend | `http://<host>:<port>` — l'indirizzo che ha risposto a `/v1/health`, raggiungibile **dal box Kodi**, non solo dal tuo portatile |
| Token API | il `KRSTREAM_API_TOKEN` del backend |
| Cache TTL | lascia il default `300` salvo motivi tuoi |
| Lingua | lascia `auto` per seguire Kodi (ripiega sull'inglese); `en`, `ko`, `it` la fissano |

Salva, poi apri **Sorgenti**: ogni adapter compare con lo stato che il backend riporta. Quella lista è
la prova più rapida che il collegamento funziona. Poi apri una categoria, una serie, un episodio:
l'add-on chiede al backend di risolvere lo stream nell'istante in cui premi play, non prima.

## Se i titoli coreani sono caselle vuote

È il font, non l'add-on. Il font di default dello skin non ha l'hangul; la soluzione è il set di font
full-Unicode dello skin, un'impostazione e un riavvio — è scritto ne
[I titoli coreani sullo schermo](tutorials-korean-title-rendering.md).

## Se sei ancora bloccato

[Risoluzione dei problemi](../it/troubleshooting.md) copre connessioni rifiutate, `401` e installazioni
fallite sulla dipendenza. Non incollare mai token, hostname o indirizzi LAN in una issue.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
