# Guide développeur — SmartJob

Ce document indique où intervenir dans le code pour faire évoluer SmartJob. Le [README](../README.md) présente le projet et le [guide Windows](INSTALLATION_WINDOWS.md) détaille son lancement.

## Flux de données

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant R as React
    participant B as FastAPI
    participant M as ManagerAgent (JADE)
    participant A as Agents spécialisés
    participant D as Base de données
    U->>R: CV et critères
    R->>B: Import et demande de workflow
    B->>M: Démarrer le workflow
    M->>A: Requêtes FIPA ACL
    A->>B: Analyse, recherche, matching, documents
    B->>D: Persister résultats et événements
    A-->>M: Résultats
    R->>B: Consulter résultats et documents
    B-->>R: Résultats stockés
    U->>R: Relire et valider
    R->>B: Demande de dépôt approuvé
```

Le workflow complet prépare les candidatures. Le dépôt est un workflow distinct (`deliver`) et dépend de l'approbation et du canal de soumission.

## Points d'entrée

| Besoin | Fichier |
|---|---|
| Interface principale | [main.jsx](../interface-react/src/main.jsx) |
| Application FastAPI | [main.py](../backend/smartjob_backend/main.py) |
| Routes utilisées par l'interface | [public.py](../backend/smartjob_backend/api/public.py) |
| Services internes des agents | [internal.py](../backend/smartjob_backend/api/internal.py) |
| Orchestration JADE | [ManagerAgent.java](../jade-mas/src/main/java/com/smartjob/mas/agents/ManagerAgent.java) |
| Définition des workflows | [WorkflowPlan.java](../jade-mas/src/main/java/com/smartjob/mas/core/WorkflowPlan.java) |
| Extraction du CV | [extractor.py](../python-ai/smartjob_ai/cv/extractor.py) |
| Structuration du profil | [parser.py](../python-ai/smartjob_ai/cv/parser.py) |
| Recherche d'offres | [search_service.py](../python-ai/smartjob_ai/jobs/search_service.py) |
| Matching hybride | [matcher.py](../python-ai/smartjob_ai/matching/matcher.py) |
| Adaptation de CV | [cv_adapter.py](../python-ai/smartjob_ai/adaptation/cv_adapter.py) |
| Lettre de motivation | [generator.py](../python-ai/smartjob_ai/letters/generator.py) |
| Configuration | [settings.py](../config/smartjob_config/settings.py) |
| Modèles de données | [models.py](../database/smartjob_db/models.py) |

## Développer et vérifier

1. Installer les dépendances avec le guide d'installation.
2. Créer la configuration locale à partir de `.env.example`. Pour les essais, utiliser des données fictives et le fournisseur LLM template.
3. Modifier la couche responsable plutôt que dupliquer sa logique dans l'interface.
4. Vérifier les tests unitaires et reconstruire React après un changement frontend.
5. Tester le scénario complet avec un CV fictif, sans envoyer de candidature réelle.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
cd interface-react
npm ci
npm run build
cd ..
```

Le point de contrôle HTTP du backend est `GET /health`. La documentation OpenAPI est disponible à `http://127.0.0.1:8000/docs` lorsque le serveur tourne. Les chemins des CV, les fichiers générés, les journaux et la base sont des données locales, pas des sources à publier.

## Sécurité et confidentialité

- Ne jamais publier de clés API, identifiants SMTP, CV personnels, journaux contenant des données personnelles ou bases locales.
- Conserver les secrets dans `.env`, exclu par `.gitignore`.
- Utiliser les offres fictives et les CV de test pour illustrer une démonstration.
- L'application est conçue pour un usage local ; un déploiement réseau nécessite un durcissement de l'authentification, de la confidentialité et de la configuration.

## Vérification de cette version

Une vérification statique de la syntaxe Python et un contrôle des fichiers et motifs de secrets connus sont réalisés pour cette préparation GitHub. Ces contrôles ne remplacent pas un audit de sécurité ni les tests d'intégration ; l'exécution complète de Java, Python et React nécessite leurs dépendances.
