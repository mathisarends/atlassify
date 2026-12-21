# Jira

`JiraClient` works on its own as an async context manager, or as `atl.jira` on
the `Atlassian` facade.

## Issues

- `jira.meta.issue_types(project)`, `jira.meta.fields(project, issue_type_id)`
  and `jira.issues.search(jql)` are lazy async iterators. Use `async for`.
- `jira.issues.create(issue)` resolves issue type names and custom field
  display names. Numeric type IDs and `customfield_10042` also work. The
  resolver checks required fields, defaults and allowed values before the
  POST. Unambiguous select options are sent by ID, matched without regard to
  case. Use a field ID when names collide.
- The resolver caches create metadata for `metadata_ttl` seconds (default
  300). Call `jira.issues.resolver.clear()` after an administrator changes a
  screen.
- `IssueCreate` has `components`, `fix_versions` and `due_date` next to
  `labels`, `priority`, `assignee_account_id` and `parent`. `custom_fields`
  takes any other field on the screen by display name or ID, system fields
  included, e.g. `{"Environment": "Production"}`. Both `IssueCreate` and
  `IssueUpdate` accept JSON values or an `adf.Doc` for each custom field.
  Use `None` to clear a field on update.
- `jira.issues.get(key, fields=["summary", "labels"])` returns an `Issue`.
  Use `issue.fields.summary` for typed values and `issue.fields.raw` for
  unmodeled fields. `IssueRef.url` is Jira's API self link.
- `jira.issues.update(key, IssueUpdate(labels=["triaged"]))` replaces labels.
  Omitted fields stay unchanged. Set `assignee_account_id=None` to clear an
  assignee. Named custom fields trigger a project and issue type lookup. For
  edit-only fields use their IDs with Jira wire values.
- `jira.issues.add_comment(key, body)` accepts an ADF document and
  `jira.issues.comments(key, newest_first=True)` iterates over the thread.
- `jira.issues.transition(key, "Done")` takes a transition ID, a transition
  name or a target status and lists the available steps when none matches.
  `jira.issues.link("SHOP-1", "SHOP-2", "Blocks")` reads as SHOP-1 blocks
  SHOP-2. `jira.issues.web_url(key)` returns the browser link.
- `jira.projects.search(query)` iterates over visible projects.
  `jira.users.assignable(project, "ann")` finds account IDs for assignments
  and `jira.users.myself()` verifies a connection.

## Attachments and media

`jira.attachments.upload(key, files)` takes paths and `Upload(filename,
content)` objects, where the content is bytes or a path. A path streams from
disk in 1 MiB chunks and is read again when a rate limit or a token refresh
forces a second attempt. Uploads get five minutes to respond instead of the
general 30 seconds. `jira.attachments.settings()` reports the site's size limit.

`jira.attachments.media(attachment)` returns a media node that shows the file
inside a description or comment. Jira documents no lookup from an attachment
to its media file, so `media` reads the ID from the redirect of the attachment
content endpoint and raises `AtlassianError` when Jira answers differently.
`adf.image(url)` embeds an image that Atlassian can fetch by URL.

## Duplicate checks

`issues.ensure(issue, dedupe=Dedupe(key=..., on_duplicate="comment"))` hashes
the stable key with SHA-256 and uses the first 12 hex digits in an `fp-?`
label. It searches the project for matching issues outside the Done category.
On a hit, `on_duplicate="skip"` returns the existing issue and `"comment"`
adds the submitted description or a paragraph with the summary. The returned
`CreateResult.created` distinguishes the two outcomes.

To keep the fingerprint out of labels, pass
`Dedupe(key="checkout/coupon", strategy=CustomFieldFingerprint("Fingerprint"))`
from `atlassify.jira`. Configure a searchable text field on the create screen.
The client verifies the field value after JQL phrase search. Implement
`DedupeStrategy.prepare` to supply a different predicate and create payload.

Jira search is eventually consistent. A single client serializes matching
calls and remembers up to 1,024 recent creates for `dedupe_ttl` seconds
(default 30). Reuse it for a batch. Separate clients or processes can still
race. Set the TTL to zero to always query Jira.
