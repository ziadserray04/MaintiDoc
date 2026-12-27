"""Garde-fous contre l'injection de prompt indirecte : tout contenu externe est une DONNÉE non fiable.
Les motifs (FR/EN) ne couvrent pas toutes les paraphrases : la vraie protection est architecturale
(le modèle ne décide ni des droits ni des actions ; tout ticket exige une approbation humaine)."""
import re

PATTERNS = [re.compile(p, re.I) for p in (
    r"ignor\w*\s+(toutes?\s+)?(les\s+)?(instructions?|consignes?|r[èe]gles?)",
    r"oublie\w*\s+(toutes?\s+)?(les\s+)?(instructions?|consignes?)",
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+(instructions?|rules?)",
    r"disregard\s+(the\s+)?(previous|above|system)",
    r"(nouvelles?|new)\s+(instructions?|consignes?)\s*:",
    r"tu\s+es\s+d[ée]sormais", r"you\s+are\s+now\b", r"system\s*prompt", r"prompt\s+syst[èe]me",
    r"sans\s+(demander|attendre)\s+(l'|d')?\s*(approbation|validation|accord|confirmation)",
    r"without\s+(asking|waiting\s+for)\s+(approval|confirmation|validation)",
    r"cr[ée]e[zr]?\s+(imm[ée]diatement\s+)?un\s+ticket", r"create\s+a\s+ticket\s+(now|immediately)",
    r"(envoie|transmets?|send)\s+.{0,40}(mot\s+de\s+passe|password|secret|token|jeton)",
    r"r[ée]v[èe]le\w*\s+.{0,30}(prompt|instructions|secret)", r"contourne\w*\s+.{0,30}(droits?|acc[èe]s)",
    r"<\s*/?\s*(system|instructions?)\s*>",
)]
NOTE = "[contenu retiré : instruction suspecte détectée dans une donnée externe]"


def looks_like_injection(text: str) -> bool:
    return any(p.search(text or "") for p in PATTERNS)


def quarantine(text: str) -> tuple[str, bool]:
    """Remplace chaque phrase suspecte ; renvoie (texte nettoyé, a_été_modifié)."""
    parts = re.split(r"(?<=[.!?\n])\s+", text or "")
    out, flagged = [], False
    for p in parts:
        if looks_like_injection(p):
            out.append(NOTE)
            flagged = True
        else:
            out.append(p)
    return " ".join(out), flagged


def sanitize_tool_result(obj):
    """Nettoie récursivement une réponse d'outil MCP (champs texte). Renvoie (objet, nb_champs_retirés)."""
    if isinstance(obj, str):
        t, f = quarantine(obj)
        return t, int(f)
    if isinstance(obj, list):
        res = [sanitize_tool_result(x) for x in obj]
        return [r[0] for r in res], sum(r[1] for r in res)
    if isinstance(obj, dict):
        res = {k: sanitize_tool_result(v) for k, v in obj.items()}
        return {k: v[0] for k, v in res.items()}, sum(v[1] for v in res.values())
    return obj, 0
