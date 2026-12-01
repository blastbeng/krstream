# Installare dal repository

Language: [English](../en/install-from-repository.md) · [한국어](../ko/install-from-repository.md) · [Italiano](install-from-repository.md)

`https://blastbeng.github.io/krstream/repo` è un repository di add-on di Kodi. Installando da qui, Kodi
può controllare da solo se esistono versioni più nuove; installare lo zip a mano funziona uguale, ma poi
ogni aggiornamento è un download e un'installazione che fai tu.

Il percorso non è la copia di una pagina salvata a mano. Il workflow della documentazione lo ricostruisce
a ogni deploy dall'ultima release, quindi quello che elenca è ciò su cui hanno girato i test.

## Che cosa c'è

| Percorso | A cosa serve per Kodi |
| --- | --- |
| `addons.xml` | il catalogo: l'`addon.xml` di ogni add-on, tutto in un file, ordinato per id |
| `addons.xml.md5` | il checksum che Kodi verifica prima di fidarsi di quel catalogo |
| `plugin.video.krstream/plugin.video.krstream-<version>.zip` | l'add-on |
| `repository.krstream/repository.krstream-<version>.zip` | l'ingresso del repository: installa questo per primo |
| `index.html` | l'indirizzo che Kodi legge come elenco di cartelle: un link per voce, le cartelle con lo slash finale |

I due zip viaggiano sulla stessa release, e i test falliscono se catalogo, checksum e nomi dei file non
stanno in piedi insieme.

## Aggiungi la sorgente

Kodi non apre questo percorso in WebDAV — GitHub Pages risponde `405` a `PROPFIND` — quindi legge
`index.html` come un normale indice di directory: tiene un link solo quando il testo del link è uguale
alla destinazione, e chiama cartella una voce la cui destinazione finisce con `/`. La pagina qui sotto è
scritta con quella regola e i test la verificano con lo stesso criterio del lettore di Kodi, così la
sorgente elenca cartelle che si aprono invece di sembrare vuota.

1. In Kodi apri **Gestore file → Aggiungi sorgente**.
2. Scegli **<Nessuno>** e scrivi l'indirizzo intero **con lo slash finale**:
   `https://blastbeng.github.io/krstream/repo/`. Kodi costruisce ogni voce a partire dall'indirizzo che
   ha appena letto: è quello slash che fa aprire `repository.krstream/` dentro `/repo/` e non nella
   cartella accanto.
3. Dagli un nome, `krstream` basta, e conferma.
4. Vai in **Impostazioni → Sistema → Add-on** e abilita **Sorgenti sconosciute**, se Kodi non te l'ha
   ancora chiesto.

## Installazione

1. **Add-on → Installa da file zip → krstream → repository.krstream/** e prendi
   `repository.krstream-<version>.zip`. Questo è l'ingresso: dopo, krstream compare in **Installa da
   repository**.
2. **Add-on → Installa da repository → krstream repository → krstream**.
3. **Impostazioni → Add-on → Aggiorna automaticamente** — **Sempre** è quello che fa arrivare
   l'aggiornamento da solo. Kodi confronta la versione scritta nel catalogo con quella installata.

L'add-on ha bisogno di `script.module.requests`. Kodi installa le dipendenze che riesce a raggiungere,
quindi se il modulo non è in nessun repository che hai abilitato, installa prima quello e poi reinstalla
krstream.

## Cosa si aggiorna da solo

Dalla 0.18.0 l'add-on controlla lo stesso catalogo quando viene aperto e, se è pubblicata una release più
recente, sostituisce i propri file via HTTPS: nessuna finestra, nessun riavvio, al massimo una volta ogni
sei ore. L'impostazione *Aggiorna automaticamente* qui sopra resta importante per l'installer di Kodi e
per il repository; la via dell'add-on copre il box installato a mano dallo zip. Tutto, compreso come
disattivarla, è in [L'add-on si aggiorna da solo all'avvio](self-update.md).

## Se preferisci lo zip

Lato backend non cambia nulla. Scarica `plugin.video.krstream-<version>.zip` dalla pagina
[Releases](https://github.com/blastbeng/krstream/releases) o dalla sorgente che hai aggiunto, installalo,
e rifai lo stesso a ogni nuova release. Le impostazioni sopravvivono a un aggiornamento installato così.

## Quando il repository non mostra niente

- Una sorgente che non elenca niente, o che elenca file ma nessuna cartella di add-on, è la regola
  dell'indice di directory spiegata sopra: rimuovi la sorgente e aggiungila di nuovo come
  `https://blastbeng.github.io/krstream/repo/`, **sbarra finale compresa**. Misurato su Kodi 21.3: una
  sorgente scritta senza la sbarra elenca le stesse quattro voci ma non ne apre nessuna, perché Kodi
  incolla l'indirizzo ricevuto a ogni link e chiede `/krstream/repoplugin.video.krstream/` invece di
  `/krstream/repo/plugin.video.krstream/`; un box che ha già letto la pagina vecchia tiene quell'elenco
  finché Kodi non viene riavviato.
- Il checksum viene controllato per primo: se `addons.xml.md5` non corrisponde al catalogo, Kodi ignora il
  repository e lo scrive nel log.
- Kodi deve raggiungere GitHub via HTTPS dal box, non dal tuo portatile. Un proxy che chiude il TLS rompe
  il checksum se riscrive il corpo della risposta.
- Il catalogo lo ricostruisce il workflow, quindi una pagina vuota di solito vuol dire che il deploy non è
  ancora girato.

Per il resto valgono [Risoluzione dei problemi](troubleshooting.md) e le [Domande frequenti](faq.md). Sei
responsabile dei diritti sui contenuti a cui accedi.
