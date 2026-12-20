# I menu in Kodi

Language: [English](../en/navigation.md) · [한국어](../ko/navigation.md) · [Italiano](navigation.md)

Apri l'add-on e il contenuto viene per primo, poi le porte, in questo ordine: **Novità · Film ·
Serie TV · Canali · Cerca · Impostazioni**. Sopra non c'è altro, così chi apre per la prima volta non
deve indovinare dove si nasconde una funzione. Ogni porta ha la propria icona e una riga che dice cosa
c'è dietro, e lo stesso vale un livello sotto: il menu è disegnato con le immagini dell'add-on, così
una lista si legge a colpo d'occhio prima ancora di leggere le etichette.

Una riga che ha bisogno di contesto lo tiene discreto invece di incollare un prefisso al titolo: la
sorgente da cui viene un titolo, quante sezioni ha una sorgente, il giorno in cui è andato in onda un
episodio. La skin predefinita disegna una sola riga per voce, quindi quel contesto segue il titolo
sulla stessa riga in un colore più tenue; una skin con la seconda riga lo mostra anche lì. I titoli
restano quelli della sorgente e una schermata aggregata resta leggibile.

Tutto ciò che sta sotto le porte arriva dal backend nel momento in cui lo apri. Nessun menu contiene una
lista scritta dentro l'add-on, e nessun menu contiene una lista inventata dal backend: le sezioni sono
quelle che ogni sorgente pubblica oggi.

## Novità

Le aggiunte più recenti di tutte le sorgenti, dalla più nuova, con ogni riga marcata dalla sorgente da
cui proviene. La pagina è divisa in pagine e la prima riga è un filtro:

- **Novità dall'ultima visita** restringe lo stesso feed a ciò che è arrivato dopo la tua ultima visita
  su questo dispositivo. Il cursore è un'impostazione per dispositivo, quindi un secondo box in casa
  tiene il proprio posto.
- Senza un cursore salvato la riga del filtro c'è comunque, e sceglierla mostra semplicemente il feed
  intero.
- Mentre il filtro è attivo la stessa prima riga diventa **Mostra tutto il feed** e riporta all'elenco
  completo: un feed filtrato non è mai una schermata senza via d'uscita.

## Film e Serie TV

Due porte sullo stesso catalogo, divise per ciò che la cosa è: **Film** apre i film pubblicati da tutte
le sorgenti, **Serie TV** apre le serie e i loro episodi, entrambe dal più recente. Una porta compare
solo mentre una sorgente abilitata elenca davvero quel tipo, letto dalle sezioni vive delle sorgenti:
la prima schermata non cresce mai una porta che apre una stanza vuota.

Dentro l'una o l'altra le viste sono le stesse di Canali — Aggiunti di recente · Categorie · Popolari —
e così la riga per provider che passa alle viste di una sola sorgente per lo stesso tipo. Una lista più
lunga della pagina finisce con una riga **Pagina successiva**: una sorgente grande si sfoglia una
schermata alla volta, e l'ordine è stabile, così una pagina non ripete ciò che la precedente ha già
mostrato.

## Canali

"Canali" qui significa le sorgenti stesse: l'elenco delle corsie che questo backend alimenta. Il menu
è:

**Tutte le fonti · \<una riga per sorgente\> · Stato delle fonti**

Ogni riga di sorgente porta il nome reale della sorgente, preso dal backend, e apre il menu di quella
sorgente:

**Tutto · Film · Serie TV · \<qualsiasi altra sezione che la sorgente espone oggi\>**

Le righe di tipo non sono fisse: una sorgente che pubblica un tipo di sezione che l'add-on non conosce
aggiunge una riga con le parole della sorgente stessa. Una sorgente senza film non mostra la riga Film.

Dentro un tipo ci sono tre viste:

**Aggiunti di recente · Categorie · Popolari**

- aperte dalla riga di una sorgente, sono le viste di quella sorgente e nessun altro canale viene
  elencato: dentro `dotoritv` il menu resta dentro `dotoritv`;
- aperte da **Tutte le fonti**, le stesse tre viste leggono insieme ogni sorgente abilitata, e il menu
  finisce con una riga per provider; scegliendo un provider si aprono le sue viste per lo stesso tipo.

**Categorie** è la tassonomia viva della sorgente, esattamente come il backend l'ha letta all'ultimo
poll. Dentro una sorgente la schermata elenca direttamente le sezioni di quella sorgente. Da **Tutte le
fonti** è una riga per sorgente — con il numero di sezioni che ha dietro — e scegliere una riga apre la
lista di quella sorgente: la schermata aggregata raggruppa, non rovescia le sezioni di ogni sorgente in
un'unica lista piatta. Quando una sorgente aggiunge, rinomina o toglie una sezione, la lista segue al
refresh successivo senza aggiornare l'add-on: l'add-on mostra ciò che riceve.

L'ultima riga di **Canali** è **Stato delle fonti**: la salute del backend, una riga per adapter, con
l'ultimo poll, l'ultimo successo, l'ultimo errore e lo stato del circuit breaker. È la stessa immagine
di `/v1/health`. Le sue righe si leggono e non si cliccano: una riga di stato non apre un'altra
schermata né uno stream.

## Ricerca

Una query in coreano, inglese o italiano, inviata al backend, con risposta da tutte le sorgenti insieme.
L'input coreano è il punto: il campo lo accetta, il backend lo codifica e i risultati tornano col titolo
coreano quando la sorgente ce l'ha.

La schermata dei risultati inizia con **Cerca di nuovo**, che riapre il campo di ricerca: una query
non ti lascia mai senza il modo di scriverne un'altra.

## Scegliere la sorgente

Quando un titolo viene scelto da un menu **globale** — Novità, Ricerca o una delle viste aggregate —
l'add-on mostra prima le sorgenti che lo hanno, una riga per sorgente, ciascuna col nome reale. L'utente
sceglie da dove riprodurlo, e viene risolta solo la rotta di quella sorgente. Un titolo presente in più
sorgenti compare una sola volta in queste liste: la riga apre questa scelta, non si ripete una volta
per sorgente.

Dentro una vista **per provider** la sorgente è già scelta, quindi il clic riproduce subito. La regola è
la stessa ovunque: l'add-on non sceglie mai una sorgente al posto tuo quando più di una ha il titolo.

Una sorgente che il backend riporta con lo stesso titolo ma senza un id episodio apre la lista episodi di
quella sorgente invece del player, che è comunque il posto giusto per la scelta.

## Impostazioni

L'ultima porta apre le impostazioni dell'add-on: indirizzo del backend, metodo di autenticazione
(**chiave API — LAN e internet**, oppure **nome utente e password — solo LAN**), lingua, TTL della
cache, dimensione pagina, timeout, filtro sorgenti, id dispositivo, log dettagliato e
auto-aggiornamento, più **Ripeti procedura guidata**, che al prossimo avvio riapre la configurazione
iniziale (lingua, indirizzo del backend, credenziali facoltative, controllo della connessione)
precompilata con i valori salvati.

## Stati vuoti e guasti

Ogni vicolo cieco ha un messaggio nella lingua dell'interfaccia e una via d'uscita:

- nessun risultato per una query, con una riga **Riprova** che riapre il campo di ricerca;
- una lista di categorie, serie o episodi vuota, con la stessa riga di retry per quella schermata;
- backend irraggiungibile, con l'impostazione da controllare;
- token rifiutato, con l'impostazione da correggere;
- una sorgente che si dichiara giù, mostrata col motivo dato dal backend.

Nulla resta come lista vuota senza spiegazione, e nulla dichiara contenuti che il backend non ha.
