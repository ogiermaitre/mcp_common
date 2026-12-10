"""Shared base of personal remote MCP servers.

A server builds its settings with `load_server_settings(Env('<PREFIX>_'))`, creates itself with
`create_server`, adds its tools, then calls `run`.
"""

from mcp_common.audit import AuditMiddleware, caller_login
from mcp_common.auth import AllowlistGitHubProvider
from mcp_common.config import ConfigError, Env, GitHubAuthConfig, ServerSettings, load_server_settings
from mcp_common.server import HEALTH_PATH, MCP_PATH, configure_logging, create_server, run

__all__ = [
    'HEALTH_PATH',
    'MCP_PATH',
    'AllowlistGitHubProvider',
    'AuditMiddleware',
    'ConfigError',
    'Env',
    'GitHubAuthConfig',
    'ServerSettings',
    'caller_login',
    'configure_logging',
    'create_server',
    'load_server_settings',
    'run',
]
