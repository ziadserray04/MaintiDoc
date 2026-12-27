from dataclasses import dataclass, fields
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


@dataclass
class Budgets:
    max_mcp_calls: int = 3
    max_model_calls: int = 6
    max_auto_seconds: float = 60
    max_approval_attempts: int = 2
    max_image_bytes: int = 5_000_000
    max_question_chars: int = 1000
    max_context_passages: int = 8
    max_new_tokens: int = 512
    approval_ttl_seconds: int = 900


def load_budgets(path: Path = ROOT / "config" / "budgets.yaml") -> Budgets:
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return Budgets(**{k: v for k, v in d.items() if k in {f.name for f in fields(Budgets)}})


def load_equipment(path: Path = ROOT / "config" / "equipements.yaml") -> dict[str, list[str]]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["equipements"]
