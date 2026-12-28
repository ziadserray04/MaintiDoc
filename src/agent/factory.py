"""Assemblage de l'agent à partir de l'environnement (utilisé par l'API)."""
import os
from pathlib import Path

from src.agent.agent import Agent
from src.agent.mcp_client import HttpMcpClient, InProcessClient, StdioMcpClient
from src.agent.tracking import Tracker
from src.mcp_server.db import get_engine, seed
from src.recherche.service import SearchService


def make_backend():
    if os.getenv("VLM_BACKEND", "extractif") == "qwen":
        from src.generation.backends import QwenVLBackend
        return QwenVLBackend(quantization=os.getenv("VLM_QUANTIZATION") or None)
    from src.generation.backends import ExtractiveBackend
    return ExtractiveBackend()


def make_mcp_factory():
    """MCP_URL défini -> service MCP en HTTP (docker-compose) ; MCP_MODE=stdio -> processus serveur ; sinon appels directs."""
    url, mode = os.getenv("MCP_URL"), os.getenv("MCP_MODE", "")
    if url:
        return lambda user: HttpMcpClient(user.user_id, url)
    if mode == "stdio":
        return lambda user: StdioMcpClient(user.user_id)
    eng = get_engine()
    seed(eng)
    return lambda user: InProcessClient(eng, user)


def make_agent(tracking: bool | None = None) -> Agent:
    svc = SearchService(Path(os.getenv("INGESTION_DIR", "data/ingestion")))
    on = tracking if tracking is not None else bool(os.getenv("MLFLOW_TRACKING_URI"))
    return Agent(svc, make_backend(), make_mcp_factory(), tracker=Tracker(enabled=on))
