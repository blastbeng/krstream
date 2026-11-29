# Risoluzione dei problemi

Language: [English](../en/troubleshooting.md) · [한국어](../ko/troubleshooting.md) · [Italiano](troubleshooting.md)

Parti dal backend: se `/v1/health` non è verde, nulla in Kodi può funzionare.

```sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

| Sintomo | Causa probabile | Cosa fare |
| --- | --- | --- |
| Connessione rifiutata / timeout | Container non attivo, o porta non pubblicata sulla LAN | `docker compose ps`, stato dell'unità dello stack, mappatura delle porte nel compose |
| `401` su ogni chiamata `/v1` tranne health | Token assente o diverso da `KRSTREAM_API_TOKEN` | Invia `Authorization: Bearer <token>`; correggi l'impostazione dell'add-on o il file dei segreti |
| L'health è `status: degraded` | Almeno un adapter ha un `last_error` o un breaker aperto | Leggi il `last_error` oscurato: stato HTTP, errore di rete o di parsing. Un errore di parsing richiede di correggere l'adapter, non i dati. L'API continua a servire l'ultimo catalogo buono |
| `last_poll` vecchio di ore | Ciclo di polling non schedulato, o processo riavviato di continuo | `docker compose logs --tail=100`; cerca errori di avvio come un token mancante |
| Breaker `open` | Fallimenti ripetuti verso un host | Nulla da fare: dopo il cooldown passa a half-open e si chiude al primo successo. Se resta aperto, l'host ti sta bloccando |
| `/v1/resolve` risponde `503` con `Retry-After` | Il circuit breaker per host è aperto | Attendi il cooldown e riprova la riproduzione. Il servizio non consegna un URL che non riesce ad aggiornare |
| `/v1/new?since=` risponde `422` | Il cursore non è ISO-8601, o un `+` letterale in `+00:00` è stato decodificato come spazio | Fai la percent-encoding del cursore (`--data-urlencode` in curl), o invialo senza offset come `...Z` |
| `/v1/new` vuoto | Database vuoto, o nessuna novità dopo il cursore | `/v1/stats` per il numero di righe; il cursore del feed si può azzerare nelle impostazioni dell'add-on |
| `/v1/new` restituisce cose vecchie | Cursore azzerato o database ricreato | Controlla il volume: i dati devono sopravvivere a un riavvio dello stack |
| `/v1/resolve` restituisce errore | Sorgente che rifiuta, o host media che blocca la nostra rete | Vedi la sezione per adapter qui sotto |
| La riproduzione parte e si ferma | L'URL risolto è scaduto prima che il player lo usasse | Tieni breve la cache di resolve; l'add-on risolve a ogni riproduzione |
| Quadratini invece del coreano in Kodi | Un font pack ha sostituito il font predefinito | Ripristina il font predefinito di Kodi, o installa Noto con copertura Hangul |
| `Installa da zip` fallisce: dipendenza mancante | `script.module.requests` non installato | Installa prima quel modulo, poi lo zip dell'add-on |
| `deploy.sh` si ferma con `configuration error` | Una variabile obbligatoria manca, è troppo corta o è ancora l'esempio | Confronta il file dei segreti con `.env.example`; il messaggio nomina la variabile |
| `deploy.sh` non raggiunge l'unità dello stack | Mancano i diritti per `systemctl`, o il nome non è quello in `KRSTREAM_STACK_NAME` | Eseguilo con i diritti che l'host usa per quell'unità, o passa `--compose` |
| `deploy.sh` avvisa che non sono arrivati elementi | Il primo polling è fallito o la sorgente è vuota | `/v1/health` e `/v1/stats` spiegano perché; il polling successivo segue la cadenza configurata |

## Verificare un deploy

`deploy.sh` è il percorso supportato e stampa cosa ha fatto. Per ripetere i suoi controlli a mano:

```sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
curl -s -H "Authorization: Bearer $TOKEN" http://<host>:<port>/v1/stats
docker compose run --rm --no-deps backend python -m krstream --poll-once
```

L'ultimo comando fa polling sincrono e stampa una riga JSON per adapter con `seen`, `new` e `updated`.
Eseguito due volte dentro la finestra di cache riporta `new: 0` e non inserisce nulla.

## I titoli coreani appaiono come rettangoli vuoti

Kodi disegna le etichette con il font della skin, e `NotoSans-Regular.ttf` di Estuary non ha i glifi
Hangul; il language pack coreano aggiunge traduzioni, non un font. L'add-on non può aggirarlo.

`scripts/kodi-hangul-font.sh` installa una copia utente di Estuary con `Font.xml` che punta a Noto
Sans KR (SIL OFL 1.1), quindi l'interfaccia mantiene l'aspetto originale:

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-hangul-font.sh
sh kodi-hangul-font.sh --restart
```

Eseguilo sulla macchina Kodi (su LibreELEC solo `/storage` è scrivibile). Due dettagli si sbagliano
facilmente:

- il font deve essere **TrueType (`.ttf`)**. Kodi 21 apre un file OpenType `.otf` senza errori nei
  log e poi non disegna più nulla: tutte le etichette di tutti gli elenchi diventano vuote.
- la copia deve mantenere l'id `skin.estuary`, altrimenti Kodi la tratta come una skin diversa e il
  layout cambia.

La copia vive in `<kodi-home>/addons/skin.estuary` e oscura la skin di sistema; cancellala per
tornare a quella originale.

## Note per adapter

**Sorgente primaria.** Elenco, ricerca e feed novità funzionano. Un resolve può fallire perché l'host
media rifiuta la nostra rete su ogni percorso sotto il suo prefisso media: è una proprietà della sorgente
da questa rete, non un bug del resolver. Le prove sono nel [report dello spike](spike-primary-source.md).
Le opzioni sono un'altra rete, oppure trattare questo adapter come solo elenco.

**Viki.** Solo browse e ricerca; la riproduzione non è implementata per scelta. Se l'API inizia a
rispondere `invalid app`, le credenziali client pubbliche in [Configurazione](configuration.md) sono state
ruotate a monte: aggiornale nel file dei segreti.

**Kiwidisk.** Parcheggiato. Aspettati `disabled` nell'health finché un operatore non paga un tier e lo stub
non viene implementato: non è un bug.

## Quando segnali un problema

Includi: l'output di `/v1/health`, l'adapter coinvolto, l'endpoint e il codice di stato esatti, e le righe
di log oscurate attorno al guasto. Non incollare mai token, cookie, hostname o indirizzi LAN in una issue.
