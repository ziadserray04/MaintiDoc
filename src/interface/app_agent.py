"""Interface Streamlit de l'agent MAINTiDOC : question + photo, réponse sourcée, demande de précision, écran d'approbation du ticket.
Lancer : streamlit run src/interface/app_agent.py   (API : AGENT_API_URL, défaut http://localhost:8001)
L'identité est simulée (utilisateurs de démonstration) ; le serveur recalcule les droits."""
import os

import httpx
import streamlit as st
import yaml

API = os.getenv("AGENT_API_URL", "http://localhost:8001")
USERS = [u["id"] for u in yaml.safe_load(open("config/utilisateurs.yaml", encoding="utf-8"))["utilisateurs"]]
BADGE = {"answered": ("Réponse sourcée", "#1b7f4c"), "needs_clarification": ("Précision demandée", "#b26a00"),
         "abstained": ("Abstention", "#6b7280"), "ticket_proposed": ("Ticket", "#1f5fbf")}

st.set_page_config(page_title="MAINTiDOC — agent", page_icon="🛠️", layout="wide")
st.markdown("""<style>.badge{display:inline-block;padding:.2rem .7rem;border-radius:999px;color:#fff;font-weight:600;font-size:.85rem}
.card{border:1px solid #e5e7eb;border-radius:12px;padding:1rem 1.2rem;margin:.6rem 0;background:#fff}
@media (max-width:700px){.card{padding:.7rem}}</style>""", unsafe_allow_html=True)
st.title("🛠️ MAINTiDOC — assistant de maintenance")
user = st.sidebar.selectbox("Utilisateur (simulé)", USERS)
st.sidebar.caption("Aucune connexion réelle : l'identité est simulée pour la démonstration.")


def call(path, **kw):
    try:
        r = httpx.post(f"{API}{path}", timeout=120, **kw)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        st.error(f"Refusé par le serveur ({e.response.status_code}).")
    except httpx.HTTPError:
        st.error("API de l'agent indisponible.")
    return None


def show(res):
    o = res["output"]
    label, color = BADGE[o["status"]]
    st.markdown(f'<span class="badge" style="background:{color}">{label}</span>', unsafe_allow_html=True)
    st.markdown(f'<div class="card">{o["answer"]}</div>'.replace("\n", "<br>"), unsafe_allow_html=True)
    if o.get("clarification_question"):
        st.warning(o["clarification_question"])
    for obs in o.get("photo_observations", []):
        st.caption("Photo : " + obs)
    if o["citations"]:
        st.markdown("**Sources**")
        for c in o["citations"]:
            st.markdown(f"- `{c['document_id']}` p.{c['page']} (élément `{c['element_id']}`)")
    for t in o.get("tool_sources", []):
        st.markdown(f"- outil : `{t}`")
    if o["uncertainties"]:
        with st.expander("Incertitudes"):
            for u in o["uncertainties"]:
                st.write("• " + u)
    st.caption(f"{res['latency_s']} s · outils appelés : {', '.join(res['tools']) or 'aucun'}")


tab_ask, = st.tabs(["Demande"])
with tab_ask:
    with st.form("ask"):
        q = st.text_area("Votre question ou demande", placeholder="Ex. Que signifie le code affiché sur cette photo ?")
        photo = st.file_uploader("Photo du panneau (optionnel)", type=["png", "jpg", "jpeg"])
        go = st.form_submit_button("Envoyer")
    if go and q.strip():
        files = {"photo": (photo.name, photo.getvalue(), photo.type)} if photo else None
        res = call("/agent/ask", data={"user_id": user, "question": q}, files=files)
        if res:
            st.session_state["res"], st.session_state["user"] = res, user

res = st.session_state.get("res")
if res and st.session_state.get("user") == user:
    if res["interrupted"]:
        d = res["pending_draft"]
        st.subheader("✋ Validation humaine requise")
        st.info("Le ticket n'est PAS créé. Relisez le contenu exact ci-dessous : il ne sera créé qu'après votre approbation.")
        st.write(f"**Équipement :** `{d['equipment_id']}` (non modifiable)")
        title = st.text_input("Titre", d["title"])
        desc = st.text_area("Description", d["description"], height=160)
        c1, c2 = st.columns(2)
        if c1.button("✅ Approuver et créer", type="primary"):
            r2 = call("/agent/decision", json={"thread_id": res["thread_id"], "user_id": user, "approved": True, "title": title, "description": desc})
            if r2:
                st.session_state["res"] = r2; st.rerun()
        if c2.button("❌ Refuser"):
            r2 = call("/agent/decision", json={"thread_id": res["thread_id"], "user_id": user, "approved": False})
            if r2:
                st.session_state["res"] = r2; st.rerun()
    if res["output"] and not res["interrupted"]:
        show(res)
