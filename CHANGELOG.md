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
- `Retry-After` is honored up to `RetryPolicy.max_retry_after`.
- Uploads from bytes or paths that stream from disk, with a longer timeout.
  Confluence uploads replace files of the same name.
- Media nodes, `adf.from_markdown` and `adf.to_markdown`.
- Markdown rendering uses 1 when it cannot read a heading level or the
  starting number of an ordered list.
- Jira system fields on create, projects, users, transitions, issue links,
  comment reads and browser links. Confluence space list, CQL search and
  browser links.
