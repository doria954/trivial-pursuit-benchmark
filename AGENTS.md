# Consignes du projet

## Règles permanentes

- Respecter les exigences académiques du Mastère Big Data & IA.
- Travailler sous Debian WSL avec Python et l’environnement `.venv` existant.
- Respecter l’architecture de données Bronze (CSV), Silver (Parquet) et Gold (DuckDB).
- Utiliser dbt avec le lignage `staging → intermediate → marts`.
- Utiliser Ollama pour l’inférence locale et Streamlit pour la visualisation.
- Tenir compte de la limite de mémoire WSL de 3,7 Gio.
- Préserver les données Bronze et Silver existantes.
- Produire du code simple, modulaire, lisible et reproductible.
- Prévoir la sauvegarde progressive et la reprise après interruption.
- Effectuer uniquement les tests indispensables, sans vérifications redondantes.
- Expliquer les choix techniques en français et avec des mots simples.
- Mettre à jour `README.md` et `requirements.txt` lorsque c’est nécessaire.
- Ne pas installer de dépendances inutiles.
- Ne supprimer aucun fichier et ne télécharger aucun nouveau modèle sans autorisation.
- Préparer le projet pour sa publication sur GitHub.

## État connu de l’environnement et des données

- Bronze : 5 299 questions uniques collectées et validées.
- Silver : 5 299 questions nettoyées, stockées au format Parquet avec compression ZSTD.
- Ollama 0.40.18 est installé et fonctionnel.
- `gemma3:1b` a été téléchargé et testé avec succès.
- Les modèles Ollama sont stockés dans `/mnt/d/ollama/models`.
- L’installation d’Ollama a été réparée manuellement après l’installation de `zstd`.

> **À ne pas refaire sans demande explicite :** ces étapes d’installation et de réparation sont terminées. Ne pas les recommencer.
