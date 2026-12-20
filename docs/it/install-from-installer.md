# Installare con l'installer

Language: [English](../en/install-from-installer.md) · [한국어](../ko/install-from-installer.md) · [Italiano](install-from-installer.md)

`krstream-installer.zip` è l'**unico artefatto Kodi** che krstream pubblica, ed è l'add-on stesso: uno
zip, un add-on, di nome **krstream**. È allegato alla
[Release](https://github.com/blastbeng/krstream/releases) più recente ed è specchiato nella cartella
navigabile qui sotto. Installarlo non scarica nulla: l'add-on intero viaggia dentro lo zip, quindi
l'installazione funziona anche quando il dispositivo non ha rete utile. Da quel momento l'add-on si
aggiorna da solo all'avvio di Kodi e ogni volta che lo apri — non c'è altro da installare o a cui
iscriversi.

## Cosa contiene la release

| Asset | Cos'è |
| --- | --- |
| `krstream-installer.zip` | l'add-on krstream, completo |
| `krstream-installer.zip.sha256` | il suo checksum, per dimostrare il download |
| `version.txt` | la versione, letta dal controllo aggiornamenti dell'add-on |

Il download diretto è
`https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip`. Tutto è
prodotto dalla CI per quel tag; niente è costruito a mano.

## Installare

1. Scarica `krstream-installer.zip` e mettilo dove Kodi può leggerlo: la cartella `Download` su
   Android, o una condivisione visibile dal dispositivo su LibreELEC. Se preferisci il terminale,
   scaricalo con `curl -L -O` dall'URL diretto qui sopra.
2. In Kodi apri **Impostazioni → Sistema → Add-on** e abilita **Sorgenti sconosciute** se Kodi non
   l'ha ancora chiesto.
3. **Add-on → Installa da file zip**, scegli `krstream-installer.zip` e attendi la notifica. Kodi dice
   quale add-on ha installato: krstream.
4. Apri **krstream** tra gli add-on. L'installazione è finita; non è stato scaricato nulla.
5. Alla prima esecuzione la procedura guidata chiede lingua, indirizzo del backend e, facoltativamente,
   credenziali, e verifica la connessione, come descritto in
   [Installare l'add-on Kodi](install-addon.md).

L'add-on non ha dipendenze da moduli: usa la libreria standard di Python che Kodi porta con sé, quindi
non serve altro nei tuoi repository perché l'installazione riesca.

## Installare direttamente dalla cartella navigabile

**Installa da file zip** di Kodi sa percorrere una cartella HTTPS, quindi lo stesso file è pubblicato
anche a un indirizzo fisso sul sito della documentazione:

`https://blastbeng.github.io/krstream/repo/`

1. In Kodi apri **Impostazioni → Gestione file → Aggiungi sorgente**, scegli **<Nessuno>**, digita
   `https://blastbeng.github.io/krstream/repo/` e dalle un nome, per esempio `krstream`.
2. **Add-on → Installa da file zip → krstream → krstream-installer.zip**, poi continua dal punto 4
   della sezione **Installare** qui sopra.

Quella cartella contiene esattamente lo zip e il suo `.sha256` — copiati dalla Release più recente
solo dopo averne verificato il checksum — dietro un solo indice di directory, lo stesso tipo di
pagina che un web server stampa per una cartella: solo il nome del file. È lo specchio di un solo
file, non una seconda build e non un repository Kodi: Kodi non vi si iscrive, nulla al suo interno
aggiorna l'add-on e non serve alcun catalogo. La cartella non ha una pagina di versione: la versione,
lo sha256 e il changelog stanno sulla pagina della Release. Gli aggiornamenti continuano ad arrivare
dall'updater dell'add-on, che legge la Release GitHub ([L'add-on si aggiorna da solo](self-update.md)),
e usa questo stesso file specchiato solo se il download della Release non è leggibile.

## Cos'è questo zip, e cosa non è

- È l'add-on: una sola cartella `plugin.video.krstream` in cima, con il suo `addon.xml`, esattamente
  l'albero che Kodi si aspetta da qualsiasi zip di add-on. L'add-on manager di Kodi lo installa come
  al solito e nell'elenco compare una sola voce, **krstream**.
- Non è il contenitore di un secondo add-on e non è un repository Kodi: nessun bootstrap da aprire,
  nessun payload incluso, nessun catalogo a cui iscriversi e nessun percorso di aggiornamento che
  passi dall'add-on manager.
- Non scarica nulla al momento dell'installazione: l'add-on è nello zip, quindi un dispositivo senza
  rete ottiene comunque un'installazione completa.

## Verificare il download

```sh
sha256sum krstream-installer.zip
```

Confronta l'output con l'asset `.sha256` della stessa release. Se differiscono, scarica di nuovo: uno
zip danneggiato non viene mai installato.

## Se hai già installato il vecchio repository

Fino alla 0.25.8 pubblicavamo un repository Kodi (`repository.krstream`). Quel percorso ora non esiste
più. Disinstalla la voce del vecchio repository, così Kodi smette di cercare un catalogo che non c'è:

**Add-on → I miei add-on → Repository di add-on → krstream repository → Disinstalla.**

Lascia installato l'add-on krstream e installa `krstream-installer.zip` sopra una volta, come qui
sopra: da quel momento si tiene aggiornato da solo.

Poi valgono le solite [Soluzioni dei problemi](troubleshooting.md) e le [FAQ](faq.md). Sei responsabile
dei diritti sui contenuti a cui accedi.
