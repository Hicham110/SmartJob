> **Depuis GitHub :** les JAR tiers, le build React et les CV de test générés ne sont pas inclus. Suivre les prérequis du [README principal](../README.md) avant les commandes ci-dessous.

# Guide d'installation

## 1. Prérequis

| Composant | Version | Vérification |
|---|---|---|
| Python | 3.10 à 3.13 | `python3 --version` |
| JDK | 17 ou plus (testé avec 21) | `javac -version` |
| PostgreSQL | 13 ou plus (testé avec 16) | `psql --version` |
| Tesseract + langue française | 4 ou 5 (optionnel, OCR des PDF scannés) | `tesseract --list-langs` |
| Git, curl | — | — |

Installation des prérequis :

* **Ubuntu / Debian**
  ```bash
  sudo apt install python3 python3-venv openjdk-21-jdk postgresql tesseract-ocr tesseract-ocr-fra curl
  ```
* **macOS (Homebrew)**
  ```bash
  brew install python openjdk@21 postgresql@16 tesseract tesseract-lang
  brew services start postgresql@16
  ```
* **Windows** : suivre le [guide Windows natif](INSTALLATION_WINDOWS.md) pour le lanceur Windows et la base SQLite locale. WSL2 reste compatible avec les scripts Bash ci-dessous.

Maven n'est **pas** nécessaire : `jade-mas/build.sh` compile avec le seul JDK. Un `pom.xml` est
fourni pour ceux qui préfèrent Maven ou un IDE.

## 2. Installation automatique

```bash
cd SmartJob
bash scripts/setup.sh
```

Le script :
1. crée l'environnement virtuel `.venv` et installe `requirements.txt` ;
2. installe les modèles spaCy `fr_core_news_sm` et `en_core_web_sm` ;
3. copie `.env.example` vers `.env` s'il n'existe pas ;
4. compile le système multi-agents (`jade-mas/build/smartjob-mas.jar`).

Options : `WITH_OPTIONAL=1 bash scripts/setup.sh` installe aussi Sentence Transformers (embeddings,
≈ 1 Go) et Playwright (pages d'offres dynamiques).

## 3. Base de données

```bash
bash scripts/init_db.sh          # rôle smartjob, bases smartjob et smartjob_test, tables
bash scripts/init_db.sh --reset  # recrée les tables (efface les données)
```

Sans droits d'administration automatiques (macOS, base distante…), créer le rôle à la main :

```sql
CREATE USER smartjob WITH PASSWORD 'smartjob' CREATEDB;
CREATE DATABASE smartjob OWNER smartjob;
CREATE DATABASE smartjob_test OWNER smartjob;
```

puis `.venv/bin/python database/init_db.py`. Le schéma SQL de référence est dans
`database/sql/schema.sql`. Adapter `DATABASE_URL` dans `.env` si l'hôte, le port ou le mot de
passe diffèrent.

## 4. Configuration (`.env`)

Valeurs minimales à vérifier :

```dotenv
DATABASE_URL=postgresql+psycopg2://smartjob:smartjob@localhost:5432/smartjob
BACKEND_API_TOKEN=une-valeur-secrète
JADE_GATEWAY_TOKEN=une-autre-valeur-secrète
JOB_SOURCES=remotive,arbeitnow,themuse,local
LLM_PROVIDER=template
```

### LLM (optionnel)

| Fournisseur | Variables |
|---|---|
| Anthropic | `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=…` (modèle par défaut `claude-sonnet-5-5`, modifiable par `LLM_MODEL`) |
| OpenAI ou serveur compatible (Azure, vLLM, LM Studio) | `LLM_PROVIDER=openai`, `OPENAI_API_KEY=…`, `OPENAI_BASE_URL=…` |
| Mistral | `LLM_PROVIDER=mistral`, `MISTRAL_API_KEY=…` |
| Ollama (local, gratuit) | `LLM_PROVIDER=ollama`, `OLLAMA_BASE_URL=http://localhost:11434`, `LLM_MODEL=llama3.1` |

Le fournisseur peut aussi être choisi dans *Paramètres* ; la clé doit être présente dans `.env`.

### Sources d'offres

| Source | Accès |
|---|---|
| `remotive`, `arbeitnow`, `themuse` | APIs publiques, sans clé |
| `adzuna` | inscription gratuite sur https://developer.adzuna.com/ → `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` |
| `france_travail` | inscription sur https://francetravail.io/, application avec l'API « Offres d'emploi v2 » → `FRANCE_TRAVAIL_CLIENT_ID`, `FRANCE_TRAVAIL_CLIENT_SECRET` |
| `local` | fichiers JSON/CSV déposés dans `data/jobs/` (colonnes : title, company, description, location, city, country, contract_type, remote, url, salary, published_at) |
| `demo` | offres fictives de démonstration (`data/samples/demo_jobs.json`) |

## 5. JADE 4.6.0

`jade-mas/lib/jade-4.6.0.jar` est fourni. Pour le reconstruire depuis les sources officielles :

```bash
bash scripts/build_jade_from_source.sh
```

ou le remplacer par le `jade.jar` de la distribution officielle 4.6.0 (https://jade.tilab.com),
renommé `jade-4.6.0.jar`.

## 6. Vérification

```bash
bash scripts/run_tests.sh
```

Résultat attendu : `58 passed` (Python : 47 unitaires + 11 d'intégration) puis `OK (9 tests)` (JADE). Voir ensuite le
[guide de lancement](LANCEMENT.md).

## 7. Dépannage

| Symptôme | Solution |
|---|---|
| `password authentication failed for user "smartjob"` | vérifier `DATABASE_URL` et le rôle PostgreSQL |
| `Modèle spaCy … introuvable` | `.venv/bin/python -m spacy download fr_core_news_sm` |
| OCR indisponible dans *Paramètres* | installer `tesseract-ocr` et `tesseract-ocr-fra` |
| `Impossible de démarrer le conteneur principal JADE` | port 1099 occupé : `JADE_PORT=1199` dans `.env` ou `scripts/start_jade.sh --port 1199` |
| « Plateforme JADE hors ligne » dans l'interface | `bash scripts/start_jade.sh` ; vérifier que `JADE_GATEWAY_TOKEN` est identique pour tous les services |
| Une source d'offres affiche une erreur | accès Internet, quotas de l'API ou identifiants ; les autres sources continuent de fonctionner |
