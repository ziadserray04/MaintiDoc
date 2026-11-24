"""Recherche multimodale : texte (BGE-M3) + visuel (CLIP) + photo -> figures proches, fusion RRF.
Le filtre d'accès est appliqué dans chaque requête vectorielle, avant toute récupération."""
from pathlib import Path

from qdrant_client import QdrantClient

from src.indexation.index import search, search_visual
from src.recherche.fusion import rrf
from src.schemas.retrieval import SearchHit, UserContext

POOL_EACH = 30


def search_multimodal(client: QdrantClient, embedder, encoder, user: UserContext, *, query: str = "",
                      photo: Path | None = None, mode: str = "fusion", top_k: int = 5) -> list[SearchHit]:
    """mode : 'texte' (texte seul), 'fusion' (texte + images, RRF). La photo est toujours une requête visuelle."""
    rankings: list[list[SearchHit]] = []
    if query.strip():
        rankings.append(search(client, embedder, query, user, top_k=POOL_EACH))
        if mode == "fusion" and encoder is not None and encoder.supports_text:
            rankings.append(search_visual(client, encoder, encoder.encode_texts([query])[0], user, top_k=POOL_EACH))
    if photo is not None and encoder is not None:
        rankings.append(search_visual(client, encoder, encoder.encode_images([Path(photo)])[0], user, top_k=POOL_EACH))
    if not rankings:
        return []
    return rrf(rankings, top_k=top_k) if len(rankings) > 1 else rankings[0][:top_k]
