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

## Documentation du projet

- Avant toute modification du pipeline, lire `documentation/ARCHITECTURE.md`, `documentation/CURRENT.md` et `documentation/DECISIONS.md`, ainsi que la spécification correspondant au composant concerné.
- Maintenir cette documentation en français, avec des mots simples et des faits vérifiables. Distinguer clairement l'existant, les travaux en cours et la cible envisagée.
- Après toute évolution importante du pipeline, des données, des modèles, des décisions ou du dashboard, mettre à jour les documents concernés dans le même changement.
- Dans `CURRENT.md`, indiquer la date de l'état décrit. Ne jamais présenter un résultat intermédiaire comme définitif; préciser le périmètre et le dénominateur des métriques.
- Dans `DECISIONS.md`, consigner les choix qui influencent les données, la comparaison des modèles ou l'architecture, avec leur raison et leurs conséquences.
- Avant de créer un commit, examiner `git status` et le diff, vérifier que les secrets, `.env`, résultats locaux et artefacts générés n'y figurent pas, et ne retenir que les fichiers liés au changement.
- Créer des commits petits et cohérents, avec un message descriptif suivant la convention `type: résumé` (par exemple `docs: documente l'architecture`). Ne pas créer de commit sans demande explicite de l'utilisateur.
- Ne pousser aucun changement sans demande explicite de l'utilisateur. Avant un push autorisé, vérifier la branche et le remote visés, l'état du commit et les fichiers inclus. Ne jamais utiliser un push forcé sans autorisation explicite spécifique.

### Consultation et mise à jour de la documentation

- `documentation/ARCHITECTURE.md` décrit le pipeline réellement présent et identifie explicitement les composants encore prévus.
- `documentation/CURRENT.md` est la référence de l'avancement et des métriques les plus récentes; actualiser sa date et ses statuts lorsque le projet avance.
- `documentation/DECISIONS.md` conserve les raisons des choix techniques, métier et fonctionnels; ajouter une décision au lieu de réécrire l'historique sans explication.
- Avant de concevoir ou modifier le tableau de bord, lire `documentation/SPECIFICATIONS/DASHBOARD.md`; la mettre à jour si les exigences ou les définitions d'indicateurs changent.
- Lorsqu'une documentation semble contredire le code ou les données, vérifier l'état réel du dépôt, corriger le document concerné et signaler clairement toute donnée provisoire ou non vérifiée.

## État connu de l’environnement et des données

- Bronze : 5 299 questions uniques collectées et validées.
- Silver : 5 299 questions nettoyées, stockées au format Parquet avec compression ZSTD.
- Le corpus OpenTDB conservé comprend 24 catégories, 4 510 QCM et 789 questions vrai/faux. Le jeton de collecte a été épuisé; les compteurs OpenTDB annoncés avant/après la collecte n'ont pas été archivés, donc ne pas revendiquer l'exhaustivité du catalogue.
- La réponse Silver Gemma 3 (`data/silver/ai_responses.parquet`) est produite localement avec Ollama; les conditions Gemma 3 indiquent que Google ne revendique pas les sorties, sous responsabilité de l'utilisateur. Elle est distribuée avec l'attribution CC BY-SA 4.0 requise pour les questions OpenTDB enregistrées dans les prompts.
- Les cinq Parquet de réponses obtenues via le serveur d'inférence du professeur restent locaux et ignorés par Git : leurs conditions de redistribution ne sont pas établies. Le paquet local `data/local_distribution/silver-reconstruction-v1.zip` les contient pour transfert séparé et reste lui-même ignoré.
- Les seuls fichiers de données autorisés au suivi sont `data/bronze/questions_raw.csv`, `data/silver/questions_clean.parquet` et `data/silver/ai_responses.parquet`. Ne pas ajouter d'exception Git pour les autres réponses, photographies, checkpoints, fichiers de reprise ou bases DuckDB sans vérification des licences et autorisations.
- Ollama 0.40.18 est installé et fonctionnel.
- `gemma3:1b` a été téléchargé et testé avec succès.
- Les modèles Ollama sont stockés dans `/mnt/d/ollama/models`.
- L’installation d’Ollama a été réparée manuellement après l’installation de `zstd`.

> **À ne pas refaire sans demande explicite :** ces étapes d’installation et de réparation sont terminées. Ne pas les recommencer.
