"""Server configuration, read from environment variables named with a per-server prefix.

Every value can also be given as a file through `<NAME>_FILE` (Docker secrets are mounted under
/run/secrets), so a secret never has to appear in the environment or in compose.yaml.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

DEPLOYED_VARIABLE = 'MCP_COMMON_DEPLOYED'
"""Set (to any non-empty value) by the deployment image: development mode is then refused, whatever
the rest of the configuration says."""

LOCAL_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1'})


class ConfigError(RuntimeError):
    """Raised when the environment does not describe a usable server."""


class Env:
    """The environment variables of one server, all named `<prefix><NAME>`."""

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix

    def name(self, name: str) -> str:
        """Full name of the variable `name`, as it must appear in the environment."""
        return f'{self.prefix}{name}'

    def get(self, name: str, default: str | None = None) -> str | None:
        """Value of `name`, or the content of the file `<name>_FILE` points to, stripped."""
        full_name = self.name(name)
        value = os.environ.get(full_name)
        if value:
            return value.strip()
        file_path = os.environ.get(f'{full_name}_FILE')
        if file_path:
            try:
                return Path(file_path).read_text(encoding='utf-8').strip()
            except OSError as error:
                raise ConfigError(f'{full_name}_FILE: cannot read {file_path}: {error}') from error
        return default

    def require(self, name: str) -> str:
        """Value of `name`; refuses to go on without one."""
        value = self.get(name)
        if not value:
            full_name = self.name(name)
            raise ConfigError(f'{full_name} (or {full_name}_FILE) is required')
        return value

    def get_list(self, name: str) -> tuple[str, ...]:
        """Comma-separated list, blanks dropped; empty when the variable is not set."""
        return tuple(item.strip() for item in (self.get(name) or '').split(',') if item.strip())


@dataclass(frozen=True)
class GitHubAuthConfig:
    """OAuth app used to identify the person connecting, and who is let in."""

    client_id: str
    client_secret: str
    allowed_logins: frozenset[str]
    """GitHub logins allowed in, lower-cased (GitHub logins are case-insensitive)."""
    jwt_signing_key: str | None
    """Signs the tokens the server hands to clients. Defaults to one derived from the client
    secret; setting it separately means rotating the GitHub secret does not log everyone out."""


@dataclass(frozen=True)
class ServerSettings:
    """What every server needs to listen and authenticate, whatever its backend."""

    host: str
    port: int
    base_url: str
    """Public URL of the server (the Funnel address), used in OAuth metadata and callbacks."""
    auth: GitHubAuthConfig | None
    """None only in development mode (`<prefix>DEV_NO_AUTH=1`), see `load_server_settings`."""


def load_server_settings(env: Env) -> ServerSettings:
    """Build the listening and authentication settings from the environment.

    Without GitHub credentials the server refuses to start. Development mode lifts that, only when
    the server both listens on localhost and has a local base URL, and never in the deployment
    image. Listening on localhost alone proves nothing: behind a Tailscale sidecar, Funnel itself
    forwards public traffic to the server's 127.0.0.1.
    """
    port_text = env.get('PORT', '8000') or '8000'
    try:
        port = int(port_text)
    except ValueError as error:
        raise ConfigError(f'{env.name("PORT")} is not a port number: {port_text!r}') from error
    host = env.get('HOST', '127.0.0.1') or '127.0.0.1'
    base_url = env.get('BASE_URL', f'http://localhost:{port}') or ''

    if env.get('DEV_NO_AUTH') == '1':
        _check_dev_mode(env, host, base_url)
        return ServerSettings(host=host, port=port, base_url=base_url, auth=None)

    allowed = frozenset(login.lower() for login in env.get_list('ALLOWED_GITHUB_LOGINS'))
    if not allowed:
        raise ConfigError(f'{env.name("ALLOWED_GITHUB_LOGINS")} lists no login')
    auth = GitHubAuthConfig(
        client_id=env.require('GITHUB_CLIENT_ID'),
        client_secret=env.require('GITHUB_CLIENT_SECRET'),
        allowed_logins=allowed,
        jwt_signing_key=env.get('JWT_SIGNING_KEY'),
    )
    return ServerSettings(host=host, port=port, base_url=base_url, auth=auth)


def _check_dev_mode(env: Env, host: str, base_url: str) -> None:
    """Refuse development mode anywhere an unauthenticated server could be reached from outside."""
    flag = env.name('DEV_NO_AUTH')
    if os.environ.get(DEPLOYED_VARIABLE):
        raise ConfigError(f'{flag}=1 is refused in a deployed image ({DEPLOYED_VARIABLE} is set)')
    if host not in LOCAL_HOSTS:
        raise ConfigError(f'{flag}=1 is only allowed when listening on localhost')
    if urlsplit(base_url).hostname not in LOCAL_HOSTS:
        raise ConfigError(f'{flag}=1 is only allowed with a local base URL, not {base_url}')
