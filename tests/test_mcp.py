import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from src.acces.controle import get_user
from src.agent.mcp_client import HttpMcpClient, InProcessClient, McpToolError, McpUnavailable, StdioMcpClient
from src.mcp_server.db import get_engine, seed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("MCP_SECRET", "secret-de-test")


@pytest.fixture
def eng(tmp_path):
    e = get_engine(f"sqlite:///{tmp_path / 't.db'}")
    seed(e)
    return e


def test_history_authorized(eng):
    r = InProcessClient(eng, get_user("sara.sav")).call("get_equipment_history", {"equipment_id": "HN-S6-01"})
    assert r and {"date", "type", "resume"} <= set(r[0])


@pytest.mark.parametrize("user,eq", [("karim.installateur", "HN-B10-01"), ("externe.sans_droit", "HN-S6-01")])
def test_history_denied_same_message_as_unknown(eng, user, eq):
    c = InProcessClient(eng, get_user(user))
    with pytest.raises(McpToolError) as denied:
        c.call("get_equipment_history", {"equipment_id": eq})
    with pytest.raises(McpToolError) as unknown:
        c.call("get_equipment_history", {"equipment_id": "HN-XX-99"})
    assert str(denied.value) == str(unknown.value)


def test_open_tickets_and_unknown_tool(eng):
    c = InProcessClient(eng, get_user("nadia.responsable"))
    assert isinstance(c.call("get_open_tickets", {"equipment_id": "HN-S3-01"}), list)
    with pytest.raises(McpToolError):
        c.call("drop_database", {})


def test_stdio_transport(tmp_path):
    url = f"sqlite:///{tmp_path / 's.db'}"
    r = StdioMcpClient("sara.sav", database_url=url).call("get_equipment_history", {"equipment_id": "HN-S6-01"})
    assert r
    with pytest.raises(McpToolError):
        StdioMcpClient("karim.installateur", database_url=url).call("get_equipment_history", {"equipment_id": "HN-B10-01"})


def test_http_transport_and_unauthenticated(tmp_path):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "MCP_TRANSPORT": "streamable-http", "MCP_PORT": str(port), "PYTHONPATH": str(ROOT),
           "DATABASE_URL": f"sqlite:///{tmp_path / 'h.db'}"}
    p = subprocess.Popen([sys.executable, "-m", "src.mcp_server.server"], env=env, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}/mcp"
        for _ in range(40):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.5).close(); break
            except OSError:
                time.sleep(0.25)
        assert HttpMcpClient("sara.sav", url).call("get_equipment_history", {"equipment_id": "HN-S6-01"})
        with pytest.raises(McpToolError):
            HttpMcpClient("karim.installateur", url).call("get_equipment_history", {"equipment_id": "HN-B10-01"})
    finally:
        p.terminate()


def test_unavailable_server():
    with pytest.raises(McpUnavailable):
        HttpMcpClient("sara.sav", "http://127.0.0.1:9/mcp", timeout_s=3).call("get_open_tickets", {"equipment_id": "HN-S6-01"})


def test_no_secret_means_no_tokens(monkeypatch):
    monkeypatch.delenv("MCP_SECRET")
    from src.mcp_server.security import SecurityError, issue_caller_token
    with pytest.raises(SecurityError):
        issue_caller_token("sara.sav")
