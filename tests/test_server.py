import logging
from pathlib import Path

import fastmcp
import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from starlette.testclient import TestClient

from mcp_common.config import GitHubAuthConfig, ServerSettings
from mcp_common.server import HEALTH_PATH, create_server, request_guard

DEV_SETTINGS = ServerSettings(host='127.0.0.1', port=8000, base_url='http://localhost:8000', auth=None)


def _server(**kwargs: object) -> FastMCP:
    server = create_server('test', 'Test server.', DEV_SETTINGS, **kwargs)  # type: ignore[arg-type]

    @server.tool
    def note(title: str, day: str) -> str:
        """A tool whose `title` argument is content."""
        return f'{day}: {title}'

    @server.tool
    def fail() -> str:
        """A tool that always fails."""
        raise ToolError('broken')

    return server


async def test_ping_without_auth() -> None:
    async with Client(_server()) as client:
        result = await client.call_tool('ping', {})
    assert result.structured_content == {'status': 'ok', 'server': 'test', 'caller': None}


def test_instructions_and_name() -> None:
    server = _server()
    assert server.name == 'test'
    assert server.instructions == 'Test server.'


def test_health_route() -> None:
    with TestClient(_server().http_app()) as client:
        response = client.get(HEALTH_PATH)
    assert response.status_code == 200
    assert response.json() == {'status': 'ok', 'server': 'test'}


def test_health_route_is_public_with_auth(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Docker's health check has no token: the route must answer anyway, and the MCP endpoint not."""
    monkeypatch.setattr(fastmcp.settings, 'home', tmp_path)
    auth = GitHubAuthConfig(
        client_id='client-id',
        client_secret='client-secret-long-enough',
        allowed_logins=frozenset({'a'}),
        jwt_signing_key=None,
    )
    settings = ServerSettings(host='127.0.0.1', port=8000, base_url='https://example.test', auth=auth)
    with TestClient(create_server('test', 'Test server.', settings).http_app(path='/mcp')) as client:
        assert client.get(HEALTH_PATH).status_code == 200
        assert client.post('/mcp', json={}).status_code == 401


async def test_audit_logs_only_listed_arguments(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger='test.audit')
    async with Client(_server(logged_arguments={'note': frozenset({'day'})})) as client:
        await client.call_tool('note', {'title': 'secret title', 'day': 'monday'})
    lines = [record.getMessage() for record in caplog.records if record.name == 'test.audit']
    assert len(lines) == 1
    assert 'tool=note caller=- args={"day": "monday"} size=' in lines[0]
    assert 'secret title' not in lines[0]


async def test_audit_logs_errors(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger='test.audit')
    async with Client(_server()) as client:
        with pytest.raises(ToolError):
            await client.call_tool('fail', {})
    lines = [record.getMessage() for record in caplog.records if record.name == 'test.audit']
    assert lines and 'tool=fail caller=- args={} error=ToolError' in lines[0]


def test_request_guard_allows_the_public_name_only():
    """The guard FastMCP 4.2.9 puts on a server bound to 127.0.0.1, as `run` configures it."""
    settings = ServerSettings(host='127.0.0.1', port=8000, base_url='https://agenda.example.ts.net', auth=None)
    app = create_server('test', 'Test server.', settings).http_app(
        path='/mcp', host_origin_protection='auto', **request_guard(settings)
    )
    client = TestClient(app)
    assert client.get(HEALTH_PATH, headers={'Host': 'agenda.example.ts.net'}).status_code == 200
    assert client.get(HEALTH_PATH, headers={'Host': 'localhost:8000'}).status_code == 200
    assert client.get(HEALTH_PATH, headers={'Host': 'other.example.net'}).status_code == 421
    # A client sending an Origin of its own (a browser-based one) is not refused.
    origin = {'Host': 'agenda.example.ts.net', 'Origin': 'https://claude.ai'}
    assert client.get(HEALTH_PATH, headers=origin).status_code == 200
