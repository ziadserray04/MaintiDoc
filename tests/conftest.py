"""Régénère le corpus fictif s'il est absent (il est reproductible et n'est pas versionné dans Git)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "samples" / "corpus"


def _ensure_corpus():
    if (CORPUS / "manifest.json").exists() and (CORPUS / "photos_manifest.json").exists():
        return
    spec = importlib.util.spec_from_file_location("gen_corpus", ROOT / "scripts" / "generate_corpus.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(str(CORPUS))


_ensure_corpus()


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def ingested(tmp_path_factory):
    """Ingestion complète du corpus, exécutée une seule fois par session de tests."""
    from src.ingestion.pipeline import ingest_corpus

    d = tmp_path_factory.mktemp("ingested")
    out, state = d / "chunks.jsonl", d / "state.json"
    reports = ingest_corpus(CORPUS, out, state)
    return dict(out=out, state=state, reports=reports)


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def svc():
    """Service de recherche L3 (embeddings hachés, CPU). Ingère le corpus du dépôt si data/ingestion est absent."""
    ing = ROOT / "data" / "ingestion"
    if not (ing / "chunks.jsonl").exists():
        import subprocess, sys
        subprocess.run([sys.executable, str(ROOT / "scripts" / "ingest.py"), "--corpus", str(ROOT / "corpus")], check=True, cwd=ROOT)
    from src.recherche.service import SearchService
    return SearchService(ing, embedding="hashing", encoder="colorgrid")
