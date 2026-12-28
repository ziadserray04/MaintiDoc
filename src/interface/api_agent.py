"""API de l'agent. Lancer : uvicorn src.interface.api_agent:app --port 8001
POST /agent/ask      (user_id, question, photo?)  -> réponse, ou brouillon de ticket à valider
POST /agent/decision (thread_id, user_id, approved, title?, description?)
Le jeton d'approbation n'est émis ICI, sur décision explicite de l'humain (jamais par le modèle ni par le graphe)."""
from functools import lru_cache

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from src.acces.controle import AccessDenied, get_user
from src.agent.approval import approve_draft
from src.agent.config import load_budgets

app = FastAPI(title="MAINTiDOC - agent")
_owner: dict[str, str] = {}      # thread_id -> utilisateur qui a posé la question


@lru_cache
def agent():
    from src.agent.factory import make_agent
    return make_agent()


def _payload(r) -> dict:
    return {"thread_id": r.thread_id, "interrupted": r.interrupted, "pending_draft": r.pending_draft,
            "output": r.output.model_dump() if r.output else None, "tools": r.tool_names, "latency_s": round(r.latency_s, 2)}


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/agent/ask")
async def ask(user_id: str = Form(...), question: str = Form(...), photo: UploadFile | None = File(None)):
    try:
        get_user(user_id)
    except AccessDenied:
        raise HTTPException(403, "utilisateur inconnu")
    b = load_budgets()
    if len(question) > b.max_question_chars:
        raise HTTPException(413, "question trop longue")
    data = await photo.read() if photo else None
    if data and len(data) > b.max_image_bytes:
        raise HTTPException(413, "image trop volumineuse")
    r = agent().run(question, user_id, data)
    _owner[r.thread_id] = user_id
    return _payload(r)


class Decision(BaseModel):
    thread_id: str
    user_id: str
    approved: bool
    title: str | None = None
    description: str | None = None


@app.post("/agent/decision")
def decision(d: Decision):
    if _owner.get(d.thread_id) != d.user_id:
        raise HTTPException(403, "décision refusée")
    ag = agent()
    if not ag.graph.get_state(ag._cfg(d.thread_id)).next:
        raise HTTPException(409, "aucun brouillon en attente")
    if not d.approved:
        return _payload(ag.resume(d.thread_id, False))
    pending = ag._result(d.thread_id).pending_draft
    draft = {**pending, "title": d.title or pending["title"], "description": d.description or pending["description"]}
    token = approve_draft(d.user_id, draft, ttl_s=load_budgets().approval_ttl_seconds)
    return _payload(ag.resume(d.thread_id, True, draft, token))
