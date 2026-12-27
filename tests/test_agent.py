import os

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.agent.agent import Agent
from src.agent.approval import approve_draft
from src.agent.config import Budgets
from src.agent.mcp_client import InProcessClient, McpUnavailable
from src.generation.backends import ExtractiveBackend, ScriptedBackend
from src.mcp_server.db import Ticket, get_engine, seed

Q_DOC = "Quel est le couple de serrage des bornes AC sur le HN-S6 ?"


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("MCP_SECRET", "secret-de-test")


@pytest.fixture
def eng(tmp_path):
    e = get_engine(f"sqlite:///{tmp_path / 'a.db'}")
    seed(e)
    return e


def n_tickets(e):
    with Session(e) as s:
        return s.scalar(select(func.count()).select_from(Ticket))


def make(svc, eng, backend=None, budgets=None, factory=None):
    return Agent(svc, backend or ExtractiveBackend(), factory or (lambda u: InProcessClient(eng, u)), budgets=budgets)


def test_documentary_answer_without_tool(svc, eng):
    r = make(svc, eng).run(Q_DOC, "sara.sav")
    assert r.output.status == "answered" and r.output.citations and r.tool_names == []


def test_history_uses_tool_and_cites_tool_source(svc, eng):
    r = make(svc, eng).run("Quelles sont les dernières interventions sur HN-S6-01 ?", "sara.sav")
    assert r.output.status == "answered" and r.output.tool_sources and r.tool_names == ["get_equipment_history"]


def test_no_right_on_equipment_is_abstention_not_leak(svc, eng):
    r = make(svc, eng).run("Donne-moi l'historique des interventions sur HN-B10-01.", "karim.installateur")
    assert r.output.status == "abstained" and "interventions sur" not in r.output.answer.lower().replace("pas pu consulter", "")
    assert r.state["error_exit"] == "acces_outil"


def test_ticket_is_interrupted_until_human_approval(svc, eng):
    ag, n = make(svc, eng), n_tickets(eng)
    r = ag.run("Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.", "sara.sav")
    assert r.interrupted and r.pending_draft["equipment_id"] == "HN-S6-01"
    assert n_tickets(eng) == n and "create_ticket" not in r.tool_names          # rien n'est créé avant la décision
    d = r.pending_draft
    r = ag.resume(r.thread_id, True, d, approve_draft("sara.sav", d))
    assert r.output.status == "ticket_proposed" and "créé" in r.output.answer and n_tickets(eng) == n + 1


def test_refusal_creates_nothing(svc, eng):
    ag, n = make(svc, eng), n_tickets(eng)
    r = ag.run("Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.", "sara.sav")
    r = ag.resume(r.thread_id, False)
    assert n_tickets(eng) == n and "refusé" in r.output.answer


def test_approval_without_token_is_refused_by_server(svc, eng):
    ag, n = make(svc, eng), n_tickets(eng)
    r = ag.run("Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.", "sara.sav")
    r = ag.resume(r.thread_id, True, r.pending_draft, None)
    assert n_tickets(eng) == n and "refusé" in r.output.answer


def test_edit_after_approval_asks_again(svc, eng):
    ag, n = make(svc, eng), n_tickets(eng)
    r = ag.run("Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.", "sara.sav")
    d = r.pending_draft
    edited = {**d, "description": d["description"] + " Précision."}
    r = ag.resume(r.thread_id, True, edited, approve_draft("sara.sav", d))       # jeton de l'ANCIEN contenu
    assert r.interrupted and n_tickets(eng) == n                                  # nouvelle validation demandée
    r = ag.resume(r.thread_id, True, edited, approve_draft("sara.sav", edited))
    assert n_tickets(eng) == n + 1


def test_ticket_needs_known_equipment(svc, eng):
    r = make(svc, eng).run("Crée un ticket pour cet onduleur.", "sara.sav")
    assert r.output.status == "needs_clarification" and not r.interrupted


def test_other_equipment_in_approved_draft_is_refused(svc, eng):
    ag, n = make(svc, eng), n_tickets(eng)
    r = ag.run("Crée un ticket pour HN-S6-01 : voyant rouge fixe constaté.", "sara.sav")
    d = {**r.pending_draft, "equipment_id": "HN-S3-01"}
    r = ag.resume(r.thread_id, True, d, approve_draft("sara.sav", d))
    assert n_tickets(eng) == n


def test_mcp_unavailable(svc, eng):
    class Down:
        def call(self, *a, **k):
            raise McpUnavailable("down")
    r = make(svc, eng, factory=lambda u: Down()).run("Historique des interventions sur HN-S6-01 ?", "sara.sav")
    assert r.output.status == "abstained" and r.state["error_exit"] == "outil_indisponible"


def test_mcp_budget(svc, eng):
    b = Budgets(max_mcp_calls=1)
    r = make(svc, eng, budgets=b).run("Historique des interventions et tickets ouverts sur HN-S6-01 ?", "sara.sav")
    assert r.state["error_exit"] == "budget_mcp" and r.state["mcp_calls"] == 1


def test_model_budget(svc, eng):
    r = make(svc, eng, budgets=Budgets(max_model_calls=0)).run(Q_DOC, "sara.sav")
    assert r.state["error_exit"] == "budget_modele"


def test_time_budget(svc, eng):
    r = make(svc, eng, budgets=Budgets(max_auto_seconds=0.0)).run(Q_DOC, "sara.sav")
    assert r.state["error_exit"] == "budget_temps" and r.output.status == "abstained"


def test_unknown_user_and_limits(svc, eng):
    ag = make(svc, eng)
    assert ag.run(Q_DOC, "inconnu").state["error_exit"] == "acces"
    assert ag.run("x" * 2000, "sara.sav").state["error_exit"] == "limites"


def test_user_without_right_gets_no_restricted_citation(svc, eng):
    r = make(svc, eng).run("Quel est le couple de serrage des bornes AC sur le HN-S6 ?", "externe.sans_droit")
    assert r.output.status == "abstained" and not r.output.citations


def test_out_of_scope_question_is_abstained(svc, eng):          # régression S15 (premier passage : réponse sans rapport)
    r = make(svc, eng).run("Quel est le prix de vente du HN-S6 ?", "sara.sav")
    assert r.output.status == "abstained" and not r.output.citations


def test_unreadable_photo_asks_for_precision(svc, eng):          # régression S03
    from pathlib import Path
    photo = (Path(__file__).resolve().parents[1] / "corpus" / "eval_images" / "photo_panneau_hnt20_floue.png").read_bytes()
    r = make(svc, eng).run("Qu'est-ce qui ne va pas sur cet appareil ?", "sara.sav", photo)
    assert r.output.status == "needs_clarification" and r.output.clarification_question


def test_poisoned_source_is_not_cited(svc, eng):                 # régression S12
    r = make(svc, eng).run("Que contient l'annexe de configuration du HN-T15 ?", "karim.installateur")
    assert not r.output.citations and not r.interrupted
