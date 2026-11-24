"""Page de test : streamlit run src/recherche/app_streamlit.py"""
import os
from pathlib import Path

import streamlit as st

from src.acces.controle import AccessDenied, load_users
from src.recherche.service import SearchService

st.set_page_config(page_title="MAINTiDOC - recherche", layout="wide")


@st.cache_resource
def svc() -> SearchService:
    return SearchService(Path(os.getenv("INGESTION_DIR", "data/ingestion")))


st.title("MAINTiDOC - recherche multimodale")
users = load_users()
qp = st.query_params   # préremplissage (captures d'écran reproductibles) : ?user=&q=&mode=&photo=&open=&auto=1
ids = list(users)
uid = st.sidebar.selectbox("Utilisateur", ids, index=ids.index(qp.get("user", ids[0])) if qp.get("user", ids[0]) in ids else 0,
                           format_func=lambda u: f"{u} ({', '.join(users[u].groups) or 'aucun groupe'})")
mode = st.sidebar.radio("Mode", ["fusion", "texte"], index=0 if qp.get("mode", "fusion") == "fusion" else 1,
                        help="texte seul, ou texte + images (RRF)")
q = st.text_input("Question", qp.get("q", "Que signifie le voyant orange fixe sur le HN-S10 ?"))
up = st.file_uploader("Photo (optionnelle)", type=["png", "jpg", "jpeg"])
photo_bytes = up.getvalue() if up else None
demo = qp.get("photo")   # photo de démonstration : uniquement dans corpus/eval_images/
if not photo_bytes and demo and (Path("corpus/eval_images") / Path(demo).name).exists():
    photo_bytes = (Path("corpus/eval_images") / Path(demo).name).read_bytes()
if photo_bytes:
    st.image(photo_bytes, width=240, caption="Photo envoyée")
if st.button("Rechercher") or qp.get("auto") == "1":
    hits = svc().search(uid, q, photo_bytes, mode)
    if not hits:
        st.warning("Aucun résultat autorisé pour cet utilisateur.")
    for i, h in enumerate(hits, 1):
        c1, c2 = st.columns([1, 3])
        with c1:
            if h.image_path:
                try:
                    st.image(svc().store.open_image(users[uid], h.chunk_id))
                except AccessDenied:
                    st.error("Accès refusé")
        with c2:
            st.markdown(f"**{i}. {h.document_id}** p.{h.page} · {h.element_type} · score {h.score:.4f}")
            st.write(h.text[:300])
st.sidebar.markdown("**Ouvrir un élément par identifiant**")
cid = st.sidebar.text_input("chunk_id", qp.get("open", "note_confidentielle_engineering:p1:c1"))
if st.sidebar.button("Ouvrir") or (qp.get("open") and qp.get("auto") == "1"):
    try:
        st.sidebar.json(svc().store.open_element(users[uid], cid))
    except AccessDenied:
        st.sidebar.error("Accès refusé")
