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
the house policy copies, ty and Pyright. They leave the source files untouched. Both type checkers
cover `atlassify` and `tests` with Python 3.12 as the target.

## House policy

The [Smelt policy](smelt.yml) keeps ADF independent of HTTP and the shared
core independent of both products. Jira and Confluence can use ADF and core.
`atlassify.oauth` builds on core alone. Only the top-level facade combines
everything. Mirror a module such as `atlassify/jira/meta.py` in
`tests/jira/test_meta.py`.

Import siblings with a single dot and other packages absolutely through their
facade, e.g. `from atlassify.core import API`. Smelt rejects `..` imports.
Comments are forbidden and only protocols carry docstrings. Put a reason into
a name or a test, usage into the guides and Atlassian's quirks into the list
below. Raise `InvalidArgument` or another `AtlassianError`, never a builtin
exception.

Use `JsonValue` for JSON fields whose keys come from Atlassian. Build ADF
with the typed nodes and builders. Keep fallbacks for incomplete or unknown
nodes in the Markdown renderer so outgoing documents stay strictly validated.
In async tests, inject a clock or wait for an event instead of sleeping or
asserting on elapsed time.

```sh
uv run smelt context atlassify/jira/meta.py --guide
uv run smelt check --changed --base origin/main --fail-on warning --format concise
uv run smelt check --strict-coverage --fail-on warning --format concise
uv run ty check --error-on-warning
uv run pyright --warnings
```

`smelt.base.yml` and `ruff.base.toml` are copies of the shared house policy.
Never edit them. Put deviations into `smelt.yml` or `[tool.ruff]`, and run
`uv run house-policy sync` after raising the Smelt and `house-policy` pins.

Coding agents read the [Smelt skill](.agents/skills/smelt/SKILL.md). Refresh it
with `uv run smelt skill install --force` whenever the pinned Smelt version
changes.

## Atlassian and ADF quirks

- The API gateway answers a missing scope with 401 instead of 403. Refreshing
  the token cannot help, so `scope_mismatch` keeps it from being tried.
- Atlassian accepts a rotated refresh token again for ten minutes. A refresh
  can therefore be replayed after a network error, a code exchange cannot.
- `accessible-resources` returns one entry per product, not per site.
- An `httpx2.Request` built from a stream gets no default headers, so uploads
  set `Host` and the content headers themselves.
- Jira's create screen may lack a field, so a create leaves out empty values.
  An update sends every field that was set, because null clears it.
- Custom text fields only support phrase search in JQL. `issues.ensure`
  compares the stored value of every hit.
- Several transitions can lead to one status. Any of them satisfies
  `issues.transition`.
- Jira documents no lookup from an attachment to its media file. Its ID comes
  from the redirect of the content endpoint.
- ADF allows only a link next to the code mark, and editors expect text before
  a nested list.
- `IncomingDoc` tries `Doc` before the dictionary, which would accept any
  document.

## Live tests

Local tests use `httpx2.MockTransport`, synthetic fixtures and the official
ADF schema. [Live tests](tests/test_live.py) are excluded by default.

To run them, choose a disposable project and space where the account can create,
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
- For nightly GitHub runs, set the site, project, issue type, space and
  cloud ID as repository variables and credentials as repository secrets.
  The workflow runs on main when the site variable is configured, outside
  pull requests.
- The nightly run reads the serialized pair from `ATLASSIFY_OAUTH_TOKENS`.
  `ATLASSIFY_SECRET_WRITER` holds a repository-scoped token with Secrets
  write permission, so the job can replace that secret after rotation.

## Releases

Configure the [PyPI trusted publisher](https://docs.pypi.org/trusted-publishers/using-a-publisher/)
for `release.yml` and the `pypi` environment. Verify both live contracts,
update the [changelog](CHANGELOG.md) and tag the matching version, e.g.
`v0.1.0`. The release workflow checks the tag and publishes the tested
source distribution and wheel using OIDC.

Versions follow SemVer. Before 1.0, minor versions may introduce breaking
changes. OpenTelemetry is planned for 0.2.
