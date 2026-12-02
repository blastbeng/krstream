# Contribuire

[English](CONTRIBUTING.md) · [한국어](CONTRIBUTING.ko.md) · Italiano

Grazie per l'aiuto. La versione estesa è in [docs/it/contributing.md](docs/it/contributing.md); questa è
quella breve.

## Regole non negoziabili

- **Nessun segreto nel repository.** Niente credenziali, token, cookie, file di sessione, hostname,
  indirizzi LAN o percorsi personali — in codice, documenti, test, log o screenshot.
  `scripts/check_no_secrets.py` gira in CI e fa fallire la build al primo riscontro.
- **Nessuna pagina catturata nel repository.** Gli input dei test si generano in codice
  (`backend/tests/pages.py`): una cattura sanificata è ciò che leggi mentre scrivi il generatore, non
  ciò che committi. A runtime non si serve mai nulla da una pagina memorizzata.
- **Rispetta le sorgenti.** Al massimo un polling ogni dieci minuti per adapter, GET condizionale, backoff,
  `User-Agent` onesto, nessuna elusione dei controlli di accesso.
- **Linguaggio neutro.** Niente "piracy", "cracked", "warez", "illegal", "scene" o "rip" in nomi, documenti,
  commit, issue o note di release.
- **MIT in, MIT out.** Il codice derivato da un altro progetto mantiene licenza e attribuzione di quel
  progetto.
- **Tre lingue sincronizzate.** L'inglese è la lingua predefinita; coreano e italiano si aggiornano nella
  stessa modifica.

## Sviluppo

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
python3 scripts/check_no_secrets.py
```

Documentazione:

```sh
pip install -r requirements-docs.txt
mkdocs serve
```

La CI non usa mai la rete: i test dei parser girano solo su pagine generate in codice. Uno smoke test dal vivo
per adapter si esegue a mano su una macchina autorizzata a raggiungere la sorgente e si riporta nella pull
request.

## Release

Un passo di roadmap per release. La voce di changelog va in `CHANGELOG.md` (Keep a Changelog) e la release
viene pubblicata dal workflow `release` (`workflow_dispatch`), che estrae quella sezione.
