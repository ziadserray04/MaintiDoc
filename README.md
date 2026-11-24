# MAINTiDOC — Livrable 2 : RAG multimodal (SERRAY)

Assistant de documentation de maintenance (onduleurs solaires + batteries de stockage, marque fictive HelioNova).
Équipe individuelle SERRAY — module « IA générative multimodale » EMSI-2026. Ce dépôt contient le livrable 2 :
**ingestion, recherche multimodale et contrôle d'accès**. Le livrable 1 est dans `livrable1/` et `corpus/`.

## Installation (CPU, sans GPU)
```bash
git clone https://github.com/ziadserray04/MaintiDoc.git && cd MaintiDoc
python -m venv .venv && source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
sudo apt install tesseract-ocr tesseract-ocr-fra            # OCR des PDF scannés (Windows : installeur UB Mannheim + langue fra)
cp .env.example .env                                         # aucune valeur secrète nécessaire en local
```
Qdrant : par défaut en mémoire (rien à lancer). Serveur réel : `docker compose up -d qdrant` puis `QDRANT_URL=http://localhost:6333` dans `.env`.

## Commandes
| Étape | Commande |
|---|---|
| Ingestion (PDF, OCR, tableaux, figures → PNG, photos) | `python scripts/ingest.py --corpus corpus/` |
| Mise à jour des colonnes L2 de `corpus/inventaire.csv` | `python scripts/ingest.py --corpus corpus/ --update-inventory` |
| API de recherche (`POST /search`) | `uvicorn src.recherche.api:app --port 8000` |
| Page de test Streamlit | `streamlit run src/recherche/app_streamlit.py` |
| Évaluation (20 questions, 2 configurations, Recall@5, MRR@10) | `python scripts/evaluer_recherche.py --embedding hashing --encoder colorgrid` |
| Benchmark OCR et encodeurs image-texte | `python scripts/benchmark_outils.py` |
| Tests, dont le contrôle d'accès | `pytest tests/` |

Exemple d'appel : `curl -F user_id=karim.installateur -F "query=Que signifie le code E301 sur le HN-S8 ?" -F photo=@corpus/eval_images/photo_panneau_hns10.png http://localhost:8000/search`

## Ce qui est indexé
- **Texte** (PyMuPDF) : sections, **une ligne de tableau = un passage**, OCR Tesseract (français) pour les 2 PDF scannés, en-têtes/pieds de page retirés.
- **Figures** : chaque légende « Figure N » → zone graphique exportée en PNG (`data/ingestion/figures/`), liée à son document et sa page.
- **Photos** du corpus (7) : indexées comme images.
- **Métadonnées** par passage (depuis `corpus/inventaire.csv`) : `document_id`, version, page, `element_id`, `element_type` (text, ocr, table, figure, image), modèle, famille, validité (version obsolète exclue par défaut), groupes d'accès.

## Recherche
Texte : BGE-M3 (dense). Images : encodeur image-texte CLIP multilingue (3 candidats comparés, voir `eval/benchmark_outils.csv`).
Fusion des classements texte + image par RRF (k = 60). Une **photo** envoyée devient une requête visuelle (photo → figures proches).
Résultat : top 5 avec document, page, type d'élément, extrait ou vignette, score. Pas de reranking.

## Contrôle d'accès
Utilisateurs fictifs dans `config/utilisateurs.yaml` (groupes `grp_installateurs`, `grp_sav`, `grp_engineering`). Le filtre sur `access_groups`
est **dans la requête vectorielle** (avant toute récupération). L'ouverture d'un passage ou d'une image (`GET /element/{id}`, `/element/{id}/image`)
est refusée sans droit, avec la même réponse qu'un élément inexistant. 9 tests : `pytest tests/test_acces.py`.

## Modèles utilisés (versions) et temps d'indexation
Voir la section « Mesures » ci-dessous (remplie à partir de `eval/resultats/`).

## Limites
- **GPU** : le PC de développement n'a pas de GPU NVIDIA. Les modèles (BGE-M3, CLIP, EasyOCR, SigLIP 2) sont mesurés sur Google Colab (GPU T4) avec `notebooks/livrable2_colab.ipynb`. En local, les backends `hashing` (texte, non sémantique) et `colorgrid` (images, grille de couleurs) servent uniquement à tester la plomberie : leurs scores ne reflètent pas la qualité de recherche.
- Corpus 100 % synthétique ; photos dessinées par code ; vérité terrain de l'OCR régénérée par le même générateur.
- Docker (Qdrant serveur), PostgreSQL et MinIO : non validés dans cet environnement ; Qdrant en mémoire utilisé pour les mesures.

## Structure
`src/{ingestion,indexation,recherche,acces}` (+ `reponse`, `stockage`, `schemas`, `core` du livrable 1), `scripts/`, `tests/`, `eval/`, `docs/{diagrammes,veille}`, `config/`, `corpus/`.
