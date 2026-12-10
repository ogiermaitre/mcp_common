from pathlib import Path

import fastmcp
import pytest
from fastmcp.server.auth import AccessToken
from fastmcp.server.auth.providers.github import GitHubProvider

from mcp_common.auth import AllowlistGitHubProvider
from mcp_common.config import GitHubAuthConfig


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
