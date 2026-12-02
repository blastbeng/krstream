# Account e interfaccia web

Language: [English](../en/accounts.md) · [한국어](../ko/accounts.md) · [Italiano](accounts.md)

Ogni client si autentica. Un box Kodi sulla LAN, uno dietro una VPN e uno su internet sono trattati
allo stesso modo: ognuno presenta una **chiave API** oppure un **nome utente e una password**, e
l'account deve essere stato approvato da un amministratore. Non c'è alcun token API condiviso
nell'ambiente del backend e nessuna eccezione basata sull'indirizzo.

## L'interfaccia web

Apri `http://<host>:<port>/web` nel browser. È volutamente piccola: accesso, registrazione, una
dashboard con i valori che serve al box Kodi e una pagina amministratore per approvare le persone.

| Pagina | Cosa fa |
| --- | --- |
| `/web/register` | Crea un account. Resta in attesa di approvazione prima che una credenziale funzioni. |
| `/web/login` | Accede con nome utente e password e apre una sessione del browser. |
| `/web/dashboard` | Mostra indirizzo del backend, nome utente, stato della chiave API e il pulsante per crearla o revocarla. Cambia anche la password. |
| `/web/admin/users` | Solo amministratori: approva gli account in attesa, disabilita, abilita o elimina. |

L'interfaccia risponde su qualunque indirizzo raggiunga il servizio: un IP LAN, un indirizzo VPN o
il nome pubblico servito da un reverse proxy. La pagina di accesso mostra l'indirizzo su cui è stata
aperta, quindi il valore da incollare nell'add-on viene dalla pagina stessa che stai guardando. Un
dispositivo che non riceve risposta non sta raggiungendo il servizio:
[risoluzione dei problemi](troubleshooting.md#linterfaccia-web-non-si-apre-da-un-altro-dispositivo)
passa in rassegna i percorsi.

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
