# MAINTiDOC — Livrable 3 : RAG agentique (SERRAY)

Assistant de maintenance (onduleurs solaires + batteries LFP, marque fictive HelioNova, corpus 100 % synthétique). Équipe individuelle SERRAY —
module « IA générative multimodale » EMSI-2026. Ce dépôt contient le livrable 3 : **réponses sourcées vérifiées par le code, workflow LangGraph,
serveur MCP (historique, tickets), validation humaine obligatoire avant tout ticket, garde-fous contre l'injection, évaluation de l'agent**.

## Principe de sécurité (ce qui est garanti par le code, pas par le modèle)
- Le modèle **ne décide jamais des droits** : le serveur MCP recalcule l'autorisation (groupes de l'utilisateur × groupes de l'équipement) à chaque appel.
- **Aucun ticket sans approbation humaine** : `create_ticket` exige un jeton signé (HMAC) émis uniquement par l'interface après clic « Approuver », lié à l'utilisateur et au contenu exact du ticket. Contenu modifié, autre utilisateur, jeton expiré ou absent : refus.
- Passages, texte OCR, réponses d'outils = **données non fiables** (balisage, quarantaine, source piégée jamais citée). Le modèle ne peut proposer aucune action.
- En cas de doute : abstention ou demande de précision. Pas de pourcentage de confiance inventé.

## Graphe du workflow LangGraph
![Graphe de l'agent](docs/diagrammes/graphe_agent.png)

Généré à partir du graphe compilé (`export_graph_mermaid`, source `docs/diagrammes/graphe_agent.mmd`, rendu avec mermaid-cli). Les flèches pointillées sont les arêtes conditionnelles.
Nœud `attendre_approbation` : `interrupt()` → l'exécution s'arrête jusqu'à la décision humaine.

## Installation
```bash
git clone https://github.com/ziadserray04/MaintiDoc.git && cd MaintiDoc
python3.12 -m venv .venv && source .venv/bin/activate        # Windows : .venv\Scripts\activate (Python 3.11+ requis pour les versions épinglées)
pip install -r requirements.txt
sudo apt install tesseract-ocr tesseract-ocr-fra               # OCR (Windows : installeur UB Mannheim + langue fra)
cp .env.example .env                                           # renseigner MCP_SECRET (chaîne aléatoire locale) ; ne jamais committer .env
python scripts/ingest.py --corpus corpus/                      # ingestion du corpus synthétique -> data/ingestion
```

## Lancer les services
**Démo locale (sans Docker, CPU)** — trois terminaux, `MCP_SECRET` défini (ex. `export MCP_SECRET=...` ; PowerShell : `$env:MCP_SECRET="..."`) :
```bash
uvicorn src.interface.api_agent:app --port 8001                 # API de l'agent (serveur MCP appelé en direct)
streamlit run src/interface/app_agent.py                        # interface : http://localhost:8501
python -m src.mcp_server.server                                 # (optionnel) serveur MCP seul, transport stdio
```
**Pile complète (Docker)** : `cp .env.example .env` (renseigner les `CHANGE_ME`) puis `docker compose up --build`. Services : Qdrant, PostgreSQL, MinIO, MLflow (http://localhost:5000), `mcp-server` (HTTP, port 8765), `api` (8001), `streamlit` (8501) ; le service `init` ingère le corpus au premier lancement.
> Le fichier `docker-compose.yml` est validé syntaxiquement (`docker compose config`) mais la pile n'a **pas** pu être démarrée dans l'environnement de développement (pas de démon Docker). Dans l'agent, l'index vectoriel reste en mémoire (Qdrant et MinIO sont lancés par le compose mais non utilisés par l'agent).

## Tests et évaluation
| Étape | Commande |
|---|---|
| Tous les tests (accès, tickets, MCP, injection, agent, API) | `pytest tests/` |
| Tests L3 seuls | `pytest tests/test_acces.py tests/test_ticket.py tests/test_injection.py tests/test_mcp.py tests/test_agent.py tests/test_generation.py tests/test_api_agent.py` |
| Évaluation automatique de l'agent (15 scénarios, MLflow) | `python scripts/evaluer_agent.py` (`--no-mlflow` pour désactiver, `--backend qwen --embedding bge-m3 --encoder siglip2` sur GPU) |
| Benchmark d'inférence du VLM (≥ 2 configurations, GPU) | `python scripts/benchmark_vlm.py --configs bf16 int4` (notebook `notebooks/l3_benchmark_vlm.ipynb`, Colab T4) |
| Interface MLflow (traces) | `mlflow ui --backend-store-uri sqlite:///data/mlflow.db` |

## Modèles
| Rôle | Modèle | Où |
|---|---|---|
| Génération multimodale | Qwen2.5-VL-7B-Instruct (imposé) via transformers, bf16 ou int4 (bitsandbytes) | GPU (Colab T4) : voir `eval/benchmark_outils.csv` |
| Référence sans VLM | « extractif » : phrases des passages vérifiés (CPU, déterministe) | local, utilisé pour les tests et l'évaluation locale |
| Embeddings texte | BGE-M3 (GPU) / `hashing` (CPU, tests, non sémantique) | L2 |
| Encodeur image-texte | SigLIP 2 (GPU) / `colorgrid` (CPU, tests) | L2 |

## Résultats (évaluation locale, backend extractif, CPU)
`eval/resultats/l3/` : `resultats_scenarios.csv`, `synthese_agent.json`, `sorties/`, `captures/`. Le **premier passage** (`premier_passage/`) a été conservé : les correctifs (`apres_correctifs/`) ont été décidés après lecture des échecs, sur les mêmes scénarios : mesure non indépendante. Limites détaillées dans le rapport.

## Limites
- Le backend extractif n'est pas un VLM : ses résultats ne mesurent pas Qwen2.5-VL (mesures GPU à part).
- Scénarios écrits par le même développeur que l'agent ; corpus synthétique.
- Checkpointer LangGraph en mémoire (`InMemorySaver`) ; OAuth non implémenté (jetons HMAC locaux) ; pile Docker non démarrée ici.

## Structure
`src/{ingestion,indexation,recherche,acces,generation,agent,schemas,mcp_server,interface,reponse}`, `prompts/`, `config/`, `scripts/`, `tests/`, `eval/`, `docs/{diagrammes,veille}`, `notebooks/`, `corpus/`.

---
# Livrable 2 (rappel)
## Livrable 2 — installation et recherche (CPU, sans GPU)
```bash
git clone https://github.com/ziadserray04/MaintiDoc.git && cd MaintiDoc
python -m venv .venv && source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt
sudo apt install tesseract-ocr tesseract-ocr-fra            # OCR des PDF scannés (Windows : installeur UB Mannheim + langue fra)
cp .env.example .env                                         # aucune valeur secrète nécessaire en local
```
Qdrant : par défaut en mémoire (rien à lancer). Serveur réel : `docker compose up -d qdrant` puis `QDRANT_URL=http://localhost:6333` dans `.env`.

### Commandes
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

### Ce qui est indexé
- **Texte** (PyMuPDF) : sections, **une ligne de tableau = un passage**, OCR Tesseract (français) pour les 2 PDF scannés, en-têtes/pieds de page retirés.
- **Figures** : chaque légende « Figure N » → zone graphique exportée en PNG (`data/ingestion/figures/`), liée à son document et sa page.
- **Photos** du corpus (7) : indexées comme images.
- **Métadonnées** par passage (depuis `corpus/inventaire.csv`) : `document_id`, version, page, `element_id`, `element_type` (text, ocr, table, figure, image), modèle, famille, validité (version obsolète exclue par défaut), groupes d'accès.

### Recherche
Texte : BGE-M3 (dense). Images : encodeur image-texte CLIP multilingue (3 candidats comparés, voir `eval/benchmark_outils.csv`).
Fusion des classements texte + image par RRF (k = 60). Une **photo** envoyée devient une requête visuelle (photo → figures proches).
Résultat : top 5 avec document, page, type d'élément, extrait ou vignette, score. Pas de reranking.

### Contrôle d'accès
Utilisateurs fictifs dans `config/utilisateurs.yaml` (groupes `grp_installateurs`, `grp_sav`, `grp_engineering`). Le filtre sur `access_groups`
est **dans la requête vectorielle** (avant toute récupération). L'ouverture d'un passage ou d'une image (`GET /element/{id}`, `/element/{id}/image`)
est refusée sans droit, avec la même réponse qu'un élément inexistant. 10 tests : `pytest tests/test_acces.py`.

### Modèles utilisés (versions) et temps d'indexation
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

### Limites du livrable 2
- **GPU** : le PC de développement n'a pas de GPU NVIDIA. Les modèles (BGE-M3, CLIP, EasyOCR, SigLIP 2) sont mesurés sur Google Colab (GPU T4) avec `notebooks/livrable2_colab.ipynb`. En local, les backends `hashing` (texte, non sémantique) et `colorgrid` (images, grille de couleurs) servent uniquement à tester la plomberie : leurs scores ne reflètent pas la qualité de recherche.
- Corpus 100 % synthétique ; photos dessinées par code ; vérité terrain de l'OCR régénérée par le même générateur.
- Docker (Qdrant serveur), PostgreSQL et MinIO : non validés dans cet environnement ; Qdrant en mémoire utilisé pour les mesures.
