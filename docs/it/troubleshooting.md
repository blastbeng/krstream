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
| Un adapter è in `error` | La sorgente ha rifiutato la richiesta o ha cambiato markup | Leggi la riga di log oscurata: stato HTTP o errore di parsing. Un errore di parsing richiede di correggere l'adapter, non i dati |
| `last_poll` vecchio di ore | Ciclo di polling non schedulato, o processo riavviato di continuo | `docker compose logs --tail=100`; cerca errori di avvio come un token mancante |
| Breaker `open` | Fallimenti ripetuti verso un host | Nulla da fare: si richiude da solo dopo il cooldown. Se resta aperto, l'host ti sta bloccando |
| `/v1/new` vuoto | Database vuoto, o nessuna novità dopo il cursore | `/v1/stats` per il numero di righe; il cursore del feed si può azzerare nelle impostazioni dell'add-on |
| `/v1/new` restituisce cose vecchie | Cursore azzerato o database ricreato | Controlla il volume: i dati devono sopravvivere a un riavvio dello stack |
| `/v1/resolve` restituisce errore | Sorgente che rifiuta, o host media che blocca la nostra rete | Vedi la sezione per adapter qui sotto |
| La riproduzione parte e si ferma | L'URL risolto è scaduto prima che il player lo usasse | Tieni breve la cache di resolve; l'add-on risolve a ogni riproduzione |
| Quadratini invece del coreano in Kodi | Un font pack ha sostituito il font predefinito | Ripristina il font predefinito di Kodi, o installa Noto con copertura Hangul |
| `Installa da zip` fallisce: dipendenza mancante | `script.module.requests` non installato | Installa prima quel modulo, poi lo zip dell'add-on |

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
