# Contributing

English · [한국어](CONTRIBUTING.ko.md) · [Italiano](CONTRIBUTING.it.md)

Thanks for helping. The long version lives at
[docs/en/contributing.md](docs/en/contributing.md); this page is the short version.

## Rules that are not negotiable

- **No secrets in the repository.** No credentials, tokens, cookies, session files, hostnames, LAN
  addresses or personal paths — in code, docs, tests, fixtures, logs or screenshots.
  `scripts/check_no_secrets.py` runs in CI and fails the build on a match.
- **Fixtures are sanitized and are tests only.** Strip session ids, cookies, account identifiers and
  callback tokens; keep the structure. Nothing is ever served from a committed file at runtime.
- **Respect the sources.** Maximum one poll every ten minutes per adapter, conditional GET, backoff,
  honest `User-Agent`, no bypass of access controls.
- **Neutral language.** No "piracy", "cracked", "warez", "illegal", "scene" or "rip" in names, docs,
  commits, issues or release notes.
- **MIT in, MIT out.** Code derived from another project keeps that project's licence and attribution.
- **Three languages stay in sync.** English is the default; Korean and Italian are updated in the same
  change.

## Development

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
python3 scripts/check_no_secrets.py
```

Docs:

```sh
pip install -r requirements-docs.txt
mkdocs serve
```

CI never touches the network: parser tests run against committed fixtures only. A live smoke test per
adapter is run by hand on a machine allowed to reach the source and reported in the pull request.

## Releasing

One roadmap step per release. The changelog entry goes into `CHANGELOG.md` (Keep a Changelog) and the
release is published from the `release` workflow (`workflow_dispatch`), which extracts that section.
