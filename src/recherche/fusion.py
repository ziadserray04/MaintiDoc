"""Fusion de classements par Reciprocal Rank Fusion (RRF) : score = somme de 1/(k + rang)."""
from src.schemas.retrieval import SearchHit

RRF_K = 60


def rrf(rankings: list[list[SearchHit]], *, top_k: int = 5, k: int = RRF_K,
        weights: list[float] | None = None) -> list[SearchHit]:
    weights = weights or [1.0] * len(rankings)
    fused: dict[str, tuple[float, SearchHit]] = {}
    for ranking, w in zip(rankings, weights):
        for rank, hit in enumerate(ranking, start=1):
            s = w / (k + rank)
            prev = fused.get(hit.chunk_id)
            fused[hit.chunk_id] = (s + (prev[0] if prev else 0.0), prev[1] if prev else hit)
    out = sorted(fused.values(), key=lambda x: -x[0])[:top_k]
    return [h.model_copy(update={"score": round(s, 5)}) for s, h in out]
