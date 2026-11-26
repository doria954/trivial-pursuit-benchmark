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

- Conserver comme documents de référence à la racine `AGENTS.md` et `README.md`; conserver dans `documentation/` `ARCHITECTURE.md`, `CURRENT.md`, `DECISIONS.md` et `SPECIFICATIONS/DASHBOARD.md`. Ne pas créer de `SPEC.md` ni de document d'inventaire séparé.
- Respecter les responsabilités documentaires : `AGENTS.md` décrit le projet et ses règles; `ARCHITECTURE.md` l'architecture et les décisions techniques; `CURRENT.md` l'avancement et les travaux en cours; `DECISIONS.md` les décisions métier et fonctionnelles; `SPECIFICATIONS/DASHBOARD.md` le dashboard; `README.md` le guide utilisateur.
- Intégrer dans `ARCHITECTURE.md` les informations d'inventaire des tables Gold nécessaires à la compréhension du pipeline et du dashboard; éviter les répétitions entre documents.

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

## Organisation générale

- Bronze conserve les CSV bruts, Silver les données préparées en Parquet et Gold les analyses DuckDB.
- dbt transforme Gold avec le lignage `staging → intermediate → marts`; Streamlit lit Gold en lecture seule.
- Ollama sert aux inférences locales. Ne pas réinstaller ou réparer l'environnement Ollama, ni télécharger de modèle, sans demande explicite.
- L'état réel, les métriques, les volumes, les travaux en cours et les chemins locaux de transfert sont documentés dans `documentation/CURRENT.md` et `documentation/ARCHITECTURE.md`, pas maintenus comme inventaire courant dans ce fichier.
- Seul `data/bronze/questions_raw.csv` est autorisé au suivi parmi les fichiers de données. Ne pas ajouter d'exception Git pour les réponses, l'OBT, les archives, les checkpoints, les fichiers de reprise ou les bases DuckDB sans vérification des licences et autorisations.
