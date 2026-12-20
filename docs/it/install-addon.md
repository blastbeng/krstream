# Installare l'add-on Kodi

Language: [English](../en/install-addon.md) · [한국어](../ko/install-addon.md) · [Italiano](install-addon.md)

!!! note "Quale zip installare"
    Installa `krstream-installer.zip` dalla [Release](install-from-installer.md). È costruito dalla CI,
    è l'unico artefatto Kodi e porta dentro di sé l'add-on completo: l'installazione non richiede rete.
    Da quel momento l'add-on si aggiorna all'avvio di Kodi e ogni volta che lo apri. Non viene
    pubblicato nessun altro zip.

L'add-on è un client sottile. Non salva né catalogo né database: tutto ciò che mostra arriva dal tuo
backend krstream via HTTP.

## Prima di iniziare

- Il backend deve rispondere sulla tua rete e deve esistere un account approvato: accedi a
  `http://<host>:<port>/web` e crea una chiave API, oppure usa nome utente e password dell'account.
- Kodi 21 "Omega": versione Play Store su Android, qualsiasi immagine 21.x su LibreELEC.
- L'add-on non ha dipendenze da installare: gira sul Python che Kodi porta con sé, con la sola
  libreria standard. Lo zip non contiene mai codice compilato e non dichiara moduli esterni.

## Installare con l'installer

1. Scarica `krstream-installer.zip` dalla pagina
   [Releases](https://github.com/blastbeng/krstream/releases) e mettilo dove Kodi può leggerlo: la
   cartella `Download` su Android, o una condivisione visibile al box su LibreELEC. Kodi può anche
   installarlo dalla cartella navigabile `https://blastbeng.github.io/krstream/repo/`
   ([Installare con l'installer](install-from-installer.md)).
2. In Kodi apri **Impostazioni → Sistema → Add-on** e abilita **Sorgenti sconosciute** (Kodi lo chiede
   una volta sola).
3. Vai su **Add-on → Installa da file zip**, scegli `krstream-installer.zip` e attendi la notifica di
   installazione: lo zip *è* krstream, quindi Kodi segnala quell'unico add-on.
4. Apri **krstream** tra gli add-on. A questo punto non viene scaricato nulla.
5. Al primo avvio la procedura guidata chiede la lingua, l'indirizzo del backend e, facoltativamente,
   le credenziali, il TTL della cache e l'auto-aggiornamento, poi verifica la connessione. La schermata
   delle impostazioni è in **Add-on → Add-on di programmi → krstream → Configura**.

## Punta al tuo backend

| Impostazione | Valore | Note |
| --- | --- | --- |
| Base URL del backend | `http://<host>:<port>` | Lo slash finale non serve. Deve essere raggiungibile dal box Kodi, non solo dal portatile. Il default LAN documentato offerto dalla procedura guidata è `krstream.local:8787` <!-- secret-check: allow -->. |
| Metodo di autenticazione | `Chiave API — LAN e internet` o `Nome utente e password — solo LAN` | La chiave API è la credenziale per la LAN, una VPN e internet. Nome utente e password sono accettati solo dalla LAN o da una VPN; il backend li rifiuta da internet. |
| Chiave API | la chiave creata su `/web` | Creala nella dashboard e incollala qui. Mostrata una sola volta. |
| Nome utente / Password | l'account approvato | Usati quando il metodo è nome utente e password. |
| TTL cache | secondi, default `300` | Per quanto tempo le liste dei menu vengono riusate prima di richiedere di nuovo al backend. |
| Timeout richiesta | secondi, default `60` | Quanto l'add-on attende il backend. Lascia il default: il backend prova il percorso sullo stream prima di rispondere a un clic. |
| Tentativi | default `1` | Letture ripetute degli elenchi quando il backend non risponde. I clic non vengono mai ripetuti. |
| Dimensione pagina novità | default `50` | Quanti elementi mostra "Novità dall'ultima visita" per richiesta. |
| Lingua | default `auto` | La lingua dei menu e dei messaggi dell'add-on. `auto` segue la lingua dell'interfaccia di Kodi e ripiega sull'inglese; `en`, `ko`, `it` la fissano. |
| Filtro sorgenti | vuoto | Slug o nomi di sorgente separati da virgola da mostrare in Canali e nei menu. Vuoto mostra tutte le sorgenti che il backend riporta attive. |
| Id dispositivo | vuoto | Un'etichetta per questo box nel cursore "novità dall'ultima visita". Cambiarlo azzera il cursore alla prossima visita a Novità. |
| Log dettagliato | spento | Scrive le righe di debug dell'add-on in `kodi.log`; il log resta oscurato in ogni caso. |
| Ripeti procedura guidata | spento | Riapre la procedura guidata al prossimo avvio dell'add-on; si spegne da solo a fine procedura. |

## Verifica

1. Apri **krstream → Canali**. Ogni sorgente che il backend riporta attiva deve comparire con il nome
   che il backend le dà. Se la lista è vuota, l'add-on non raggiunge il backend — vedi
   [Risoluzione dei problemi](troubleshooting.md).
2. Apri una sorgente, poi **Serie TV → Categorie**, scegli una categoria, apri una serie, apri un
   episodio. Lo stato del backend è una riga più sotto, in **Canali → Stato delle sorgenti**. L'add-on
   chiede al backend di
   risolvere lo stream in quel momento; non riproduce mai un URL salvato prima.
3. I titoli coreani devono apparire in coreano. Il font predefinito di Estuary (Noto Sans) copre
   latino, greco e cirillico ma non l'Hangul, quindi su un'installazione stock le etichette coreane
   sono rettangoli vuoti. L'add-on non può cambiare i font della skin:
   [Risoluzione dei problemi](troubleshooting.md#i-titoli-coreani-appaiono-come-rettangoli-vuoti) ha
   la soluzione lato host.

## Note su Android

- Il selettore file parte in una vista isolata. Metti prima lo zip in `Download/`, poi scegli
  **Archivio esterno → Download**.
- Non installare l'add-on con "apri con Kodi" dal file manager: quel percorso salta il controllo delle
  dipendenze.

## Disinstallazione

**Add-on → krstream → Disinstalla** rimuove l'add-on e le sue impostazioni. I dati del backend restano:
il database vive nel volume del container, non sul box Kodi.
