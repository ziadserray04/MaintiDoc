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
est refusée sans droit, avec la même réponse qu'un élément inexistant. 10 tests : `pytest tests/test_acces.py`.

## Modèles utilisés (versions) et temps d'indexation
Mesures sur Google Colab (GPU T4), détail dans `eval/resultats/`.
| Rôle | Modèle | Version / environnement | Temps |
|---|---|---|---|
| Texte | BAAI/bge-m3 (dense, 1024 dim) | sentence-transformers 5.7.0, torch 2.14.1+cu130 | index de 2 199 éléments : 9,2 s |
| Images / photos | SigLIP 2 base (`google/siglip2-base-patch16-224`) | transformers 5.22.1 | index de 55 images : 1,2 s |
| OCR | Tesseract (français) via pytesseract 0.3.13 | — | 16 pages : 33,4 s (CER 0,162) |
| Index | Qdrant (mode mémoire) | qdrant-client 1.20.0 | — |
| Ingestion complète | PyMuPDF 2.0 | CPU Colab | 169 s (OCR et export des figures compris) |

Benchmark : OCR (Tesseract, EasyOCR 1.7.2) et encodeurs (CLIP, OpenCLIP, SigLIP 2) dans `eval/benchmark_outils.csv`.
Résultats d'évaluation (20 questions) : `eval/resultats_evaluation.csv`. Définitions (celles du sujet) : **Recall@5** = part des questions pour lesquelles
un élément attendu figure dans les 5 premiers résultats ; **MRR@10** = moyenne de 1/rang du premier bon résultat (0 hors du top 10) ; en plus,
`recall_elements_at_5` = part des éléments attendus retrouvés. La question d'accès refusé (Q15) est comptée à part : les moyennes portent sur 19 questions.
**Premier passage** (texte seul / texte + images, SigLIP 2) : Recall@5 0,789 / 0,684 ; MRR@10 0,650 / 0,575 : sur ces questions la fusion fait moins bien que le texte seul.
Les variantes « après analyse » (`eval/resultats/apres_analyse/`) ont été décidées après lecture des échecs, sur les mêmes questions : non indépendantes.
Le notebook `notebooks/livrable2_colab.ipynb` refait toutes les mesures (SigLIP 2 exige le correctif présent dans `src/indexation/visual.py`).

## Limites
- **GPU** : le PC de développement n'a pas de GPU NVIDIA. Les modèles (BGE-M3, CLIP, EasyOCR, SigLIP 2) sont mesurés sur Google Colab (GPU T4) avec `notebooks/livrable2_colab.ipynb`. En local, les backends `hashing` (texte, non sémantique) et `colorgrid` (images, grille de couleurs) servent uniquement à tester la plomberie : leurs scores ne reflètent pas la qualité de recherche.
- Corpus 100 % synthétique ; photos dessinées par code ; vérité terrain de l'OCR régénérée par le même générateur.
- Docker (Qdrant serveur), PostgreSQL et MinIO : non validés dans cet environnement ; Qdrant en mémoire utilisé pour les mesures.

## Structure
`src/{ingestion,indexation,recherche,acces}` (+ `reponse`, `stockage`, `schemas`, `core` du livrable 1), `scripts/`, `tests/`, `eval/`, `docs/{diagrammes,veille}`, `config/`, `corpus/`.
