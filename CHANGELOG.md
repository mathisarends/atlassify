# Changelog

## 0.1.0 (unreleased)

- Async clients for Jira Cloud v3 and Confluence Cloud v2 with a shared HTTP/2 pool.
- Basic API tokens and OAuth 2.0 (3LO) with rotating refresh tokens.
- Typed ADF documents, issue creation metadata and duplicate checks.
- Jira custom fields validate JSON values and ADF documents when creating
  or updating issues. Other Python objects raise a validation error.
- Versioned page updates, title-based upsert, remote links, comments and attachments.
- `OAuthApp` serves many tenants over one pool. Token stores provide a rotation
  lock, tokens are cached in memory and carry their scopes.
- `ReauthorizationRequired` and `InsufficientScope` errors. A missing scope no
  longer triggers a token refresh.
- API tokens with scopes through `BasicTokenAuth(..., cloud_id=...)`.
- `Retry-After` is honored up to `RetryPolicy.max_retry_after_seconds`.
- Uploads from bytes or paths that stream from disk, with a longer timeout.
  Confluence uploads replace files of the same name.
- Media nodes, `adf.from_markdown` and `adf.to_markdown`.
- Markdown rendering uses 1 when it cannot read a heading level or the
  starting number of an ordered list.
- Jira system fields on create, projects, users, transitions, issue links,
  comment reads and browser links. Confluence space list, CQL search and
  browser links.
- Development checks use Smelt 0.34.0. Module names keep at most two
  underscore-separated parts and no shared prefix among imported siblings.
  Pydantic unions discriminate on `type`, and frozen models hold no mutable
  collections. Duplicate string enums, repeated `Annotated` parameters and
  mutually exclusive boolean flags are errors.
  Tests import no other test module, and methods that return their own type
  are annotated with `Self`.
  README, CONTRIBUTING and the guides in `docs/` have word budgets and keep
  paragraphs within 60 words.

### Breaking

These changes affect installations from GitHub before this version.

- `RetryPolicy` names the unit of its delays.

  ```python
  # before
  RetryPolicy(base_delay=0.5, max_delay=30, max_retry_after=60)
  # after
  RetryPolicy(base_delay_seconds=0.5, max_delay_seconds=30, max_retry_after_seconds=60)
  ```

- `oauth.authorization_url` takes everything after the client ID by keyword.
  `OAuthApp.authorization_url` is unchanged.

  ```python
  oauth.authorization_url(client_id, redirect_uri, scopes, state)  # before
  oauth.authorization_url(
      client_id, redirect_uri=redirect_uri, scopes=scopes, state=state
  )  # after
  ```

- `InMemoryTokenStore`, `OAuth3LO`, `TenantLocks`, `TokenStore` and `Tokens` left
  `atlassify.core`, and `atlassify.core.oauth` is gone. Import them from
  `atlassify` or `atlassify.oauth`.

  ```python
  from atlassify.core import Tokens  # before
  from atlassify import Tokens  # after
  ```

- Wrong arguments raise `InvalidArgument` instead of a plain `ValueError`. It
  derives from both `AtlassianError` and `ValueError`, so `except ValueError`
  still works, while `except AtlassianError` now catches these errors too.
- The `type` of ADF nodes, marks and media attributes is a member of the new
  `NodeType`, `MarkType` and `MediaSource` enums in `atlassify.adf.nodes`.
  Members equal their wire strings, and validation and JSON output are
  unchanged. `model_dump()` contains the members; use
  `model_dump(mode="json")` where a plain `str` is required, e.g. for YAML.

  ```python
  Text(type="text", text="a")  # before, now rejected by type checkers
  Text(text="a")  # after
  ```

- `adf.from_markdown` no longer accepts `media=None`. Omit the argument or pass
  an empty mapping.

  ```python
  adf.from_markdown(text, media=None)  # before
  adf.from_markdown(text)  # after
  ```

- `API.page` and the fetch functions of `OffsetPaginator`, `TokenPaginator` and
  `CursorPaginator` return the model `atlassify.core.Page` instead of a
  dictionary. The `parse` callback receives an `object`.

  ```python
  async def fetch(start: int) -> Page:
      return {"values": [], "isLast": True}  # before
      return Page.model_validate({"values": [], "isLast": True})  # after


  data["results"]  # before
  page.raw["results"]  # after
  ```
