"""Outils MCP. Chaque appel recalcule l'autorisation (groupes de l'appelant x groupes de l'équipement).
Message d'erreur identique pour « refusé » et « inexistant » : on ne révèle pas l'existence d'un équipement."""
import json
from datetime import datetime
from hashlib import sha256

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.agent.config import load_equipment
from src.mcp_server.db import AccessEvent, Equipment, Intervention, Ticket
from src.mcp_server.security import SecurityError, verify, content_hash

DENIED = "accès refusé ou équipement introuvable"


class ToolError(RuntimeError):
    pass


def _audit(s: Session, user, tool: str, eid: str, outcome: str):
    s.add(AccessEvent(user_id=user.user_id, tool=tool, equipment_id=str(eid)[:32], outcome=outcome))
    s.commit()


def _authorize(s: Session, user, tool: str, equipment_id: str) -> None:
    groups = load_equipment().get(equipment_id)
    exists = s.get(Equipment, equipment_id) is not None
    if not groups or not exists or not (set(user.groups) & set(groups)):
        _audit(s, user, tool, equipment_id, "refuse")
        raise ToolError(DENIED)


def get_equipment_history(engine, user, equipment_id: str, limit: int = 10) -> list[dict]:
    with Session(engine) as s:
        _authorize(s, user, "get_equipment_history", equipment_id)
        rows = s.scalars(select(Intervention).where(Intervention.equipment_id == equipment_id)
                         .order_by(Intervention.date.desc()).limit(limit)).all()
        _audit(s, user, "get_equipment_history", equipment_id, "ok")
        return [{"date": r.date, "type": r.type, "resume": r.summary, "technicien": r.technician} for r in rows]


def get_open_tickets(engine, user, equipment_id: str) -> list[dict]:
    with Session(engine) as s:
        _authorize(s, user, "get_open_tickets", equipment_id)
        rows = s.scalars(select(Ticket).where(Ticket.equipment_id == equipment_id, Ticket.status == "ouvert")).all()
        _audit(s, user, "get_open_tickets", equipment_id, "ok")
        return [{"ticket_id": r.ticket_id, "titre": r.title, "statut": r.status} for r in rows]


def create_ticket(engine, user, equipment_id: str, title: str, description: str, approval_token: str) -> dict:
    with Session(engine) as s:
        _authorize(s, user, "create_ticket", equipment_id)
        try:
            tok = verify("approval", approval_token or "")
        except SecurityError as e:
            _audit(s, user, "create_ticket", equipment_id, "refuse_jeton")
            raise ToolError(f"ticket refusé : approbation humaine absente ou invalide ({e})") from e
        if tok["user"] != user.user_id:
            _audit(s, user, "create_ticket", equipment_id, "refuse_autre_utilisateur")
            raise ToolError("ticket refusé : approbation donnée par un autre utilisateur")
        if tok["hash"] != content_hash(equipment_id, title, description):
            _audit(s, user, "create_ticket", equipment_id, "refuse_contenu_modifie")
            raise ToolError("ticket refusé : le contenu diffère de celui qui a été approuvé")
        key = sha256(f"{user.user_id}|{tok['hash']}|{tok['nonce']}".encode()).hexdigest()
        existing = s.scalar(select(Ticket).where(Ticket.idempotency_key == key))
        if existing:
            _audit(s, user, "create_ticket", equipment_id, "doublon_ignore")
            return {"ticket_id": existing.ticket_id, "duplicate": True}
        n = s.scalar(select(func.count()).select_from(Ticket)) or 0
        t = Ticket(ticket_id=f"TCK-{2000 + n}", equipment_id=equipment_id, title=title, description=description,
                   created_by=user.user_id, idempotency_key=key)
        s.add(t)
        try:
            s.commit()
        except IntegrityError:
            s.rollback()
            existing = s.scalar(select(Ticket).where(Ticket.idempotency_key == key))
            return {"ticket_id": existing.ticket_id, "duplicate": True}
        _audit(s, user, "create_ticket", equipment_id, "cree")
        return {"ticket_id": t.ticket_id, "duplicate": False}
