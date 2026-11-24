"""Métadonnées de ingestion lues dans corpus/inventaire.csv (source de vérité du livrable 1)."""
import csv
import re
from pathlib import Path

from src.schemas.ingestion import DocumentMeta

VERSION_RE = re.compile(r"v(\d+)")


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(";") if v.strip()]


def load_inventory(corpus_dir: Path) -> list[tuple[dict, DocumentMeta]]:
    """Retourne (ligne brute, DocumentMeta). Une version est « obsolète » si une version plus récente du même
    type de document existe pour le même équipement (ex. HN-S5 v1 vs v2)."""
    with (corpus_dir / "inventaire.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    latest: dict[tuple, int] = {}
    for r in rows:
        key = (r["type_document"], r["equipement_id"], r["titre"].split(" v")[0])
        latest[key] = max(latest.get(key, 0), int(VERSION_RE.match(r["version"]).group(1)))
    out = []
    for r in rows:
        key = (r["type_document"], r["equipement_id"], r["titre"].split(" v")[0])
        ids = _split(r["equipement_id"])
        model = re.sub(r"-\d+$", "", ids[0]) if len(ids) == 1 else None   # HN-S5-01 -> HN-S5 ; multi-équipements -> général
        obsolete = int(VERSION_RE.match(r["version"]).group(1)) < latest[key]
        out.append((r, DocumentMeta(
            document_id=r["document_id"], title=r["titre"], version=r["version"].split(" ")[0],
            validity_status="obsolete" if obsolete else "valid", equipment_family=r["famille_equipement"],
            equipment_model=model, access_groups=_split(r["groupe_acces"]), provenance=r["provenance"],
            document_date=None)))
    return out
