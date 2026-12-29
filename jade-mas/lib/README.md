# Dépendances Java locales

Les binaires tiers ne sont pas versionnés dans ce dépôt. Placez ici les fichiers suivants issus de leurs distributions officielles :

- `jade-4.6.0.jar` : JADE 4.6.0, obtenu depuis la distribution JADE ou reconstruit depuis le miroir des sources avec `bash scripts/build_jade_from_source.sh` à la racine (voir le script pour la révision exacte).
- `commons-codec-1.3.jar` : Apache Commons Codec 1.3, Maven Central.
- `junit-4.12.jar` et `hamcrest-core-1.3.jar` : pour les tests JUnit.

Si vous avez déjà la distribution privée SmartJob, vous pouvez copier ses quatre JAR dans ce dossier local, sans les pousser sur GitHub. Les scripts de compilation utilisent le classpath `lib/*`. Respectez les licences propres à chaque dépendance.
