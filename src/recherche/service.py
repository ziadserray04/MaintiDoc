"""Service de recherche : index (Qdrant) + registre d'éléments + utilisateurs. Utilisé par l'API et Streamlit."""
import os
import tempfile
import time
from pathlib import Path

from qdrant_client import QdrantClient

from src.acces.controle import ElementStore, get_user
from src.indexation.embeddings import get_embedder
from src.indexation.index import build_index, build_visual_index
from src.indexation.visual import get_image_encoder
from src.recherche.multimodal import search_multimodal


class SearchService:
    def __init__(self, ingestion_dir: Path = Path("data/ingestion"), embedding: str | None = None,
                 encoder: str | None = None, qdrant_url: str | None = None, rebuild: bool = True):
        self.dir = Path(ingestion_dir)
        self.embedder = get_embedder(embedding or os.getenv("EMBEDDING_BACKEND", "hashing"))
        self.encoder = get_image_encoder(encoder or os.getenv("IMAGE_ENCODER", "colorgrid"))
        url = (qdrant_url if qdrant_url is not None else os.getenv("QDRANT_URL")) or ":memory:"
        self.client = QdrantClient(location=url) if url == ":memory:" else QdrantClient(url=url)
        self.store = ElementStore(self.dir)
        if rebuild:
            t0 = time.time()
            self.n_text = build_index(self.dir / "chunks.jsonl", self.client, self.embedder)
            self.t_text = round(time.time() - t0, 1)
            t0 = time.time()
            self.n_visual = build_visual_index(self.dir / "chunks.jsonl", self.dir, self.client, self.encoder)
            self.t_visual = round(time.time() - t0, 1)

    def search(self, user_id: str, query: str = "", photo: bytes | None = None, mode: str = "fusion", top_k: int = 5,
               text_weight: float = 1.0):
        user = get_user(user_id)
        tmp = None
        if photo:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
                fh.write(photo)
            tmp = Path(fh.name)
        try:
            return search_multimodal(self.client, self.embedder, self.encoder, user, query=query, photo=tmp,
                                     mode=mode, top_k=top_k, text_weight=text_weight)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
