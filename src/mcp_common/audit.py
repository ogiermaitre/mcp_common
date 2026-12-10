"""Call log: one line per tool call, without the content of the answer."""

import json
import logging
import time
from collections.abc import Mapping

import mcp_types as mt
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult

MAX_ARGS_CHARS = 200


def caller_login() -> str | None:
    """GitHub login of the caller, or None when authentication is off (development mode)."""
    token = get_access_token()
    if token is None:
        return None
    return str(token.claims.get('login') or token.client_id)


def _result_size(result: ToolResult) -> int:
    """Size in characters of what the model will receive."""
    size = sum(len(block.text) for block in result.content if isinstance(block, mt.TextContent))
    if result.structured_content is not None:
        size += len(json.dumps(result.structured_content, default=str))
    return size


class AuditMiddleware(Middleware):
    """Logs who called which tool, with truncated arguments, the size of the answer and the time.

    The answer itself is never logged: the log must not become a copy of the data the server
    gives access to.
    """

    def __init__(self, logger_name: str, logged_arguments: Mapping[str, frozenset[str]] | None = None) -> None:
        """`logged_arguments` names, for the tools whose arguments carry content (an event's title,
        a task's description), the only arguments to log. Other tools have all their arguments
        logged, truncated."""
        self.logger = logging.getLogger(logger_name)
        self.logged_arguments: Mapping[str, frozenset[str]] = logged_arguments or {}

    def _arguments(self, tool: str, arguments: dict[str, object]) -> str:
        kept = self.logged_arguments.get(tool)
        if kept is not None:
            arguments = {name: value for name, value in arguments.items() if name in kept}
        text = json.dumps(arguments, ensure_ascii=False, default=str)
        return text if len(text) <= MAX_ARGS_CHARS else f'{text[:MAX_ARGS_CHARS]}…'

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        name = context.message.name
        args = self._arguments(name, context.message.arguments or {})
        caller = caller_login() or '-'
        started = time.perf_counter()
        try:
            result = await call_next(context)
        except Exception as error:
            elapsed_ms = (time.perf_counter() - started) * 1000
            self.logger.info(
                'tool=%s caller=%s args=%s error=%s ms=%.0f', name, caller, args, type(error).__name__, elapsed_ms
            )
            raise
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.logger.info(
            'tool=%s caller=%s args=%s size=%d ms=%.0f', name, caller, args, _result_size(result), elapsed_ms
        )
        return result
