# Account e interfaccia web

Language: [English](../en/accounts.md) · [한국어](../ko/accounts.md) · [Italiano](accounts.md)

Ogni client si autentica. La credenziale che funziona ovunque è la **chiave API**: è accettata sulla
LAN, attraverso una VPN e attraverso l'ingresso pubblico HTTPS. Un **nome utente e una password** è
una credenziale solo LAN/VPN: il backend la rifiuta quando la richiesta è arrivata dall'ingresso
pubblico, prima ancora di guardare il segreto, e il rifiuto indica la chiave API come credenziale per
internet. L'account dietro l'una o l'altra deve essere stato approvato da un amministratore. Non c'è
alcun token API condiviso nell'ambiente del backend.

## L'interfaccia web

Apri `http://<host>:<port>/web` nel browser. È volutamente piccola: accesso, registrazione, una
dashboard con i valori che serve al box Kodi e una pagina amministratore per approvare le persone.

| Pagina | Cosa fa |
| --- | --- |
| `/web/register` | Crea un account. Resta in attesa di approvazione prima che una credenziale funzioni. |
| `/web/login` | Accede con nome utente e password e apre una sessione del browser. |
| `/web/dashboard` | Mostra indirizzo del backend, nome utente, stato della chiave API e il pulsante per crearla o revocarla. Cambia anche la password. |
| `/web/admin/users` | Solo amministratori: approva gli account in attesa, disabilita, abilita o elimina. |

L'interfaccia è una superficie **solo LAN/VPN**. Risponde su un IP LAN o un indirizzo VPN, e la pagina
di accesso mostra l'indirizzo su cui è stata aperta, quindi il valore da incollare nell'add-on viene
dalla pagina stessa che stai guardando. **Non viene mai servita attraverso l'ingresso pubblico HTTPS**:
ogni richiesta `/web` che arriva attraverso il proxy riceve `404`, senza form, senza redirect e senza
cookie, perché la superficie pubblica non conferma nemmeno che un'interfaccia esista. La decisione è
del backend, presa dall'origine della richiesta, quindi non dipende da come è configurato il proxy. Un
dispositivo che non riceve risposta non sta raggiungendo il servizio:
[risoluzione dei problemi](troubleshooting.md#linterfaccia-web-non-si-apre-da-un-altro-dispositivo)
passa in rassegna i percorsi.

## Raggiungere il backend attraverso un reverse proxy

Un operatore può pubblicare la sola API JSON su un nome HTTPS con un reverse proxy che termina il TLS
e inoltra la richiesta invariata alla porta del backend. Il proxy non fa parte del confine di
sicurezza: entrambe le regole di accesso sono applicate dal backend.

- Di al backend quale peer è quel proxy: `KRSTREAM_TRUSTED_PROXIES` (indirizzi o CIDR). Gli header
  inoltrati da ogni altro peer vengono ignorati.
- Punta l'add-on all'URL base `https://` completo e scegli **Chiave API**. Una password digitata su un
  box che raggiunge il servizio da quell'ingresso viene rifiutata, di proposito, e l'add-on conserva
  il valore digitato invece di cancellarlo.
- Una richiesta inoltrata senza client inoltrato è trattata come pubblica, mai come LAN.
- Ogni rifiuto prodotto dalle due regole è registrato senza segreti: il log nomina il percorso e il
  motivo, mai un credential, e entrambi i rifiuti compaiono come contatori in `/v1/health`.

## Il primo amministratore

Al primo avvio il backend crea un solo amministratore dall'ambiente dell'host:

```sh
KRSTREAM_ADMIN_USERNAME=admin
KRSTREAM_ADMIN_PASSWORD=admin
```

`admin` / `admin` è il valore predefinito pubblico. Cambialo nel file dei segreti prima che il
servizio sia raggiungibile da altri. Il bootstrap gira una volta sola: ai successivi avvii un
amministratore esistente non viene toccato, quindi cambiare le variabili non sostituisce la password.
Cambiala dalla dashboard.

Imposta `KRSTREAM_REGISTRATION_OPEN=false` quando il nucleo familiare ha i suoi account, così nessun
altro può registrarsi; l'amministratore può comunque creare e gestire account.

## Due credenziali, un account

### Chiave API

Accedi, premi **Crea chiave API** nella dashboard e copia il valore. Viene mostrato una sola volta:
il database conserva solo il digest SHA-256, quindi non può essere mostrato di nuovo. La chiave si
può revocare o ruotare dalla stessa pagina senza cambiare la password.

Nell'add-on scegli **Autenticazione → Metodo → Chiave API** e incolla il valore. L'add-on la invia
come `X-Api-Key`; il backend accetta anche `Authorization: Bearer <key>`.

### Nome utente e password

Nell'add-on scegli **Metodo → Nome utente e password** e compila entrambi i campi. L'add-on li invia
come HTTP Basic a ogni chiamata.

Entrambi i metodi funzionano anche da script:

```sh
curl -s -u '<utente>:<password>' http://<host>:<port>/v1/stats
curl -s -H "X-Api-Key: <key>" http://<host>:<port>/v1/stats
```

Le due prove sono controllate sullo stesso stato dell'account: un account in attesa, disabilitato o
eliminato viene rifiutato anche con password o chiave corrette. Chiudere o disabilitare un account
chiude anche le sue sessioni del browser.

## Memorizzazione e sicurezza

- Le password sono derivate con PBKDF2-HMAC-SHA256 e un salt per account.
- Le chiavi API sono digest SHA-256; il testo in chiaro esiste solo nella risposta che le crea.
- Le sessioni del browser sono cookie HttpOnly, SameSite=Lax; ogni form che cambia stato è un POST
  con token CSRF a doppio invio.
- Nessuna credenziale è scritta nel repository, nei documenti, nei log o nella memoria del progetto.
  Tieni la password di bootstrap nel file dei segreti dell'host, mai in questo albero.
