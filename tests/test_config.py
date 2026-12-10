from pathlib import Path

import pytest

from mcp_common.config import DEPLOYED_VARIABLE, ConfigError, Env, load_server_settings

PREFIX = 'TEST_MCP_'
ALL_VARS = (
    'HOST',
    'PORT',
    'BASE_URL',
    'DEV_NO_AUTH',
    'ALLOWED_GITHUB_LOGINS',
    'GITHUB_CLIENT_ID',
    'GITHUB_CLIENT_SECRET',
    'JWT_SIGNING_KEY',
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test from an environment without any of the server's variables."""
    monkeypatch.delenv(DEPLOYED_VARIABLE, raising=False)
    for name in ALL_VARS:
        monkeypatch.delenv(f'{PREFIX}{name}', raising=False)
        monkeypatch.delenv(f'{PREFIX}{name}_FILE', raising=False)


def load() -> object:
    return load_server_settings(Env(PREFIX))


def test_refuses_to_start_without_auth() -> None:
    with pytest.raises(ConfigError, match='TEST_MCP_ALLOWED_GITHUB_LOGINS'):
        load()


def test_dev_mode_without_auth_on_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f'{PREFIX}DEV_NO_AUTH', '1')
    settings = load_server_settings(Env(PREFIX))
    assert settings.auth is None
    assert settings.host == '127.0.0.1'
    assert settings.base_url == 'http://localhost:8000'


def test_dev_mode_refused_on_public_interface(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f'{PREFIX}DEV_NO_AUTH', '1')
    monkeypatch.setenv(f'{PREFIX}HOST', '0.0.0.0')
    with pytest.raises(ConfigError, match='listening on localhost'):
        load()


def test_dev_mode_refused_with_public_base_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Behind a Tailscale sidecar, Funnel reaches the server on 127.0.0.1: the base URL tells."""
    monkeypatch.setenv(f'{PREFIX}DEV_NO_AUTH', '1')
    monkeypatch.setenv(f'{PREFIX}BASE_URL', 'https://server.example.ts.net')
    with pytest.raises(ConfigError, match='local base URL'):
        load()


def test_dev_mode_refused_in_deployed_image(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f'{PREFIX}DEV_NO_AUTH', '1')
    monkeypatch.setenv(DEPLOYED_VARIABLE, '1')
    with pytest.raises(ConfigError, match='deployed image'):
        load()


def test_github_auth_with_secret_from_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    secret_file = tmp_path / 'secret'
    secret_file.write_text('s3cret\n', encoding='utf-8')
    monkeypatch.setenv(f'{PREFIX}ALLOWED_GITHUB_LOGINS', ' Alice , bob ,,')
    monkeypatch.setenv(f'{PREFIX}GITHUB_CLIENT_ID', 'client-id')
    monkeypatch.setenv(f'{PREFIX}GITHUB_CLIENT_SECRET_FILE', str(secret_file))

    settings = load_server_settings(Env(PREFIX))

    assert settings.auth is not None
    assert settings.auth.client_secret == 's3cret'
    assert settings.auth.allowed_logins == frozenset({'alice', 'bob'})
    assert settings.auth.jwt_signing_key is None


def test_missing_secret_file_is_reported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(f'{PREFIX}ALLOWED_GITHUB_LOGINS', 'alice')
    monkeypatch.setenv(f'{PREFIX}GITHUB_CLIENT_ID', 'client-id')
    monkeypatch.setenv(f'{PREFIX}GITHUB_CLIENT_SECRET_FILE', str(tmp_path / 'absent'))
    with pytest.raises(ConfigError, match='GITHUB_CLIENT_SECRET_FILE: cannot read'):
        load()


def test_missing_client_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f'{PREFIX}ALLOWED_GITHUB_LOGINS', 'alice')
    with pytest.raises(ConfigError, match='TEST_MCP_GITHUB_CLIENT_ID'):
        load()


def test_bad_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f'{PREFIX}PORT', 'http')
    with pytest.raises(ConfigError, match='not a port number'):
        load()


def test_get_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f'{PREFIX}HOST', ' a, b ,,c ')
    assert Env(PREFIX).get_list('HOST') == ('a', 'b', 'c')
    assert not Env(PREFIX).get_list('PORT')
