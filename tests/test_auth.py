from pathlib import Path

import fastmcp
import pytest
from fastmcp.server.auth import AccessToken
from fastmcp.server.auth.providers.github import GitHubProvider
from starlette.testclient import TestClient

from mcp_common.auth import AllowlistGitHubProvider
from mcp_common.config import GitHubAuthConfig, ServerSettings
from mcp_common.server import create_server


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> AllowlistGitHubProvider:
    """A provider whose OAuth state goes to a temporary directory instead of the user's home."""
    monkeypatch.setattr(fastmcp.settings, 'home', tmp_path)
    config = GitHubAuthConfig(
        client_id='client-id',
        client_secret='client-secret-long-enough',
        allowed_logins=frozenset({'alice'}),
        jwt_signing_key=None,
    )
    return AllowlistGitHubProvider(config, base_url='https://example.test')


def _fake_upstream(monkeypatch: pytest.MonkeyPatch, login: str | None) -> None:
    """Make the parent provider accept any token as belonging to `login` (None: reject it)."""

    async def load(_self: GitHubProvider, token: str) -> AccessToken | None:
        if login is None:
            return None
        return AccessToken(token=token, client_id='1', scopes=[], claims={'login': login})

    monkeypatch.setattr(GitHubProvider, 'load_access_token', load)


async def test_allowlisted_login_is_accepted(
    provider: AllowlistGitHubProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_upstream(monkeypatch, 'Alice')
    assert await provider.load_access_token('token') is not None


async def test_other_login_is_refused(provider: AllowlistGitHubProvider, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_upstream(monkeypatch, 'mallory')
    assert await provider.load_access_token('token') is None


async def test_token_rejected_upstream_stays_rejected(
    provider: AllowlistGitHubProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_upstream(monkeypatch, None)
    assert await provider.load_access_token('token') is None


@pytest.mark.parametrize(
    ('redirect_uri', 'status'),
    [
        ('https://claude.ai/api/mcp/auth_callback', 201),
        ('http://localhost:57864/callback', 201),
        ('http://127.0.0.1:3118/callback', 201),
        ('https://evil.example/callback', 400),
        ('https://claude.ai/elsewhere', 400),
        ('https://claude.ai.evil.example/api/mcp/auth_callback', 400),
        ('http://localhost@evil.example/callback', 400),
        ('evilapp://callback', 400),
    ],
)
def test_only_known_redirect_addresses_register(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, redirect_uri: str, status: int
) -> None:
    """Over HTTP, as a client does it: the list must reach FastMCP's registration route."""
    monkeypatch.setattr(fastmcp.settings, 'home', tmp_path)
    auth = GitHubAuthConfig('client-id', 'client-secret-long-enough', frozenset({'alice'}), None)
    settings = ServerSettings(host='127.0.0.1', port=8000, base_url='https://example.test', auth=auth)
    app = create_server('test', 'Test server.', settings).http_app()
    with TestClient(app, base_url='https://example.test') as client:
        response = client.post('/register', json={'client_name': 'x', 'redirect_uris': [redirect_uri]})
    assert response.status_code == status, response.text
