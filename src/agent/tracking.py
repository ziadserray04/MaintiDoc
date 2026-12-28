"""Traçabilité (MLflow) : versions du modèle, des prompts et de l'index ; métriques et trace SANS contenu brut."""
import hashlib
import json
import os
from pathlib import Path


def index_version(chunks_path: Path) -> str:
    return "chunks@" + hashlib.sha256(Path(chunks_path).read_bytes()).hexdigest()[:10]


class Tracker:
    def __init__(self, enabled: bool = True, experiment: str = "maintidoc-l3", uri: str | None = None):
        self.enabled, self.mlflow = enabled, None
        if enabled:
            import mlflow
            Path('data').mkdir(exist_ok=True)
            mlflow.set_tracking_uri(uri or os.getenv("MLFLOW_TRACKING_URI") or f"sqlite:///{Path('data/mlflow.db').resolve()}")
            mlflow.set_experiment(experiment)
            self.mlflow = mlflow

    def log_run(self, name: str, params: dict, metrics: dict, trace: dict | None = None):
        if not self.enabled:
            return None
        m = self.mlflow
        with m.start_run(run_name=name) as run:
            m.log_params({k: str(v)[:250] for k, v in params.items()})
            m.log_metrics({k: float(v) for k, v in metrics.items()})
            if trace:
                m.log_text(json.dumps(trace, ensure_ascii=False, indent=2), "trace.json")
            return run.info.run_id
