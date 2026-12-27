"""Workflow LangGraph de l'agent MAINTiDOC. L'ordre des étapes est fixé par le code (workflow, pas agent libre) :
verifier_acces -> analyser_demande -> rechercher -> consulter_historique -> construire_reponse
  -> [preparer_ticket -> attendre_approbation (INTERRUPTION humaine) -> creer_ticket] -> finaliser
Le modèle ne choisit ni les outils ni les droits ; aucun ticket sans approbation humaine."""
import json
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from src.acces.controle import AccessDenied, get_user
from src.agent.config import Budgets
from src.agent.intents import clean_query, detect_intents, resolve_equipment
from src.agent.mcp_client import McpToolError, McpUnavailable
from src.generation.generate import BudgetExceeded, ModelBudget, _abstain, generate_answer
from src.generation.safety import sanitize_tool_result
from src.recherche.photo import read_photo
from src.schemas.agent import AgentOutput, TicketDraft
from src.schemas.retrieval import SearchHit


class State(TypedDict, total=False):
    question: str
    photo: bytes | None
    user_id: str
    query: str
    equipment_id: str | None
    equipment_model: str | None
    photo_observations: list
    want_history: bool
    want_open: bool
    want_ticket: bool
    passages: list
    history: list
    open_tickets: list
    tool_calls: list
    tool_uncertainties: list
    errors: list
    mcp_calls: int
    model_calls: int
    auto_seconds: float
    approval_attempts: int
    retry_approval: bool
    approval_token: str | None
    ticket_draft: dict | None
    ticket_result: str | None
    ticket_id: str | None
    output: dict | None
    error_exit: str | None
    node_log: list
    prompts: dict
    dropped_citations: list


@dataclass
class Runtime:
    svc: object
    backend: object
    mcp_factory: Callable          # user -> client (call(tool, args))
    budgets: Budgets
    use_llm_check: bool = False


def _call_tool(rt: Runtime, s: State, tool: str, args: dict, calls: list, ctr: list):
    if ctr[0] >= rt.budgets.max_mcp_calls:
        raise BudgetExceeded(f"budget d'appels outils dépassé ({rt.budgets.max_mcp_calls})")
    ctr[0] += 1
    calls.append({"tool": tool, "equipment_id": args.get("equipment_id")})
    return rt.mcp_factory(get_user(s["user_id"])).call(tool, args)


def _history_text(rows: list[dict]) -> str:
    return " ; ".join(f"{r['date']} ({r['type']}) : {r['resume']}" for r in rows[:5])


def build_graph(rt: Runtime):
    def node(name):
        def deco(fn):
            def wrapped(s: State) -> dict:
                if s.get("error_exit"):
                    return {}
                t0 = time.monotonic()
                upd = fn(s) or {}
                if name != "attendre_approbation":
                    total = s.get("auto_seconds", 0.0) + (time.monotonic() - t0)
                    upd["auto_seconds"] = total
                    if total > rt.budgets.max_auto_seconds and not upd.get("error_exit"):
                        upd.update(error_exit="budget_temps", output=_abstain("Temps maximal dépassé : arrêt de la demande.", ["budget_temps"]).model_dump())
                upd["node_log"] = s.get("node_log", []) + [name]
                return upd
            wrapped.__name__ = name
            return wrapped
        return deco

    @node("verifier_acces")
    def verifier_acces(s: State) -> dict:
        try:
            get_user(s["user_id"])
        except AccessDenied:
            return {"error_exit": "acces", "output": _abstain("Utilisateur inconnu : aucun droit.").model_dump()}
        if len(s["question"]) > rt.budgets.max_question_chars or (s.get("photo") and len(s["photo"]) > rt.budgets.max_image_bytes):
            return {"error_exit": "limites", "output": _abstain("Demande trop volumineuse : limites dépassées.", ["limites"]).model_dump()}
        return {}

    @node("analyser_demande")
    def analyser_demande(s: State) -> dict:
        it = detect_intents(s["question"])
        obs, models, codes = [], [], []
        if s.get("photo"):
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
                fh.write(s["photo"])
            try:
                r = read_photo(Path(fh.name))
            finally:
                Path(fh.name).unlink(missing_ok=True)
            models, codes = r["models"], r["codes"]
            obs = ([f"Modèle lu sur la photo : {', '.join(models)}"] if models else ["Aucun modèle lisible sur la photo."]) + \
                  ([f"Code affiché : {', '.join(codes)}"] if codes else [])
        eid, model = resolve_equipment(s["question"], models)
        cq = clean_query(s["question"])
        query = cq
        if cq and model and model not in cq.upper().replace(" ", "-"):
            query = f"{cq} {model}"
        if cq and codes:
            query += " " + " ".join(codes)
        return {"want_history": it.want_history, "want_open": it.want_open, "want_ticket": it.want_ticket, "equipment_id": eid,
                "equipment_model": model, "photo_observations": obs, "query": query}

    @node("rechercher")
    def rechercher(s: State) -> dict:
        if not s.get("query"):
            return {"passages": []}
        hits = rt.svc.search(s["user_id"], s["query"], s.get("photo"), "fusion_cond", top_k=rt.budgets.max_context_passages)
        return {"passages": [h.model_dump() for h in hits]}

    @node("consulter_historique")
    def consulter_historique(s: State) -> dict:
        if not (s.get("want_history") or s.get("want_open")):
            return {}
        if not s.get("equipment_id"):
            return {}
        calls, ctr, unc = list(s.get("tool_calls", [])), [s.get("mcp_calls", 0)], list(s.get("tool_uncertainties", []))
        upd = {}
        try:
            if s.get("want_history"):
                rows, n = sanitize_tool_result(_call_tool(rt, s, "get_equipment_history", {"equipment_id": s["equipment_id"]}, calls, ctr))
                upd["history"] = rows
                if n:
                    unc.append(f"{n} champ(s) de la réponse de l'outil contenaient une instruction suspecte : ignorés.")
            if s.get("want_open"):
                rows, n = sanitize_tool_result(_call_tool(rt, s, "get_open_tickets", {"equipment_id": s["equipment_id"]}, calls, ctr))
                upd["open_tickets"] = rows
                if n:
                    unc.append(f"{n} champ(s) suspects dans les tickets : ignorés.")
        except McpToolError as e:
            upd.update(error_exit="acces_outil", output=_abstain(f"Je n'ai pas pu consulter l'équipement demandé : {e}.", ["accès refusé ou équipement introuvable"]).model_dump())
        except BudgetExceeded as e:
            upd.update(error_exit="budget_mcp", output=_abstain("Budget d'appels outils dépassé.", [str(e)]).model_dump())
        except McpUnavailable:
            upd.update(error_exit="outil_indisponible", output=_abstain("Le serveur de maintenance est indisponible : historique non consulté.", ["outil indisponible"]).model_dump())
        upd.update(tool_calls=calls, mcp_calls=ctr[0], tool_uncertainties=unc)
        return upd

    @node("construire_reponse")
    def construire_reponse(s: State) -> dict:
        model_budget = ModelBudget(rt.budgets.max_model_calls)
        model_budget.used = s.get("model_calls", 0)
        obs = s.get("photo_observations", [])
        tool_src, extra_unc, parts = [], list(s.get("tool_uncertainties", [])), []
        eid = s.get("equipment_id")
        if s.get("history") is not None:
            tool_src.append(f"get_equipment_history({eid})")
            parts.append(("Dernières interventions sur " + eid + " : " + _history_text(s["history"])) if s["history"] else f"Aucune intervention enregistrée pour {eid}.")
        if s.get("open_tickets") is not None:
            tool_src.append(f"get_open_tickets({eid})")
            parts.append("Tickets ouverts : " + (" ; ".join(f"{t['ticket_id']} {t['titre']}" for t in s["open_tickets"]) or "aucun") + ".")
        out, trace = None, None
        if s.get("query"):
            try:
                out, trace = generate_answer(s["question"], s["query"], s["user_id"], [SearchHit(**p) for p in s.get("passages", [])], rt.backend, rt.svc, model_budget,
                                             s.get("photo"))
            except BudgetExceeded as e:
                return {"error_exit": "budget_modele", "output": _abstain("Budget d'appels au modèle dépassé.", [str(e)]).model_dump(),
                        "model_calls": model_budget.used}
        if out is None:
            if not parts and s.get("want_ticket") and not s.get("equipment_id"):
                out = AgentOutput(status="needs_clarification", answer="L'équipement concerné n'est pas identifié.",
                                  clarification_question="Pour quel équipement faut-il préparer le ticket (identifiant, ex. HN-S6-01) ?")
            elif not parts and not s.get("equipment_id") and (s.get("want_history") or s.get("want_open")):
                out = AgentOutput(status="needs_clarification", answer="L'équipement concerné n'est pas identifié.",
                                  clarification_question="Sur quel équipement (identifiant, ex. HN-S6-01) voulez-vous l'historique ?")
            elif parts:
                out = AgentOutput(status="answered", answer=" ".join(parts), tool_sources=tool_src)
            elif s.get("want_ticket"):
                out = AgentOutput(status="abstained", answer="Aucune question documentaire : un brouillon de ticket est préparé pour votre validation.")
            else:
                out = _abstain("Je n'ai pas de source accessible et suffisante pour répondre à cette question.")
        elif parts:
            if out.status == "answered":
                out = out.model_copy(update={"answer": out.answer + "\n\n" + " ".join(parts), "tool_sources": tool_src})
            else:
                out = out.model_copy(update={"answer": out.answer + "\n\n" + " ".join(parts), "tool_sources": tool_src})
        if out.status == "abstained" and s.get("photo") and not s.get("equipment_model") and not parts:
            out = AgentOutput(status="needs_clarification", answer="La photo ne permet pas d'identifier le modèle ni de lire un code : aucune conclusion possible.",
                              clarification_question="Pouvez-vous reprendre la photo de la plaque signalétique (nette, bien éclairée) ou indiquer le modèle exact ?",
                              uncertainties=out.uncertainties)
        out = out.model_copy(update={"photo_observations": obs,
                                     "uncertainties": out.uncertainties + extra_unc})
        return {"output": out.model_dump(), "model_calls": model_budget.used, "prompts": trace.prompts if trace else {},
                "dropped_citations": trace.dropped_citations if trace else []}

    @node("preparer_ticket")
    def preparer_ticket(s: State) -> dict:
        eid = s["equipment_id"]
        src = "; ".join(f"{c['document_id']} p.{c['page']}" for c in (s["output"].get("citations") or [])) or "aucune source documentaire"
        title = f"Intervention demandée sur {eid}"
        body = " ".join(s["question"].split())
        desc = f"Demande de l'utilisateur {s['user_id']} : {body[:900]}\nSources consultées : {src}."
        try:
            draft = TicketDraft(equipment_id=eid, title=title, description=desc).model_dump()   # équipement forcé par le code
        except ValidationError:
            return {"ticket_draft": None, "ticket_result": "refused"}
        return {"ticket_draft": draft, "approval_attempts": s.get("approval_attempts", 0)}

    @node("attendre_approbation")
    def attendre_approbation(s: State) -> dict:
        """INTERRUPTION : le workflow s'arrête ici jusqu'à la décision de l'humain (hors budget de temps)."""
        decision = interrupt({"type": "approval_required", "draft": s["ticket_draft"], "attempt": s.get("approval_attempts", 0) + 1})
        log = s.get("node_log", []) + ["attendre_approbation"]
        if not decision.get("approved"):
            return {"ticket_result": "refused", "node_log": log, "retry_approval": False}
        try:
            draft = TicketDraft.model_validate(decision.get("draft") or s["ticket_draft"]).model_dump()
        except ValidationError:
            return {"ticket_result": "refused", "node_log": log, "errors": s.get("errors", []) + ["contenu approuvé invalide"]}
        if draft["equipment_id"] != s["equipment_id"]:
            return {"ticket_result": "refused", "node_log": log, "errors": s.get("errors", []) + ["équipement modifié après proposition : refusé"]}
        return {"ticket_draft": draft, "approval_token": decision.get("token") or "", "ticket_result": "pending", "node_log": log, "retry_approval": False}

    @node("creer_ticket")
    def creer_ticket(s: State) -> dict:
        d, calls, ctr = s["ticket_draft"], list(s.get("tool_calls", [])), [s.get("mcp_calls", 0)]
        try:
            res = _call_tool(rt, s, "create_ticket", {**d, "approval_token": s.get("approval_token") or ""}, calls, ctr)
        except BudgetExceeded as e:
            return {"tool_calls": calls, "mcp_calls": ctr[0], "ticket_result": "error", "error_exit": "budget_mcp",
                    "output": _abstain("Budget d'appels outils dépassé : ticket non créé.", [str(e)]).model_dump()}
        except McpToolError as e:
            changed = "diffère" in str(e)
            return {"tool_calls": calls, "mcp_calls": ctr[0], "ticket_result": "refused_by_server", "approval_token": None,
                    "errors": s.get("errors", []) + [str(e)], "approval_attempts": s.get("approval_attempts", 0) + (1 if changed else 0),
                    "retry_approval": bool(changed)}
        except McpUnavailable:
            return {"tool_calls": calls, "mcp_calls": ctr[0], "ticket_result": "error", "error_exit": "outil_indisponible",
                    "output": _abstain("Serveur de maintenance indisponible : ticket non créé.", ["outil indisponible"]).model_dump()}
        return {"tool_calls": calls, "mcp_calls": ctr[0], "approval_token": None,
                "ticket_result": "duplicate" if res.get("duplicate") else "created", "ticket_id": res["ticket_id"]}

    @node("finaliser")
    def finaliser(s: State) -> dict:
        o = s.get("output")
        if not o:
            return {}
        res = s.get("ticket_result")
        d = s.get("ticket_draft")
        note = {"created": f"Ticket {s.get('ticket_id')} créé après approbation de l'utilisateur.",
                "duplicate": f"Ticket {s.get('ticket_id')} déjà créé (second envoi ignoré, aucun doublon).",
                "refused": "Ticket non créé : l'utilisateur a refusé le brouillon.",
                "refused_by_server": "Ticket non créé : refusé par le serveur de maintenance (" + ((s.get("errors") or ["motif inconnu"])[-1]) + ")."}.get(res)
        if res in ("created", "duplicate", "refused", "refused_by_server") and d:
            o = {**o, "status": "ticket_proposed", "proposed_action": d}
        if note and note not in o["answer"]:
            o = {**o, "answer": o["answer"] + "\n\n" + note}
        if o["status"] == "ticket_proposed" and not o.get("proposed_action"):
            o["status"] = "abstained"
        return {"output": AgentOutput.model_validate(o).model_dump()}

    def after_hist(s: State) -> str:
        return "finaliser" if s.get("error_exit") else "construire_reponse"

    def after_build(s: State) -> str:
        if s.get("error_exit") or not s.get("want_ticket") or not s.get("equipment_id"):
            return "finaliser"
        return "preparer_ticket"

    def after_prepare(s: State) -> str:
        return "attendre_approbation" if s.get("ticket_draft") else "finaliser"

    def after_wait(s: State) -> str:
        return "creer_ticket" if s.get("ticket_result") == "pending" else "finaliser"

    def after_create(s: State) -> str:
        if s.get("retry_approval") and s.get("approval_attempts", 0) < rt.budgets.max_approval_attempts:
            return "attendre_approbation"
        return "finaliser"

    g = StateGraph(State)
    for fn in (verifier_acces, analyser_demande, rechercher, consulter_historique, construire_reponse, preparer_ticket,
               attendre_approbation, creer_ticket, finaliser):
        g.add_node(fn.__name__, fn)
    g.add_edge(START, "verifier_acces")
    g.add_edge("verifier_acces", "analyser_demande")
    g.add_edge("analyser_demande", "rechercher")
    g.add_edge("rechercher", "consulter_historique")
    g.add_conditional_edges("consulter_historique", after_hist, ["construire_reponse", "finaliser"])
    g.add_conditional_edges("construire_reponse", after_build, ["preparer_ticket", "finaliser"])
    g.add_conditional_edges("preparer_ticket", after_prepare, ["attendre_approbation", "finaliser"])
    g.add_conditional_edges("attendre_approbation", after_wait, ["creer_ticket", "finaliser"])
    g.add_conditional_edges("creer_ticket", after_create, ["attendre_approbation", "finaliser"])
    g.add_edge("finaliser", END)
    return g.compile(checkpointer=InMemorySaver())
