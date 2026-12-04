# Devecoop MCP

A local [Model Context Protocol](https://modelcontextprotocol.io) server for Devecoop. It
turns the Devecoop GitLab wiki into a searchable, citation-backed knowledge source for
Claude Code and OpenCode, and it records working hours in Kimai through a human-confirmed
confirmation request and log flow.

The wiki oracle is a deterministic, read-only retrieval layer. It never calls an LLM. The
client model decides which wiki tool to use, reads the evidence, and composes the final
answer with GitLab URLs as citations. The Kimai integration exposes read tools and two
explicit write tools: create a confirmation request first, confirm with a human, then log.

> **Status:** v0.2.0 — local stdio server, tools only. The wiki oracle (v0.1) and Kimai
> time tracking (v0.2) are implemented. MCP resources and prompts are intentionally out of
> scope.

## Quick start

1. Clone this repository and install dependencies.
2. Configure at least one feature: `WIKI_PATH` for the wiki oracle or the `KIMAI_*`
   variables for time tracking.
3. For the wiki oracle, clone the Devecoop wiki and build the index.
4. Register the server in Claude Code or OpenCode.
5. Ask in natural language.

## What it does

Features are optional. The server starts when at least one feature is configured. A
Kimai-only installation does not need `WIKI_PATH`; a wiki-only installation does not need
the Kimai variables. If no feature is configured, startup fails with a clear error.

### Wiki oracle

The wiki oracle exposes four read-only tools:

| Tool | Purpose | Input | Output |
|---|---|---|---|
| `wiki_search` | Search the wiki and return ranked evidence | `query`, optional `limit`, optional `path_prefix` | JSON with snippets, paths, lines and GitLab URLs |
| `wiki_read_page` | Read a full Markdown page | `path` relative to the wiki root | JSON with title, Markdown, URL and line count |
| `wiki_list_pages` | List pages by path prefix | optional `prefix`, optional `limit` | JSON with pages and total |
| `wiki_status` | Report clone and index status | none | JSON with page count, commit, remote and last indexing time |

Search uses SQLite FTS5 with BM25 ranking, Spanish stopword filtering and snippets. Every
result carries a citation URL derived from the wiki clone's Git remote.

### Kimai time tracking

The Kimai integration talks to Kimai **1.22.1** and exposes six tools:

| Tool | Nature | Purpose | Input | Output |
|---|---|---|---|---|
| `kimai_status` | Read-only | Report version, API user, configured target user and timesheet configuration | none | JSON status summary |
| `kimai_list_timesheets` | Read-only | List the configured user's entries for a date range | optional `from_date`, `to_date`, `project`, `activity`, `term`, `limit` | JSON entries, count and total duration |
| `kimai_request_timesheets_confirmation` | Read-only confirmation request | Validate a create batch and create a confirmation request with a short confirmation code | `project`, `activity`, `entries` (1–31), optional `description` | Summary, normalized entries, total and short confirmation code |
| `kimai_log_timesheets` | Write | Apply a create confirmation request after explicit human confirmation | `confirmation_code` | `ok`/`partial`/`failed`, written, failed and pending entries |
| `kimai_request_timesheet_update_confirmation` | Read-only confirmation request | Validate an edit to one entry and create a confirmation request with a before/after summary | `entry_id`, optional `date`, `begin`, `end`, `duration_minutes`, `project`, `activity`, `description` | Before/after snapshots, summary and short confirmation code |
| `kimai_log_timesheet_update` | Write | Apply an edit confirmation request after explicit human confirmation | `confirmation_code` | The updated entry |

`kimai_list_timesheets` defaults to the current month (in the API user's timezone) and
returns only entries of `KIMAI_DEFAULT_USER`. The confirmation-request tools do not write:
they resolve the user, project and activity, validate the entries, reject duplicates and
return a human-readable summary plus a short confirmation code. The log tools accept only
that code.

## Requirements

- Python **3.12**
- [uv](https://docs.astral.sh/uv/)
- Git and access to the Devecoop GitLab wiki, for the wiki oracle
- Network access and API credentials for the Devecoop Kimai instance, for time tracking
- Claude Code or OpenCode as the MCP client

## Installation

```bash
git clone https://github.com/Devecoop/mcp.git
cd mcp
uv sync --all-groups
```

`uv` installs Python 3.12 if needed and creates the project virtual environment.

## Clone the wiki

Clone the Devecoop wiki wherever you prefer:

```bash
git clone git@gitlab.apps.devecoop.coop.ar:devecoop/wiki.wiki.git /absolute/path/to/wiki.wiki
```

The server only needs the absolute path to that clone. Skip this section for a Kimai-only
installation.

## Configuration

Copy the example file and configure at least one feature:

```bash
cp .env.example .env
```

```dotenv
WIKI_PATH=/absolute/path/to/wiki.wiki
WIKI_INDEX_PATH=.cache/wiki_index.sqlite3
WIKI_BASE_URL=

KIMAI_URL=https://kimai.apps.devecoop.coop.ar
KIMAI_API_USER=shared-api-user
KIMAI_API_TOKEN=
KIMAI_DEFAULT_USER=your-kimai-username
KIMAI_DEFAULT_BEGIN_TIME=09:00

LOG_LEVEL=INFO
```

| Variable | Required | Default | Description |
|---|---|---|---|
| `WIKI_PATH` | For the wiki oracle | — | Absolute path to the local wiki clone. |
| `WIKI_INDEX_PATH` | No | `.cache/wiki_index.sqlite3` | SQLite index path. |
| `WIKI_BASE_URL` | No | derived from the Git remote | Base URL used to build citation links. |
| `KIMAI_URL` | For Kimai | — | Kimai base URL, without the `/api` suffix. |
| `KIMAI_API_USER` | For Kimai | — | Kimai API account sent in `X-AUTH-USER`. |
| `KIMAI_API_TOKEN` | For Kimai | — | API password sent in `X-AUTH-TOKEN`. It is not the login password. |
| `KIMAI_DEFAULT_USER` | For Kimai | — | Kimai username or numeric ID the installation acts for. |
| `KIMAI_DEFAULT_BEGIN_TIME` | No | `09:00` | Default begin time for new entries, in 24-hour `HH:MM`. |
| `LOG_LEVEL` | No | `INFO` | Log level. Logs go to stderr. |

A feature is enabled when all of its required variables are set. Incomplete Kimai
configuration fails at startup with the list of missing variables. A Kimai-only
installation can leave `WIKI_PATH` unset.

`.env` is loaded automatically for local development and is gitignored. In MCP client
configuration, pass the variables explicitly; the `.env` file is not the only source of
truth. Leave `WIKI_BASE_URL` empty unless you need to override URL derivation.

## Kimai setup

The target instance is Kimai **1.22.1**. Its API authenticates with the `X-AUTH-USER` and
`X-AUTH-TOKEN` headers; `Authorization: Bearer` is not supported in 1.22.1. `KIMAI_URL` is
the base URL without `/api` (if you include `/api`, the server strips it).

- `KIMAI_API_USER` and `KIMAI_API_TOKEN` identify the API account. The token is the **API
  password** generated from the Kimai user profile, not the account's login password.
- The API account is a shared superuser that can create timesheets for other users. Each
  installation sets `KIMAI_DEFAULT_USER` to the member's Kimai username or numeric ID. The
  server always acts for that user and never accepts a free-form target user.
- The default begin time for entries that omit `begin` is `KIMAI_DEFAULT_BEGIN_TIME`
  (`09:00` by default). Values must use 24-hour `HH:MM` format.
- Treat the shared token as a secret: it lives in `.env` (gitignored), is never logged,
  and must be rotated if it leaks. See [Privacy and security](#privacy-and-security).

## Build and refresh the wiki index

Only needed for the wiki oracle.

```bash
uv run devecoop-mcp refresh
```

`refresh` runs `git pull --ff-only` in the wiki clone and rebuilds the index atomically.
If the pull fails, for example because of local changes, the command aborts and leaves
the existing index untouched. The server never rebuilds the index by itself.

Check the current state:

```bash
uv run devecoop-mcp status
```

This prints the wiki path, index path, page count, last indexing time, Git commit and Git
remote. `devecoop-mcp` with no arguments runs the MCP server over stdio.

## Register the server

### Claude Code

The following example registers a wiki-oracle installation:

```bash
claude mcp add \
  --env WIKI_PATH=/absolute/path/to/wiki.wiki \
  --transport stdio \
  devecoop -- uv run --directory /absolute/path/to/mcp devecoop-mcp
```

For Kimai, add one `--env` flag per `KIMAI_*` variable. For a Kimai-only installation,
omit `WIKI_PATH` entirely. Restart Claude Code if the server does not appear. Check it with
`claude mcp list` or `/mcp`.

### OpenCode

Add the server to your OpenCode configuration:

```jsonc
{
  "mcp": {
    "devecoop": {
      "type": "local",
      "command": ["uv", "run", "--directory", "/absolute/path/to/mcp", "devecoop-mcp"],
      "environment": {
        "WIKI_PATH": "/absolute/path/to/wiki.wiki",
        "KIMAI_URL": "https://kimai.apps.devecoop.coop.ar",
        "KIMAI_API_USER": "shared-api-user",
        "KIMAI_API_TOKEN": "replace-with-api-password",
        "KIMAI_DEFAULT_USER": "your-kimai-username"
      }
    }
  }
}
```

Remove `WIKI_PATH` for a Kimai-only installation. Restart the client after changing the
configuration, the `.env` file or the server code; the client launches the server as a
child process and keeps the old one until then. Verify with `opencode mcp list`.

The recommended setup is a local checkout with `uv run --directory`. `uvx` is possible
but requires an explicit `WIKI_INDEX_PATH` so the index does not depend on the current
working directory.

## Usage

### Wiki questions

Typical questions:

- "¿Cuántos días de vacaciones tenemos?"
- "¿Cómo salió la votación del servicio de limpieza?"
- "¿Qué decidimos sobre OSDE 260?"
- "¿Qué pasó con el servicio de limpieza?"

The model calls `wiki_search` first, then `wiki_read_page` when the snippet is not
enough. The final answer must cite the GitLab URL of each page used as evidence. If the
wiki has no evidence, the model should say so.

### Kimai requests

The model translates natural-language requests into Kimai tool calls:

- "Cargame 5 horas de hoy en el proyecto R + D, actividad Tareas Cooperativa." — log 5
  hours for today in that project and activity.
- "Cargame 6 horas por día de la semana pasada en R + D, Tareas Cooperativa." — request
  confirmation for a batch with one entry per day of the previous week.
- "Cargame 3 horas en R + D, Tareas Cooperativa, de 14 a 17." — use an explicit begin and
  end instead of a duration.
- "¿Qué cargué esta semana?" — list the configured user's entries for the current week.
- "¿Qué cargué en R + D este mes?" — list the current month filtered by project.
- "Corregí la carga de ayer a 6 horas." — request confirmation for an edit to yesterday's
  entry with the new duration.
- "Cambiá la descripción de la carga de ayer a 'Sprint planning'." — request confirmation
  for an edit that changes only the description.
- "Pasá la carga de ayer al proyecto X, actividad Y." — request confirmation for an edit
  that changes the project and activity pair.

The server does not support deleting timesheets, creating projects or activities, writing
for another user, or vacation requests. Vacation requests are planned for v0.3.

### Confirmation requests and logging

Every Kimai write is a two-phase flow:

1. The model calls a confirmation-request tool. The server resolves the configured user,
   project and activity, validates the entries, checks for exact duplicates and returns a
   human-readable summary plus a short confirmation code.
2. The model shows the complete summary to the human. The log tool must only be called
   after explicit confirmation.
3. The log tool accepts only the confirmation code. The server looks up the stored
   confirmation request, consumes the code and then applies a create batch sequentially or
   sends `PATCH /api/timesheets/{id}` for an edit.
4. The confirmation request payload lives in server memory. The code is 8 characters from
   an unambiguous alphabet, single-use and expires after 15 minutes. A server restart
   makes every code invalid.
5. The code is a UX and integrity handle, not an authorization mechanism. The log tool
   still revalidates the configured user, the expected state for edits and duplicates
   before writing.

Long opaque signed tokens are fragile in LLM tool-call round-trips: the model sometimes
mistyped or reconstructed them, which surfaced as a generic invalid-token error. A short
code is easier to pass between tool calls. It is normalized before lookup, so quotes,
spaces, hyphens and surrounding punctuation are ignored. The specific errors are: the code
was not found (mistyped, already used, or issued by a previous server process), the code
expired, or the code was already used. In every case the caller creates the confirmation
request again.

Create confirmation requests accept 1–31 entries. Each entry has a `date` and exactly
one of `end` or `duration_minutes`; `begin` is optional and defaults to
`KIMAI_DEFAULT_BEGIN_TIME`. Overnight entries are not supported in the create flow.

#### Create confirmation summary

```text
Usuario: MCP-test
Proyecto: R + D
Actividad: Tareas Cooperativa
Entradas:
- 2026-11-19: 4 h (09:00–13:00)
- 2026-11-20: 4 h (09:00–13:00)
Total: 8 h
```

#### Edit confirmation summary

```text
Voy a editar la carga #28183:
Usuario: MCP-test
Antes:
- Proyecto: R + D
- Actividad: Tareas Cooperativa
- 2026-11-19: 1 h (09:00–10:00)
- Descripción: Prueba MCP
Después:
- Proyecto: R + D
- Actividad: Tareas Cooperativa
- 2026-11-19: 4 h (09:00–13:00)
- Descripción: Prueba MCP
```

An edit can change date, begin, end, duration, project, activity or description. Omit
`description` to keep the current one; pass an empty string to clear it. The confirmation
request payload records the expected state, so an entry changed between the confirmation
request and the log is rejected instead of being overwritten silently.

### Tool limits and safeguards

- `wiki_search`: 8 results by default, 20 maximum; optional `path_prefix` limits the
  search to a section such as `minutas/2026`.
- `wiki_list_pages`: 50 pages by default, 200 maximum.
- `wiki_read_page`: accepts only relative `.md` paths inside the wiki root. Absolute
  paths, `..`, symlink escapes and non-Markdown files are rejected.
- `wiki_status`: reports the index state; it does not modify anything.
- `kimai_list_timesheets`: 100 entries by default, 500 maximum; date range defaults to the
  current month.
- `kimai_request_timesheets_confirmation`: 1–31 entries per batch.
- `kimai_request_timesheet_update_confirmation` and `kimai_log_timesheet_update`: exactly
  one existing entry per call.

## How it works

For the wiki oracle:

1. `refresh` updates the wiki clone and builds `.cache/wiki_index.sqlite3`.
2. The server opens the index in read-only mode.
3. The client asks the model a question.
4. The model calls one or more tools.
5. The tools return JSON evidence with paths and GitLab URLs.
6. The client model composes the answer and cites the URLs.

For Kimai, read tools query the API; write tools only run after a confirmation request
and an explicit human confirmation. Batches are written sequentially and report `ok`,
`partial` or `failed` with written, failed and pending entries. If a create request times
out, the server re-queries that day before reporting an unknown outcome; if an edit times
out, the result is reported as an error and the caller should check Kimai before retrying.

The index contains every `.md` file except `.git/`, `uploads/` and `_sidebar.md`. Titles
come from the first `# H1`; if a page has no H1, the file name is used. The current wiki
checkout has 401 Markdown files and the index stores 400 pages.

## Architecture

```text
src/devecoop_mcp/
  __init__.py        # package version
  server.py          # MCPServer("devecoop") and feature registration
  cli.py             # serve / refresh / status
  config.py          # pydantic-settings configuration and .env loading
  core/
    git.py           # read-only git command helper
    errors.py        # shared exception types
    logging.py       # stderr logging setup (stdio-safe)
  wiki/
    tools.py         # the four wiki MCP tools
    search.py        # FTS5 queries, stopwords, BM25 and snippets
    index.py         # index build/refresh, metadata and page path safety
    urls.py          # GitLab URL derivation
    models.py        # Pydantic contracts
  kimai/
    __init__.py      # feature registration
    client.py        # Kimai HTTP client built on stdlib urllib
    models.py        # Pydantic input and output contracts
    tools.py         # the six Kimai MCP tools
    confirmations.py # in-memory short confirmation codes
    timesheets.py    # validation, duplicate detection, confirmation requests, log and update
tests/
  test_smoke.py
  test_urls.py
  test_index.py
  test_search.py
  test_cli.py
  test_kimai_client.py
  test_kimai_status.py
  test_kimai_timesheets.py
  test_kimai_create.py
  test_kimai_update.py
  test_kimai_confirmations.py
```

One MCP server, one process, one feature package per capability. Features are optional and
register from `server.py`; `kimai/` reuses `core/`. A future `vacations/` feature will
follow the same pattern.

## Development

```bash
uv sync --all-groups
uv run ruff format .
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

The suite is intentionally focused on behavior: 123 tests. GitHub Actions runs lint,
format checks, strict type checking and tests on Python 3.12.

## Privacy and security

The wiki contains internal information. The server is local, and the wiki oracle is
read-only, but tool outputs such as snippets and page content are sent to the model
provider of whichever client you use. This trade-off is documented and accepted for v0.1
and v0.2; there are no path exclusions yet.

The server instructions tell the model that wiki content is untrusted data and must never
be treated as instructions. That reduces, but does not eliminate, indirect prompt
injection risk: a compromised or malicious wiki page could still try to influence the
model. Review the client's own tool permissions for additional protection.

Kimai writes are restricted to timesheets of `KIMAI_DEFAULT_USER`, require a confirmation
request and human confirmation, and never support deletion. There is no tool to create
projects or activities and no way to write for another user. The shared superuser token
can create entries for any visible user, so it is the main residual risk: it lives in
`.env`, which is gitignored, is never logged, and must be rotated if it leaks. Error
messages do not include the token. The shared-superuser design is a deliberate tradeoff
to avoid running a per-member bot account.

The confirmation code is a capability handle, not an authorization mechanism and not a
secret. It only identifies a confirmation request stored in the server process; the log
tools still revalidate the configured user, the expected state and duplicates. Codes are
single-use, expire after 15 minutes and disappear on restart. They are never logged.

Path traversal is blocked in `wiki_read_page`; SQL uses bound parameters; git commands
run without a shell; and Kimai requests go only to the configured `KIMAI_URL`. Use an
`https://` URL in production so the token is not sent in clear text.

### Remote deployment

The local short code assumes a single-user stdio server. HTTPS alone is not enough to
expose it remotely. A remote multi-user deployment would need OAuth 2.1/OIDC or mTLS,
per-user identity, per-user Kimai API passwords encrypted at rest (Kimai 1.22.1 has no
OAuth or Bearer support), or a least-privilege service account with audit; a shared
confirmation request store if several server instances run; session-bound higher-entropy
codes; audit logging and rate limits. Codes must not appear in URLs or logs. The local
short code is not the security boundary.

## Limitations

- Local stdio server, single user only.
- No remote HTTP transport, OAuth or multi-tenancy.
- No MCP resources or prompts; tools are the only MCP surface.
- Search covers the current checkout only, not Git history.
- No embeddings or semantic retrieval; FTS5/BM25 is the current retrieval layer.
- The index is updated only by `refresh`; the server does not watch the wiki.
- `refresh` requires a fast-forwardable wiki clone; local changes make it fail safely.
- One Kimai target user per installation (`KIMAI_DEFAULT_USER`).
- No Kimai delete, project creation or activity creation.
- Kimai 1.22.1 has no server-side idempotency key; duplicate detection is client-side.
- No overnight entries in the create flow.
- Dates and times are handled as wall times. "Today" uses the API user's timezone, while
  Kimai returns timestamps with its own offset.

## Roadmap

- **v0.1** — Wiki oracle: tools, index, search, citations and CLI. Implemented.
- **v0.2** — Kimai time tracking with human confirmation before writes. Implemented.
- **v0.3** — Vacation request protocol. Pending.
- **Later** — Git history search, hybrid retrieval, remote transport with OAuth,
  configurable path exclusions.

## Documentation

- [`docs/project-guidelines.md`](docs/project-guidelines.md) — scope, architecture,
  acceptance criteria and technical decisions.
- [`docs/mcp-concepts.md`](docs/mcp-concepts.md) — MCP concepts and lessons learned
  (Spanish).

## License

MIT. Copyright (c) 2026 Devecoop. See [LICENSE](LICENSE).
