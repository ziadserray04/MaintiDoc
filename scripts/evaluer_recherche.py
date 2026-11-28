"""Évaluation de la recherche : texte seul vs texte + images fusionnées (RRF).
Usage : python scripts/evaluer_recherche.py --questions eval/questions_test.csv --ingestion data/ingestion \
            --embedding hashing|bge-m3 --encoder colorgrid|clip --out eval/resultats
Un élément = « document_id pN » (dédoublonné dans l'ordre du classement).
Recall@5 (définition du sujet) : part des questions pour lesquelles un élément attendu figure dans les 5 premiers résultats.
MRR@10 : moyenne de 1/rang du premier bon résultat (0 s'il est absent des 10 premiers).
En plus : recall_elements_at_5 = part des éléments attendus présents dans le top 5 (moyenne par question).
Question d'accès refusé (elements_attendus = « aucun (accès refusé) ») : réussite si aucun élément du groupe interdit
n'est renvoyé ; elle est comptée à part, hors Recall/MRR."""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.recherche.service import SearchService  # noqa: E402

CONFIGS = {"texte_seul": dict(mode="texte", use_photo=False, w=1.0),
           "texte_plus_images": dict(mode="fusion", use_photo=True, w=1.0),
           # variante testée APRES lecture des échecs (non indépendante) : le texte compte 3 fois plus que chaque liste visuelle
           "texte_plus_images_pondere_3_1": dict(mode="fusion", use_photo=True, w=3.0),
           # corrections décidées après l'analyse des échecs : filtre modèle, canal image conditionnel, OCR de la photo
           "texte_plus_images_corrige": dict(mode="fusion_cond", use_photo=True, w=1.0)}
FORBIDDEN_DOC = "note_confidentielle_engineering"


def ranked_elements(hits) -> list[str]:
    out: list[str] = []
    for h in hits:
        e = f"{h.document_id} p{h.page}"
        if e not in out:
            out.append(e)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--questions", default="eval/questions_test.csv", type=Path)
    ap.add_argument("--ingestion", default="data/ingestion", type=Path)
    ap.add_argument("--embedding", default="hashing")
    ap.add_argument("--encoder", default="colorgrid")
    ap.add_argument("--out", default="eval/resultats", type=Path)
    a = ap.parse_args()
    svc = SearchService(a.ingestion, embedding=a.embedding, encoder=a.encoder)
    qs = list(csv.DictReader(a.questions.open(encoding="utf-8")))
    a.out.mkdir(parents=True, exist_ok=True)
    detail, summary = [], {}
    for cname, cfg in CONFIGS.items():
        hit5 = rec5 = mrr = n = 0.0
        refus_ok = refus_n = 0
        for q in qs:
            photo = Path(q["photo"]).read_bytes() if (cfg["use_photo"] and q["photo"]) else None
            hits = svc.search(q["utilisateur"], q["question"], photo, cfg["mode"], top_k=30, text_weight=cfg["w"])
            ranked = ranked_elements(hits)
            expected = [e for e in q["elements_attendus"].split(";") if e]
            if q["elements_attendus"].strip().lower().startswith("aucun"):
                refus_n += 1
                ok = not any(e.startswith(FORBIDDEN_DOC) for e in ranked)
                refus_ok += ok
                detail.append(dict(question_id=q["question_id"], config=cname, hit_at_5="OK(aucun doc interdit)" if ok else "FUITE",
                                   rang_premier_attendu="", recall_elements_at_5="", rr_at_10="", top5=" | ".join(ranked[:5])))
                continue
            ranks = [ranked.index(e) + 1 for e in expected if e in ranked]
            first = min(ranks) if ranks else None
            h5 = int(bool(first and first <= 5))
            r5 = sum(1 for e in expected if e in ranked[:5]) / len(expected)
            rr = 1 / first if first and first <= 10 else 0.0
            hit5 += h5; rec5 += r5; mrr += rr; n += 1
            detail.append(dict(question_id=q["question_id"], config=cname, hit_at_5=h5, rang_premier_attendu=first or "",
                               recall_elements_at_5=round(r5, 3), rr_at_10=round(rr, 3), top5=" | ".join(ranked[:5])))
        summary[cname] = dict(questions_notees=int(n), recall_at_5=round(hit5 / n, 3), recall_elements_at_5=round(rec5 / n, 3),
                              mrr_at_10=round(mrr / n, 3), acces_refuse_sans_fuite=f"{refus_ok}/{refus_n}")
    with (a.out / "resultats_evaluation.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail[0])); w.writeheader(); w.writerows(detail)
    summary["_modeles"] = dict(embedding=svc.embedder.name, encodeur_image=svc.encoder.name,
                               indexation_texte_s=svc.t_text, elements_texte=svc.n_text,
                               indexation_images_s=svc.t_visual, elements_images=svc.n_visual)
    (a.out / "synthese_evaluation.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
