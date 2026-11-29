# Installare l'add-on Kodi

Language: [English](../en/install-addon.md) · [한국어](../ko/install-addon.md) · [Italiano](install-addon.md)

!!! warning "Percorso pianificato"
    Lo zip dell'add-on viene prodotto dal passo 5 della roadmap. Fino ad allora non c'è nulla da
    installare; questa pagina documenta i passi esatti che lo zip richiederà, comprese le parti dove
    di solito ci si blocca.

L'add-on è un client sottile. Non salva né catalogo né database: tutto ciò che mostra arriva dal tuo
backend krstream via HTTP.

## Prima di iniziare

- Il backend deve rispondere sulla tua rete: `http://<host>:<port>/v1/health` deve restituire JSON.
- Kodi 21 "Omega": versione Play Store su Android, qualsiasi immagine 21.x su LibreELEC.
- L'add-on usa `requests`. Se Kodi segnala la dipendenza mancante `script.module.requests` durante
  l'installazione, installa prima quel modulo da un repository di add-on e poi reinstalla krstream.
  Lo zip non contiene mai codice compilato.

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
| Token API | il valore di `KRSTREAM_API_TOKEN` | Può restare vuoto solo se hai disabilitato il token sul backend, cosa che il progetto sconsiglia. |
| TTL cache | secondi, default `300` | Per quanto tempo le liste dei menu vengono riusate prima di richiedere di nuovo al backend. |
| Dimensione pagina novità | default `50` | Quanti elementi mostra "Novità dall'ultima visita" per richiesta. |

## Verifica

1. Apri **krstream → Sorgenti**. Ogni adapter deve comparire con il suo stato, esattamente come lo
   riporta `/v1/health`. Se la lista è vuota, l'add-on non raggiunge il backend — vedi
   [Risoluzione dei problemi](troubleshooting.md).
2. Apri **Categorie**, scegli una, apri una serie, apri un episodio. L'add-on chiede al backend di
   risolvere lo stream in quel momento; non riproduce mai un URL salvato prima.
3. I titoli coreani devono apparire in coreano. Kodi 21 su LibreELEC e Android include un font con
   copertura Hangul; se vedi dei quadratini, il box usa un font pack che ha sostituito Noto — vedi
   [Risoluzione dei problemi](troubleshooting.md).

## Note su Android

- Il selettore file parte in una vista isolata. Metti prima lo zip in `Download/`, poi scegli
  **Archivio esterno → Download**.
- Non installare l'add-on con "apri con Kodi" dal file manager: quel percorso salta il controllo delle
  dipendenze.

## Disinstallazione

**Add-on → krstream → Disinstalla** rimuove l'add-on e le sue impostazioni. I dati del backend restano:
il database vive nel volume del container, non sul box Kodi.
