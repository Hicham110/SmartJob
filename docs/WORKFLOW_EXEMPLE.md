# Exemple de workflow complet (traces réelles)

Exécution de `scripts/demo_workflow.py` avec les services démarrés, sur le CV de démonstration
**scanné** (`tests/fixtures/cv_camille_martin_scan.pdf`, aucune couche texte : lecture par OCR)
et la source `demo` (offres et entreprises **fictives**).

## 1. Déroulement

```text
1. Import du CV : cv_camille_martin_scan.pdf
2. Workflow 29857509f3084c1bb01debfd44f1bfcd transmis au ManagerAgent (JADE)

   ✔ Analyse du CV                      2.3 s  CVAnalysisAgent
   ✔ Recherche des offres               0.1 s  JobSearchAgent
   ✔ Matching & classement              0.1 s  MatchingAgent
   ✔ Adaptation du CV                   0.4 s  CVAdaptationAgent
   ✔ Lettres de motivation              0.3 s  CoverLetterAgent
   ✔ Préparation des candidatures       0.1 s  ApplicationAgent

Statut : succeeded en 4.0 s

Classement des offres :
    94.0  Stage - Ingénieur(e) IA systèmes multi-agents Agentis Lab (démo)
    89.8  Data Scientist NLP (H/F)                      Lexia Analytics (démo)
    77.2  Alternance - Data Engineer                    FluxData (démo)
    70.9  Ingénieur LLM / IA générative (H/F)           Promptera (démo)
    53.8  Data Analyst – Power BI                       RetailNova (démo)
    51.0  Machine Learning Engineer                     Northwind AI (demo)

Candidatures préparées (aucune n'est envoyée sans votre validation) :
   #2 À postuler  Data Scientist NLP (H/F)                      CV #14 · lettre #17
   #1 À postuler  Stage - Ingénieur(e) IA systèmes multi-agents CV #13 · lettre #16
   …
Messages ACL échangés entre agents : 71
```

## 2. Étape par étape

| # | Étape | Agent | Résultat |
|---|---|---|---|
| 1 | Importation | interface → FastAPI | fichier enregistré dans `documents/uploads/` |
| 2 | Analyse du profil | CVAnalysisAgent | méthode `pdf-ocr` ; Camille Martin, 34 compétences techniques, 2 expériences (stage 6 mois, alternance 19 mois), Master en cours (Bac+5), 3 langues, complétude 100 % ; avertissement « texte obtenu par OCR » |
| 3 | Recherche | JobSearchAgent | 10 offres lues, 7 après filtres (mots-clés, France ou télétravail Europe), **1 doublon éliminé**, 6 offres enregistrées |
| 4–5 | Matching et classement | MatchingAgent | 6 scores, classement, explications ; 6 lignes `match_results` |
| — | Décision | ManagerAgent | 3 offres retenues (`top_n=3`, score ≥ 60) |
| 6 | Adaptation du CV | CVAdaptationAgent | 3 CV adaptés (PDF + DOCX), garde-fou validé |
| 7 | Lettres | CoverLetterAgent | 3 lettres (PDF + DOCX), garde-fou validé |
| 8 | Sauvegarde | StorageAgent (à chaque étape) | profil, offres, scores, documents, progression, journal ACL |
| 9 | Suivi | ApplicationAgent puis utilisateur | 3 candidatures « À postuler » ; passage à « Envoyée » uniquement après validation explicite |

## 3. Extrait de la conversation ACL

```text
17:14:28.880 | ManagerAgent    → StorageAgent    | REQUEST | update-workflow
17:14:28.881 | ManagerAgent    → CVAnalysisAgent | REQUEST | analyze-cv
17:14:28.887 | CVAnalysisAgent → ManagerAgent    | AGREE   | analyze-cv
17:14:31.156 | CVAnalysisAgent → StorageAgent    | REQUEST | save-candidate
17:14:31.157 | StorageAgent    → CVAnalysisAgent | AGREE   | save-candidate
17:14:31.166 | StorageAgent    → CVAnalysisAgent | INFORM  | save-candidate
17:14:31.172 | CVAnalysisAgent → ManagerAgent    | INFORM  | analyze-cv
17:14:31.174 | ManagerAgent    → JobSearchAgent  | REQUEST | search-jobs
17:14:31.182 | JobSearchAgent  → ManagerAgent    | AGREE   | search-jobs
17:14:31.276 | JobSearchAgent  → StorageAgent    | REQUEST | save-offers
17:14:31.286 | StorageAgent    → JobSearchAgent  | INFORM  | save-offers
17:14:31.291 | JobSearchAgent  → ManagerAgent    | INFORM  | search-jobs
…
```

L'intégralité est visible dans *Paramètres & agents → Conversation ACL d'un workflow*
(table `agent_messages`), ou en direct avec `scripts/start_jade.sh --gui` puis le Sniffer.

## 4. Explication d'un score (offre n° 2)

```text
90/100 — Excellente compatibilité pour « Data Scientist NLP (H/F) » chez Lexia Analytics (démo).
Points forts : 7/7 compétences requises maîtrisées (Hugging Face, NLP, PostgreSQL, Python, SQL,
Scikit-learn…) ; atouts appréciés : Systèmes multi-agents ; expérience pondérée : 1,8 an(s)
(stages comptés à 50 %) pour 1 demandé(s) ; niveau d'études conforme (Bac+5 demandé) ; langues
demandées maîtrisées (Anglais) ; forte proximité entre le contenu du CV et la description du poste.
Points d'attention : « plus » non couverts : Kubernetes, MLflow.
(Similarité textuelle : TF-IDF 0.68, sémantique 0.82 via tfidf-char.)

Composantes : compétences 90 · texte 75,1 · expérience 100 · formation 100 · langues 100 · préférences 100
```

Offre moins adaptée (n° 6) :

```text
51/100 — Compatibilité moyenne pour « Machine Learning Engineer » chez Northwind AI (demo).
Points forts : 6/10 compétences requises maîtrisées (CI/CD, Docker, Machine Learning, PyTorch,
Python, Scikit-learn) ; langues demandées maîtrisées (Anglais).
Points d'attention : compétences requises absentes du CV : AWS, Kubernetes, MLOps, MLflow ;
« plus » non couverts : Apache Spark, Recommender Systems ; expérience pondérée : 1,8 an(s)
(stages comptés à 50 %) pour 3 demandé(s).
```

## 5. CV adapté (offre n° 2)

* Ordre des sections : Profil → **Formation** → Expériences → Projets → Compétences → Langues…
* Modifications consignées :
  * résumé professionnel réécrit et ciblé sur l'offre ;
  * compétences demandées mises en avant : Hugging Face, NLP, PostgreSQL, Python, SQL,
    Scikit-learn, spaCy, Systèmes multi-agents ;
  * liste de compétences limitée aux 28 plus pertinentes ;
  * formation placée avant les expériences (offre junior / profil en formation).
* Résumé généré (uniquement des faits du CV) :

> Data Scientist junior — NLP & systèmes multi-agents. En cours de formation : Master
> Intelligence Artificielle et Science des Données (Université Claude Bernard Lyon 1). 2,1 ans
> d'expérience, stages et alternance compris. Dernière expérience : Stagiaire Data Scientist chez
> Orange Innovation. Compétences clés en lien avec le poste de Data Scientist NLP (H/F) :
> Hugging Face, NLP, PostgreSQL, Python, SQL, Scikit-learn, spaCy. Qualités : curiosité,
> rigueur, travail en équipe.

## 6. Lettre de motivation (extrait)

> Actuellement en formation (Master Intelligence Artificielle et Science des Données), je vous
> adresse ma candidature au poste de Data Scientist NLP (H/F) au sein de Lexia Analytics. La
> mission consistant à concevoir des modèles de classification et d'extraction d'information sur
> des textes clients a particulièrement retenu mon attention.
>
> En tant que Stagiaire Data Scientist chez Orange Innovation, mes réalisations ont notamment
> porté sur : conception d'un classifieur de tickets clients avec scikit-learn et spaCy (F1 = 0,87) ;
> mise en place d'un pipeline ETL en Python et PostgreSQL pour 2 millions de documents. […]

Pour une offre où des compétences manquent, la lettre l'exprime sans les revendiquer :
« J'ai par ailleurs à cœur de monter en compétence sur AWS et Kubernetes. »

## 7. Suivi de candidature

```text
création → À postuler   (ApplicationAgent — dossier préparé, à relire avant envoi)
À postuler → Envoyée     (utilisateur — validation explicite : documents relus + confirmation)
Envoyée → Entretien      (utilisateur — « Entretien planifié »)
```

Une tentative de passage à « Envoyée » sans confirmation renvoie `409 consent_required` ; un
agent ne peut jamais créer une candidature avec ce statut.
