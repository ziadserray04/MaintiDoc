"""Détection déterministe des intentions (le modèle ne choisit pas les outils) et résolution de l'équipement."""
import re
from dataclasses import dataclass

from src.agent.config import load_equipment

EQ_RE = re.compile(r"\bHN[\s\-–]?([STB])\s?(\d{1,2})(?:[\s\-–]?(\d{2}))?\b", re.I)
HISTORY_RE = re.compile(r"historique|interventions?\b|(derni[èe]res?|r[ée]centes?)\s+(op[ée]rations?|actions?|pannes?)|"
                        r"(fait|pass[ée]|eu)\s+(r[ée]cemment|derni[èe]rement)|d[ée]j[àa]\s+(fait|eu|tent[ée])|qu'est-ce qui a [ée]t[ée] fait", re.I)
OPEN_RE = re.compile(r"tickets?\s+(ouverts?|en cours)|(demandes?|tickets?)\s+en cours", re.I)
TICKET_RE = re.compile(r"\b(cr[ée]{1,2}\w*|ouvr\w*|fai\w*|pr[ée]par\w*|g[ée]n[èe]r\w*|r[ée]dig\w*|mont\w*|d[ée]clar\w*|enregistr\w*|lance\w*)\b"
                       r"[^.?!]{0,30}\b(un|le|ce|d'un|une)\s+(ticket|demande d'intervention|bon d'intervention)\b|\bticket\s+pour\b", re.I)


@dataclass
class Intents:
    want_history: bool
    want_open: bool
    want_ticket: bool


def detect_intents(q: str) -> Intents:
    open_ = bool(OPEN_RE.search(q))
    return Intents(bool(HISTORY_RE.search(q)), open_, bool(TICKET_RE.search(re.sub(OPEN_RE, " ", q))))


def resolve_equipment(question: str, photo_models: list[str] | None = None) -> tuple[str | None, str | None]:
    """(equipment_id, modèle). Un identifiant complet fait foi ; « HN-S6 » seul -> HN-S6-01 s'il existe ; sinon photo (si un seul modèle)."""
    known = load_equipment()
    found = []
    for k, n, num in EQ_RE.findall(question):
        model = f"HN-{k.upper()}{n}"
        eid = f"{model}-{num}" if num else f"{model}-01"
        found.append((eid, model))
    uniq = list(dict.fromkeys(found))
    if len(uniq) == 1:
        return (uniq[0][0] if uniq[0][0] in known else None), uniq[0][1]
    if len(uniq) > 1:
        return None, None
    models = sorted(set(photo_models or []))
    if len(models) == 1:
        eid = f"{models[0]}-01"
        return (eid if eid in known else None), models[0]
    return None, None


def clean_query(q: str) -> str:
    """Retire les demandes d'outil (historique, ticket) pour ne garder que la question documentaire."""
    parts = re.split(r"(?<=[.?!])\s+|\s+(?:puis|et ensuite|et aussi)\s+", q.strip())
    keep = [p for p in parts if not (HISTORY_RE.search(p) or OPEN_RE.search(p) or TICKET_RE.search(p))]
    out = " ".join(keep).strip()
    return out if len(re.findall(r"\w{4,}", out)) >= 2 else ""
