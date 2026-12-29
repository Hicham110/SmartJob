# Guide de lancement et d'utilisation

## 1. Démarrer

Sous Windows, utiliser `.\SmartJob-Windows.cmd start` depuis PowerShell, après avoir suivi le [guide Windows](INSTALLATION_WINDOWS.md). Les commandes Bash ci-dessous s’appliquent à Linux, macOS et WSL.

```bash
bash scripts/start_all.sh
```

| Service | Adresse | Journal |
|---|---|---|
| Interface Streamlit | http://127.0.0.1:8501 | `logs/ui.out` |
| Backend FastAPI (+ documentation `/docs`) | http://127.0.0.1:8000 | `logs/backend.out`, `logs/backend.log` |
| Plateforme JADE (passerelle) | http://127.0.0.1:8090/health | `logs/jade.out`, `logs/jade-mas-0.log` |

Arrêt : `bash scripts/stop_all.sh`.

### Lancement manuel (trois terminaux)

```bash
bash scripts/start_backend.sh        # 1. API + services IA (doit démarrer en premier)
bash scripts/start_jade.sh           # 2. 9 agents + passerelle   (option --gui : RMA JADE)
bash scripts/start_ui.sh             # 3. interface
```

`scripts/start_jade.sh --gui` ouvre l'interface RMA de JADE : on peut y lancer le **Sniffer**,
sélectionner les agents SmartJob et observer en direct les messages ACL d'un workflow.

## 2. Utilisation pas à pas

1. **Importer un CV** — cliquez sur **Rechercher et préparer mes dossiers**. Les agents enchaînent
   l’analyse, la recherche, le classement, la génération des documents et la préparation du canal.
   Le profil extrait reste consultable sur la page d’import.
2. **Profil & critères** — corriger le profil si nécessaire (nom, titre, résumé, compétences) et
   renseigner les critères : mots-clés, technologies, domaine, pays, villes, entreprises,
   contrats, ancienneté maximale, télétravail, sources.
3. **Recherche d'offres** —
   * *Lancer la recherche* : recherche + matching ;
   * *Lancer le workflow complet* : recherche → matching → CV adaptés et lettres pour les
     `N` meilleures offres au-dessus du score minimal → candidatures préparées ;
   * *Importer une offre depuis son URL*.
   La progression s'affiche étape par étape avec l'agent responsable.
4. **Résultats du matching** — classement, barre de score, compétences manquantes, explication
   détaillée et décomposition du score. Sélectionner des offres pour générer CV et lettres ou les
   sauvegarder dans le suivi.
5. **Détail d'une offre** — description, exigences extraites, radar des composantes du score,
   documents, favoris.
6. **CV adaptés** — générer, consulter les modifications, vérifier le garde-fou, modifier le
   résumé et les puces (nouvelle version), télécharger en PDF/DOCX, valider.
7. **Lettres de motivation** — choisir le ton, la langue, ajouter une motivation personnelle,
   générer, modifier le texte librement (nouvelle version), télécharger, valider.
8. **Mes candidatures** — ouvrez **Relire et postuler**. Vérifiez le CV, la lettre et la destination,
   puis validez. Utilisez le brouillon e-mail avec les PDF ou suivez le lien de candidature.
   Une fois le dépôt effectué, confirmez-le dans le suivi. Les notes et l’historique restent consultables.
9. **Tableau de bord** — indicateurs, statuts, distribution des scores, activité, sources,
   derniers workflows.
10. **Paramètres & agents** — fournisseur LLM, pondérations du matching, sources par défaut ;
    état des 9 agents (requêtes traitées, échecs) et conversation ACL de chaque workflow.

## 3. Démonstration sans Internet

```bash
.venv/bin/python scripts/demo_workflow.py
```

Utilise le CV de démonstration (PDF scanné, lu par OCR) et la source `demo` (offres fictives).
Options : `--cv mon_cv.pdf`, `--sources remotive,themuse`, `--keywords "data scientist,python"`,
`--country France`, `--top-n 5`, `--min-score 55`.

## 4. API

La documentation interactive (Swagger) est disponible sur http://127.0.0.1:8000/docs.
Toutes les routes (sauf `/health`) exigent l'en-tête `X-SmartJob-Token: <BACKEND_API_TOKEN>`.

```bash
TOKEN=change-me
curl -H "X-SmartJob-Token: $TOKEN" -F file=@mon_cv.pdf http://127.0.0.1:8000/api/cv/upload
curl -H "X-SmartJob-Token: $TOKEN" -H 'Content-Type: application/json' \
     -d '{"kind":"full","upload_path":"…","criteria":{"keywords":["data scientist"],"countries":["France"]}}' \
     http://127.0.0.1:8000/api/workflows
curl -H "X-SmartJob-Token: $TOKEN" http://127.0.0.1:8000/api/workflows/<id>
```

## 5. Commandes utiles

| Action | Commande |
|---|---|
| Tous les tests | `bash scripts/run_tests.sh` (`E2E=1` pour le test de bout en bout) |
| Tests JADE seuls | `bash jade-mas/build.sh test` |
| Pages Streamlit (smoke test) | `.venv/bin/python tests/ui/smoke_pages.py <candidate_id>` |
| Réinitialiser la base | `bash scripts/init_db.sh --reset` |
| Régénérer le schéma SQL | `.venv/bin/python database/init_db.py --dump-sql` |
| Régénérer les CV de test | `.venv/bin/python tests/fixtures/make_fixtures.py` |
