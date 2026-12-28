# Veille technique — RAG multimodal pour la maintenance (MAINTiDOC, équipe SERRAY)

> Sources S1 à S7 retrouvées avec l'aide d'une IA (Claude), puis ouvertes et lues par l'étudiant (voir `consulte_le` et `verifie_par` dans `sources_veille_rag.csv`).

## Méthode
Question de départ : quelles pratiques RAG changent réellement la qualité de MAINTiDOC (documents de maintenance en français, tableaux, schémas, photos, accès par groupe) ?
Sources cherchées par thème (chunking, recherche hybride, recherche multimodale, métadonnées/accès, évaluation), en privilégiant les documentations officielles
(Qdrant), les articles scientifiques (arXiv) et les rapports techniques (Anthropic, OWASP), publiés ou mis à jour depuis 2023. Chaque pratique est classée
**appliquée / reportée / écartée** selon son coût et ce que nous avons pu mesurer au livrable 2.
**Outils :** moteur de recherche web et documentations officielles ; un assistant IA (Claude) a proposé des pistes et les liens, puis chaque source a été ouverte et lue par l'étudiant (colonnes `consulte_le` et `verifie_par` de `sources_veille_rag.csv`). **Période :** du 24 au 25 novembre 2026.

## Fiche 1 — Chunking et contexte du passage (S5, S3)
- **Problème résolu.** Un passage découpé perd son contexte : « limitation à 63 °C » ne dit plus de quel modèle il s'agit (S5).
- **Approches courantes.** Découpage par taille fixe ; par structure (titres, lignes de tableau) ; ajout d'un contexte au passage avant indexation, rédigé par un LLM (S5). Le modèle d'embedding accepte jusqu'à 8 192 tokens (S3), donc la taille n'est pas la contrainte principale.
- **Avantages / limites.** Le contexte ajouté réduit les échecs de récupération (S5 rapporte −35 % avec les embeddings contextuels, −49 % avec BM25 contextuel en plus) mais demande un appel LLM par passage.
- **À retenir pour MAINTiDOC.** Un passage = une section ou **une ligne de tableau** (le code d'erreur reste avec sa cause) ; préfixe déterministe « modèle + section » devant chaque passage, sans LLM. Le contexte généré par LLM est **reporté**.

## Fiche 2 — Recherche hybride et fusion (S1, S5, S3)
- **Problème résolu.** Les vecteurs gèrent le sens, mais ratent un identifiant exact comme E301 ; le lexical l'inverse (S5).
- **Approches courantes.** Dense + BM25/sparse, fusionnés par RRF (rang) ou DBSF (scores normalisés) ; Qdrant les propose dans l'API de requête (S1). BGE-M3 produit dense, sparse et multi-vecteurs (S3).
- **Avantages / limites.** RRF ne demande aucune calibration de scores ; S1 indique un `k` par défaut de 2 (réglable) et conseille de régler les poids sur un jeu d'évaluation.
- **À retenir.** RRF pour fusionner texte et images (**appliquée**, k = 60 choisi, non comparé au k par défaut de Qdrant faute de temps). Boost lexical simple pour les codes d'erreur (déjà en place). BM25/sparse complet : **reporté**.

## Fiche 3 — Recherche multimodale (S4, S1)
- **Problème résolu.** Les schémas et photos ne sont pas retrouvables par du texte extrait ; une photo de panneau doit mener aux figures proches.
- **Approches courantes.** Encodeur image-texte de type CLIP sur les figures ; ou indexation directe des images de pages par un modèle vision-langage à multi-vecteurs (ColPali, S4), qui évite l'OCR.
- **Avantages / limites.** ColPali rapporte de meilleurs résultats que les chaînes OCR + texte sur ViDoRe (S4), mais exige un VLM et beaucoup de mémoire GPU.
- **À retenir.** Encodeur CLIP multilingue sur les figures PNG et les photos, fusion RRF avec le texte (**appliquée**). Indexation de pages complètes à la ColPali : **écartée** (GPU limité).

## Fiche 4 — Métadonnées et contrôle d'accès (S2, S7)
- **Problème résolu.** Dans un index partagé, un passage d'un autre groupe peut être récupéré puis divulgué par le modèle (S7).
- **Approches courantes.** Filtre sur la charge utile appliqué dans la requête vectorielle (`must`, `should`, `match any`, `is_null`, S2) ; partitionnement logique des données ; journaux de récupération non modifiables (S7).
- **Avantages / limites.** Un filtrage après coup (sur les résultats) peut déjà avoir exposé le contenu ; un filtre dans la requête n'expose rien (S2 ; S7 recommande des magasins vectoriels sensibles aux permissions).
- **À retenir.** Groupes d'accès dans la charge utile de **chaque** passage et image, filtre `match any` dans la requête, ouverture d'une page ou d'une image refusée avec le même message qu'un élément inexistant (**appliquée**, testée dans `tests/test_acces.py`). Journal de récupération immuable : **reportée**.

## Fiche 5 — Évaluation (S6)
- **Problème résolu.** Sans mesure, on ne sait pas si la fusion ou l'OCR améliorent quelque chose.
- **Approches courantes.** Jeu de questions avec éléments attendus et mesures Recall@k / MRR ; évaluation de la chaîne complète avec des métriques sans référence humaine (fidélité, pertinence du contexte, S6).
- **Avantages / limites.** Les métriques sans référence s'appuient sur un LLM juge, donc coûteuses et elles héritent de ses biais ; Recall@5/MRR@10 sont simples mais demandent d'écrire les éléments attendus à la main.
- **À retenir.** 20 questions écrites avec `document_id pN` attendus, comparaison texte seul / texte + images, Recall@5 et MRR@10 (**appliquée**). Mesures de fidélité à la Ragas : **reportées** au livrable sur la génération de réponse.

## Synthèse des pratiques
| # | Pratique | Sources | Décision | Justification pour MaintiDoc |
|---|---|---|---|---|
| 1 | Découpage par section / ligne de tableau | S5 | appliquée | code d'erreur et cause dans le même passage (`src/ingestion/pipeline.py`) |
| 2 | Préfixe modèle + section (contexte déterministe) | S5 | appliquée | version légère, sans LLM (`build_index`) |
| 3 | Contexte du passage généré par LLM | S5 | reportée (semaine 5) | un appel LLM par passage ; à tester si l'évaluation complète montre des échecs de contexte |
| 4 | Fusion RRF texte + images | S1 | appliquée | `src/recherche/fusion.py` ; k = 60 non comparé à k = 2 ; la fusion de base a fait moins bien que le texte seul |
| 5 | BM25 / sparse en plus du dense | S1, S3, S5 | reportée (semaine 5) | boost lexical des codes en attendant ; à comparer à l'évaluation complète |
| 6 | Encodeur image-texte sur figures et photos | S4 | appliquée | 3 encodeurs comparés, SigLIP 2 retenu (`eval/benchmark_outils.csv`) |
| 7 | Indexation d'images de pages (ColPali) | S4 | écartée | exige un VLM et trop de mémoire GPU pour notre T4 |
| 8 | Filtre d'accès dans la requête vectorielle | S2, S7 | appliquée | `src/indexation/index.py` ; 10 tests automatiques |
| 9 | Journal de récupération immuable | S7 | reportée (semaine 6) | hors périmètre du livrable 2 ; à ajouter à la finalisation |
| 10 | Recall@5 / MRR@10 sur questions écrites | S6 | appliquée | `scripts/evaluer_recherche.py`, 20 questions |
| 11 | Évaluation sans référence (Ragas) | S6 | reportée (semaine 5) | dépend de la génération de réponse (semaine 3) |

## Sources
Voir `sources_veille_rag.csv` (S1 à S7). [S1] Qdrant, *Hybrid and Multi-Stage Queries*. [S2] Qdrant, *Filtering*. [S3] Chen et al., 2024, *M3-Embedding*. [S4] Faysse et al., 2024, *ColPali*. [S5] Anthropic, 2024, *Introducing Contextual Retrieval*. [S6] Es et al., 2023, *Ragas*. [S7] OWASP, 2025, *LLM08:2025 Vector and Embedding Weaknesses*.
