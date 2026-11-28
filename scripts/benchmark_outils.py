"""Benchmark OCR et encodeurs image-texte, mêmes documents / mêmes questions / même machine.
  python scripts/benchmark_outils.py --out eval/benchmark_outils.csv --ocr tesseract,easyocr --encoders colorgrid,clip,openclip,siglip2
Chaque outil tourne dans un sous-processus (mémoire mesurée proprement). Un outil indisponible est noté « indisponible »."""
import argparse
import csv
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LICENCES = {"tesseract": "Apache-2.0", "easyocr": "Apache-2.0", "doctr": "Apache-2.0",
            "colorgrid": "(interne, test)", "clip": "MIT (sentence-transformers / OpenAI CLIP)",
            "openclip": "MIT (open_clip, LAION)", "siglip2": "Apache-2.0"}
SCANNED = ["procedure_hns3_v1", "procedure_hnb5_v1"]


def _rss_mb() -> float:
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def _gpu_mb() -> float:
    try:
        import torch
        return torch.cuda.max_memory_allocated() / 2**20 if torch.cuda.is_available() else 0.0
    except Exception:
        return 0.0


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def run_ocr(tool: str, corpus: Path) -> dict:
    import io

    import pymupdf
    from PIL import Image
    from rapidfuzz.distance import Levenshtein
    inv = {r["document_id"]: r for r in csv.DictReader((corpus / "inventaire.csv").open(encoding="utf-8"))}
    if tool == "tesseract":
        import pytesseract
        read = lambda im: pytesseract.image_to_string(im, lang="fra")  # noqa: E731
    elif tool == "easyocr":
        import easyocr
        import numpy as np
        rd = easyocr.Reader(["fr"], gpu=True, verbose=False)
        read = lambda im: "\n".join(rd.readtext(np.array(im), detail=0, paragraph=True))  # noqa: E731
    elif tool == "doctr":
        import numpy as np
        from doctr.models import ocr_predictor
        pred = ocr_predictor(pretrained=True)
        read = lambda im: pred([np.array(im)]).render()  # noqa: E731
    else:
        raise ValueError(tool)
    errs = chars = 0
    t0 = time.time()
    n = 0
    for doc in SCANNED:
        d = pymupdf.open(corpus / inv[doc]["fichier"])
        for pno, page in enumerate(d, 1):
            im = Image.open(io.BytesIO(page.get_pixmap(dpi=200).tobytes("png")))
            truth = _norm((ROOT / "eval" / "ocr_verite_terrain" / f"{doc}_p{pno}.txt").read_text(encoding="utf-8"))
            hyp = _norm(read(im))
            errs += Levenshtein.distance(truth, hyp)
            chars += len(truth)
            n += 1
    dt = time.time() - t0
    return {"qualite": f"CER={errs / chars:.3f}", "temps": f"{dt:.1f} s / {n} pages", "memoire": f"RSS {_rss_mb():.0f} Mo ; GPU {_gpu_mb():.0f} Mo"}


def run_encoder(name: str, ingestion: Path) -> dict:
    from src.indexation.visual import get_image_encoder
    rows = [json.loads(l) for l in (ingestion / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r.get("image_path")]
    t0 = time.time()
    enc = get_image_encoder(name)
    t_load = time.time() - t0
    t0 = time.time()
    vecs = enc.encode_images([ingestion / r["image_path"] for r in rows])
    t_idx = time.time() - t0
    import numpy as np
    M = np.array(vecs)

    def model_of(r):
        m = re.search(r"(hn[stb]\d+)", r["document_id"])
        return m.group(1) if m else None

    def top(vec, k=5):
        order = np.argsort(-(M @ np.array(vec)))[:k]
        return [model_of(rows[i]) for i in order]

    photos = sorted((ROOT / "corpus" / "eval_images").glob("*.png"))
    pv = enc.encode_images(photos)
    t1 = t5 = 0
    for p, v in zip(photos, pv):
        want = re.search(r"(hn[stb]\d+)", p.name).group(1)
        res = top(v)
        t1 += res[0] == want
        t5 += want in res
    out = {"qualite": f"photo->figure Top1={t1}/{len(photos)} Top5={t5}/{len(photos)}"}
    if enc.supports_text:
        models = sorted({model_of(r) for r in rows if model_of(r)})
        tv = enc.encode_texts([f"panneau de commande {m.upper()[:2]}-{m.upper()[2:]}, voyant orange fixe" for m in models])
        a1 = a5 = 0
        for m, v in zip(models, tv):
            res = top(v)
            a1 += res[0] == m
            a5 += m in res
        out["qualite"] += f" ; texte->figure Top1={a1}/{len(models)} Top5={a5}/{len(models)}"
    else:
        out["qualite"] += " ; texte->figure : non supporté"
    out["temps"] = f"chargement {t_load:.1f} s ; indexation {len(rows)} images {t_idx:.1f} s"
    out["memoire"] = f"RSS {_rss_mb():.0f} Mo ; GPU {_gpu_mb():.0f} Mo"
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="eval/benchmark_outils.csv", type=Path)
    ap.add_argument("--ocr", default="tesseract,easyocr")
    ap.add_argument("--encoders", default="colorgrid,clip,openclip,siglip2")
    ap.add_argument("--corpus", default="corpus", type=Path)
    ap.add_argument("--ingestion", default="data/ingestion", type=Path)
    ap.add_argument("--worker", nargs=2, metavar=("KIND", "NAME"))
    a = ap.parse_args()
    if a.worker:
        kind, name = a.worker
        res = run_ocr(name, a.corpus) if kind == "ocr" else run_encoder(name, a.ingestion)
        print("RESULT " + json.dumps(res, ensure_ascii=False))
        return
    rows = []
    for kind, names in (("ocr", a.ocr), ("encodeur_image_texte", a.encoders)):
        for name in filter(None, names.split(",")):
            cmd = [sys.executable, __file__, "--worker", "ocr" if kind == "ocr" else "enc", name,
                   "--corpus", str(a.corpus), "--ingestion", str(a.ingestion)]
            p = subprocess.run(cmd, capture_output=True, text=True)
            line = next((l for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
            if line:
                r = json.loads(line[7:])
            else:
                r = {"qualite": "indisponible", "temps": "", "memoire": "", "note": (p.stderr.strip().splitlines() or ["?"])[-1][:160]}
            rows.append({"Composant": "OCR" if kind == "ocr" else "Encodeur texte-image", "Option": name,
                         "Qualité": r["qualite"], "Temps": r["temps"], "Mémoire": r["memoire"],
                         "Licence": LICENCES.get(name, "?"), "Décision": "à renseigner d'après les mesures"})
            print(rows[-1], flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    main()
