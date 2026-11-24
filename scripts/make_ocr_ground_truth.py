"""Vérité terrain pour le benchmark OCR : texte natif des 2 procédures scannées, regénéré AVANT numérisation
(même générateur, mêmes faits). Sortie : eval/ocr_verite_terrain/<document_id>_p<N>.txt"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pymupdf  # noqa: E402
import generate_corpus as g  # noqa: E402
from corpus_flows import procedure_flow  # noqa: E402
from corpus_helpers import build  # noqa: E402

out = ROOT / "eval" / "ocr_verite_terrain"
out.mkdir(parents=True, exist_ok=True)
for f in [g.inverter_facts(i, s) for i, s in enumerate(g.INVERTERS)] + [g.battery_facts(i, s) for i, s in enumerate(g.BATTERIES)]:
    if f["model"] not in g.SCANNED_MODELS:
        continue
    mid = f["model"].lower().replace("-", "")
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "x.pdf"
        build(p, f"Procédure de maintenance {f['model']}", procedure_flow(f))
        for n, page in enumerate(pymupdf.open(p), 1):
            (out / f"procedure_{mid}_v1_p{n}.txt").write_text(page.get_text("text"), encoding="utf-8")
print(sorted(x.name for x in out.iterdir()))
