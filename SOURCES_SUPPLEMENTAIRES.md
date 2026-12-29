# SmartJob : sources supplémentaires

| Source | Ce qu’elle ajoute |
| --- | --- |
| [Pôle Digital de l’Agriculture](https://poledigital.ma/recrutements/) | Les sujets des campagnes PFE publiées au Maroc, avec le lien du formulaire officiel. |
| [Inria](https://jobs.inria.fr/public/classic/fr/offres?locale=fr) | Les offres de recherche publiées sur la première page du portail français. Le filtre Stage PFE n’assimile pas tous les stages à un PFE. |
| [Jobicy](https://jobicy.com/jobs-rss-feed) | Les annonces récentes de télétravail avec leur zone d’éligibilité. Source ignorée en recherche strictement Stage / PFE / Alternance. |

Ces trois sources de recherche ne nécessitent pas de clé. Les offres passent par les filtres et la déduplication existants. Le Pôle Digital et Inria ne retiennent que les annonces avec une date limite connue et non passée. Les règles d’accès publiées par les sites sont respectées. Pas de nouvelle fonction de dépôt ou d’envoi.

## Windows
Décompresser le dossier et l’ouvrir dans VS Code. Dans PowerShell, depuis le dossier qui contient `SmartJob-Windows.cmd` :

```powershell
.\SmartJob-Windows.cmd setup
.\SmartJob-Windows.cmd start
```

Pour mettre à jour une installation existante : garder son fichier `.env`, son dossier `data` et son environnement Python, puis ajouter `pole_digital,inria,jobicy` à la ligne `JOB_SOURCES` de ce fichier. Ne pas remplacer les clés par celles du modèle. Redémarrer SmartJob après la modification.

Les tests utilisent des réponses simulées pour vérifier le filtrage, la déduplication, les dates limites, l’inscription dans le moteur et le respect des règles d’accès. Le nombre d’offres en ligne dépend des campagnes, des critères saisis et de la disponibilité des plateformes.
