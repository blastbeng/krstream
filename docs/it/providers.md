# Registro di ricerca dei provider

Language: [English](../en/providers.md) · [한국어](../ko/providers.md) · [Italiano](providers.md)

krstream si alimenta da più di una sorgente, e l'elenco cresce attraverso il loop di ricerca, non a
memoria: ogni sessione controlla dei candidati, registra le prove ed esprime un verdetto —
implementare, o parcheggiare con una ragione. Al massimo un candidato viene promosso per sessione;
promuovere significa un adapter vero: modulo proprio, fixture, test e slot di polling proprio. I
candidati si nominano per piattaforma e ruolo, non per marchio; gli hostname qui sono i segnaposto
configurati, mai quelli reali.

Gli utenti sono responsabili dei diritti sui contenuti a cui accedono.

## 2026-12-01 — la sessione della seconda sorgente primaria

Passo 9 della roadmap: la seconda sorgente primaria — il frontend rotante di una piattaforma
comunitaria coreana — ha avuto il suo spike e il suo adapter. La catena completa, le tre risposte
dello spike e le fixture sono nel [rapporto di spike](spike-provider-b.md); questa voce registra solo
la fetta di ricerca attorno ad esso.

**Promossa e implementata (quella di questa sessione):** la seconda sorgente primaria stessa, come
pianificato. Il suo adapter (`primary_b`) legge in live corsie di navigazione, pagine programma,
embed del player e ricerca su HTTP semplice, e risolve l'indirizzo media dalla pagina embed al click.
La riproduzione è **bloccata** su questa rete ed è riportata come tale: il CDN pull della piattaforma
rifiuta la nostra uscita, le uscite del pool del proxy media sono rifiutate nelle regioni dei suoi
hint, un'uscita coreana su rete di hosting è rifiutata anch'essa (il rifiuto nomina il paese, KR), e
tre allestimenti di intestazioni non cambiano nulla. L'opzione scelta è scritta nella sezione (b) del
rapporto di spike: la corsia resta abilitata per navigazione, ricerca e feed delle novità,
`/v1/resolve` continua a coniare l'indirizzo al click, e la correzione è del passo del router media.
Fixture ripulite committate:
[`fixtures/primary_b/2026-12-01/`](https://github.com/blastbeng/krstream/tree/main/fixtures/primary_b/2026-12-01).

Candidati controllati in questa sessione:

| Candidato (piattaforma e ruolo) | Prove | Verdetto |
| --- | --- | --- |
| L'host di backend della piattaforma della seconda primaria, trattato come sorgente a sé (gemello di piattaforma) | È già il passo 3 della catena che l'adapter percorre: risponde a un client HTTP anonimo e stampa l'indirizzo media lato server. Una "sorgente" la cui lista si raggiunge solo attraverso una pagina programma è lo stesso database dietro i frontend rotanti | **Coperta** — una piattaforma, un adapter; il base URL di qualunque frontend della famiglia è configurazione, non un nuovo modulo |
| Un frontend rotante fratello della famiglia della seconda primaria (candidato famiglia-mirror) | La famiglia ruota spesso il dominio del frontend; il base URL dell'adapter è configurazione a runtime per progettazione, quindi qualunque frontend della famiglia che è su serve le stesse rotte e la stessa catena. Riverificato in live il 2026-12-01: griglia 200, pagina programma 200, embed che stampa l'indirizzo, edge media 403 dalla nostra uscita (fixture) | **Coperto** — unirsi a questa famiglia significa cambiare il base URL configurato, non aggiungere un adapter; non matura uno slot di polling separato |
| Un'altra istanza pubblica della piattaforma della prima primaria (candidato istanza-famiglia) | Stessa piattaforma della prima sorgente primaria, quindi la stessa forma di richiesta: griglie di categorie renderizzate dal server, una pagina player che stampa l'indirizzo media, e la stessa politica CDN sul media edge. Nulla è stato sondato in questa sessione oltre a ciò che lo spike della prima primaria aveva già registrato | **Parcheggiato** — promuovere significherebbe un secondo base URL live sul modulo `primary` (uno slot di registro e una decisione di budget di polling per la regola per-adapter), che è più della fetta-di-un-adapter di questa sessione; prossima sessione |
| Canali ufficiali di emittenti/studi che pubblicano gli episodi da sé | Pubblicano in una grande piattaforma video cui il backend non può soddisfare senza browser o senza stack DRM: non esiste un resolver browser-free per il backend, e il DRM resta client-side. Il box esegue già l'add-on di quella piattaforma per questi canali | **Parcheggiato** — fallisce il test «risolvibile in codice, senza browser» per il backend; la corsia resta servita sul box dall'add-on della piattaforma |
| Cataloghi e indici di contenuti coreani mantenuti dalla comunità | Rispondono ad anonimi e si parsano in codice, ma sono cataloghi: puntano a player che non controllano, quindi non c'è un URL di stream che il backend possa risolvere al click; una corsia così esiste già nel registro come `secondary`, e quello slot se l'è guadagnato con un resolver vero | **Parcheggiato** — nessun percorso di riproduzione browser-free proprio; i sorgenti di soli metadati non maturano uno slot di polling |

Nessun altro candidato è stato promosso in questa sessione, quindi nulla d'altro è stato costruito:
la seconda sorgente primaria è l'adapter di questa sessione, e il resto della tabella è parcheggiato
con la ragione dichiarata, come dicono le regole del loop.

## Come si legge questo registro

- la voce più recente per prima; le voci sono datate per sessione;
- ogni affermazione ha bisogno di prove committate insieme a essa — una fixture, una risposta di
  sondo, una rotta che ha risposto;
- **implementare** significa: rapporto di spike → modulo adapter → fixture → test dei parser → prove
  di accettazione 3, 4 e 8 eseguite;
- **parcheggiato** dice perché il candidato non può passare com'è, o cosa servirebbe;
- un base URL è sempre configurazione a runtime; il registro nomina piattaforme e ruoli, la macchina
  tiene gli hostname.
