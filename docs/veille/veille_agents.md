# Veille technique — agents, outils et sécurité (MAINTiDOC, équipe SERRAY)

> Sources A1 à A7 retrouvées avec l'aide d'une IA (Claude) lors d'une recherche web le 27 décembre 2026, puis ouvertes et lues par l'étudiant (colonnes `consulte_le` et `verifie_par` de `sources_veille.csv`). Les sources du livrable 2 sont dans `sources_veille_rag.csv`.

## Méthode
Question de départ : comment faire agir un assistant de maintenance (outil d'historique, brouillon de ticket) sans qu'il puisse décider seul d'un droit d'accès ni créer un ticket, et comment le prouver ?
Sources cherchées par thème (architecture d'agent, validation humaine, sécurité des outils MCP, injection de prompt indirecte, citations, observabilité), en privilégiant documentations officielles (LangGraph, MCP, MLflow), référentiel OWASP et articles scientifiques (arXiv, 2023 et après).
**Outils :** moteur de recherche web ; assistant IA (Claude) pour la recherche et le premier tri ; lecture et vérification par l'étudiant. **Période :** décembre 2026.

## Fiche 1 — Workflow ou agent autonome ? (A1)
- **Problème résolu.** Choisir le niveau d'autonomie : A1 distingue les *workflows* (LLM et outils orchestrés par des chemins de code prédéfinis) des *agents* (le LLM dirige lui-même son processus et ses outils) et recommande de chercher la solution la plus simple, voire de ne pas construire de système agentique.
- **Avantages / limites.** Les workflows apportent prévisibilité et cohérence pour les tâches bien définies ; les agents conviennent quand il faut de la flexibilité et des décisions pilotées par le modèle (A1).
- **À retenir pour MAINTiDOC.** Le graphe LangGraph est un **workflow** : l'ordre des étapes (accès, recherche, historique, réponse, ticket) est fixé par le code ; le modèle ne choisit ni les outils ni les droits. Un budget d'appels borne la boucle.

## Fiche 2 — Validation humaine et reprise d'état (A2, A1)
- **Problème résolu.** Une action à effet (créer un ticket) ne doit pas partir sans accord. `interrupt()` suspend le graphe, sauvegarde son état et attend la reprise avec `Command(resume=...)` (A2).
- **Avantages / limites.** L'état est conservé par la couche de persistance (checkpointer) tant que l'humain n'a pas répondu (A2). La documentation déconseille les boucles d'`interrupt` non déterministes : un seul appel par nœud, puis une arête conditionnelle pour reboucler.
- **À retenir.** Nœud `attendre_approbation` avec un seul `interrupt()` ; contenu modifié après approbation → nouvelle validation, via arête conditionnelle. `InMemorySaver` en test ; un checkpointer durable reste à brancher (limite assumée).

## Fiche 3 — Sécurité des outils MCP (A3)
- **Problème résolu.** A3 décrit des attaques propres aux serveurs MCP, dont le *confused deputy* (serveur proxy qui obtient des droits sans consentement de l'utilisateur) et le *token passthrough* : un serveur qui accepte des jetons non émis pour lui ; la spécification dit que les serveurs MCP ne doivent accepter aucun jeton qui ne leur est pas destiné.
- **À retenir.** Le serveur MCP de MAINTiDOC ne fait pas confiance au modèle : identité de l'appelant par jeton signé (HMAC), autorisation recalculée à chaque appel, message d'erreur identique pour « refusé » et « inexistant », jeton d'approbation émis uniquement côté interface et lié au contenu exact du ticket. Nous n'implémentons pas OAuth (hors périmètre, serveur local) : limite déclarée.

## Fiche 4 — Injection de prompt indirecte (A4, A5)
- **Problème résolu.** Quand un modèle lit des données externes, la frontière entre données et instructions s'efface : A4 montre qu'on peut atteindre des applications intégrées en injectant des instructions dans des données susceptibles d'être récupérées. A5 classe l'injection en première place du Top 10 2025 et note que RAG et fine-tuning ne la suppriment pas ; elle peut aussi passer par des images (risque multimodal).
- **Mesures citées (A5).** Contraindre le rôle du modèle, valider les formats de sortie par du code déterministe, filtrer entrées et sorties, appliquer le moindre privilège.
- **À retenir.** Passages, texte OCR, réponses d'outils traités comme **données non fiables** (balisage + quarantaine par motifs FR/EN) ; sortie validée par schéma Pydantic ; le modèle ne peut proposer aucune action (ignorée par le code) ; photo → OCR limité au modèle/code ; une source contenant une consigne n'est jamais citée. Limite : des motifs ne couvrent pas toute paraphrase ; la vraie protection est architecturale (le modèle n'a aucun pouvoir).

## Fiche 5 — Réponses citées et vérifiables (A6, A5)
- **Problème résolu.** A6 propose ALCE, benchmark d'évaluation automatique des citations, avec des métriques de fluidité, de justesse et de qualité des citations, corrélées au jugement humain.
- **À retenir.** Chaque citation `(document, page, élément)` est vérifiée par le code : élément réellement récupéré, autorisé pour l'utilisateur, passage pertinent et soutenant la réponse. Sans preuve valable : abstention. Aucun pourcentage de confiance inventé. Nous mesurons un taux de citations conformes aux attentes sur 15 scénarios, pas la qualité ALCE complète (limite).

## Fiche 6 — Observabilité et évaluation d'agent (A7)
- **Problème résolu.** A7 présente le *tracing* (compatible OpenTelemetry) qui enregistre entrées, étapes intermédiaires et sorties pour déboguer et évaluer un agent.
- **À retenir.** Chaque exécution journalise dans MLflow les versions de prompt et d'index, les durées, le nombre d'appels outils et un `trace.json` **sans contenu brut** (confidentialité). Le script `evaluer_agent.py` calcule taux de statuts, citations, appels outils par requête, latence médiane et p95.

## Synthèse des pratiques
| # | Pratique | Sources | Décision | Justification pour MaintiDoc |
|---|---|---|---|---|
| 1 | Workflow à étapes fixes plutôt qu'agent libre | A1 | appliquée | `src/agent/graph.py` ; le modèle ne choisit pas les outils |
| 2 | `interrupt()` avant toute action à effet | A2 | appliquée | nœud `attendre_approbation`, `tests/test_ticket.py`, `tests/test_agent.py` |
| 3 | Un seul `interrupt` par nœud, reboucle par arête | A2 | appliquée | modification après approbation → nouvelle validation |
| 4 | Pas de jeton accepté s'il n'est pas destiné au serveur | A3 | appliquée (version locale) | jetons HMAC liés à l'utilisateur et au contenu ; OAuth complet **écarté** |
| 5 | Données externes traitées comme non fiables | A4, A5 | appliquée | balisage, quarantaine, `tests/test_injection.py` |
| 6 | Validation de sortie par code déterministe | A5 | appliquée | schéma Pydantic `extra="forbid"` |
| 7 | Moindre privilège pour le modèle | A5, A3 | appliquée | aucune action proposée par le modèle n'est exécutée ; droits recalculés par outil |
| 8 | Vérification de chaque citation | A6 | appliquée | `verify_citations` ; évaluation ALCE complète **reportée** |
| 9 | Traces d'exécution et métriques | A7 | appliquée | MLflow, `evaluer_agent.py` |
| 10 | Checkpointer durable (PostgreSQL) | A2 | reportée | `InMemorySaver` suffit pour la démo ; à brancher en production |
| 11 | Détecteur d'injection par modèle dédié | A5 | écartée | coût et faux positifs ; motifs + isolation architecturale retenus |

## Sources
Voir `sources_veille.csv` (A1 à A7). [A1] Anthropic, 2024, *Building effective agents*. [A2] LangChain, *Interrupts* (LangGraph). [A3] MCP, *Security Best Practices*. [A4] Greshake et al., 2023, *Not what you've signed up for*. [A5] OWASP, 2025, *LLM01:2025 Prompt Injection*. [A6] Gao et al., 2023, *Enabling LLMs to Generate Text with Citations*. [A7] MLflow, *Tracing*.
