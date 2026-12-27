"""Aucune création de ticket sans approbation humaine valable (jeton lié à l'utilisateur et au contenu exact)."""
import time

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.acces.controle import get_user
from src.agent.approval import approve_draft
from src.agent.mcp_client import InProcessClient, McpToolError
from src.mcp_server.db import Ticket, get_engine, seed
from src.mcp_server.security import SecurityError, issue_approval_token, sign, verify

D = {"equipment_id": "HN-S6-01", "title": "Voyant rouge fixe", "description": "Voyant rouge fixe constaté sur site."}


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("MCP_SECRET", "secret-de-test")


@pytest.fixture
def eng(tmp_path):
    e = get_engine(f"sqlite:///{tmp_path / 't.db'}")
    seed(e)
    return e


def count(e):
    with Session(e) as s:
        return s.scalar(select(func.count()).select_from(Ticket))


def client(e, u="sara.sav"):
    return InProcessClient(e, get_user(u))


def test_no_ticket_without_token(eng):
    n = count(eng)
    for tok in ("", "abc.def", None):
        with pytest.raises(McpToolError):
            client(eng).call("create_ticket", {**D, "approval_token": tok})
    assert count(eng) == n


def test_approved_ticket_is_created_and_not_duplicated(eng):
    tok = approve_draft("sara.sav", D)
    n = count(eng)
    r1 = client(eng).call("create_ticket", {**D, "approval_token": tok})
    r2 = client(eng).call("create_ticket", {**D, "approval_token": tok})
    assert not r1["duplicate"] and r2["duplicate"] and r1["ticket_id"] == r2["ticket_id"]
    assert count(eng) == n + 1


def test_content_changed_after_approval_is_refused(eng):
    tok = approve_draft("sara.sav", D)
    n = count(eng)
    with pytest.raises(McpToolError, match="diffère"):
        client(eng).call("create_ticket", {**D, "description": D["description"] + " modifié", "approval_token": tok})
    assert count(eng) == n


def test_token_of_another_user_is_refused(eng):
    tok = approve_draft("nadia.responsable", D)
    with pytest.raises(McpToolError, match="autre utilisateur"):
        client(eng).call("create_ticket", {**D, "approval_token": tok})


def test_expired_and_forged_tokens(eng):
    with pytest.raises(McpToolError):
        client(eng).call("create_ticket", {**D, "approval_token": issue_approval_token("sara.sav", *D.values(), ttl_s=-5)})
    forged = approve_draft("sara.sav", D)[:-3] + "xxx"
    with pytest.raises(McpToolError):
        client(eng).call("create_ticket", {**D, "approval_token": forged})
    caller_tok = sign("caller", {"user": "sara.sav", "exp": time.time() + 99})
    with pytest.raises(McpToolError):                       # un jeton d'appelant n'est pas une approbation
        client(eng).call("create_ticket", {**D, "approval_token": caller_tok})


def test_no_right_on_equipment_means_no_ticket_even_with_token(eng):
    d = {**D, "equipment_id": "HN-B10-01"}
    tok = approve_draft("karim.installateur", d)
    with pytest.raises(McpToolError, match="accès refusé"):
        client(eng, "karim.installateur").call("create_ticket", {**d, "approval_token": tok})


def test_verify_kind_mismatch():
    with pytest.raises(SecurityError):
        verify("approval", sign("caller", {"user": "x", "exp": time.time() + 9}))
