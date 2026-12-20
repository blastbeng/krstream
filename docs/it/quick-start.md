# Avvio rapido

Language: [English](../en/quick-start.md) · [한국어](../ko/quick-start.md) · [Italiano](quick-start.md)

Questa pagina porta da un clone a un backend in esecuzione che risponde su `/v1/health` e sta
riempiendo il database dalla sorgente live, e poi all'add-on Kodi che lo naviga. Ogni passo del
backend si può verificare anche con `curl` e `python3` prima di toccare Kodi.

## Cosa ti serve

- Un Docker host che controlli, sulla tua rete. Il percorso documentato è la LAN: nessun tunnel,
  nessun port forwarding. Un operatore può pubblicare l'API JSON su un unico nome HTTPS tramite il
  proprio reverse proxy — la chiave API è allora la credenziale per internet, mentre nome utente e
  password restano solo LAN/VPN (vedi [Account](accounts.md)).
- Una directory per stack sotto la directory degli stack dell'host, governata dalla sua unità
  systemd `docker-compose@<name>.service`. krstream segue quella convenzione invece di inventarne una.
- Docker 24 o più recente con il plugin compose, `git` e `curl` oppure `python3` sull'host.
- Una porta libera sull'host, per esempio `8080`, raggiungibile dal box Kodi.
- Kodi 21 "Omega" su LibreELEC x86_64 o su Android, con l'add-on installato tramite
  [l'installer](install-from-installer.md); dopo si mantiene aggiornato da sé.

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

    Come minimo contiene:

    - `KRSTREAM_ADMIN_USERNAME` / `KRSTREAM_ADMIN_PASSWORD` — il primo amministratore, creato al primo
      avvio. Cambia il default `admin` / `admin` prima che il servizio sia raggiungibile da altri.
      Questi valori non si committano mai.
    - `KRSTREAM_PORT` — la porta sulla LAN, `8080` se non ne serve un'altra.

    È tutta la lista. L'indirizzo di una sorgente non è configurazione: ogni adapter trova da sé il
    proprio indirizzo attuale sul web a runtime (vedi
    [Da dove viene l'indirizzo di una sorgente](configuration.md#da-dove-viene-lindirizzo-di-una-sorgente)),
    quindi non c'è nulla da riempire quando una sorgente ruota il frontend.

    Il resto ha default funzionanti; vedi [Configurazione](configuration.md). `deploy.sh` legge il
    file da sé (righe `KEY=VALUE`, nessuna esecuzione di shell) e lo porta a permessi 600 se serve.

3. **Fai il deploy.** Un comando idempotente: pull del repository, pull dell'immagine pubblicata,
   migrazioni, avvio, attesa dell'health e attesa che il primo polling inserisca righe. Eseguito due
   volte lascia lo stesso stato e non crea duplicati.

    ```sh
    KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
    ```

    Il container esegue l'immagine che la pipeline pubblica — `ghcr.io/blastbeng/krstream-backend`, tag mobile
    `latest` — a meno che `KRSTREAM_IMAGE` non ne fissi una versione. L'host non costruisce mai
    un'immagine: ogni versione consegnata arriva dalla CI.

    Se lo stack è governato da un'unità `docker-compose@<name>.service`, aggiungi
    `KRSTREAM_STACK_NAME=<name>`: `deploy.sh` riavvia quell'unità invece di chiamare
    `docker compose up` direttamente. `--help` elenca gli altri flag.

4. **Accedi e crea le credenziali** su `http://<host>:<port>/web` con l'amministratore di bootstrap.
   Ogni box Kodi, sulla LAN o altrove, deve autenticarsi: con una chiave API creata in quella
   dashboard, oppure con nome utente e password di un account approvato. I nuovi account si
   registrano su `/web/register` e attendono l'approvazione. Vedi
   [Account e interfaccia web](accounts.md).

5. **Controlla health e catalogo**, autenticato come un box Kodi — HTTP Basic o chiave API:

    ```sh
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/stats
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/categories
    curl -s -u '<admin-user>:<admin-password>' -G --data-urlencode "q=테이블" \
        http://<host>:<port>/v1/search
    # oppure, con una chiave creata nella dashboard:
    curl -s -H "X-Api-Key: <key>" http://<host>:<port>/v1/stats
    ```

    Usa `--data-urlencode` (o la percent-encoding) per `q=` e `since=`: un `+` grezzo in un timestamp
    viene decodificato come spazio.

6. **Installa l'add-on.** Al primo avvio si apre una breve procedura guidata: scegli la lingua,
   inserisci il base URL del backend (`http://<host>:<port>`) e, facoltativamente, l'autenticazione
   — chiave API (LAN e internet) oppure nome utente e password (solo LAN) — poi verifica la
   connessione. Le modifiche successive stanno nelle impostazioni dell'add-on. Segui
   [Installare l'add-on Kodi](install-addon.md).

## Come si riconosce che funziona, oggi

- `/v1/health` risponde `ok`, l'adapter ha un `last_ok_at` e `/v1/stats` mostra righe.
- Il primo polling riempie il database; lo stesso polling ripetuto (`--poll-once` due volte, o il
  prossimo giro pianificato) riporta `new: 0` e non crea righe duplicate.
- `/v1/new` restituisce elementi con `first_seen_at` successivo al cursore, e il catalogo live ha
  oggi elementi pubblicati nelle ultime 24 ore.
- `POST /v1/resolve` restituisce un URL e, per una sorgente diretta, `is_direct: true`. Che quell'URL
  sia riproducibile dipende dall'host dei media: da alcune reti risponde `403` per ogni percorso sotto
  il suo prefisso, come documenta il [report dello spike](spike-dotoritv.md). Un rifiuto è
  onesto e visibile; non viene mai sostituito da un link vecchio.
- Premendo riproduci, quel clic viene risolto e la risposta passata al player: l'URL con le condizioni
  che la sorgente richiede, oppure, per una risposta DRM, il manifest e l'indirizzo della licenza
  passati a `inputstream.adaptive`. I sottotitoli elencati dalla sorgente vengono allegati.
- Riavviare lo stack conserva i dati; togliere la rete apre il circuit breaker per host e il servizio
  continua a rispondere su `/v1/health` con `status: degraded` invece di entrare in crash loop.

## Dopo

- [Configurazione](configuration.md) — endpoint, adapter, intervallo di polling, token.
- [Architettura](architecture.md) — perché un container e un file SQLite.
- [Risoluzione dei problemi](troubleshooting.md) — quando l'health non è verde o l'API rifiuta una chiamata.
