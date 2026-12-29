# Architecture de SmartJob

## 1. Vue d'ensemble

```mermaid
flowchart TB
    subgraph Présentation
      UI["Streamlit (interface/app.py)<br/>10 pages · client REST"]
    end
    subgraph Coordination["Système multi-agents — Java 17+ / JADE 4.6.0 (jade-mas/)"]
      GW["GatewayServer<br/>HTTP 127.0.0.1:8090"]
      M["ManagerAgent"]
      A1[CVAnalysisAgent]
      A2[JobSearchAgent]
      A3[MatchingAgent]
      A4[CVAdaptationAgent]
      A5[CoverLetterAgent]
      A6[ApplicationAgent]
      S[StorageAgent]
      DF[("DF<br/>pages jaunes")]
    end
    subgraph Services["Backend Python — FastAPI (backend/)"]
      PUB["/api/* — interface"]
      AIEP["/ai/* — calculs IA"]
      STO["/storage/* — persistance"]
    end
    subgraph IA["python-ai/smartjob_ai"]
      CV[cv] --- JOBS[jobs] --- MATCH[matching] --- ADA[adaptation] --- LET[letters] --- LLM[llm] --- DOCS[documents]
    end
    DB[("PostgreSQL")]
    EXT["APIs d'offres · LLM (optionnels)"]

    UI --> PUB
    PUB -- "workflow" --> GW -- "O2A" --> M
    M -- "ACL" --> A1 & A2 & A3 & A4 & A5 & A6
    A1 & A2 & A3 & A4 & A5 & A6 & M -- "ACL" --> S
    A1 & A2 & A3 & A4 & A5 -- HTTP --> AIEP
    S -- HTTP --> STO
    AIEP --> IA
    IA --> EXT
    PUB & STO --> DB
    M & A1 & A2 & A3 & A4 & A5 & A6 & S -. "enregistrement / abonnement" .- DF
```

| Couche | Rôle | Technologies |
|---|---|---|
| Interface | saisie, visualisation, édition, validation | Streamlit, Plotly, httpx |
| Coordination | enchaînement des étapes, décisions, gestion des erreurs | Java, JADE 4.6.0 (DF, ACL, FSM, FIPA-Request, O2A) |
| Services | exposition des modules IA, persistance, API de l'interface | FastAPI, Pydantic, Uvicorn |
| IA | NLP, ML, génération, rendu de documents | spaCy, scikit-learn, rapidfuzz, Sentence Transformers (opt.), LLM via API, PyMuPDF, python-docx, Tesseract, ReportLab, BeautifulSoup, Requests, Playwright (opt.) |
| Données | profils, offres, scores, documents, candidatures, workflows, journal ACL | PostgreSQL, SQLAlchemy 2 |

## 2. Système multi-agents

### 2.1 Agents

| Agent | Service DF | Actions (champ `action`) | Dépend de |
|---|---|---|---|
| **ManagerAgent** | `coordination` | — (reçoit les workflows par O2A) | tous les services |
| **CVAnalysisAgent** | `cv-analysis` | `analyze-cv` | storage, `/ai/cv/parse` |
| **JobSearchAgent** | `job-search` | `search-jobs`, `import-offer` | storage, `/ai/jobs/*` |
| **MatchingAgent** | `matching` | `match-offers` | storage, `/ai/match` |
| **CVAdaptationAgent** | `cv-adaptation` | `adapt-cv` | storage, `/ai/cv/adapt` |
| **CoverLetterAgent** | `cover-letter` | `generate-letter` | storage, `/ai/letters/generate` |
| **StorageAgent** | `storage` | `save-candidate`, `get-candidate`, `save-offers`, `get-offers`, `save-matches`, `get-match`, `save-document`, `save-applications`, `update-workflow` | `/storage/*` |
| **ApplicationAgent** | `application-management` | `prepare-applications` | storage |

Comportements de décision propres à chaque agent :

* **CVAnalysisAgent** : signale un profil incomplet (< 50 %), l'absence de compétences, l'usage de
  l'OCR ; propose des mots-clés de recherche à partir du titre et des compétences.
* **JobSearchAgent** : échoue explicitement si toutes les sources sont en erreur ; distingue
  offres nouvelles et déjà connues.
* **MatchingAgent** : récupère lui-même profil et offres, classe et fait enregistrer les scores.
* **CVAdaptationAgent / CoverLetterAgent** (classe commune `DocumentGenerationAgent`) : isolent les
  échecs par offre ; n'échouent que si aucun document n'a pu être produit.
* **ApplicationAgent** : statut initial « À postuler » si le dossier est complet et le score
  suffisant, sinon « À examiner » ; ne soumet jamais rien à l'extérieur.
* **ManagerAgent** : choisit le plan, sélectionne les `top_n` offres au-dessus de `min_score`,
  saute les étapes sans objet, utilise les mots-clés suggérés si l'utilisateur n'en a pas fourni,
  arrête le workflow en cas d'échec et en consigne la cause.

### 2.2 Protocole et messages

* Protocole **FIPA-Request** : `REQUEST → AGREE → INFORM | FAILURE`, ou `REFUSE` (action non
  supportée) / `NOT_UNDERSTOOD` (contenu invalide).
* Langue `application/json`, ontologie `smartjob-ontology`, paramètre utilisateur `X-Workflow-Id`
  (recopié dans les réponses) pour rattacher chaque échange à un workflow.
* Délais : `reply-by` par étape (5 à 20 min selon l'étape) côté Manager ; délai d'attente des
  requêtes synchrones entre agents (30 s à 2 min).

Exemple de contenu :

```json
REQUEST  ManagerAgent → MatchingAgent
{"action": "match-offers", "candidate_id": 1, "job_ids": [1, 2, 3, 4, 5, 6],
 "preferences": {"cities": [], "contract_types": [], "remote_only": false}, "weights": {...}}

INFORM   MatchingAgent → ManagerAgent
{"action": "match-offers", "status": "done", "duration_ms": 112, "count": 6, "best_score": 94.0,
 "ranking": [{"job_id": 2, "rank": 1, "score": 94.0, "title": "...", "label": "Excellente compatibilité"}, ...]}
```

### 2.3 Classe de base `SmartJobAgent`

* enregistrement du service dans le DF à `setup()`, désenregistrement à `takeDown()` ;
* **abonnement DF** (`SubscriptionInitiator`) : annuaire local des services, mis à jour par
  notification (pas de recherche bloquante) ;
* serveur FIPA-Request (`CyclicBehaviour`) : validation du JSON, contrôle de l'action, `AGREE`
  immédiat, traitement dans un **pool de threads** (l'agent reste réactif pendant les appels IA
  longs), `INFORM`/`FAILURE` ; file **séquentielle** pour les actions qui doivent rester ordonnées
  (`update-workflow` du StorageAgent) ;
* `request(...)` : requête synchrone vers un autre agent depuis un thread de travail (corrélation
  par `conversation-id` et `in-reply-to`) ;
* `createMessageQueue()` : file de messages **traçante** (extension prévue par JADE) qui consigne
  chaque message SmartJob livré ; le StorageAgent persiste ce journal toutes les 1,5 s.

### 2.4 Exécution d'un workflow par le ManagerAgent

```mermaid
stateDiagram-v2
    [*] --> ANALYZE_CV
    ANALYZE_CV --> SEARCH_JOBS: OK
    SEARCH_JOBS --> MATCH: OK
    MATCH --> ADAPT_CV: OK (sélection top_n ≥ min_score)
    ADAPT_CV --> COVER_LETTER: OK
    COVER_LETTER --> PREPARE_APPLICATIONS: OK
    PREPARE_APPLICATIONS --> DONE: OK
    ANALYZE_CV --> FAILED: FAILURE / REFUSE / délai
    SEARCH_JOBS --> FAILED
    MATCH --> FAILED
    ADAPT_CV --> FAILED
    COVER_LETTER --> FAILED
    PREPARE_APPLICATIONS --> FAILED
    DONE --> [*]
    FAILED --> [*]
```

Chaque état est un `AchieveREInitiator` dont la requête est construite à l'entrée dans l'état
(`prepareRequests`) à partir des résultats précédents (`WorkflowContext`). Une étape sans objet
(aucune offre trouvée, aucune offre au-dessus du seuil) est sautée sans échec.

| Type | Plan |
|---|---|
| `full` | ANALYZE_CV (si un CV est fourni) → SEARCH_JOBS → MATCH → ADAPT_CV → COVER_LETTER → PREPARE_APPLICATIONS |
| `analyze_cv` | ANALYZE_CV |
| `search` | SEARCH_JOBS → MATCH |
| `match` | MATCH |
| `documents` | ADAPT_CV → COVER_LETTER → PREPARE_APPLICATIONS |
| `adapt_cv` / `cover_letter` | ADAPT_CV / COVER_LETTER |
| `import_offer` | IMPORT_OFFER → MATCH (si un candidat est indiqué) |

### 2.5 Séquence du workflow complet

```mermaid
sequenceDiagram
    autonumber
    participant UI as Streamlit
    participant API as FastAPI
    participant GW as Passerelle
    participant M as ManagerAgent
    participant CVA as CVAnalysisAgent
    participant JS as JobSearchAgent
    participant MA as MatchingAgent
    participant GEN as CVAdaptation / CoverLetter
    participant AP as ApplicationAgent
    participant S as StorageAgent
    UI->>API: POST /api/cv/upload puis /api/workflows {kind: full}
    API->>API: workflow_runs (pending)
    API->>GW: POST /workflows
    GW->>M: putO2AObject(WorkflowRequest)
    M->>S: REQUEST update-workflow (running, plan)
    M->>CVA: REQUEST analyze-cv
    CVA->>API: /ai/cv/parse (PDF/DOCX/OCR → profil)
    CVA->>S: REQUEST save-candidate
    CVA-->>M: INFORM {candidate_id, mots-clés suggérés}
    M->>JS: REQUEST search-jobs {criteria}
    JS->>API: /ai/jobs/search (sources, filtres, analyse, doublons)
    JS->>S: REQUEST save-offers
    JS-->>M: INFORM {job_ids}
    M->>MA: REQUEST match-offers
    MA->>S: get-candidate, get-offers
    MA->>API: /ai/match
    MA->>S: save-matches
    MA-->>M: INFORM {ranking}
    Note over M: sélection top_n ≥ min_score
    M->>GEN: REQUEST adapt-cv / generate-letter {job_ids}
    GEN->>S: get-candidate, get-offers, get-match
    GEN->>API: /ai/cv/adapt · /ai/letters/generate (PDF + DOCX)
    GEN->>S: save-document
    GEN-->>M: INFORM {documents}
    M->>AP: REQUEST prepare-applications
    AP->>S: save-applications (À postuler / À examiner)
    AP-->>M: INFORM
    M->>S: update-workflow (succeeded, résumé)
    UI->>API: GET /api/workflows/{id} (progression + messages ACL)
```

## 3. Modules d'IA

### 3.1 Analyse du CV (`cv/`)
1. `extractor.py` : PyMuPDF (texte trié par position) ; une page de moins de 40 caractères est
   rastérisée à 300 dpi et lue par Tesseract (`fra+eng`) ; DOCX lu dans l'ordre du document
   (paragraphes, tableaux) avec les en-têtes.
2. `parser.py` : sections par lexique de titres FR/EN (≈ 120 variantes) ; regroupement des lignes
   en entrées autour des périodes (`dates.py` : « Avril 2025 - Septembre 2025 », « 09/2023 – aujourd'hui »,
   « depuis 2022 »…) ; intitulé / organisation par séparateurs et mots-clés de métiers ; type
   (emploi, stage, alternance) ; niveau d'études (Bac à Bac+8) ; durée totale sans double comptage
   des chevauchements ; nom par NER spaCy (`PER`) puis heuristique ; puces d'OCR (« + », « ¢ »)
   reconnues.

### 3.2 Offres (`jobs/`)
* `providers/` : un connecteur par source, client HTTP commun (délais, réessais, User-Agent).
* `analyzer.py` : sections « profil recherché » / « un plus » / « missions », compétences
  obligatoires et appréciées, années d'expérience, niveau minimal (« Bac+3 à Bac+5 » → 3),
  langues, séniorité.
* `search_service.py` : interrogation parallèle, isolement des sources en erreur, filtres,
  doublons exacts (SHA-256 de titre/entreprise/ville normalisés) et approximatifs.

### 3.3 Matching (`matching/`)

score = 100 × [ Σ<sub>cœur</sub> w·s + r × Σ<sub>contexte</sub> w·s ]

| Composante | Poids | Calcul |
|---|---|---|
| compétences | 0,40 | 0,85 × couverture des requises + 0,15 × couverture des appréciées (compétences induites incluses) ; 0,4 si l'offre n'en mentionne aucune |
| texte | 0,25 | ½ TF-IDF mots (1-2 grammes, cosinus calibré /0,30) + ½ sémantique (embeddings calibrés, ou TF-IDF caractères 3-5) |
| expérience | 0,15 | années du candidat (stages à 50 %) / années exigées ; règles stage/junior/senior |
| formation | 0,10 | niveau ≥ exigé → 1 ; écart ≤ 2 → 0,55 ; sinon 0,2 |
| langues | 0,05 | langues exigées présentes (niveau ≥ B2 → 1, inférieur → 0,5) |
| préférences | 0,05 | ville / télétravail / contrat selon les critères |

`r` = facteur de pertinence ∈ [0,3 ; 1] proportionnel au cœur (compétences + texte) : une offre
hors domaine ne gagne pas de points grâce au diplôme ou aux langues. Les poids sont modifiables
dans l'interface et renormalisés.

### 3.4 Génération (`adaptation/`, `letters/`, `llm/`, `documents/`)
* Pertinence des expériences, projets et puces = 0,6 × recouvrement pondéré des compétences de
  l'offre + 0,4 × cosinus TF-IDF.
* Le résumé et la lettre « règles » n'assemblent que des faits du profil (titre, formation,
  expériences, compétences communes, qualités) ; les compétences manquantes sont formulées comme
  un objectif d'apprentissage.
* `llm/guard.py` : toute compétence du référentiel, tout diplôme ou certification cité doit
  figurer dans le profil (reprises textuelles de l'offre et intentions d'apprentissage exclues).
  Une sortie LLM non conforme est rejetée et remplacée par la version à base de règles ; la raison
  est consignée dans le document.
* Fournisseurs LLM : interface `LLMProvider.generate(system, prompt)` ; ajout d'un fournisseur =
  une classe + une entrée dans `PROVIDERS`.

## 4. Données

```mermaid
erDiagram
    candidates ||--o{ search_criteria : "critères"
    candidates ||--o{ match_results : ""
    job_offers ||--o{ match_results : ""
    candidates ||--o{ generated_documents : ""
    job_offers ||--o{ generated_documents : ""
    candidates ||--o{ applications : ""
    job_offers ||--o{ applications : ""
    applications ||--o{ application_events : "historique"
    generated_documents |o--o{ applications : "CV / lettre"
    candidates |o--o{ workflow_runs : ""
    workflow_runs ||--o{ agent_messages : "journal ACL"
    workflow_runs ||--o{ operation_logs : ""
```

* `candidates.profile` (JSONB) : profil structuré complet ; `job_offers.raw.analysis` : exigences ;
  `match_results.breakdown` : détail du score ; `generated_documents.content` : contenu éditable,
  `files` : chemins PDF/DOCX, `version` incrémentée à chaque régénération ou édition.
* `applications.status` : type énuméré PostgreSQL ; transitions contrôlées par
  `ALLOWED_TRANSITIONS` ; `user_confirmed_at` obligatoire pour « Envoyée ».
* Schéma SQL : `database/sql/schema.sql` (généré par `python database/init_db.py --dump-sql`).

## 5. Transverse
* **Configuration** : `.env` unique lu par Python et Java.
* **Journalisation** : `logs/backend.log` (rotation), `logs/jade-mas-*.log`, journal métier
  `operation_logs`, journal ACL `agent_messages`.
* **Exceptions** : hiérarchie `SmartJobError` (code, message, détails) traduite en réponses JSON
  par des gestionnaires FastAPI centralisés ; `AgentException` côté Java, transmise en `FAILURE`.
* **Sécurité** : jetons `X-SmartJob-Token` (backend) et passerelle JADE, services sur
  `127.0.0.1`, lecture de CV limitée au dossier d'upload, secrets jamais stockés en base,
  `robots.txt` respecté, consentement explicite avant envoi.
