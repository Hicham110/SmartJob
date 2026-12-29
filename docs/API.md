# Référence de l'API SmartJob

Documentation interactive : http://127.0.0.1:8000/docs (générée par FastAPI). Toutes les routes, sauf `/health`, exigent l'en-tête `X-SmartJob-Token`.

Erreurs : corps JSON `{"error": code, "message": texte, "details": {...}}` — 401 jeton invalide, 404 `not_found`, 409 `consent_required` / conflit, 415 `unsupported_format`, 422 `validation_error`, 502 `external_service_error`, 503 `agent_platform_unavailable` / base indisponible.

## Interface — tableau de bord et état

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/dashboard` | Dashboard |
| GET | `/api/status` | Platform Status |
| GET | `/api/history` | History |
| GET | `/api/meta` | Meta |

## CV et profils

| Méthode | Route | Description |
|---|---|---|
| POST | `/api/cv/upload` | Upload Cv |
| GET | `/api/candidates` | List Candidates |
| GET | `/api/candidates/{candidate_id}` | Get Candidate |
| PUT | `/api/candidates/{candidate_id}` | Update Candidate |
| DELETE | `/api/candidates/{candidate_id}` | Delete Candidate |
| GET | `/api/candidates/{candidate_id}/criteria` | Get Criteria |
| PUT | `/api/candidates/{candidate_id}/criteria` | Put Criteria |

## Workflows multi-agents

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/workflows/kinds` | Workflow Kinds |
| POST | `/api/workflows` | Create Workflow |
| GET | `/api/workflows` | List Workflows |
| GET | `/api/workflows/{workflow_id}` | Get Workflow |
| GET | `/api/workflows/latest-search` | Dernière recherche |
| GET | `/api/workflows/{workflow_id}/matches` | Résultats du matching du workflow |
| GET | `/api/agents` | Agents |

## Offres

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/sources` | Sources |
| GET | `/api/jobs` | List Jobs |
| GET | `/api/jobs/{job_id}` | Get Job |
| PATCH | `/api/jobs/{job_id}/favorite` | Set Favorite |

## Matching

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/matches` | List Matches |

## Documents

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/documents` | List Documents |
| GET | `/api/documents/{document_id}` | Get Document |
| PUT | `/api/documents/{document_id}` | Update Document |
| POST | `/api/documents/{document_id}/validate` | Validate Document |
| GET | `/api/documents/{document_id}/download` | Download Document |

## Candidatures

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/applications` | List Apps |
| POST | `/api/applications` | Create App |
| GET | `/api/applications/{application_id}` | Get App |
| POST | `/api/applications/deliver` | Démarrage du dépôt approuvé |
| POST | `/api/applications/{application_id}/handoff` | Préparation du transfert vers le canal de dépôt |
| PATCH | `/api/applications/{application_id}/status` | Change App Status |
| PATCH | `/api/applications/{application_id}/notes` | Update Notes |

## Paramètres

| Méthode | Route | Description |
|---|---|---|
| GET | `/api/settings` | Get App Settings |
| PUT | `/api/settings/{key}` | Put App Settings |

## Interne — services IA (agents)

| Méthode | Route | Description |
|---|---|---|
| POST | `/ai/cv/parse` | Ai Parse Cv |
| POST | `/ai/jobs/search` | Ai Search |
| POST | `/ai/jobs/import` | Ai Import |
| POST | `/ai/match` | Ai Match |
| POST | `/ai/cv/adapt` | Ai Adapt |
| POST | `/ai/letters/generate` | Ai Letter |

## Interne — stockage (StorageAgent)

| Méthode | Route | Description |
|---|---|---|
| POST | `/storage/candidates` | St Save Candidate |
| GET | `/storage/candidates/{candidate_id}` | St Get Candidate |
| POST | `/storage/offers` | St Save Offers |
| POST | `/storage/offers/get` | St Get Offers |
| POST | `/storage/matches` | St Save Matches |
| GET | `/storage/matches/{candidate_id}/{job_id}` | St Get Match |
| POST | `/storage/documents` | St Save Document |
| POST | `/storage/applications/prepare` | St Prepare Applications |
| POST | `/storage/workflows/{workflow_id}` | St Update Workflow |
| POST | `/storage/agent-messages` | St Agent Messages |
| POST | `/storage/logs` | St Log |

## Système

| Méthode | Route | Description |
|---|---|---|
| GET | `/health` | Health |
