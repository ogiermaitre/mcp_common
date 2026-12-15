"""Creating and running a server: authentication, call log, health endpoint and `ping` wired in."""

import logging
from collections.abc import Mapping, Sequence
from typing import TypedDict
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.server.auth import AuthProvider
from fastmcp.server.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp_common.audit import AuditMiddleware, caller_login
from mcp_common.auth import AllowlistGitHubProvider
from mcp_common.config import ServerSettings

MCP_PATH = '/mcp'
HEALTH_PATH = '/health'


class PingResult(TypedDict):
    """Answer of the `ping` tool."""

    status: str
    server: str
    caller: str | None


def create_server(
    name: str,
    instructions: str,
    settings: ServerSettings,
    *,
    logged_arguments: Mapping[str, frozenset[str]] | None = None,
    middleware: Sequence[Middleware] = (),
) -> FastMCP:
    """Create a server with what every server shares; the caller adds its own tools.

    `name` is what clients show for the server and names its log (`<name>.audit`).
    `logged_arguments`: see `AuditMiddleware`. GitHub authentication is on unless `settings.auth`
    is None, which `load_server_settings` allows in development mode only.
    """
    auth: AuthProvider | None = None
    if settings.auth is not None:
        auth = AllowlistGitHubProvider(settings.auth, base_url=settings.base_url)
    server = FastMCP(
        name=name,
        instructions=instructions,
        auth=auth,
        middleware=[AuditMiddleware(f'{name}.audit', logged_arguments), *middleware],
    )
    _add_ping(server, name)
    _add_health(server, name)
    return server


def _add_ping(server: FastMCP, name: str) -> None:
    """A tool without effect, for clients checking the connection and for the smoke tests."""

    def ping() -> PingResult:
        return {'status': 'ok', 'server': name, 'caller': caller_login()}

    server.tool(
        ping,
        description=(
            f'Check that the {name} server is reachable and which GitHub account it sees as the caller. '
            'Has no effect.'
        ),
        annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
    )


def _add_health(server: FastMCP, name: str) -> None:
    """`GET /health`, outside authentication (FastMCP never puts custom routes behind it): for
    Docker's health check and the smoke tests. Says nothing beyond the server being up."""

    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({'status': 'ok', 'server': name})

    server.custom_route(HEALTH_PATH, methods=['GET'], include_in_schema=False)(health)


def configure_logging() -> None:
    """One line per record, with time and logger name: what `docker compose logs` shows."""
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')


class RequestGuard(TypedDict):
    """Host and Origin rules for FastMCP's request guard."""

    allowed_hosts: list[str]
    allowed_origins: list[str]


def request_guard(settings: ServerSettings) -> RequestGuard:
    """Allow the public host name of `BASE_URL`, and any Origin.

    Since FastMCP 4.2.9, a server listening on a loopback address refuses requests whose Host is
    not local (421 Misdirected Request), against DNS rebinding. Behind the Tailscale sidecar the
    server listens on 127.0.0.1, and Funnel's requests carry the public name: that name is
    allowed, and other names are still refused. Origin is left unchecked, as before 4.2.9: the
    clients (claude.ai's backend) are not browsers, and the Origin they send is not documented."""
    host = urlsplit(settings.base_url).hostname or 'localhost'
    return {'allowed_hosts': [host], 'allowed_origins': ['*']}


def run(server: FastMCP, settings: ServerSettings) -> None:
    """Serve over Streamable HTTP at `/mcp`, until stopped."""
    server.run(
        transport='http',
        host=settings.host,
        port=settings.port,
        path=MCP_PATH,
        show_banner=False,
        **request_guard(settings),
    )
