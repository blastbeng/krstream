# Installare con l'installer

Language: [English](../en/install-from-installer.md) · [한국어](../ko/install-from-installer.md) · [Italiano](install-from-installer.md)

`https://blastbeng.github.io/krstream/repo/` è una sorgente file di Kodi che contiene **un solo
file**: `krstream-installer.zip`. Non è un repository Kodi e non c'è alcun catalogo da leggere. Lo zip
è un piccolo bootstrap con lo stesso id dell'add-on: scarica la release corrente da GitHub, ne verifica
lo `sha256`, la installa e passa all'add-on. Da quel momento l'add-on si aggiorna all'avvio di Kodi e
ogni volta che lo apri — non c'è altro da installare o a cui iscriversi.

## Cosa contiene

| Percorso | Cos'è |
| --- | --- |
| `krstream-installer.zip` | il bootstrap che installa la release corrente |
| `index.html` | l'elenco che Kodi legge, perché GitHub Pages non ha una lista cartelle |

Il percorso è ricostruito dal workflow della documentazione, quindi l'installer punta sempre alla
release pubblicata più recente. La release è un artefatto CI sulla pagina
[Releases](https://github.com/blastbeng/krstream/releases); niente è costruito a mano.

## Aggiungere la sorgente

Kodi non naviga questo percorso via WebDAV — GitHub Pages risponde `405` a `PROPFIND` — quindi legge
`index.html` come un normale indice di cartella. Tiene un link solo quando il testo coincide con la
destinazione, e la pagina generata segue quella regola.

1. In Kodi apri **File manager → Aggiungi sorgente**.
2. Scegli **<Nessuno>** e digita l'indirizzo intero **con la barra finale**:
   `https://blastbeng.github.io/krstream/repo/`.
3. Dagli un nome, `krstream` basta, e conferma.
4. **Impostazioni → Sistema → Add-on** e abilita **Sorgenti sconosciute** se Kodi non l'ha ancora
   chiesto.

## Installare

1. **Add-on → Installa da file zip → krstream** e scegli `krstream-installer.zip`.
2. Apri **krstream** una volta. Il bootstrap scarica la release, la verifica e sostituisce se stesso
   con l'add-on completo; il menu che vedi è quello vero. Se Kodi aveva già avviato il servizio
   dell'installer, questo passo è avvenuto all'ultimo avvio.
3. Alla prima esecuzione indica il backend, come descritto in
   [Installare l'add-on Kodi](install-addon.md).

L'add-on non ha dipendenze da moduli: usa la libreria standard di Python che Kodi porta con sé, quindi
non serve altro nei tuoi repository perché l'installazione riesca.

## Se hai già installato il vecchio repository

Fino alla 0.25.8 pubblicavamo un repository Kodi (`repository.krstream`). Quel percorso ora non esiste
più. Disinstalla la voce del vecchio repository, così Kodi smette di cercare un catalogo che non c'è:

**Add-on → I miei add-on → Repository di add-on → krstream repository → Disinstalla.**

Lascia installato l'add-on krstream: la nuova release si installa sopra alla prossimo avvio o apertura,
quando è in esecuzione la versione che porta questo canale di installazione. Se è ancora la vecchia
versione e rifiuta di aggiornarsi, installa `krstream-installer.zip` sopra una volta a mano e passa al
nuovo canale.

## Se preferisci usare uno zip

Scarica `krstream-installer.zip` dalla pagina [Releases](https://github.com/blastbeng/krstream/releases)
o dalla sorgente che hai aggiunto, installalo con **Installa da file zip** e apri krstream una volta.
Le impostazioni e lo stato di riproduzione restano; l'installer scrive la release sopra la cartella
dell'add-on.

## Quando la sorgente non mostra nulla

- Una sorgente che non elenca nulla è la regola dell'indice qui sopra: rimuovila e aggiungila di nuovo
  come `https://blastbeng.github.io/krstream/repo/`, **barra finale compresa**.
- Kodi deve raggiungere GitHub via HTTPS dal dispositivo, non dal tuo portatile: l'installer e ogni
  aggiornamento successivo arrivano da GitHub.
- La pagina è ricostruita dal workflow della documentazione, quindi una pagina vuota di solito
  significa che il deploy non è ancora passato.

Poi valgono le solite [Soluzioni dei problemi](troubleshooting.md) e le [FAQ](faq.md). Sei responsabile
dei diritti sui contenuti a cui accedi.
