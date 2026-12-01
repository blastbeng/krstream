# L'add-on si aggiorna da solo all'avvio

Language: [English](../en/self-update.md) · [한국어](../ko/self-update.md) · [Italiano](self-update.md)

L'add-on si installa una volta. Dopo basta aprirlo ogni tanto: se è pubblicata una release più recente,
l'add-on la scarica via HTTPS e sostituisce i propri file, senza finestre, senza schermata delle
impostazioni e senza riavviare Kodi. Questa pagina dice cosa fa, cosa è stato misurato per dimostrarlo e
come disattivarlo.

## Cosa succede all'avvio

Ogni volta che apri **krstream** dall'elenco degli add-on di Kodi, dopo che il menu è già sullo schermo:

1. l'add-on chiede al catalogo pubblicato — `https://blastbeng.github.io/krstream/repo/addons.xml` —
   quale versione di `plugin.video.krstream` è quella corrente;
2. se quella versione è più recente di quella in esecuzione, scarica lo zip corrispondente dallo stesso
   repository;
3. scompatta lo zip sopra la propria directory, elimina il bytecode vecchio e chiede a Kodi di rileggere
   gli add-on locali;
4. ricevi una sola notifica: *Aggiornamento installato: 0.18.0*.

Al massimo un controllo ogni sei ore per installazione — l'intervallo che userebbe Kodi stesso — e non
succede nulla quando il catalogo non è più recente. Un controllo fallito viene registrato nel log e non
ripetuto per sei ore, così un'interruzione di rete non diventa una richiesta a ogni apertura del menu.

## Perché esiste questa via

Tutto quanto segue è stato misurato su Kodi 21.3 (LibreELEC 12.2.1, x86_64) durante lo spike che ha
prodotto questa funzione, non dato per scontato:

- Un plugin **può** sostituire i propri file mentre è in esecuzione. Sostituendo l'albero e lanciando
  `UpdateLocalAddons`, il Kodi in esecuzione ha riportato la nuova versione in circa un secondo, senza
  riavvio e senza finestre.
- La via è stata poi eseguita per intero via HTTPS sul box: prima l'elenco del menu, `0.17.0 -> 0.18.0`
  nel log, 15 file scritti in circa 300 ms, e Kodi che risponde `0.18.0` a `Addons.GetAddonDetails`
  subito dopo. Un secondo avvio nella stessa ora ha registrato il confronto senza fare richieste.
- L'installer di Kodi non è raggiungibile da un plugin senza un costo. `InstallAddon` su un add-on già
  installato è un no-op: nessun job, nessuna riga di log. `InstallFromZip` — da URL o da percorso locale —
  apre il browser file modale, e finché quel modale è aperto Kodi rifiuta le altre chiamate
  (`Activate of window '10000' refused because there are active modal dialogs`).
- `UpdateAddonRepos` aggiorna solo i manifest e riprogramma il controllo successivo sei ore dopo
  (`closest next update check … in 21600s`).
- La via del repository funziona, ma sull'orologio di Kodi: un box che aveva `repository.krstream`
  installato ma **disattivato** non controllava nulla e restava su una release vecchia mentre il catalogo
  ne elencava una più recente.

Quindi la [via del repository](install-from-repository.md) resta il modo giusto per installare e per
tenere una casa aggiornata tramite Kodi stesso; questa via chiude la distanza tra "la release è
pubblicata" e "il box la esegue", per chi ha installato lo zip a mano.

## Cosa non fa

- Non tocca impostazioni di Kodi, repository o altri add-on. Scrive solo dentro la propria directory.
- Non installa nulla da terzi: il catalogo e lo zip sono il nostro sito Pages, costruito dal workflow
  della documentazione a partire dalla release pubblicata.
- Non gira quando l'add-on è inattivo: il controllo avviene quando apri l'add-on.
- Non si lascia rompere da un pacchetto difettoso: i file sostituiti vengono ripristinati se una scrittura
  fallisce, e la versione elencata nel catalogo deve coincidere con quella dentro lo zip.

## Disattivarlo

**Impostazioni → Add-on → krstream → Aggiornamenti → Aggiorna l'add-on all'avvio**: spegni l'interruttore.
L'add-on resta sulla versione installata finché non installi a mano uno zip più recente o non aggiorni
tramite il [repository](install-from-repository.md). Riaccendendolo, i controlli riprendono dall'avvio
successivo.

## Cosa si vede nel log

```
[krstream 0.18.0] self-update: running 0.17.0, published 0.18.0
[krstream 0.18.0] self-update: 0.17.0 -> 0.18.0
[krstream 0.18.0] self-update: wrote 15 files for 0.18.0, Kodi rescans local add-ons
```

Un errore si legge come `self-update failed:` con il motivo: un URL che ha risposto, un pacchetto che non
ha superato la verifica, una directory non scrivibile. Nulla di questo impedisce di sfogliare e
riprodurre ciò che è già installato.

Poi valgono la solita [Risoluzione dei problemi](troubleshooting.md) e le [Domande frequenti](faq.md).
Sei responsabile dei diritti sui contenuti a cui accedi.
