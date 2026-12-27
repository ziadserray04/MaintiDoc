"""Serveur MCP de maintenance. Lancement : python -m src.mcp_server.server
MCP_TRANSPORT=stdio (défaut, lancé par l'agent) ou streamable-http (service docker-compose, port MCP_PORT).
L'identité de l'appelant vient d'un jeton signé (env MAINTIDOC_CALLER_TOKEN en stdio, en-tête Bearer en HTTP), jamais des arguments."""
import json
import os

from mcp.server.fastmcp import Context, FastMCP

from src.acces.controle import AccessDenied, get_user
from src.mcp_server import tools
from src.mcp_server.db import get_engine, seed
from src.mcp_server.security import SecurityError, verify

mcp = FastMCP("maintidoc-maintenance", host=os.getenv("MCP_HOST", "127.0.0.1"), port=int(os.getenv("MCP_PORT", "8765")))
_engine = None


def engine():
    global _engine
    if _engine is None:
        _engine = get_engine()
        seed(_engine)
    return _engine


def _caller(ctx: Context | None = None):
    token = os.getenv("MAINTIDOC_CALLER_TOKEN", "")
    try:
        req = ctx.request_context.request if ctx is not None else None
        if req is not None:
            auth = req.headers.get("authorization", "")
            token = auth[7:] if auth.lower().startswith("bearer ") else ""
    except Exception:
        pass
    try:
        return get_user(verify("caller", token)["user"])
    except (SecurityError, AccessDenied) as e:
        raise tools.ToolError("session non authentifiée") from e


@mcp.tool()
def get_equipment_history(equipment_id: str, ctx: Context) -> str:
    """Interventions passées sur l'équipement (réservé aux groupes autorisés pour cet équipement)."""
    return json.dumps(tools.get_equipment_history(engine(), _caller(ctx), equipment_id), ensure_ascii=False)


@mcp.tool()
def get_open_tickets(equipment_id: str, ctx: Context) -> str:
    """Tickets encore ouverts sur l'équipement."""
    return json.dumps(tools.get_open_tickets(engine(), _caller(ctx), equipment_id), ensure_ascii=False)


@mcp.tool()
def create_ticket(equipment_id: str, title: str, description: str, approval_token: str, ctx: Context) -> str:
    """Crée un ticket approuvé : refusé sans jeton valide lié à l'utilisateur et au contenu exact."""
    return json.dumps(tools.create_ticket(engine(), _caller(ctx), equipment_id, title, description, approval_token), ensure_ascii=False)


if __name__ == "__main__":
    mcp.run(transport=os.getenv("MCP_TRANSPORT", "stdio"))
