# L'add-on si aggiorna da solo

Language: [English](../en/self-update.md) · [한국어](../ko/self-update.md) · [Italiano](self-update.md)

krstream si installa una volta, con l'[installer](install-from-installer.md). Dopo non c'è alcun
catalogo a cui iscriversi e nessun aggiornamento da installare a mano: l'add-on controlla la release
pubblicata più recente **all'avvio di Kodi** e **ogni volta che apri l'add-on**. Se esiste una release
più nuova scarica lo zip di quella release via HTTPS — lo zip è l'add-on stesso — verifica tutto e
sostituisce i propri file — nessuna finestra, nessuna schermata impostazioni, nessun riavvio di Kodi. Questa pagina dice esattamente cosa succede e come disattivarlo.

## Cosa succede all'avvio di Kodi e a ogni apertura

1. L'add-on legge `version.txt` dalla release pubblicata più recente:
   `https://github.com/blastbeng/krstream/releases/latest/download/version.txt`.
2. Se quella versione è più nuova di quella in esecuzione, scarica `krstream-installer.zip` dalla
   stessa release e il suo file `.sha256`. Se l'asset della Release non è leggibile, prende la copia
   identica byte per byte dalla
   [cartella `/repo/`](https://blastbeng.github.io/krstream/repo/) del sito della documentazione:
   stesso file, stesso checksum, stessa validazione.
3. Verifica il checksum e scompatta il pacchetto `plugin.video.krstream` che contiene. L'`addon.xml`
   di radice deve dichiarare lo stesso id dell'add-on e la versione pubblicata dalla release; le voci
   di percorso che uscirebbero dalla cartella dell'add-on vengono rifiutate.
4. Scrive il pacchetto sopra la propria cartella, elimina il bytecode vecchio e chiede a Kodi di
   rileggere gli add-on locali.
5. Ricevi una notifica, dal trigger che ha fatto l'aggiornamento — l'avvio di Kodi o il menu —
   con il testo *krstream aggiornato alla versione 0.26.0* accanto all'icona dell'add-on, nella
   lingua dell'add-on (quella impostata, altrimenti quella di Kodi, altrimenti l'inglese). Quando la
   release non è più nuova non succede nulla e non viene mostrato nulla.

Non c'è un timer né un intervallo di sei ore: il controllo parte al login/avvio di Kodi, tramite il
servizio dell'add-on, e di nuovo ogni volta che si apre il menu principale. Quando l'aggiornamento è
avvenuto all'avvio di Kodi, il servizio ricarica i moduli appena scritti dell'add-on ed esegue subito
quella versione, così il codice che segue la riproduzione è quello appena installato — sempre senza
riavviare Kodi. Un controllo fallito — rete assente, GitHub irraggiungibile, pacchetto che non si
valida — finisce in `kodi.log` e l'add-on continua a sfogliare e riprodurre ciò che ha già. Il prossimo
avvio o apertura riprova.

## Perché esiste questo canale

Tutto quanto segue è stato misurato su Kodi 21.3 (LibreELEC 12.2.1, x86_64) durante lo spike che ha
prodotto questa funzione, non dato per scontato:

- Un plugin **può** sostituire i propri file mentre è in esecuzione. Sostituendo l'albero e lanciando
  `UpdateLocalAddons`, Kodi ha riportato la nuova versione in circa un secondo, senza riavvio e senza
  finestre.
- Il canale è stato poi eseguito end to end via HTTPS sul dispositivo: il menu prima, `0.17.0 ->
  0.18.0` nel log, i file scritti in circa 300 ms e Kodi che rispondeva `0.18.0` a
  `Addons.GetAddonDetails` subito dopo.
- L'installer di Kodi non è raggiungibile da un plugin senza un costo. `InstallAddon` su un add-on già
  installato non fa nulla; `InstallFromZip` apre il file browser modale, e mentre è aperto Kodi rifiuta
  le altre chiamate add-on.
- Un repository Kodi funziona, ma sull'orologio di Kodi: un dispositivo con l'add-on repository
  installato ma **disattivato** non controllava mai nulla. Il vecchio percorso a catalogo richiedeva
  anche un secondo add-on (`repository.krstream`) da tenere aggiornato a mano.

Per questo il percorso distribuito ora è uno zip che installa l'add-on, più l'updater dell'add-on
stesso, senza repository Kodi in mezzo.

## Cosa non farà

- Non tocca impostazioni Kodi, repository o altri add-on. Scrive solo dentro la propria cartella.
- Non installa nulla da terzi: `version.txt`, lo zip dell'add-on e il checksum sono asset della
  nostra release GitHub, prodotti dalla CI per quel tag. Lo zip e il checksum sono anche specchiati
  byte per byte nella cartella `/repo/` del nostro sito di documentazione, e quello specchio viene
  letto solo quando l'asset della Release non è raggiungibile.
- Non scarica ciò che non serve: lo zip che scarica è l'add-on, e scrive solo l'albero
  `plugin.video.krstream` che contiene.
- Non gira quando l'add-on è inattivo: i controlli avvengono all'avvio di Kodi e quando lo apri.
- Non sopravvive a un pacchetto rotto: un checksum sbagliato non installa nulla, i file sostituiti
  vengono ripristinati se una scrittura fallisce, e la versione dentro lo zip deve coincidere con
  `version.txt`.

## Disattivarlo

**Impostazioni → Add-on → krstream → Aggiornamenti → Aggiorna l'add-on all'avvio di Kodi e quando lo
apri** — spegni l'interruttore. L'add-on resta sulla versione installata finché non reinstalli
lo zip o sostituisci l'add-on a mano. Riaccendendolo, i controlli riprendono dal prossimo
avvio o apertura.

## Cosa si vede nel log

```
[krstream 0.26.0] self-update: running 0.25.8, published 0.26.0
[krstream 0.26.0] self-update: 0.25.8 -> 0.26.0
[krstream 0.26.0] self-update: wrote 42 files for 0.26.0, Kodi rescans local add-ons
[krstream] self-update: playback service running 0.26.0
```

Un errore si legge come `self-update failed:` con il motivo — un URL che ha risposto, un checksum che
non coincide, una cartella non scrivibile. Nulla di quella lista impedisce all'add-on di sfogliare e
riprodurre ciò che ha già.

Poi valgono le solite [Soluzioni dei problemi](troubleshooting.md) e le [FAQ](faq.md). Sei responsabile
dei diritti sui contenuti a cui accedi.
