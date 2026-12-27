"""Approbation humaine : appelée par l'INTERFACE quand l'utilisateur clique « Approuver » sur le contenu exact du ticket.
Ni le modèle ni le graphe ne produisent de jeton : sans cette fonction, create_ticket est toujours refusé."""
from src.mcp_server.security import issue_approval_token


def approve_draft(user_id: str, draft: dict, ttl_s: int = 900) -> str:
    return issue_approval_token(user_id, draft["equipment_id"], draft["title"], draft["description"], ttl_s=ttl_s)
