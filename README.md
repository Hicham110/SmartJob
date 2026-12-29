# SmartJob | Recherche d'emploi assistée par un système multi-agents

![Java](https://img.shields.io/badge/Java-17%2B-E76F00) ![Python](https://img.shields.io/badge/Python-3.12-3776AB) ![FastAPI](https://img.shields.io/badge/FastAPI-009688) ![React](https://img.shields.io/badge/React-61DAFB) ![JADE](https://img.shields.io/badge/Architecture-JADE-4361EE)

**Projet académique de Master IA & Science des Données — Université Mohammed Premier.**

Auteur : Hicham Ourkiya.

SmartJob transforme un CV en dossiers de candidature personnalisés. Un système multi-agents Java/JADE coordonne l'analyse du profil, la recherche multi-sources, le classement des offres, l'adaptation du CV et la rédaction des lettres. L'utilisateur conserve la décision finale de postuler.

## Problématique et objectifs

Une recherche d'emploi manuelle implique de consulter plusieurs sites, comparer de nombreuses offres puis adapter chaque dossier. SmartJob vise à réduire ces étapes répétitives sans inventer de compétences ni soumettre une candidature sans validation.

- Extraire et structurer le contenu des CV (PDF, DOCX, TXT, OCR optionnel).
- Rechercher des offres selon le profil et les critères, en distinguant les données réelles des offres de démonstration.
- Évaluer la compatibilité offre–profil sur 100 avec un score explicable.
- Préparer un CV et une lettre par offre retenue, en permettant leur relecture.
- Organiser le suivi et préparer le dépôt par e-mail ou via une plateforme.

## Architecture technique

```mermaid
flowchart TD
    U["Utilisateur"] --> UI["React / Streamlit"]
    UI --> API["FastAPI"]
    API --> GW["Passerelle HTTP JADE"]
    GW --> M["ManagerAgent · FSM"]
    M --> CV["CVAnalysisAgent"]
    M --> JS["JobSearchAgent"]
    M --> MATCH["MatchingAgent"]
    M --> ADAPT["CVAdaptationAgent"]
    M --> LETTER["CoverLetterAgent"]
    M --> APP["ApplicationAgent"]
    APP --> SUB["SubmissionAgent"]
    CV & JS & MATCH & ADAPT & LETTER & APP & SUB --> STORE["StorageAgent"]
    CV & JS & MATCH & ADAPT & LETTER --> API
    STORE --> API
    API --> AI["Python · NLP, ML, LLM"]
    API --> DB[("SQLite / PostgreSQL")]
    UI --> REVIEW["Relecture et validation humaine"]
    REVIEW --> API
```

Le ManagerAgent orchestre les workflows via une machine à états (FSMBehaviour). Les agents s'enregistrent auprès du Directory Facilitator (DF) de JADE, échangent des messages ACL suivant le protocole FIPA-Request et appellent les services IA via FastAPI. L'interface affiche la progression et les événements JADE.

| Agent | Responsabilité |
|---|---|
| ManagerAgent | Coordonne les étapes, sélectionne les résultats et gère les erreurs. |
| CVAnalysisAgent | Extracteur de texte, structure du profil, compétences et expériences. |
| JobSearchAgent | Recherche par connecteurs, filtres et déduplication. |
| MatchingAgent | Score de pertinence et classement. |
| CVAdaptationAgent | Sélectionne et réorganise les faits pertinents du CV. |
| CoverLetterAgent | Prépare une lettre adaptée au poste à partir des faits fournis. |
| ApplicationAgent | Assemble et associe les documents à l'offre. |
| SubmissionAgent | Prépare ou traite le canal de dépôt après autorisation. |
| StorageAgent | Centralise la persistance des données et le journal des messages. |

## Fonctionnement du matching

Chaque composante est normalisée sur [0, 1]. Pondérations par défaut (voir `python-ai/smartjob_ai/matching/matcher.py`) :

| Composante | Pondération |
|---|---:|
| Compétences | 40 % |
| Similarité textuelle | 25 % |
| Expérience | 15 % |
| Formation | 10 % |
| Langues | 5 % |
| Préférences | 5 % |

La couverture des compétences distingue les exigences et les compétences appréciées (85/15 lorsque les deux sont présentes). La similarité textuelle combine TF-IDF et similarité sémantique (50/50). La composante sémantique utilise Sentence Transformers si disponible et un repli TF-IDF caractères sinon.

Soient C la somme pondérée des compétences et du texte, K la somme pondérée des quatre autres composantes et r = clip((C / 0,65) / 0,6 ; 0,3 ; 1). Le score par défaut est **100 × (C + r × K)**. Le facteur r pénalise les offres hors domaine. Le détail par critère, les compétences manquantes et le seuil de préparation restent visibles.

## Technologies

| Couche | Outils |
|---|---|
| Interface | React, Vite ; interface Streamlit alternative |
| Agents et communication | Java, JADE, FIPA ACL, DF, FSM |
| Backend et stockage | Python, FastAPI, SQLAlchemy, SQLite/PostgreSQL |
| NLP et ML | spaCy, scikit-learn, TF-IDF, RapidFuzz ; embeddings facultatifs |
| Documents | PyMuPDF, python-docx, ReportLab, Tesseract optionnel |
| Génération de texte | Mode template hors ligne ; fournisseurs LLM configurables |
| Tests | pytest, JUnit ; tests de composants React |

## Installation — Windows / PowerShell

Prérequis : Python 3.12, JDK 17 ou 21, Node.js 20+ compatible avec Vite, Git. Le projet fonctionne en local sans API payante pour la démo.

1. Récupérer le dépôt et ouvrir son dossier dans VS Code.
2. Installer les fichiers JAR locaux (JADE, Commons Codec et, pour les tests, JUnit/Hamcrest), conformément à [jade-mas/lib/README.md](jade-mas/lib/README.md). Ils sont exclus du dépôt public.
3. Construire l'interface React :
   ```powershell
   cd interface-react
   npm ci
   npm run build
   cd ..
   ```
4. Installer l'application et préparer la base SQLite locale :
   ```powershell
   .\SmartJob-Windows.cmd setup
   ```
5. Lancer les services :
   ```powershell
   .\SmartJob-Windows.cmd start
   ```
6. Ouvrir [http://127.0.0.1:8000](http://127.0.0.1:8000).

Les fichiers générés, les journaux et les CV restent en local. Le lanceur crée un `.env` à partir du modèle si nécessaire. Pour arrêter l'application, utiliser la commande prévue dans [le guide Windows](docs/INSTALLATION_WINDOWS.md).

Linux/macOS et variante PostgreSQL/Streamlit : lire [docs/INSTALLATION.md](docs/INSTALLATION.md) et [docs/LANCEMENT.md](docs/LANCEMENT.md).

## Démonstration hors ligne

Après l'installation, générer un CV fictif (les documents binaires ne sont pas versionnés) :

```powershell
.\.venv\Scripts\python.exe tests\fixtures\make_fixtures.py
```

Dans l'écran d'import, sélectionner **Essayer avec des offres fictives**, importer `tests/fixtures/cv_camille_martin.pdf`, lancer la recherche puis ouvrir les dossiers. Les résultats de démonstration sont explicitement fictifs. Le dépôt simulé ne doit envoyer aucune candidature réelle. Voir [SOUTENANCE.md](SOUTENANCE.md).

## Configuration des sources et des LLM

- `JOB_SOURCES` sélectionne les connecteurs. Sources accessibles selon leurs conditions : Inria, Pôle Digital, Jobicy, Remotive, Arbeitnow, The Muse, SmartRecruiters, Greenhouse, Lever, Ashby, Himalayas, import local. Les offres réelles varient avec les sources et leurs filtres.
- Les connecteurs Apify, JSearch, Jooble, Adzuna, France Travail, Brave/Tavily nécessitent selon le service un compte, un abonnement ou une clé. Pour Brave/Tavily, ajouter `web_search` à la liste des sources. Les services externes peuvent limiter les requêtes ou facturer des crédits.
- `LLM_PROVIDER=template` permet une rédaction hors ligne à base de règles. Les autres fournisseurs sont optionnels : Anthropic, OpenAI ou compatible, Mistral et Ollama.
- Les paramètres SMTP et les clés de dépôt Greenhouse sont facultatifs et **désactivés tant que non configurés**. Les portails sans intégration autorisée donnent un lien/dossier pour un dépôt manuel.

Consulter [`.env.example`](.env.example) et [SOURCES_SUPPLEMENTAIRES.md](SOURCES_SUPPLEMENTAIRES.md). Ne jamais committer le vrai `.env`, les clés API, les mots de passe, les CV personnels, les bases ou les résultats de candidature. Avant activation d’un LLM externe, vérifier les données personnelles transmises au fournisseur. Pour un usage réseau, changer les jetons de développement ; ce projet est prévu pour un usage local mono-utilisateur.

## Tests

Dans un environnement isolé, avec les dépendances installées :

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit -v
node tests/demo-components.cjs
```

Générer les CV fictifs avec le script indiqué dans la démonstration avant les tests de composants.

Sous Bash avec le JDK et JAR de test locaux :

```bash
bash jade-mas/build.sh test
```

Pour cette préparation du dépôt, la syntaxe Python et les deux scénarios de test de composants React (mode réel et démo, réponses simulées, sur le bundle de la distribution précédente) ont été vérifiés. Le build React depuis les sources, les tests Java et les tests Python n’ont pas été rejoués intégralement faute de dépendances disponibles dans l’environnement de préparation.

Les tests d'intégration et E2E requièrent leur infrastructure de test (base séparée et services lancés). Ne jamais utiliser de compte SMTP ou de clés de production pour les tests. Les résultats et limites des essais antérieurs sont décrits dans [SOUTENANCE.md](SOUTENANCE.md) ; ils ne constituent pas une garantie de disponibilité de tous les connecteurs.

## Organisation

```text
SmartJob/
├── backend/            API FastAPI, stockage, workflow et dépôt
├── config/             Configuration et journalisation
├── database/           Modèles SQLAlchemy et schéma SQL
├── interface-react/    Interface web React/Vite
├── interface/          Interface Streamlit
├── jade-mas/           Agents Java, communication et tests JUnit
├── python-ai/          NLP, recherche, matching et génération de documents
├── data/samples/       Offres fictives
├── scripts/            Installation et lancement
├── tests/              Tests Python, Java via jade-mas et interface
└── docs/               Documentation technique
```

## Limites et perspectives

- Couverture des offres variable selon les quotas, restrictions, filtres et qualité des sources.
- Les scores aident à sélectionner les dossiers, sans garantir leur acceptation.
- Le mode template peut produire des formulations similaires ; un LLM facultatif et des garde-fous peuvent aider, mais les documents doivent toujours être relus.
- L'adaptation d'un CV doit rester fidèle aux faits et à sa présentation. Les formulaires non intégrés nécessitent un dépôt manuel.
- Perspectives : enrichissement des sources officielles, amélioration du matching multilingue, évaluation des lettres personnalisées, détection des annonces expirées, suivi des événements et amélioration de l'interface.

## Documentation complémentaire

- [Guide développeur et points d’entrée du code](docs/DEVELOPPEUR.md)
- [Architecture détaillée](docs/ARCHITECTURE.md)
- [Installation Windows](docs/INSTALLATION_WINDOWS.md)
- [Workflow illustré](docs/WORKFLOW_EXEMPLE.md)
- [API FastAPI](docs/API.md)
- [Sources supplémentaires](SOURCES_SUPPLEMENTAIRES.md)

Projet académique. Les dépendances externes gardent leurs licences respectives. Les documents et configurations privées ne sont pas distribués avec le code source.
