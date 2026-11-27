"""Encodeurs image-texte. `ClipEncoder` (sentence-transformers, multilingue, GPU/Colab) est le vrai modèle ;
`ColorGridEncoder` est un encodeur CPU sans réseau (grille de couleurs) qui ne sert qu'à tester la plomberie
(photo -> figures proches). Il ne comprend pas le texte."""
import io
import math
from pathlib import Path
from typing import Protocol

from PIL import Image


class ImageEncoder(Protocol):
    name: str
    dim: int
    supports_text: bool

    def encode_images(self, paths: list[Path]) -> list[list[float]]: ...
    def encode_texts(self, texts: list[str]) -> list[list[float]]: ...


def _norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class ColorGridEncoder:
    name, dim, supports_text = "colorgrid-v1", 8 * 8 * 3, False

    def encode_images(self, paths: list[Path]) -> list[list[float]]:
        out = []
        for p in paths:
            im = Image.open(p).convert("RGB").resize((8, 8), Image.BILINEAR)
            vals = [c / 255.0 - 0.5 for px in im.getdata() for c in px]   # centré : le fond blanc ne domine pas le cosinus
            out.append(_norm(vals))
        return out

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError("ColorGridEncoder n'encode pas le texte")


class ClipEncoder:
    """Paire CLIP : image = clip-ViT-B-32 ; texte multilingue = clip-ViT-B-32-multilingual-v1 (même espace)."""
    supports_text = True

    def __init__(self, image_model: str = "clip-ViT-B-32", text_model: str = "sentence-transformers/clip-ViT-B-32-multilingual-v1",
                 device: str | None = None, name: str = "clip-b32-multi"):
        from sentence_transformers import SentenceTransformer
        self.name, self.dim = name, 512
        self.img = SentenceTransformer(image_model, device=device)
        self.txt = SentenceTransformer(text_model, device=device)

    def encode_images(self, paths: list[Path]) -> list[list[float]]:
        ims = [Image.open(p).convert("RGB") for p in paths]
        v = self.img.encode(ims, batch_size=16, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)
        return [x.astype("float32").tolist() for x in v]

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        v = self.txt.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)
        return [x.astype("float32").tolist() for x in v]


class OpenClipEncoder:
    """open_clip (ex. xlm-roberta-base-ViT-B-32 / laion5b_s13b_b90k, texte multilingue, licence MIT)."""
    supports_text = True

    def __init__(self, model: str = "xlm-roberta-base-ViT-B-32", pretrained: str = "laion5b_s13b_b90k",
                 device: str | None = None, name: str = "openclip-xlmr-b32"):
        import open_clip
        import torch
        self.name, self.torch = name, torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model, _, self.pre = open_clip.create_model_and_transforms(model, pretrained=pretrained, device=self.device)
        self.model.eval()
        self.tok = open_clip.get_tokenizer(model)
        self.dim = int(self.model.visual.output_dim)

    def encode_images(self, paths: list[Path]) -> list[list[float]]:
        out = []
        with self.torch.no_grad():
            for i in range(0, len(paths), 16):
                x = self.torch.stack([self.pre(Image.open(p).convert("RGB")) for p in paths[i:i + 16]]).to(self.device)
                v = self.model.encode_image(x)
                out += self.torch.nn.functional.normalize(v, dim=-1).float().cpu().tolist()
        return out

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        with self.torch.no_grad():
            v = self.model.encode_text(self.tok(texts).to(self.device))
        return self.torch.nn.functional.normalize(v, dim=-1).float().cpu().tolist()


class SigLip2Encoder:
    """SigLIP 2 (transformers, Apache-2.0), variante multilingue."""
    supports_text = True

    def __init__(self, model: str = "google/siglip2-base-patch16-224", device: str | None = None, name: str = "siglip2-base"):
        import torch
        from transformers import AutoModel, AutoProcessor
        self.name, self.torch = name, torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model = AutoModel.from_pretrained(model).to(self.device).eval()
        self.proc = AutoProcessor.from_pretrained(model)
        self.dim = int(self.model.config.vision_config.hidden_size)

    def encode_images(self, paths: list[Path]) -> list[list[float]]:
        out = []
        with self.torch.no_grad():
            for i in range(0, len(paths), 16):
                inp = self.proc(images=[Image.open(p).convert("RGB") for p in paths[i:i + 16]], return_tensors="pt").to(self.device)
                v = self.model.get_image_features(**inp)
                v = v if hasattr(v, 'norm') else v.pooler_output   # transformers >= 5 renvoie un objet
                out += self.torch.nn.functional.normalize(v, dim=-1).float().cpu().tolist()
        return out

    def encode_texts(self, texts: list[str]) -> list[list[float]]:
        with self.torch.no_grad():
            inp = self.proc(text=texts, padding="max_length", max_length=64, return_tensors="pt").to(self.device)
            v = self.model.get_text_features(**inp)
            v = v if hasattr(v, 'norm') else v.pooler_output
        return self.torch.nn.functional.normalize(v, dim=-1).float().cpu().tolist()


def get_image_encoder(name: str = "colorgrid") -> ImageEncoder:
    if name == "colorgrid":
        return ColorGridEncoder()
    if name == "clip":
        return ClipEncoder()
    if name == "openclip":
        return OpenClipEncoder()
    if name == "siglip2":
        return SigLip2Encoder()
    raise NotImplementedError(f"Encodeur d'images '{name}' inconnu")
