import hashlib
from pathlib import Path

import yaml

DIR = Path(__file__).resolve().parents[2] / "prompts"


def load_prompt(name: str) -> dict:
    path = DIR / f"{name}_v1.yaml"
    raw = path.read_bytes()
    d = yaml.safe_load(raw)
    d["ref"] = f"{d['name']}_v{d['version']}@{hashlib.sha256(raw).hexdigest()[:10]}"
    return d
