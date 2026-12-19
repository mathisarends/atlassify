# Contributing

## Checks

Run the same static checks as CI and the offline tests with

```sh
uv sync --locked --all-extras
uv run prek run --all-files
uv run pytest --cov=atlassify
uv build
```

Run `uv run prek install` once to enable the [commit hooks](.pre-commit-config.yml)
in a checkout. The hooks check the lockfile, Ruff lint and formatting, Smelt,
ty and Pyright. They leave the source files untouched. Both type checkers
cover `atlassify` and `tests` with Python 3.12 as the target.

## House policy

The [Smelt policy](smelt.yml) keeps ADF independent of HTTP and the shared
core independent of both products. Jira and Confluence can use ADF and core.
Only the top-level facade combines both clients. Mirror a module such as
`atlassify/jira/meta.py` in `tests/jira/test_meta.py`.

Use `JsonValue` for JSON fields whose keys come from Atlassian. Build ADF
with the typed nodes and builders. Keep fallbacks for incomplete or unknown
nodes in the Markdown renderer so outgoing documents stay strictly validated.
In async tests, inject a clock or wait for an event instead of sleeping or
asserting on elapsed time.

```sh
uv run smelt context atlassify/jira/meta.py --guide
uv run smelt check --changed --base origin/main --fail-on warning --format concise
uv run smelt check --fail-on warning --format concise
uv run ty check --error-on-warning
uv run pyright --warnings
```

## Live tests

Local tests use `httpx2.MockTransport`, synthetic fixtures and the official
ADF schema. [Live tests](tests/test_live.py) are excluded by default. To run
them, choose a disposable project and space where the account can create,
edit, attach and delete content. Choose an issue type with standard required
fields and labels enabled. The tests delete the created issue and move the
test page to trash in cleanup blocks, which needs `write:jira-work` and
`delete:page:confluence` under OAuth.

- Set `ATLASSIFY_SITE`, `ATLASSIFY_PROJECT`, `ATLASSIFY_SPACE`,
  `ATLASSIFY_ISSUE_TYPE` (default `Task`) and `ATLASSIFY_CLOUD_ID`.
- Basic auth uses `ATLASSIFY_EMAIL` and `ATLASSIFY_API_TOKEN`.
  OAuth uses `ATLASSIFY_CLIENT_ID`, `ATLASSIFY_CLIENT_SECRET` and a private
  `ATLASSIFY_TOKEN_FILE` (default `.atlassify-tokens.json`) containing a
  serialized `Tokens` pair. The test updates that file on rotation.
- Run `uv run pytest -m live`, or add `-k basic` or `-k oauth`.
  For nightly GitHub runs, set the site, project, issue type, space and
  cloud ID as repository variables and credentials as repository secrets.
  Use `ATLASSIFY_OAUTH_TOKENS` for the serialized pair and
  `ATLASSIFY_SECRET_WRITER` for a repository-scoped token with Secrets write
  permission so the job can replace that secret after rotation. The workflow
  runs on main when the site variable is configured, outside pull requests.

## Releases

Configure the [PyPI trusted publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
for `release.yml` and the `pypi` environment. Verify both live contracts,
update the [changelog](CHANGELOG.md) and tag the matching version, e.g.
`v0.1.0`. The release workflow checks the tag and publishes the tested
source distribution and wheel using OIDC.

Versions follow SemVer. Before 1.0, minor versions may introduce breaking
changes. OpenTelemetry is planned for 0.2.
