# Avvio rapido

Language: [English](../en/quick-start.md) · [한국어](../ko/quick-start.md) · [Italiano](quick-start.md)

!!! warning "Percorso pianificato"
    Il container del backend e `scripts/deploy.sh` arrivano con il passo 4 della roadmap, lo zip
    dell'add-on con il passo 5. Questa pagina descrive il percorso che il repository sta costruendo:
    su `main` oggi nulla di quanto segue è eseguibile. Vedi [Stato](index.md#stato).

## Cosa ti serve

- Un Docker host che controlli, sulla tua rete. Tutto è solo LAN: nessun dominio pubblico, nessun
  tunnel, nessun port forwarding.
- Una directory per stack sotto la directory degli stack dell'host, governata dalla sua unità
  systemd `docker-compose@<name>.service`. krstream segue quella convenzione invece di inventarne una.
- Kodi 21 "Omega" su LibreELEC x86_64 o su Android: lo stesso zip gira su entrambi.
- Una porta libera sull'host, per esempio `8080`, raggiungibile dal box Kodi.

## Passi

1. **Metti lo stack al suo posto.** Tieni il repository nella sua directory di stack sul Docker host e
   aggiornalo con un pull, non copiando file in giro.

    ```sh
    cd <stacks-dir>/krstream
    git pull --ff-only
    ```

2. **Crea il file dei segreti** fuori dal repository, così non finisce mai in git. Nel repository ci
   sono solo segnaposto (`.env.example`); i valori reali stanno qui, permessi 600.

    ```sh
    install -d -m 700 <secrets-dir>/krstream
    install -m 600 /dev/null <secrets-dir>/krstream/krstream.env
    ${EDITOR:-vi} <secrets-dir>/krstream/krstream.env
    ```

    Come minimo contiene `KRSTREAM_API_TOKEN` (una stringa casuale lunga; un token condiviso per
    nucleo familiare). Vedi [Configurazione](configuration.md).

3. **Fai il deploy.** Un comando idempotente: pull, migrazioni, compose up, attesa dell'health,
   verifica. Eseguito due volte lascia lo stesso stato e non crea duplicati.

    ```sh
    ./scripts/deploy.sh
    ```

4. **Controlla l'health** da qualsiasi macchina sulla LAN:

    ```sh
    curl -s -H "Authorization: Bearer <token>" http://<host>:<port>/v1/health
    ```

    Una risposta verde elenca ogni adapter, l'ultimo polling riuscito e lo stato del circuit breaker.
    Il primo polling riempie il database: niente viene seminato da un file committato.

5. **Installa l'add-on** e imposta il base URL del backend a `http://<host>:<port>`. Segui
   [Installare l'add-on Kodi](install-addon.md).

6. **Apri "Novità dall'ultima visita"**. Al primo avvio mostra quello che l'ultimo polling ha trovato;
   poi solo ciò che è comparso dalla visita precedente.

## Come si riconosce che funziona

- `/v1/new` restituisce almeno un episodio pubblicato nelle ultime 24 ore.
- `POST /v1/resolve` restituisce un URL che `ffprobe` apre da un client HTTP semplice, senza browser.
- Riavviare lo stack conserva i dati; due minuti di rete assente aprono il circuit breaker per host e
  poi lo richiudono senza crash loop.

## Dopo

- [Configurazione](configuration.md) — endpoint, adapter, intervallo di polling, token.
- [Architettura](architecture.md) — perché un container e un file SQLite.
- [Risoluzione dei problemi](troubleshooting.md) — quando l'health non è verde o l'add-on non si connette.
