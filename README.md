# mcp-common

Shared base of my personal remote MCP servers, built on [FastMCP](https://gofastmcp.com). Each
server (calendar, tasks, YouTube transcripts…) lives in its own repository and depends on a tag of
this one. Published because it holds nothing private: no secret, address or account name is in
this code; all of them come from each server's configuration.

## What it provides

- **GitHub OAuth with an allowlist** (`AllowlistGitHubProvider`): FastMCP's GitHub proxy, which
  lets any GitHub account through, restricted to a list of logins. A refused account gets a 401 on
  every request, the tool list included.
- **Configuration** (`Env`, `load_server_settings`): environment variables named with a
  per-server prefix; every value can also come from a file through `<NAME>_FILE` (Docker
  secrets). The server refuses to start without authentication, except in development mode.
- **Call log** (`AuditMiddleware`): one line per tool call (tool, GitHub login, arguments,
  answer size, duration), never the answer. For tools whose arguments carry content, only the
  arguments listed in `logged_arguments` are logged.
- **`ping` tool and `GET /health`**: a tool without effect and an unauthenticated health check,
  for clients and smoke tests.
- **OAuth clients** (`AllowlistGitHubProvider`): authorization codes are only sent to claude.ai's
  callback or to the person's own machine (`CLIENT_REDIRECT_URIS`), and a client registration
  unused for 30 days expires. Another hosted client needs its callback added to that list.
- **Host check behind a proxy** (`run`): FastMCP 4.2.9 and later refuse, on a server listening on
  127.0.0.1, requests whose Host is not local (421). `run` allows the host name of `BASE_URL`,
  the name the proxy (Tailscale Funnel) forwards; other names stay refused, Origin is not checked.

## Use

```python
from mcp_common import Env, configure_logging, create_server, load_server_settings, run

INSTRUCTIONS = 'Whose data this is, what the service holds, and why to use it.'


def main() -> None:
    configure_logging()
    settings = load_server_settings(Env('EXAMPLE_MCP_'))
    server = create_server('example', INSTRUCTIONS, settings, logged_arguments={'add_note': frozenset({'day'})})

    @server.tool
    def add_note(day: str, text: str) -> str:
        """Add a note to a day."""
        ...

    run(server, settings)
```

Depend on a tag: `uv add "mcp-common @ git+https://github.com/ogiermaitre/mcp_common@v0.1.2"`.
`uv lock --upgrade` does not move a tag: write the new one with the same `uv add`.

### Variables (with the prefix, e.g. `EXAMPLE_MCP_`)

| Variable | Default | |
|---|---|---|
| `HOST` | `127.0.0.1` | listening address |
| `PORT` | `8000` | |
| `BASE_URL` | `http://localhost:<PORT>` | public URL, used in OAuth metadata and callbacks |
| `ALLOWED_GITHUB_LOGINS` | required | comma-separated, case-insensitive |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | required | GitHub OAuth app, callback `<BASE_URL>/auth/callback` |
| `JWT_SIGNING_KEY` | derived from the client secret | signs the tokens handed to clients |
| `DEV_NO_AUTH` | | `1`: no authentication, see below |

Development mode (`DEV_NO_AUTH=1`) is accepted only when the server listens on localhost **and**
its base URL is local, and never when `MCP_COMMON_DEPLOYED` is set (the deployment image sets it).
Listening on localhost alone proves nothing: behind a Tailscale sidecar, Funnel forwards public
traffic to the server's 127.0.0.1.

## Development

```sh
uv sync
uv run pytest
pre-commit install
```

The pre-commit hooks run gitleaks, a check for private strings, black, isort, pylint and pyright.
The private strings (tailnet name, host names, personal addresses) are read from
`~/.config/mcp-servers/private-patterns.txt`, or the file `MCP_PRIVATE_PATTERNS` names, one per
line: outside the repository, since the list holds the very strings it keeps out. Without that file
every commit is refused.
