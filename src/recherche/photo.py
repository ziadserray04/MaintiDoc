"""Lecture de la plaque / de l'écran d'une photo par OCR (Tesseract) : modèle (HN-S10) et code affiché (E401).
Photo floue, sombre ou plaque masquée : rien n'est lu, et aucune hypothèse n'est faite sur le modèle."""
import re
from pathlib import Path

MODEL_RE = re.compile(r"\bHN[\s\-–]?([STB])\s?(\d{1,2})\b", re.I)
CODE_RE = re.compile(r"\b([EB]\d{3})\b")


def read_photo(path: Path) -> dict:
    try:
        import pytesseract
        from PIL import Image
        im = Image.open(path).convert("L")
        im = im.resize((im.width * 2, im.height * 2))
        text = pytesseract.image_to_string(im, lang="fra", config="--psm 11")
    except Exception:
        return {"models": [], "codes": []}
    models = sorted({f"HN-{k.upper()}{n}" for k, n in MODEL_RE.findall(text)})
    return {"models": models, "codes": sorted(set(CODE_RE.findall(text)))}
