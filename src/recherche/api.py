"""API de recherche : POST /search, GET /element/{id}, GET /element/{id}/image.
Lancer : uvicorn src.recherche.api:app --port 8000   (INGESTION_DIR, EMBEDDING_BACKEND, IMAGE_ENCODER, QDRANT_URL via .env)"""
import os
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Response, UploadFile

from src.acces.controle import AccessDenied, get_user
from src.recherche.service import SearchService

app = FastAPI(title="MAINTiDOC - recherche multimodale")


@lru_cache
def service() -> SearchService:
    return SearchService(Path(os.getenv("INGESTION_DIR", "data/ingestion")))


def _hit(h) -> dict:
    d = h.model_dump()
    d["extrait"] = h.text[:300]
    d["vignette"] = f"/element/{h.chunk_id}/image" if h.image_path else None
    return d


@app.post("/search")
async def post_search(user_id: str = Form(...), query: str = Form(""), mode: str = Form("fusion"),
                      photo: UploadFile | None = File(None)):
    """L'identité vient de config/utilisateurs.yaml : un utilisateur inconnu n'a aucun droit."""
    try:
        get_user(user_id)
    except AccessDenied:
        raise HTTPException(403, "utilisateur inconnu")
    data = await photo.read() if photo else None
    return {"user_id": user_id, "resultats": [_hit(h) for h in service().search(user_id, query, data, mode)]}


@app.get("/element/{chunk_id:path}/image")
def get_image(chunk_id: str, x_user_id: str = Header(...)):
    try:
        return Response(service().store.open_image(get_user(x_user_id), chunk_id), media_type="image/png")
    except AccessDenied:
        raise HTTPException(403, "accès refusé")


@app.get("/element/{chunk_id:path}")
def get_element(chunk_id: str, x_user_id: str = Header(...)):
    try:
        return service().store.open_element(get_user(x_user_id), chunk_id)
    except AccessDenied:
        raise HTTPException(403, "accès refusé")
