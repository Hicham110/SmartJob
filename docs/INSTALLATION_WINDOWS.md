> **Depuis GitHub :** les JAR tiers, le build React et les CV de test générés ne sont pas inclus. Suivre les prérequis du [README principal](../README.md) avant les commandes ci-dessous.

# SmartJob React sur Windows

1. Installez Python 3.12 et le JDK Eclipse Temurin 21 si nécessaire. Si WinGet est disponible, utilisez PowerShell :

   ```powershell
   winget install -e --id Python.Python.3.12
   winget install -e --id EclipseAdoptium.Temurin.21.JDK
   ```

   Fermez puis rouvrez VS Code après l’installation pour actualiser le PATH.
2. Extrayez l’archive. Dans VS Code, ouvrez le dossier **SmartJob** qui contient `SmartJob-Windows.cmd`.
3. Dans **Terminal → Nouveau terminal**, lancez :

   ```powershell
   .\SmartJob-Windows.cmd setup
   if ($LASTEXITCODE -eq 0) {
       .\SmartJob-Windows.cmd start
   }
   ```

4. Lorsque le terminal affiche **SmartJob React est démarré**, ouvrez
   [http://127.0.0.1:8000](http://127.0.0.1:8000).
   Pour un essai, sélectionnez `tests/fixtures/cv_camille_martin.docx`,
   cochez **Essayer avec des offres fictives** et lancez la recherche.

Le lanceur démarre FastAPI, qui héberge React, et les agents JADE.
La base SQLite locale est créée lors du premier setup. Le brouillon de candidature
ou le lien de dépôt est accessible après la validation du dossier.
Laissez le terminal ouvert pendant l’utilisation. **Ctrl+C** arrête les services.
Aux lancements suivants, utilisez uniquement `.\SmartJob-Windows.cmd start`.

Le dossier `interface-react/dist` contient l’interface déjà compilée. Pour modifier le code
de l’interface, installez Node.js compatible avec Vite (20.19+ ou 22.12+), puis reconstruisez :

```powershell
Set-Location .\interface-react
npm.cmd ci
npm.cmd run build
Set-Location ..
```

Relancez SmartJob après la compilation. En cas d’échec du démarrage, consultez
`logs/backend.out` ou `logs/jade.out` selon le service indiqué.


## Sources d’offres

La recherche consulte directement les offres publiques au Maroc de Coface, Inetum,
Digital Virgo et Devoteam via l’API de publication SmartRecruiters. Ce flux
ne demande ni clé API ni compte candidat. Les pages sont configurables dans
`SMARTRECRUITERS_BOARDS`. Les résultats Maroc apparaissent en priorité dans
le classement, avec les autres offres disponibles ensuite.

Remotive, Arbeitnow, The Muse, les fichiers locaux et les pages carrières
configurées sur Greenhouse, Lever et Ashby fournissent aussi des résultats.
Le réglage `JOB_SOURCES` dans `.env` sélectionne les connecteurs.
Si vous avez une liste personnalisée, ajoutez-y `smartrecruiters` et redémarrez.
Le lanceur met à jour l’ancienne liste par défaut à l’installation.

Le panneau **Résultats de la dernière recherche** indique les résultats par
source, les pages consultées et le nombre de dossiers préparés.

### Jooble Maroc et Himalayas

Pour chercher dans le catalogue marocain de Jooble, demandez une clé régionale sur
[Jooble Maroc](https://ma.jooble.org/api/about). Le formulaire demande notamment un site web.
Renseignez `JOOBLE_API_KEY` dans `.env`. La recherche principale active Jooble dès que
la clé est renseignée. Si vous avez configuré une sélection de sources dans les critères
de recherche, ajoutez-y `jooble`. Le rapport affiche les annonces de Jooble Maroc,
avec leur lien et le type de contrat quand il est identifiable. Jooble fournit des extraits
d’annonces. Le filtre Stage PFE exige une indication de fin d’études dans les données reçues.

Himalayas est activé dans la liste par défaut des nouvelles installations. Sur une
installation existante, ajoutez `himalayas` à la fin de votre ligne `JOB_SOURCES`. Le
connecteur interroge les offres à distance accessibles depuis le Maroc. Une
[clé Himalayas](https://himalayas.app/api) peut être renseignée dans `HIMALAYAS_API_KEY`
pour augmenter le quota. Elle est facultative.

Après les modifications de `.env`, redémarrez SmartJob et lancez la recherche avec
**Essayer avec des offres fictives** décoché.

### Type de contrat

Sur la page d’import, choisissez **Type d’offre recherché** avant de lancer le traitement.
**Stage** couvre aussi les stages PFE. **Stage PFE uniquement** exige une indication de fin d’études dans l’annonce.
Le filtre s’applique aux annonces collectées par la recherche automatique.

## Recherche, progression et dépôt

Le parcours principal demande uniquement un CV et, si souhaité, le type d’offre.
Les agents analysent le CV, interrogent les sources, appliquent les filtres et préparent
un dossier par annonce qui atteint le seuil de correspondance. Le rapport d’activité
montre les nombres d’offres reçues, écartées, dédupliquées et retenues par source.
Les annonces au Maroc et les offres à distance explicitement compatibles sont classées
en premier parmi les annonces pertinentes. Les annonces dont la localisation ou les
conditions restent ambiguës sont signalées.

- **Sources sans configuration supplémentaire** : Remotive, Arbeitnow, The Muse,
  pages carrières configurées sur Greenhouse, Lever, Ashby et SmartRecruiters, fichiers locaux.
- **Découverte Web facultative**. Renseignez `BRAVE_SEARCH_API_KEY` et/ou `TAVILY_API_KEY` dans `.env`,
  puis ajoutez `web_search` à votre liste `JOB_SOURCES` et redémarrez. Les deux moteurs travaillent
  en parallèle si les deux clés sont renseignées, avec les connecteurs publics. La recherche emploie plusieurs
  termes du CV et des variantes français et anglais, avec priorité au Maroc. Brave peut lire une page de résultats
  supplémentaire par requête. Tavily utilise jusqu’à cinq requêtes en mode `basic` par lancement.
  Les moteurs repèrent des liens sur les domaines prévus, dont LinkedIn, Indeed, Welcome to the Jungle,
  ReKrute, Emploi.ma et ANAPEC. Le rapport indique les liens repérés, les pages lues et les rapprochements
  avec les annonces officielles. Les clés se configurent une fois et sont utilisées automatiquement ensuite.
- **Lecture de pages carrières** : une fois l’autorisation vérifiée, énumérez les hôtes
  exacts à lire dans `WEB_CAREER_HOSTS`, par exemple `orange.jobs,careers.ocpgroup.ma`.
  Seules les pages accessibles et comportant une annonce structurée `JobPosting` sont
  admises. Chaque hôte reste soumis aux restrictions déclarées et à la disponibilité
  technique de ses pages. Les connecteurs API existants fonctionnent en parallèle.
- **Démo** : cochez **Essayer avec des offres fictives**. Après préparation, ouvrez un dossier, choisissez
  **Passer à la simulation**, puis confirmez. Vous pouvez aussi sélectionner plusieurs dossiers. Un résultat **Dépôt simulé** apparaît sans
  requête de dépôt externe.

### Envoyer après approbation

Dans **Mes candidatures**, cochez les dossiers voulus et ouvrez la sélection. Relisez les
deux PDF et la destination, cochez la confirmation, puis cliquez sur **Valider et postuler**.
L’agent de dépôt JADE exécute la sélection. Les résultats sont rapportés dossier par dossier.

Pour l’e-mail, configurez `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER` et
`SMTP_PASSWORD` dans `.env`. Le mode par défaut est TLS implicite (465), pour STARTTLS
configurez `SMTP_STARTTLS=true` et le port de votre fournisseur. Redémarrez SmartJob.
Le statut **Envoyé** indique l’acceptation par le serveur SMTP.

Pour un formulaire Greenhouse simple, configurez une clé d’envoi remise par l’employeur pour
le board concerné, par exemple `GREENHOUSE_SUBMIT_KEYS={"nom-du-board":"clé-autorisée"}`.
Les formulaires avec questions supplémentaires, déclarations obligatoires ou opérations
manuelles sont remis sous forme d’un lien et de documents à joindre. Les autres plateformes
suivent ce même parcours manuel. Un brouillon e-mail est proposé si SMTP est absent.

En cas de réponse réseau ambiguë, le résultat **Envoi à vérifier** empêche un nouvel envoi
automatique du même dossier. Vérifiez directement la destination ou la boîte d’envoi.

### Comprendre le nombre de résultats

**Mes candidatures** présente les dossiers préparés. Ouvrez **Voir les offres classées**
pour retrouver également les annonces qui n’ont pas atteint le seuil de préparation.
**Résultats de la dernière recherche** indique les résultats par source et le seuil utilisé.
Avec **Voir le travail des agents**, le ManagerAgent apparaît au centre de l’animation
circulaire, et les états des agents suivent les événements JADE.
