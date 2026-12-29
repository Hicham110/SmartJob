# SmartJob sous Windows

Utiliser un dossier neuf pour conserver les données et paramètres de toute installation précédente. Installer Python 3.12 et un JDK 17 ou 21. Depuis le répertoire contenant SmartJob-Windows.cmd, ouvrir PowerShell et lancer les commandes suivantes.

```powershell
.\SmartJob-Windows.cmd setup
.\SmartJob-Windows.cmd start
```

Le lanceur fournit React, FastAPI, JADE et SQLite par défaut. La documentation historique décrit également Streamlit et PostgreSQL. Dans la distribution GitHub, construisez React au préalable (npm ci puis npm run build dans interface-react) et installez les JAR locaux (voir README). La distribution privée contenait déjà le build.

## Démonstration

1. Dans Importer un CV, choisir « Essayer avec des offres fictives » avant de sélectionner le fichier. Le changement de mode recharge la page.
2. Choisir tests/fixtures/cv_camille_martin.pdf et conserver tous les types de contrat. La recherche utilise uniquement la source demo de data/samples. Utiliser un profil fictif et laisser les services LLM externes désactivés.
3. Lancer la préparation et regarder Activité des agents. Le choix des offres dépend du seuil et du profil.
4. Dans Mes candidatures, ouvrir le dossier retenu, relire les deux pièces et vérifier la destination. La case et le bouton de simulation sont distincts. Aucun envoi réel n’est requis. Le mode démo filtre les dossiers, mais partage la base et la liste des profils avec le mode réel. Pour projeter sans données privées, utiliser une installation neuve.
5. Revenir aux offres réelles depuis Importer un CV. Le mode réel reste le mode par défaut.

## Vérifications

Les classes JsonTest et PlatformIntegrationTest ont réussi sous OpenJDK 21 avec JUnit 4.12, soit 9 tests. JADE et le DF fonctionnaient réellement. Le serveur simulait les services Python, la base et les documents. Voir docs/TRACE_JADE.txt pour la conversation du test et non une extraction de Camille. L’identifiant change à chaque exécution.

Le test Node 20+ ci-dessous utilise le bundle fourni et remplace les hooks et les réponses HTTP. Il contrôle le formulaire, les filtres et le consentement. Il ne lance ni navigateur ni dépôt.

```powershell
node tests/demo-components.cjs
```

Le script facultatif tests/demo-ui.cjs nécessite Playwright et son navigateur Chromium. Il utilise des réponses simulées. Il reste à exécuter, tout comme le lancement Windows et les tests Python. Pour le test de bout en bout, démarrer les services dans un environnement de test avec le jeton de test adapté, puis lancer depuis un second terminal :

```powershell
.\.venv\Scripts\python.exe -m pytest tests/e2e/test_full_workflow.py -v
```

Un test ignoré ne valide pas le parcours. Vérifier la disponibilité des agents. Ouvrir ensuite les pièces dans l’interface et vérifier les faits, la mise en page et l’absence de dépôt réel. Aucun test en ligne ni envoi n’a été effectué.
