# Tutorial: installare l'add-on dallo zip

Language: [English](../en/tutorials-install-from-zip.md) · [한국어](../ko/tutorials-install-from-zip.md) · [Italiano](tutorials-install-from-zip.md)

Questo è il percorso completo dal pulsante di download a una lista sullo schermo, scritto per chi lo
fa per la prima volta. La versione di riferimento degli stessi passi è
[Installare l'add-on Kodi](../it/install-addon.md); qui si prende per mano, tutto qui.

## Cosa serve prima di iniziare

- Il backend già in esecuzione sulla tua rete e un account approvato al suo interno. Se non c'è
  ancora, fermati e finisci prima l'[avvio rapido](../it/quick-start.md).
- Kodi 21 "Omega" — su un box LibreELEC o su Android.
- L'installer zip dalla [pagina delle release](https://github.com/blastbeng/krstream/releases):
  `krstream-installer.zip`. CI lo costruisce dallo stesso commit su cui hanno girato i test e porta
  dentro di sé l'add-on corrente, quindi l'installazione non richiede rete.
- Una credenziale: la chiave API creata su `http://<host>:<port>/web` dopo l'accesso, oppure nome utente
  e password del tuo account approvato. Il backend non risponde a nessuna chiamata senza.

## Installare

1. **Metti lo zip dove Kodi può leggerlo.** Su un box LibreELEC, un qualunque share che il box monta.
   Su Android, la cartella `Download` — il selettore file si apre in una vista sandboxata, quindi
   mettilo prima lì.
2. **Permetti a Kodi di leggere fuori dalle sue cartelle.** **Impostazioni → Sistema → Add-on**,
   attiva **Sorgenti sconosciute**. Kodi lo chiede una volta per installazione e poi se ne dimentica:
   normale.
3. **Installa lo zip.** **Add-on → Installa dallo zip**, scegli `krstream-installer.zip`. Arriva la
   notifica quando è fatto. Non serve installare altro prima: l'add-on non dichiara moduli esterni e
   usa solo la libreria standard di Python che Kodi ha già.
4. **Apri l'add-on una volta.** **Add-on → Add-on programma → krstream**. L'installer valida l'add-on
   incluso nello zip, lo scrive nella propria cartella add-on accanto a sé e lo abilita; non viene
   scaricato nulla. I menu sono:
   Nuove dall'ultima visita, Canali, Cerca, Impostazioni.
5. **Smetti di installare aggiornamenti a mano.** Da ora l'add-on controlla la release più recente
   all'avvio di Kodi e ogni volta che lo apri; vedi
   [l'add-on si aggiorna da solo](self-update.md).

## Puntalo al backend

Apri **krstream → Configura** (l'ingranaggio accanto all'add-on) e compila questi campi:

| Campo | Cosa scrivere |
| --- | --- |
| Base URL del backend | `http://<host>:<port>` — l'indirizzo che ha risposto a `/v1/health`, raggiungibile **dal box Kodi**, non solo dal tuo portatile |
| Autenticazione | scegli Chiave API e incolla quella di `/web`; oppure scegli Nome utente e password e compila entrambi |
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
fallite sulla dipendenza. Non incollare mai chiavi API, password, hostname o indirizzi LAN in una issue.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.
