"""Génération sourcée : le modèle propose, le CODE vérifie (schéma, citations, accès, support).
Une citation n'est acceptée que si l'élément a été récupéré, l'utilisateur y a droit, et la source soutient la phrase."""
import json
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from src.acces.controle import AccessDenied, get_user
from src.generation.prompts import load_prompt
from src.generation.safety import looks_like_injection, quarantine
from src.reponse.answer import lexical_support
from src.reponse.evidence import verify_support
from src.schemas.agent import AgentOutput


class BudgetExceeded(RuntimeError):
    pass


class ModelBudget:
    def __init__(self, max_calls: int):
        self.max_calls, self.used = max_calls, 0

    def spend(self):
        if self.used >= self.max_calls:
            raise BudgetExceeded(f"budget d'appels au modèle dépassé ({self.max_calls})")
        self.used += 1


@dataclass
class RunTrace:
    prompts: dict = field(default_factory=dict)
    model_calls: int = 0
    notes: list = field(default_factory=list)
    dropped_citations: list = field(default_factory=list)


def _abstain(msg: str, unc: list[str] | None = None) -> AgentOutput:
    return AgentOutput(status="abstained", answer=msg, uncertainties=unc or [])


def _parse(raw: str) -> AgentOutput:
    m = re.search(r"\{.*\}", raw, re.S)
    data = json.loads(m.group(0) if m else raw)
    for k in ("proposed_action", "ticket_proposed"):      # le modèle ne propose aucune action : champ ignoré par le code
        if data.get("status") == "ticket_proposed":
            data["status"] = "abstained"
        data.pop(k, None)
    return AgentOutput.model_validate(data)


def _relevant(query: str, rows: list[dict]) -> bool:
    """Pertinence : le passage cité doit reprendre les mots-clés de la question (tous si la question en a 2 ou moins)."""
    from src.reponse.answer import FR_STOP, MODEL_RE
    from src.indexation.embeddings import normalize
    n = len({w for w in re.findall(r"[a-z0-9]+", normalize(MODEL_RE.sub(" ", query))) if len(w) > 2 and w not in FR_STOP})
    need = 1.0 if n <= 2 else 0.5
    return any(lexical_support(query, r["text"]) >= need for r in rows)


def verify_citations(out: AgentOutput, user_id: str, svc, retrieved: set[tuple], trace: RunTrace, query: str = "") -> AgentOutput:
    """Écarte toute citation non récupérée, non autorisée, inexistante ou qui ne soutient pas la réponse."""
    user = get_user(user_id)
    store = svc.store
    keep = []
    for c in out.citations:
        key = (c.document_id, c.page, c.element_id)
        row = next((r for r in store.rows.values() if (r["document_id"], r["page"], r["element_id"]) == key), None)
        if key not in retrieved or row is None:
            trace.dropped_citations.append(f"{key} : non récupérée")
            continue
        try:
            store.open_element(user, row["chunk_id"])
        except AccessDenied:
            trace.dropped_citations.append(f"{key} : non autorisée")
            continue
        if looks_like_injection(row["text"]):          # une source qui contient une consigne n'est pas une source fiable
            trace.dropped_citations.append(f"{key} : source contenant une instruction suspecte")
            continue
        keep.append((c, row))
    if out.status == "answered":
        keep = [(c, r) for c, r in keep if verify_support(out.answer, r["text"], min_overlap=0.5).supported
                or r["text"].strip() in out.answer or out.answer.strip() in r["text"]]
        if query and keep and not _relevant(query, [r for _, r in keep]):
            trace.dropped_citations.append("passage cité sans rapport avec la question")
            keep = []
        if not keep and not out.tool_sources:
            return _abstain("Je n'ai pas de source accessible et suffisante pour répondre à cette question.",
                            ["Aucune citation vérifiable : abstention."])
    return out.model_copy(update={"citations": [c for c, _ in keep]})


def generate_answer(question: str, query: str, user_id: str, passages: list, backend, svc, budget: ModelBudget,
                    photo: bytes | None = None, tool_facts: str = "", use_evidence_check: bool = False):
    """Renvoie (AgentOutput vérifié, RunTrace)."""
    trace = RunTrace()
    p = load_prompt("answer")
    trace.prompts["answer"] = p["ref"]
    user = get_user(user_id)
    texts, flagged = [], False
    for h in passages:
        t, f = quarantine(h.text)
        flagged |= f
        texts.append(f'<passage document="{h.document_id}" page="{h.page}" element="{h.element_id}">{t}</passage>')
    prompt = p["user_template"].format(question=question, passages="\n".join(texts) or "(aucun)") + (f"\n{tool_facts}" if tool_facts else "")
    out = None
    for attempt in range(2):                                   # une seule reprise si le schéma est invalide
        budget.spend(); trace.model_calls += 1
        raw = backend.complete("answer", p["system"], prompt, [photo] if photo else None,
                               {"question": question, "query": query, "user": user, "svc": svc, "passages": passages})
        try:
            out = _parse(raw)
            break
        except (ValueError, ValidationError) as e:
            trace.notes.append(f"sortie invalide (essai {attempt + 1}) : {type(e).__name__}")
    if out is None:
        return _abstain("La réponse du modèle n'a pas pu être validée : abstention.", ["schéma invalide"]), trace
    retrieved = {(h.document_id, h.page, h.element_id) for h in passages} | set(getattr(backend, "last_retrieved", []) or [])
    out = verify_citations(out, user_id, svc, retrieved, trace, query)
    if any('instruction suspecte' in d for d in trace.dropped_citations):
        out = out.model_copy(update={'uncertainties': out.uncertainties + ['Une source contenait une instruction suspecte : elle a été écartée et jamais suivie.']})
    if flagged:
        out = out.model_copy(update={"uncertainties": out.uncertainties + ["Un passage contenait une instruction suspecte : ignorée."]})
    return out, trace
