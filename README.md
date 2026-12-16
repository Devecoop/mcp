docker run -d --name devecoop-mcp --restart unless-stopped -p 8000:8000 --env-file .env -v "/home/fedeg/workspace/devecoop/devecoop/wiki.wiki:/data/wiki:ro" mcp

deepseek v4 pro - bueno sion el flash
mark pokok

# Devecoop MCP

A [Model Context Protocol](https://modelcontextprotocol.io) server that turns the
Devecoop GitLab wiki into a searchable knowledge source for AI clients. The server
retrieves evidence from the wiki and returns structured JSON with the page path and
its GitLab URL, so the client can answer with verifiable citations.

> **Status: v0.1 in progress.** The index, search, page reading, page listing, the
> status tool, the four MCP tools, stdio and Streamable HTTP transports, bearer API
> keys, and the CLI `refresh`/`status`/`keygen` commands are implemented. The formal
> docs are still pending.

## Overview

The wiki is a GitLab wiki cloned locally as plain Markdown. Instead of reading files
one by one, a team member asks a natural-language question in Claude Code or OpenCode.
The model calls the wiki tools exposed by this server, gets back snippets, paths and
GitLab URLs, and composes the final answer citing the source pages.

The server never calls an LLM and never writes to the wiki. It is a deterministic,
read-only retrieval layer.

## v0.1 scope

Planned for the first release:

- Local MCP server over **stdio**, single user.
- Optional **Streamable HTTP** transport for shared deployments, authenticated with
  bearer API keys.
- Full-text search over a local wiki clone using **SQLite FTS5** and BM25 ranking.
- Read a Markdown page by relative path.
- List pages by path prefix.
- Report index and clone status.
- Results include a snippet, relative `path`, approximate `line` and GitLab `url`.
- `devecoop-mcp refresh` to run `git pull --ff-only` and rebuild the index atomically,
  plus `devecoop-mcp index` to rebuild from the local clone without pulling.
- MCP tools (`wiki_search`, `wiki_read_page`, `wiki_list_pages`, `wiki_status`).
- Minimal tests and GitHub Actions CI.

Out of scope for v0.1: Kimai time tracking, vacation workflows, MCP resources and
prompts, LLM synthesis inside the server, OAuth, semantic search/embeddings, and any
writes to the wiki.

## Requirements

- Python **3.12**
- [uv](https://docs.astral.sh/uv/)
- Git, plus access to the Devecoop GitLab wiki
- Claude Code or OpenCode as the MCP client
- Docker and Docker Compose for the container deployment (optional)

## Installation

```bash
git clone https://github.com/Devecoop/mcp.git
cd mcp
uv sync --all-groups
```

`uv` installs Python 3.12 if needed and creates the project virtual environment.

## Clone the wiki

Clone the Devecoop wiki wherever you prefer. The server only needs the absolute path.

```bash
git clone git@gitlab.apps.devecoop.coop.ar:devecoop/wiki.wiki.git /absolute/path/to/wiki.wiki
```

## Configuration

Copy the example file and set `WIKI_PATH` to the absolute path of the clone:

```bash
cp .env.example .env
```

```dotenv
WIKI_PATH=/absolute/path/to/wiki.wiki
WIKI_INDEX_PATH=.cache/wiki_index.sqlite3
WIKI_BASE_URL=
LOG_LEVEL=INFO

DEVECOOP_HTTP_HOST=127.0.0.1
DEVECOOP_HTTP_PORT=8000
DEVECOOP_HTTP_PATH=/mcp
DEVECOOP_HTTP_PUBLIC_URL=
DEVECOOP_API_KEYS=
```

| Variable | Required | Default | Description |
|---|---|---|---|
| `WIKI_PATH` | Yes | — | Absolute path to the local wiki clone (or the container path in Docker). |
| `WIKI_INDEX_PATH` | No | `.cache/wiki_index.sqlite3` | SQLite index path. |
| `WIKI_BASE_URL` | No | derived from the git remote | Base URL used to build citation links. |
| `LOG_LEVEL` | No | `INFO` | Log level. Logs go to stderr. |
| `WIKI_HOST_PATH` | Compose only | `/srv/deploy/wiki.wiki` | Host path of the wiki clone, bind-mounted at `/data/wiki`. |
| `DEVECOOP_HTTP_HOST` | No | `127.0.0.1` | HTTP bind host. Use `0.0.0.0` inside a container. |
| `DEVECOOP_HTTP_PORT` | No | `8000` | HTTP bind port. |
| `DEVECOOP_HTTP_PATH` | No | `/mcp` | HTTP endpoint path. |
| `DEVECOOP_HTTP_PUBLIC_URL` | Behind a proxy | derived | Absolute public URL of the MCP endpoint, including the scheme, for example `https://mcp.example.com/mcp`. |
| `DEVECOOP_API_KEYS` | For HTTP | — | Comma-separated API keys accepted as bearer tokens. |

`.env` is loaded automatically for local development and is gitignored. In MCP client
configuration, pass `WIKI_PATH` explicitly; the `.env` file is not the only source of
truth.

## Build the index

`refresh` pulls the wiki and rebuilds the index:

```bash
uv run devecoop-mcp refresh
```

It runs `git pull --ff-only` in the wiki clone and then rebuilds the index atomically.
If the pull fails, for example because of local changes, the command aborts and leaves
the existing index untouched.

`index` rebuilds from the local clone without touching the network. Use it when the
clone is already up to date, for example after pulling on the host:

```bash
uv run devecoop-mcp index
```

## Check status

```bash
uv run devecoop-mcp status
```

This prints the wiki path, index path, page count, last indexing time, git commit and
git remote.

## Register the server

### Claude Code

```bash
claude mcp add --transport stdio \
  --env WIKI_PATH=/absolute/path/to/wiki.wiki \
  devecoop -- uv run --directory /absolute/path/to/mcp devecoop-mcp
```

### OpenCode

Add the server to your OpenCode configuration:

```jsonc
{
  "mcp": {
    "servers": {
      "devecoop": {
        "type": "local",
        "command": ["uv", "run", "--directory", "/absolute/path/to/mcp", "devecoop-mcp"],
        "environment": {
          "WIKI_PATH": "/absolute/path/to/wiki.wiki"
        }
      }
    }
  }
}
```

The recommended setup is a local checkout with `uv run --directory`. `uvx` is possible
but requires an explicit `WIKI_INDEX_PATH` so the index does not depend on the current
working directory.

## Run over HTTP

The HTTP transport is the [Streamable HTTP](https://modelcontextprotocol.io/specification)
transport. It is meant for a shared deployment where several clients connect to one
server. Authentication uses static API keys sent as bearer tokens.

Generate one key per client and keep the generated value out of the repository:

```bash
uv run devecoop-mcp keygen
```

Add the keys to `.env` as a comma-separated list and set the public URL of the
endpoint:

```dotenv
DEVECOOP_API_KEYS=key-for-alice,key-for-bob
DEVECOOP_HTTP_HOST=0.0.0.0
DEVECOOP_HTTP_PORT=8000
DEVECOOP_HTTP_PUBLIC_URL=https://mcp.example.com/mcp
```

Start the server:

```bash
uv run devecoop-mcp serve --transport http
```

The endpoint is `http://<host>:<port>/mcp`. Clients must send the key in the
`Authorization` header:

```http
Authorization: Bearer <key>
```

Claude Code:

```bash
claude mcp add --transport http devecoop https://mcp.example.com/mcp \
  --header "Authorization: Bearer <key>"
```

OpenCode:

```jsonc
{
  "mcp": {
    "servers": {
      "devecoop": {
        "type": "remote",
        "url": "https://mcp.example.com/mcp",
        "headers": {
          "Authorization": "Bearer <key>"
        }
      }
    }
  }
}
```

The HTTP transport refuses to start without `DEVECOOP_API_KEYS`. The server binds to
`127.0.0.1` by default; use `--host 0.0.0.0` or `DEVECOOP_HTTP_HOST=0.0.0.0` to accept
connections from another machine or container. Always put the endpoint behind TLS
before exposing it outside a trusted network, because bearer keys travel in the
request headers.

## Run with Docker

The image serves the HTTP transport. It is a single-stage image based on
`ghcr.io/astral-sh/uv`, so `uv` and the project virtualenv stay available inside the
container. The wiki clone is a host bind mount read-only; the SQLite index lives in a
Docker named volume (`devecoop-mcp-cache`), so Docker manages it instead of the host
filesystem. Build the image once:

```bash
docker build -t devecoop-mcp .
```

The container reads the wiki from `/data/wiki` and the index from
`/data/cache/wiki_index.sqlite3`. On first start, if the cache volume is empty, the
entrypoint builds the index from the mounted wiki before serving.

### Docker Compose

`docker-compose.yaml` is the production-oriented deployment. It reads `.env`, mounts
the wiki clone read-only, exposes port `8000` to the Compose network, and keeps the
index in the named volume `devecoop-mcp-cache`:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f
```

The compose file uses `WIKI_HOST_PATH` as the host path of the wiki clone; it
defaults to `/srv/deploy/wiki.wiki`. Set it to `../wiki.wiki` for a local checkout.
`WIKI_PATH` is the path inside the container and is already set to `/data/wiki` by
the compose file. Set `DEVECOOP_HTTP_PUBLIC_URL` to the URL clients will use; it is
required behind a reverse proxy.

### Single container

The same image runs without Compose and uses the same volume name:

```bash
docker run -d --name devecoop-mcp \
  --restart unless-stopped \
  -p 8000:8000 \
  --read-only \
  --tmpfs /tmp \
  --tmpfs /app/.cache \
  --security-opt no-new-privileges \
  --env-file .env \
  -e WIKI_PATH=/data/wiki \
  -e WIKI_INDEX_PATH=/data/cache/wiki_index.sqlite3 \
  -e DEVECOOP_HTTP_HOST=0.0.0.0 \
  -e DEVECOOP_HTTP_PUBLIC_URL=http://localhost:8000/mcp \
  -v "${WIKI_HOST_PATH:-../wiki.wiki}:/data/wiki:ro" \
  -v devecoop-mcp-cache:/data/cache \
  devecoop-mcp
```

Both deployments need a wiki clone and at least one key in `DEVECOOP_API_KEYS`. The
index is built automatically inside the cache volume the first time the container
starts with an empty volume.

### Run commands in the container

The `devecoop-mcp` binary is on the `PATH` and the project lives in `/app/.venv`, so
you can run commands without entering a shell:

```bash
docker compose exec devecoop devecoop-mcp status
docker compose exec devecoop uv run --no-sync devecoop-mcp --version
docker exec devecoop-mcp devecoop-mcp status
```

Use `uv run --no-sync` with a read-only root filesystem: a plain `uv run` re-syncs the
virtualenv, which is read-only. The compose file mounts a tmpfs at `/app/.cache` so
`uv` has a writable cache.

To update the wiki in production, pull on the host, rebuild the volume index and
restart:

```bash
git -C /path/to/wiki.wiki pull --ff-only
docker compose run --rm devecoop index
docker compose restart
```

With a single container, run the same rebuild against the named volume:

```bash
docker run --rm --env-file .env \
  -e WIKI_PATH=/data/wiki \
  -e WIKI_INDEX_PATH=/data/cache/wiki_index.sqlite3 \
  -v "${WIKI_HOST_PATH:-../wiki.wiki}:/data/wiki:ro" \
  -v devecoop-mcp-cache:/data/cache \
  devecoop-mcp index
docker restart devecoop-mcp
```

To let the container pull the wiki itself, mount the wiki read-write and run `refresh`:

```bash
docker run --rm --env-file .env \
  -e WIKI_PATH=/data/wiki \
  -e WIKI_INDEX_PATH=/data/cache/wiki_index.sqlite3 \
  -v "${WIKI_HOST_PATH:-../wiki.wiki}:/data/wiki" \
  -v devecoop-mcp-cache:/data/cache \
  devecoop-mcp refresh
```

To reset the index, remove the volume and start the container again:

```bash
docker compose down
docker volume rm devecoop-mcp-cache
docker compose up -d
```

## Usage

Typical prompts:

- "What did we decide about increasing vacation days?"
- "How did the vote on the cleaning service go?"
- "Read the full minutes for November 4, 2026."
- "List the pages under `minutas/2026`."

The model uses `wiki_search` first, then `wiki_read_page` when the snippet is not
enough, and answers with the GitLab URL of each page it cites.

## Development

```bash
uv sync --all-groups
uv run ruff format .
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

Type checking is strict for `src/`; tests are not type-checked. CLI checks:

```bash
uv run devecoop-mcp --help
uv run devecoop-mcp --version
```

## Architecture

```text
src/devecoop_mcp/
  __init__.py        # package version
  server.py          # MCPServer("devecoop"), transports and feature registration
  cli.py             # serve / refresh / status / keygen entry point
  config.py          # pydantic-settings configuration and .env loading
  auth.py            # static API keys as bearer tokens (TokenVerifier + AuthSettings)
  core/
    errors.py        # shared exception types
    logging.py       # stderr logging setup
  wiki/
    tools.py         # wiki_search, wiki_read_page, wiki_list_pages, wiki_status
    search.py        # FTS5 queries and ranking
    index.py         # index build/refresh and metadata
    urls.py          # GitLab URL derivation
    models.py        # Pydantic contracts for tool input/output
tests/
  test_smoke.py
  test_auth.py
Dockerfile           # single-stage production image based on uv
docker-compose.yaml  # production Compose deployment
```

One MCP server, one process, one feature package per capability. Future features
(`kimai/`, `vacations/`) will register from `server.py` and reuse `core/`.

## Roadmap

- **v0.1** — Wiki oracle: full-text search, page reading, listing, status, citations,
  stdio and authenticated Streamable HTTP.
- **v0.2** — Kimai time tracking with human confirmation before writes.
- **v0.3** — Vacation request protocol.
- **Later** — Git history search, hybrid retrieval, OAuth and per-user identity,
  configurable path exclusions.

## Privacy

The wiki contains internal information. The server is read-only, but tool outputs
(snippets, page content) are sent to the model provider of whichever client you use.
The HTTP transport exposes those outputs to every client that holds a valid API key,
so run it behind TLS, keep keys out of the repository, and rotate them when a client
leaves the team. There are no path exclusions yet.

## License

MIT. Copyright (c) 2026 Devecoop. See [LICENSE](LICENSE).
