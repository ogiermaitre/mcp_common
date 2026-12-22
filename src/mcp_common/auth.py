"""GitHub authentication restricted to a list of logins."""

import logging

from fastmcp.server.auth.providers.github import GitHubProvider
from mcp.server.auth.provider import AccessToken

from mcp_common.config import GitHubAuthConfig

logger = logging.getLogger(__name__)

TOKEN_CACHE_SECONDS = 300

CLIENT_REDIRECT_URIS = (
    'https://claude.ai/api/mcp/auth_callback',
    'http://localhost:*',
    'http://127.0.0.1:*',
)
"""Where an authorization code may be sent: claude.ai (web, desktop, mobile) and programs on the
person's own machine (Claude Code listens on a random port). Anyone can present a client to the
server; without this list, a link prepared by a stranger could have the code sent to their site,
with only the consent page in the way."""

CLIENT_REGISTRATION_SECONDS = 30 * 24 * 3600
"""Registration needs no authentication, so by default anyone can fill the store for good. Each
token obtained or refreshed starts the period again: only unused registrations expire."""


class AllowlistGitHubProvider(GitHubProvider):  # pylint: disable=too-many-ancestors
    """GitHub OAuth proxy that only accepts tokens of allowed GitHub accounts.

    GitHub lets any account complete the OAuth flow. The check happens where every request's
    token is validated, so a refused account gets a 401 on every call, including the tool list,
    instead of seeing the tools and being refused one call at a time.
    """

    def __init__(self, config: GitHubAuthConfig, base_url: str) -> None:
        super().__init__(
            client_id=config.client_id,
            client_secret=config.client_secret,
            base_url=base_url,
            # Only the identity is needed: no access to the account's repositories.
            required_scopes=['read:user'],
            jwt_signing_key=config.jwt_signing_key,
            # Without a cache every MCP request costs two GitHub API calls (about 0.5 s). The
            # price: a token revoked on GitHub keeps working up to this long.
            cache_ttl_seconds=TOKEN_CACHE_SECONDS,
            allowed_client_redirect_uris=list(CLIENT_REDIRECT_URIS),
            client_registration_ttl_seconds=CLIENT_REGISTRATION_SECONDS,
        )
        self.allowed_logins: frozenset[str] = config.allowed_logins

    async def load_access_token(self, token: str) -> AccessToken | None:
        access_token = await super().load_access_token(token)
        if access_token is None:
            return None
        login = str((access_token.claims or {}).get('login') or '').lower()
        if login not in self.allowed_logins:
            logger.warning('refused GitHub account %r: not in the allowlist', login)
            return None
        return access_token
