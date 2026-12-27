"""Base de maintenance (SQLAlchemy) : SQLite par défaut, PostgreSQL via DATABASE_URL (docker-compose).
Données initiales = parc fictif du corpus (scripts/corpus_history.py), les mêmes que les PDF d'historique."""
import importlib.util
import os
from datetime import datetime
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

ROOT = Path(__file__).resolve().parents[2]


class Base(DeclarativeBase):
    pass


class Equipment(Base):
    __tablename__ = "equipment"
    equipment_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    model: Mapped[str] = mapped_column(String(32))
    site: Mapped[str] = mapped_column(String(80))


class Intervention(Base):
    __tablename__ = "intervention"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    equipment_id: Mapped[str] = mapped_column(ForeignKey("equipment.equipment_id"))
    date: Mapped[str] = mapped_column(String(10))
    type: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(Text)
    technician: Mapped[str] = mapped_column(String(60))


class Ticket(Base):
    __tablename__ = "ticket"
    __table_args__ = (UniqueConstraint("idempotency_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(String(20), unique=True)
    equipment_id: Mapped[str] = mapped_column(ForeignKey("equipment.equipment_id"))
    title: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ouvert")
    created_by: Mapped[str] = mapped_column(String(60))
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AccessEvent(Base):
    """Journal d'audit : qui, quel outil, quel équipement, quel résultat. Jamais le contenu brut."""
    __tablename__ = "access_event"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    user_id: Mapped[str] = mapped_column(String(60))
    tool: Mapped[str] = mapped_column(String(40))
    equipment_id: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(40))


def get_engine(url: str | None = None):
    url = url or os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'data' / 'maintenance.db'}"
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url)
    Base.metadata.create_all(eng)
    return eng


def _park() -> dict:
    spec = importlib.util.spec_from_file_location("corpus_history_l3", ROOT / "scripts" / "corpus_history.py")
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build_park()


def seed(engine, extra_interventions: list[dict] | None = None) -> None:
    with Session(engine) as s:
        if s.scalar(select(func.count()).select_from(Equipment)):
            pass
        else:
            for eid, p in _park().items():
                s.add(Equipment(equipment_id=eid, model=p["model"], site=p["site"]))
                for h in p["history"]:
                    s.add(Intervention(equipment_id=eid, date=h["date"], type=h["type"], summary=h["summary"], technician=h["technician"]))
                for t in p["open_tickets"]:
                    s.add(Ticket(ticket_id=t["ticket_id"], equipment_id=eid, title=t["title"], description=t["title"],
                                 status="ouvert", created_by="historique"))
        for e in extra_interventions or []:      # utilisé par les tests d'injection (donnée empoisonnée)
            s.add(Intervention(**e))
        s.commit()
