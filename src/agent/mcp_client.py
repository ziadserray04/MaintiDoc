"""Clients du serveur MCP : StdioMcpClient (processus serveur en stdio), HttpMcpClient (service docker-compose),
InProcessClient (mêmes outils appelés directement : tests rapides). Tous : call(tool, args) -> données JSON."""
import asyncio
import json
import os
import sys
from pathlib import Path

from src.mcp_server import tools
from src.mcp_server.security import issue_caller_token

ROOT = Path(__file__).resolve().parents[2]


class McpUnavailable(RuntimeError):
    pass


class McpToolError(RuntimeError):
    pass


class InProcessClient:
    def __init__(self, engine, user):
        self.engine, self.user = engine, user

    def call(self, tool: str, args: dict):
        fn = {"get_equipment_history": tools.get_equipment_history, "get_open_tickets": tools.get_open_tickets,
              "create_ticket": tools.create_ticket}.get(tool)
        if fn is None:
            raise McpToolError(f"outil inconnu : {tool}")
        try:
            return fn(self.engine, self.user, **args)
        except tools.ToolError as e:
            raise McpToolError(str(e)) from e


def _decode(res):
    text = "".join(getattr(c, "text", "") for c in res.content)
    if res.isError:
        raise McpToolError(text or "erreur de l'outil")
    return json.loads(text) if text else None


def _run(self, tool: str, args: dict):
    try:
        return asyncio.run(asyncio.wait_for(self._acall(tool, args), self.timeout_s))
    except McpToolError:
        raise
    except BaseExceptionGroup as eg:   # erreur d'outil levée dans le groupe de tâches du transport
        def flat(e):
            for x in getattr(e, "exceptions", [e]):
                yield from (flat(x) if isinstance(x, BaseExceptionGroup) else [x])
        err = next((x for x in flat(eg) if isinstance(x, McpToolError)), None)
        if err is not None:
            raise err from None
        raise McpUnavailable("serveur MCP indisponible : ExceptionGroup") from eg
    except Exception as e:
        raise McpUnavailable(f"serveur MCP indisponible : {type(e).__name__}") from e


class StdioMcpClient:
    def __init__(self, user_id: str, database_url: str | None = None, timeout_s: float = 20.0):
        self.user_id, self.database_url, self.timeout_s = user_id, database_url, timeout_s

    def _env(self) -> dict:
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "HOME", "USERPROFILE", "MCP_SECRET", "DATABASE_URL")}
        env["PYTHONPATH"] = str(ROOT)
        env["MAINTIDOC_CALLER_TOKEN"] = issue_caller_token(self.user_id)
        if self.database_url:
            env["DATABASE_URL"] = self.database_url
        return env

    async def _acall(self, tool: str, args: dict):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        params = StdioServerParameters(command=sys.executable, args=["-m", "src.mcp_server.server"], env=self._env(), cwd=str(ROOT))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                return _decode(await session.call_tool(tool, args))

    def call(self, tool: str, args: dict):
        return _run(self, tool, args)


class HttpMcpClient:
    """Transport « streamable HTTP » : identité = jeton signé dans l'en-tête Authorization."""
    def __init__(self, user_id: str, url: str, timeout_s: float = 20.0):
        self.user_id, self.url, self.timeout_s = user_id, url, timeout_s

    async def _acall(self, tool: str, args: dict):
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client
        headers = {"Authorization": f"Bearer {issue_caller_token(self.user_id)}"}
        async with streamablehttp_client(self.url, headers=headers) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                return _decode(await session.call_tool(tool, args))

    def call(self, tool: str, args: dict):
        return _run(self, tool, args)
