"""Contrôle d'accès : utilisateurs fictifs (config/utilisateurs.yaml), filtre avant recherche, ouverture protégée.
Le filtre de recherche vit dans src/indexation/index.py (condition Qdrant sur access_groups) ; ici : identité et
ouverture d'une page ou d'une image, refusée si l'élément n'appartient à aucun groupe de l'utilisateur."""
import json
from pathlib import Path

import yaml

from src.schemas.retrieval import UserContext

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "utilisateurs.yaml"


class AccessDenied(PermissionError):
    pass


def load_users(path: Path = DEFAULT_CONFIG) -> dict[str, UserContext]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return {u["id"]: UserContext(user_id=u["id"], groups=list(u.get("groupes") or [])) for u in data["utilisateurs"]}


def get_user(user_id: str, path: Path = DEFAULT_CONFIG) -> UserContext:
    users = load_users(path)
    if user_id not in users:
        raise AccessDenied(f"utilisateur inconnu : {user_id}")   # inconnu = aucun droit
    return users[user_id]


def is_allowed(user: UserContext, access_groups: list[str]) -> bool:
    return bool(set(user.groups) & set(access_groups))


class ElementStore:
    """Registre des éléments ingérés (chunks.jsonl) : sert l'ouverture protégée d'une page/image/extrait."""

    def __init__(self, ingestion_dir: Path):
        self.root = Path(ingestion_dir)
        self.rows = {}
        for line in (self.root / "chunks.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                self.rows[r["chunk_id"]] = r

    def open_element(self, user: UserContext, chunk_id: str) -> dict:
        r = self.rows.get(chunk_id)
        # même réponse pour « inexistant » et « interdit » : on ne révèle pas l'existence d'un document restreint
        if r is None or not is_allowed(user, r["access_groups"]):
            raise AccessDenied("accès refusé ou élément introuvable")
        return r

    def open_image(self, user: UserContext, chunk_id: str) -> bytes:
        r = self.open_element(user, chunk_id)
        if not r.get("image_path"):
            raise AccessDenied("accès refusé ou élément introuvable")
        return (self.root / r["image_path"]).read_bytes()
