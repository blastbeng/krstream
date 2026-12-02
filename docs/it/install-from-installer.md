# Installare con l'installer

Language: [English](../en/install-from-installer.md) · [한국어](../ko/install-from-installer.md) · [Italiano](install-from-installer.md)

`krstream-installer.zip` è l'**unico artefatto Kodi** che krstream pubblica. È allegato alla
[Release](https://github.com/blastbeng/krstream/releases) più recente ed è un piccolo add-on Kodi che
porta dentro di sé l'add-on completo, della stessa versione. Installarlo non scarica nulla: l'add-on
viaggia dentro lo zip, quindi l'installazione funziona anche quando il dispositivo non ha rete utile.
Al primo avvio l'installer scompatta quella copia inclusa nella propria cartella add-on, accanto a sé,
poi non fa più nulla. L'installer ha quindi un id add-on proprio
(`plugin.video.krstream.installer`): non scrive mai sopra la cartella dell'add-on che installa, ed è
anche ciò che permette allo stesso zip di installarsi su Windows, dove Kodi non può rinominare la
cartella di un add-on i cui file sono caricati. Da quel momento l'add-on si aggiorna da solo all'avvio
di Kodi e ogni volta che lo apri — non c'è altro da installare o a cui iscriversi.

## Cosa contiene la release

| Asset | Cos'è |
| --- | --- |
| `krstream-installer.zip` | l'installer con l'add-on corrente dentro |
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
3. **Add-on → Installa da file zip**, scegli `krstream-installer.zip` e attendi la notifica.
4. Apri **krstream** una volta. L'installer valida l'add-on incluso, lo scrive nella propria cartella
   add-on accanto a sé, chiede a Kodi di rileggere gli add-on locali e lo abilita; il menu che vedi è
   quello vero, eseguito con l'id dell'add-on. Se Kodi aveva già avviato il servizio dell'installer,
   questo passo è avvenuto all'ultimo avvio.
5. Alla prima esecuzione indica il backend, come descritto in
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

## Cosa fa l'installer, e cosa non fa

- Valida lo zip prima di scrivere: il manifest di radice deve essere l'id e la versione
  dell'installer, il payload incluso deve essere `plugin.video.krstream` con la stessa versione, e
  ogni voce dello zip che scriverebbe fuori dalla cartella di destinazione viene rifiutata.
- Installa una sola volta e registra un flag persistente; gli avvii successivi non fanno nulla, anche
  se il bootstrap fosse ancora il file in esecuzione.
- Non scarica mai nulla, non chiede conferme, non riavvia Kodi e non aggiorna l'add-on: dopo la prima
  installazione l'updater dell'add-on è l'unico scrittore dei suoi file.
- Non è un repository Kodi; non c'è alcun catalogo a cui iscriversi.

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

Lascia installato l'add-on krstream: la nuova release si installa sopra al prossimo avvio o apertura,
quando è in esecuzione la versione che porta questo canale di installazione. Se è ancora la vecchia
versione e rifiuta di aggiornarsi, installa `krstream-installer.zip` sopra una volta a mano e passa al
nuovo canale.

Poi valgono le solite [Soluzioni dei problemi](troubleshooting.md) e le [FAQ](faq.md). Sei responsabile
dei diritti sui contenuti a cui accedi.
