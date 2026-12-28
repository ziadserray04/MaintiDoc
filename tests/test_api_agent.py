import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("MCP_SECRET", "secret-de-test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'api.db'}")
    import src.interface.api_agent as m
    m.agent.cache_clear(); m._owner.clear()
    return TestClient(m.app)


def ask(c, user, q):
    return c.post("/agent/ask", data={"user_id": user, "question": q}).json()


def test_full_approval_flow(client):
    r = ask(client, "sara.sav", "Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.")
    assert r["interrupted"] and r["pending_draft"]
    d = client.post("/agent/decision", json={"thread_id": r["thread_id"], "user_id": "sara.sav", "approved": True}).json()
    assert "créé" in d["output"]["answer"]


def test_other_user_cannot_decide(client):
    r = ask(client, "sara.sav", "Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.")
    resp = client.post("/agent/decision", json={"thread_id": r["thread_id"], "user_id": "nadia.responsable", "approved": True})
    assert resp.status_code == 403


def test_unknown_user_and_long_question(client):
    assert client.post("/agent/ask", data={"user_id": "x", "question": "q"}).status_code == 403
    assert client.post("/agent/ask", data={"user_id": "sara.sav", "question": "x" * 2000}).status_code == 413


def test_refusal(client):
    r = ask(client, "sara.sav", "Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.")
    d = client.post("/agent/decision", json={"thread_id": r["thread_id"], "user_id": "sara.sav", "approved": False}).json()
    assert "refusé" in d["output"]["answer"]
