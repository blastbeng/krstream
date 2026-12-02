# Installare l'add-on Kodi

Language: [English](../en/install-addon.md) · [한국어](../ko/install-addon.md) · [Italiano](install-addon.md)

!!! note "Da dove arriva lo zip"
    Ogni release dalla 0.5.0 allega `plugin.video.krstream-<version>.zip`, costruito dalla CI sullo
    stesso commit su cui girano i test. Se vuoi che Kodi tenga l'add-on aggiornato da sé, installalo
    dall'[repository](install-from-repository.md).

L'add-on è un client sottile. Non salva né catalogo né database: tutto ciò che mostra arriva dal tuo
backend krstream via HTTP.

## Prima di iniziare

- Il backend deve rispondere sulla tua rete e deve esistere un account approvato: accedi a
  `http://<host>:<port>/web` e crea una chiave API, oppure usa nome utente e password dell'account.
- Kodi 21 "Omega": versione Play Store su Android, qualsiasi immagine 21.x su LibreELEC.
- L'add-on non ha dipendenze da installare: gira sul Python che Kodi porta con sé, con la sola
  libreria standard. Lo zip non contiene mai codice compilato e non dichiara moduli esterni.

## Installazione da zip

1. Scarica `plugin.video.krstream-<version>.zip` dalla pagina
   [Releases](https://github.com/blastbeng/krstream/releases) e mettilo dove Kodi può leggerlo: la
   cartella `Download` su Android, o una condivisione visibile al box su LibreELEC.
2. In Kodi apri **Impostazioni → Sistema → Add-on** e abilita **Sorgenti sconosciute** (Kodi lo chiede
   una volta sola).
3. Vai su **Add-on → Installa da file zip**, scegli lo zip e attendi la notifica di installazione.
4. Apri **Add-on → Add-on di programmi → krstream → Configura**.

## Punta al tuo backend

| Impostazione | Valore | Note |
| --- | --- | --- |
| Base URL del backend | `http://<host>:<port>` | Lo slash finale non serve. Deve essere raggiungibile dal box Kodi, non solo dal portatile. |
| Metodo di autenticazione | `Chiave API` o `Nome utente e password` | Ogni box si autentica, sulla LAN, in VPN o su internet. Scegli uno dei due metodi. |
| Chiave API | la chiave creata su `/web` | Creala nella dashboard e incollala qui. Mostrata una sola volta. |
| Nome utente / Password | l'account approvato | Usati quando il metodo è nome utente e password. |
| TTL cache | secondi, default `300` | Per quanto tempo le liste dei menu vengono riusate prima di richiedere di nuovo al backend. |
| Timeout richiesta | secondi, default `60` | Quanto l'add-on attende il backend. Lascia il default: il backend prova il percorso sullo stream prima di rispondere a un clic. |
| Tentativi | default `1` | Letture ripetute degli elenchi quando il backend non risponde. I clic non vengono mai ripetuti. |
| Dimensione pagina novità | default `50` | Quanti elementi mostra "Novità dall'ultima visita" per richiesta. |
| Lingua | default `auto` | La lingua dei menu e dei messaggi dell'add-on. `auto` segue la lingua dell'interfaccia di Kodi e ripiega sull'inglese; `en`, `ko`, `it` la fissano. |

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
