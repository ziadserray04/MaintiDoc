"""Recherche multimodale : texte (BGE-M3) + visuel (CLIP/SigLIP) + photo -> figures proches, fusion RRF.
Le filtre d'accès est appliqué dans chaque requête vectorielle, avant toute récupération.

Modes :
- « texte »        : texte seul.
- « fusion »       : texte + image du texte + photo, fusionnés par RRF (version de base, mesurée au livrable 2).
- « fusion_cond »  : « fusion » + corrections issues de l'analyse des échecs : (1) filtre sur le modèle cité par la
                     question ou lu sur la photo (OCR), (2) canal image du texte seulement si la question parle de
                     visuel, (3) code d'erreur lu sur la photo ajouté à la requête texte."""
import re
from pathlib import Path

from qdrant_client import QdrantClient

from src.indexation.index import known_models, search, search_visual
from src.recherche.fusion import rrf
from src.recherche.photo import MODEL_RE, read_photo
from src.schemas.retrieval import SearchHit, UserContext

POOL_EACH = 30
VISUAL_INTENT = re.compile(r"\b(voyants?|photos?|panneaux?|figures?|sch[ée]mas?|images?|plaque|[ée]cran|affich\w*|led)\b", re.I)


def models_in_text(text: str, known: set[str]) -> set[str]:
    return {m for m in (f"HN-{k.upper()}{n}" for k, n in MODEL_RE.findall(text)) if m in known}


def search_multimodal(client: QdrantClient, embedder, encoder, user: UserContext, *, query: str = "",
                      photo: Path | None = None, mode: str = "fusion", top_k: int = 5,
                      text_weight: float = 1.0) -> list[SearchHit]:
    cond = mode == "fusion_cond"
    model, text_query = None, query
    if cond:
        read = read_photo(Path(photo)) if photo is not None else {"models": [], "codes": []}
        found = models_in_text(query, known_models(client, embedder)) | set(read["models"])
        model = next(iter(found)) if len(found) == 1 else None   # 0 ou plusieurs modèles : pas de filtre
        if read["codes"] and query.strip():
            text_query = f"{query} {' '.join(read['codes'])}"
    rankings: list[list[SearchHit]] = []
    weights: list[float] = []   # RRF pondéré : text_weight pour la liste texte, 1.0 pour chaque liste visuelle
    if text_query.strip():
        rankings.append(search(client, embedder, text_query, user, top_k=POOL_EACH, equipment_model=model))
        weights.append(text_weight)
        wants_image = mode == "fusion" or (cond and (VISUAL_INTENT.search(query) or photo is not None))
        if wants_image and encoder is not None and encoder.supports_text:
            rankings.append(search_visual(client, encoder, encoder.encode_texts([query])[0], user, top_k=POOL_EACH,
                                          equipment_model=model))
            weights.append(1.0)
    if photo is not None and encoder is not None and mode != "texte":
        rankings.append(search_visual(client, encoder, encoder.encode_images([Path(photo)])[0], user, top_k=POOL_EACH,
                                      equipment_model=model))
        weights.append(1.0)
    if not rankings:
        return []
    return rrf(rankings, top_k=top_k, weights=weights) if len(rankings) > 1 else rankings[0][:top_k]
