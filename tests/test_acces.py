"""Contrôle d'accès : un utilisateur ne voit jamais un document d'un groupe auquel il n'appartient pas,
même quand la question le vise directement. Lancer : pytest tests/test_acces.py"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from src.acces.controle import AccessDenied, ElementStore, get_user
from src.indexation.visual import ColorGridEncoder
from src.recherche.service import SearchService


def _row(doc, groups, text, page=1, image=None, etype="text"):
    return {"chunk_id": f"{doc}:p{page}:c1", "document_id": doc, "version": "v1.0", "page": page,
            "element_id": f"p{page}_c1", "element_type": etype, "section": "Test", "text": text,
            "validity_status": "valid", "equipment_family": "onduleurs", "equipment_model": None,
            "access_groups": groups, "image_path": image}


@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    d = tmp_path_factory.mktemp("ingestion")
    (d / "figures").mkdir()
    for name, color in (("sav.png", (200, 30, 30)), ("inst.png", (30, 30, 200)), ("eng.png", (30, 200, 30))):
        Image.new("RGB", (64, 64), color).save(d / "figures" / name)
    rows = [
        _row("doc_sav", ["grp_sav"], "Procédure interne SAV : remplacer le module de puissance avec le code SAVSECRET."),
        _row("doc_inst", ["grp_installateurs"], "Guide installateur : raccordement DC avec le code INSTSECRET."),
        _row("doc_eng", ["grp_engineering"], "Note confidentielle engineering : code 1234.", etype="text"),
        _row("fig_sav", ["grp_sav"], "Figure 1 - schéma interne SAV", image="figures/sav.png", etype="figure"),
        _row("fig_inst", ["grp_installateurs"], "Figure 1 - schéma installateur", image="figures/inst.png", etype="figure"),
        _row("fig_eng", ["grp_engineering"], "Figure 1 - schéma engineering", image="figures/eng.png", etype="figure"),
    ]
    (d / "chunks.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return SearchService(d)


def docs(hits):
    return {h.document_id for h in hits}


def test_installateur_ne_voit_pas_le_document_sav_meme_si_la_question_le_vise(svc):
    for mode in ("texte", "fusion"):
        hits = svc.search("karim.installateur", "procédure interne SAV module de puissance SAVSECRET", mode=mode, top_k=10)
        assert docs(hits) <= {"doc_inst", "fig_inst"}


def test_sav_ne_voit_pas_le_document_installateur(svc):
    hits = svc.search("sara.sav", "guide installateur raccordement DC INSTSECRET", top_k=10)
    assert docs(hits) <= {"doc_sav", "fig_sav"}


def test_note_engineering_invisible_sans_le_groupe_et_visible_avec(svc):
    q = "note confidentielle engineering code 1234"
    for uid in ("karim.installateur", "sara.sav", "externe.sans_droit"):
        assert not {"doc_eng", "fig_eng"} & docs(svc.search(uid, q, top_k=10))
    assert "doc_eng" in docs(svc.search("nadia.responsable", q, top_k=10))


def test_photo_requete_ne_remonte_pas_une_figure_interdite(svc, tmp_path):
    green = tmp_path / "q.png"
    Image.new("RGB", (64, 64), (30, 200, 30)).save(green)   # identique à la figure engineering
    assert "fig_eng" not in docs(svc.search("karim.installateur", "", green.read_bytes(), top_k=10))
    assert docs(svc.search("nadia.responsable", "", green.read_bytes(), top_k=10)) >= {"fig_eng"}


def test_ouverture_page_ou_image_refusee_sans_droit(svc):
    store: ElementStore = svc.store
    with pytest.raises(AccessDenied):
        store.open_element(get_user("karim.installateur"), "doc_eng:p1:c1")
    with pytest.raises(AccessDenied):
        store.open_image(get_user("karim.installateur"), "fig_eng:p1:c1")
    with pytest.raises(AccessDenied):
        store.open_image(get_user("sara.sav"), "fig_inst:p1:c1")
    assert store.open_image(get_user("nadia.responsable"), "fig_eng:p1:c1")[:4] == b"\x89PNG"


def test_refus_identique_pour_inexistant_et_interdit(svc):
    u = get_user("karim.installateur")
    msgs = set()
    for cid in ("doc_eng:p1:c1", "n_existe_pas:p9:c9"):
        with pytest.raises(AccessDenied) as e:
            svc.store.open_element(u, cid)
        msgs.add(str(e.value))
    assert len(msgs) == 1   # on ne révèle pas l'existence d'un document restreint


def test_utilisateur_inconnu_ou_sans_groupe_n_a_rien(svc):
    assert svc.search("externe.sans_droit", "guide installateur") == []
    with pytest.raises(AccessDenied):
        svc.search("inconnu", "guide installateur")


def test_api_refuse_acces_direct(svc, monkeypatch):
    from src.recherche import api
    monkeypatch.setattr(api, "service", lambda: svc)
    c = TestClient(api.app)
    r = c.post("/search", data={"user_id": "karim.installateur", "query": "note confidentielle engineering 1234"})
    assert r.status_code == 200 and "doc_eng" not in {h["document_id"] for h in r.json()["resultats"]}
    assert c.post("/search", data={"user_id": "inconnu", "query": "x"}).status_code == 403
    assert c.get("/element/doc_eng:p1:c1", headers={"X-User-Id": "karim.installateur"}).status_code == 403
    assert c.get("/element/fig_eng:p1:c1/image", headers={"X-User-Id": "sara.sav"}).status_code == 403
    assert c.get("/element/fig_eng:p1:c1/image", headers={"X-User-Id": "nadia.responsable"}).status_code == 200


def test_document_confidentiel_reel_du_corpus_ingere_avec_son_groupe():
    from src.ingestion.inventaire import load_inventory
    from src.ingestion.pipeline import ingest_pdf
    corpus = Path(__file__).resolve().parents[1] / "corpus"
    row, meta = next(x for x in load_inventory(corpus) if x[1].document_id == "note_confidentielle_engineering")
    chunks, _ = ingest_pdf(corpus / row["fichier"], meta)
    assert chunks and all(c.access_groups == ["grp_engineering"] for c in chunks)


def test_mode_fusion_cond_respecte_aussi_le_filtre_d_acces(svc, tmp_path):
    green = tmp_path / "g.png"
    Image.new("RGB", (64, 64), (30, 200, 30)).save(green)
    q = "note confidentielle engineering code 1234 voyant schéma"
    hits = svc.search("karim.installateur", q, green.read_bytes(), mode="fusion_cond", top_k=10)
    assert not {"doc_eng", "fig_eng"} & docs(hits)
    assert {"doc_eng", "fig_eng"} & docs(svc.search("nadia.responsable", q, green.read_bytes(), mode="fusion_cond", top_k=10))
