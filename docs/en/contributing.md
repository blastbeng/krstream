# Contributing

Language: [English](contributing.md) · [한국어](../ko/contributing.md) · [Italiano](../it/contributing.md)

Contributions are welcome: adapters, parser fixes, translations, documentation. The repository is
public, so treat every byte as public.

## Ground rules

- **No secrets, ever.** No credentials, tokens, cookies, session files, hostnames, LAN addresses or
  personal paths in code, docs, tests, logs or screenshots. `scripts/check_no_secrets.py`
  runs in CI and fails the build on a match.
- **No captured pages in the tree.** Test input is built in code (`backend/tests/pages.py`): a
  sanitized capture is what you read while writing the generator, not what you commit.
- **Tests are tests, not data.** Nothing is ever served from a stored page at runtime.
- **Politeness is a feature.** No poll faster than ten minutes per adapter, no retry storms, no
  bypassing a source's access controls.
- **Neutral language.** This project deals with unofficial community sources: no words like
  "piracy", "cracked", "warez", "illegal", "scene" or "rip" in names, docs, commits or releases.
- **MIT in, MIT out.** By contributing you agree your code is released under the project licence.
  Code derived from another project keeps that project's licence and attribution.

## Development

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
```

Documentation:

```sh
pip install -r requirements-docs.txt
mkdocs serve
```

Everything CI lints or tests must pass locally first. CI never touches the network: parser tests run
against pages generated in code.

## Tests

- Unit tests for parsers, using the in-code pages; a parser test must fail when the generated page
  stops matching the parser.
- One live smoke test per adapter is run by hand on a machine that is allowed to reach the source,
  and its result is reported in the pull request, not replayed in CI.
- Every bug fix for a parser comes with the smallest change to the in-code page that reproduces the
  break.

## Layout

| Path | Contents |
| --- | --- |
| `backend/` | FastAPI service, adapters, poll loop, database, tests |
| `addon/` | Kodi add-on, packaged as a zip by CI |
| `scripts/` | Deployment, release and repository hygiene scripts |
| `docs/` | Documentation site, English / Korean / Italian |
| `.github/workflows/` | Lint, tests, image build, image publish, add-on packaging, Pages, release draft |

## Commits and releases

- Small, focused commits; one roadmap step per release.
- The container image is built and published by the pipeline, never from a workstation. A release
  publishes exactly two tags from one build — the immutable `<version>` and `latest`, the same
  digest; a branch push compiles the image and publishes nothing. The stack runs `latest`. The
  pipeline logs in with repository secrets, which are never written into a committed file.
- Release notes come from `CHANGELOG.md` (Keep a Changelog format) and are published from a
  `workflow_dispatch` run, not by hand.
- English is the default; Korean and Italian translations are updated in the same change as the
  English text.

## Language policy

English is the default (`README.md`, `docs/en/`). Korean (`README.ko.md`, `docs/ko/`) and Italian
(`README.it.md`, `docs/it/`) are kept in sync on every release; a pull request that changes behaviour
and not the three language versions is incomplete.

## Reporting issues

Include the `/v1/health` output, the adapter name, the endpoint and status code, and redacted logs.
Never paste tokens, cookies, hostnames or LAN addresses.
