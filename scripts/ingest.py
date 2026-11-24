"""Ingestion du corpus : python scripts/ingest.py --corpus corpus/ [--out data/ingestion]
Produit data/ingestion/chunks.jsonl (éléments + métadonnées), figures/*.png et rapport_ingestion.json."""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.ingestion.pipeline import available_ocr_lang, ingest_inventory  # noqa: E402


def update_inventory(corpus: Path, out: Path, reports) -> None:
    """Réécrit inventaire.csv avec les colonnes L2 (idempotent : les colonnes sont remplacées, pas dupliquées)."""
    import csv

    from src.ingestion.inventaire import load_inventory
    counts = Counter(); figs = Counter()
    for line in (out / "chunks.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        counts[r["document_id"]] += 1
        figs[r["document_id"]] += bool(r.get("image_path"))
    ocr = {r.document_id for r in reports if r.ocr_pages}
    valid = {m.document_id: m.validity_status for _, m in load_inventory(corpus)}
    path = corpus / "inventaire.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8", newline="")))
    new = ["statut_validite", "nb_elements_indexes", "nb_figures_exportees", "ocr_applique"]
    fields = [f for f in rows[0] if f not in new] + new
    for r in rows:
        d = r["document_id"]
        r.update(statut_validite=valid[d], nb_elements_indexes=counts[d], nb_figures_exportees=figs[d],
                 ocr_applique="oui" if d in ocr else "non")
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--corpus", default="corpus/", type=Path)
    ap.add_argument("--out", default="data/ingestion", type=Path)
    ap.add_argument("--update-inventory", action="store_true",
                    help="ajoute à corpus/inventaire.csv les colonnes L2 (statut_validite, nb_elements_indexes, nb_figures_exportees, ocr_applique)")
    a = ap.parse_args()
    t0 = time.time()
    reports = ingest_inventory(a.corpus, a.out)
    types = Counter(json.loads(l)["element_type"] for l in (a.out / "chunks.jsonl").read_text(encoding="utf-8").splitlines())
    summary = {"documents": len(reports), "ok": sum(r.status == "ok" for r in reports),
               "erreurs": [r.document_id for r in reports if r.status == "error"],
               "elements_par_type": dict(types), "ocr_lang": available_ocr_lang(),
               "pages_ocr": {r.document_id: r.ocr_pages for r in reports if r.ocr_pages},
               "temps_s": round(time.time() - t0, 1)}
    (a.out / "rapport_ingestion.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.update_inventory:
        update_inventory(a.corpus, a.out, reports)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
