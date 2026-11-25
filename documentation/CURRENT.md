# État actuel du projet

État relevé le **26 novembre 2026**. Les résultats ci-dessous proviennent des fichiers Silver définitifs et du dernier build Gold. Aucun benchmark ni appel modèle n'a été lancé pendant cette finalisation. Les métriques expérimentales portent sur l'échantillon stratifié de 500 questions; elles ne sont pas les résultats du dataset complet.

## Livraison et reproductibilité

- Le corpus conservé contient **5 299 questions**, **24 catégories**, **4 510 QCM** et **789 vrai/faux**. Le jeton de collecte a été épuisé. Le collecteur imprimait les compteurs OpenTDB au début et à la fin, mais les preuves conservées n'archivent pas ces compteurs historiques; l'exhaustivité du catalogue global n'est donc pas démontrable.
- Un paquet local `data/local_distribution/silver-reconstruction-v1.zip` (2 171 137 octets) et son manifeste SHA-256 couvrent les sept Parquet indispensables (questions + six fichiers de réponses). Le paquet a été vérifié localement, mais il reste ignoré par Git.
- OpenTDB indique CC BY-SA 4.0 pour les données API; l'attribution est conservée. La réponse Gemma 3, générée localement avec Ollama, est distribuée séparément avec cette attribution; Google indique ne pas revendiquer les sorties Gemma 3 et laisse leur usage sous la responsabilité de l'utilisateur. Les termes ou l'autorisation du serveur d'inférence du professeur ne sont pas disponibles : les cinq réponses obtenues via ce serveur restent locales et doivent être transférées séparément.
- Reconstruction isolée validée depuis un clone de travail et le paquet local : photographie des sources, `dbt build` avec modèles expérimentaux activés (**17 modèles, 79 tests réussis**), puis trois analyses sous les identifiants de référence. Le Gold de travail principal n'a pas été modifié par cette validation.
- La Vue d'ensemble fournit aussi une analyse du biais de position. Elle peut être lancée seule avec `streamlit run dashboard/single_page.py`; l'application à six pages reste accessible avec `streamlit run dashboard/app.py`.

## Terminé

- L'accueil du dashboard a été enrichi en grande vue analytique; six pages sont conservées avec une navigation explicite. Les graphiques utilisent Gold, les couleurs sont cohérentes, les filtres et exports CSV sont disponibles. L'import `dashboard.*` résout la racine à partir du fichier de l'application. Les contrôles AppTest de navigation et d'interaction ont réussi; détails dans `documentation/SPECIFICATIONS/DASHBOARD.md`.

- Bronze contient **5 299 questions uniques** et Silver contient les mêmes **5 299 questions nettoyées**, au format Parquet ZSTD.
- Le benchmark `gemma3:1b` est terminé : **5 299/5 299** questions uniques, **2 207** bonnes réponses, accuracy **41,65 %**, format valide **100 %**, latence moyenne **3,50 s**, **0 erreur technique**.
- Le benchmark `Gemma-4-12b` est terminé : **5 299/5 299** questions uniques, **3 771** bonnes réponses, accuracy **71,16 %**, format valide **99,64 %** (**5 280/5 299**), latence moyenne **1,54 s**, **0 erreur technique**. Les **19** réponses hors format sont des réponses évaluées incorrectes, pas des erreurs techniques.
- Les deux benchmarks utilisent le prompt `letter_choice_v1` et couvrent exactement les mêmes **5 299 identifiants**. Les deux ont zéro erreur technique. La baseline moyenne théorique d'une réponse au hasard, calculée selon le nombre de choix par question, vaut **28,72 %**.
- Gold contient **10 598 réponses principales** et **2 000 réponses expérimentales**, soit **12 598 évaluations** dans deux périmètres séparés. Les identifiants sont uniques dans chaque périmètre et il n'y a aucune erreur technique.
- Le manifeste de photographie comprend les **7 Parquet** attendus. Les empreintes SHA-256 et les tailles des sources Silver correspondent aux copies Gold.
- La validation groupée finale, avec les modèles expérimentaux activés, a réussi le **26 novembre 2026** : **17 modèles** et **79 tests**, sans avertissement ni échec. Les **11 modèles historiques et leurs 45 tests** sont conservés, ainsi que les **4 modèles expérimentaux et 23 tests**; les deux nouveaux modèles analytiques et leurs 11 tests ajoutent l'analyse de position.
- Les sept fichiers de photographie ont été vérifiés par SHA-256 avant la reconstruction et correspondaient aux empreintes du manifeste. La reconstruction dbt n'a pas modifié les fichiers Bronze, Silver ni les Parquet de photographie.
- Les quatre stratégies de prompt ont chacune **500 réponses**, sur les mêmes 500 identifiants : `letter_choice_v1`, `few_shot_v1`, `expert_v1` et `structured_json_v1`. Chacune a zéro erreur technique; les 2 000 lignes signalent zéro token de raisonnement et sont admissibles à l'analyse confirmatoire.
- Les analyses statistiques sont enregistrées dans le schéma `statistics` de Gold. Les runs de référence sont `final-complete-v2-20261125`, `prompt-study-500-final-20261125` et le diagnostic JSON `prompt-study-json-diagnostic-v2-20261125`. Des runs antérieurs restent dans les tables append-only; ils ne remplacent pas ces résultats.
- Les résultats des analyses se reproduisent depuis les tables `intermediate` et `experimental_intermediate` : le recalcul en lecture seule du diagnostic reproduit ses **120 mesures et 11 tests** sans différence. Le run JSON demandé est toujours présent et non provisoire.
- L'inventaire des tables, des champs, des indicateurs et des pages est dans `documentation/GOLD_INVENTORY.md`.

## Analyse de position et baseline par dimension

La position a été reconstruite à partir des options consignées dans les prompts. Les **10 598 réponses principales** et **2 000 réponses expérimentales** ont chacune 2 ou 4 choix, avec une unique option correspondant à la réponse attendue. L'ordre reconstruit correspond à `choice_order` pour les **2 000/2 000** réponses expérimentales. `int_answer_position.position_reconstructed` reste vrai pour toutes les lignes.

Les benchmarks principaux partagent le même ordre de choix. Les positions correctes se répartissent ainsi pour chacun des deux modèles : A/1 **1 514**, B/2 **1 509**, C/3 **1 085**, D/4 **1 191** sur 5 299. Le dashboard sépare les QCM et les vrai/faux, compare l'accuracy stricte selon la position, présente les sélections A–D valides et conserve le nombre de réponses invalides à part. Ces résultats sont descriptifs et ne contrôlent pas les différences de difficulté des questions entre groupes.

Dans les marts principaux `mart_category_performance`, `mart_difficulty_performance` et `mart_question_type`, la baseline `random_baseline_accuracy` est calculée comme la moyenne de `1/k` sur les réponses terminées du sous-groupe. `accuracy_minus_random_baseline` fournit l'écart en proportion (à afficher en points de pourcentage). Pour les positions et stratégies expérimentales, `mart_answer_position_performance` expose séparément `raw_accuracy`, `weighted_accuracy`, les baselines brute/pondérée, leurs écarts, les formats invalides et les effectifs.

Les résultats du protocole initial restent inchangés : Gemma 3 **2 207/5 299 (41,65 %)**; Gemma 4 **3 771/5 299 (71,16 %)**, dont **19/5 299** hors format; zéro erreur technique pour les deux. Les quatre stratégies restent chacune sur **500 questions communes**, sans erreur technique. Les scores JSON stricts et diagnostiques, les accuracies brutes et pondérées, et les analyses descriptives et inférentielles demeurent distincts.

## Audit du cahier des charges et limites de livraison

| Nature | Exigence | État observé |
| --- | --- | --- |
| Obligatoire | OpenTDB, Bronze CSV, Silver Parquet et normalisation | 5 299 questions uniques collectées dans le périmètre du projet; CSV brut et Parquet ZSTD nettoyé. Ce chiffre décrit le corpus collecté, pas l'ensemble global et évolutif d'OpenTDB. Attribution CC BY-SA 4.0 inscrite dans le README. |
| Obligatoire | Réponses IA et latence en secondes | `ai_answer`, `ai_correct`, `format_valid` et `response_time_seconds` sont conservés; résultats locaux Ollama et distants LM Studio séparés. |
| Obligatoire | Gold, DuckDB/dbt et indicateurs métiers | 17 modèles, lignage `sources → staging → intermediate → marts`, 79 tests réussis; statistiques append-only conservées dans leur schéma Python séparé. |
| Obligatoire | Dashboard, documentation et reproductibilité | Six pages Streamlit, thème cohérent, lecture seule, filtres/CSV; commandes et limites documentées. Un clone a besoin des Parquet de réponses Silver locaux pour reconstruire les résultats. |
| Fonctionnalité complémentaire | Stratégies de prompt et inférence statistique | 4 stratégies sur 500 questions communes; résultats bruts/pondérés, IC et tests appariés distincts; JSON strict et diagnostic secondaire séparés. |
| Fonctionnalité complémentaire | Baseline aléatoire et biais de position | Baseline 1/k et deltas par dimensions; positions reconstruites pour les 12 598 évaluations; fréquences A–D, mesures QCM/vrai-faux et formats invalides. |
| Fonctionnalité complémentaire | Latences détaillées | Boxplots sur les durées mesurées, extrêmes conservés et échelle logarithmique facultative; infrastructure décrite comme facteur de confusion. |
| Livraison GitHub | Secrets, historique et disponibilité des données | `.env` ignoré et `.env.example` sans secret; réponses d'inférence et Gold locales/ignorées. Le clone seul ne reconstruit pas les métriques : fichiers de résultats Silver requis ou nouvelle inférence avec accès au serveur. Inspection visuelle dans le navigateur à effectuer manuellement. |

La base DuckDB et les cinq Parquet de réponses distantes sont des artefacts locaux et non livrés dans Git. Le Parquet de réponses Gemma 3 local est suivi avec attribution. Le code peut reconstruire Gold sans appel API lorsque les cinq fichiers distants sont présents dans Silver. Sans eux, l'application n'a pas les faits expérimentaux nécessaires et ne doit pas afficher de données substitutives.

## Résultats appariés des modèles

Le test de McNemar exact compare les réponses correctes et incorrectes question par question. Il porte sur **5 298 paires** : une ligne Gemma 4 possède `reasoning_tokens=145` et est exclue du test pour respecter le filtre de raisonnement. Cette même ligne reste incluse dans les métriques descriptives de couverture et d'accuracy sur 5 299 questions. Les désaccords sont de **1 977** questions correctes uniquement pour Gemma 4 et **413** correctes uniquement pour Gemma 3.

- Différence appariée observée Gemma 4 moins Gemma 3 : **+29,52 points**; IC t à 95 % indicatif : **[+27,90; +31,15] points**.
- Rapport des désaccords Gemma 4/Gemma 3 : **4,79**; IC exact à 95 % : **[4,30; 5,34]**.
- McNemar exact : p = **1,13 × 10⁻²⁴³** (p ajustée de Holm identique, une seule comparaison).

L'IC affiché est une mesure indicative de variabilité sous répétition des questions; le jeu de 5 299 questions a été recensé, et non échantillonné aléatoirement.

## Résultats de l'expérience de prompt

L'accuracy brute utilise 500 réponses par stratégie. L'estimation pondérée et son IC à 95 % respectent le plan catégorie × difficulté × type, les poids `N_h/n_h` et la correction de population finie.

| Stratégie | Bonnes réponses / 500 | Accuracy brute | Accuracy pondérée (IC 95 %) | Format valide |
| --- | ---: | ---: | ---: | ---: |
| `letter_choice_v1` | 376 | 75,20 % | 74,72 % [70,70; 78,74] % | 100,00 % |
| `few_shot_v1` | 377 | 75,40 % | 74,44 % [70,51; 78,38] % | 99,80 % |
| `expert_v1` | 374 | 74,80 % | 74,42 % [70,47; 78,37] % | 99,40 % |
| `structured_json_v1` | 204 | 40,80 % | 37,84 % [33,40; 42,27] % | 51,00 % |

La baseline aléatoire pondérée est **28,72 %** pour chaque stratégie. Les quatre stratégies couvrent les mêmes 500 questions. Le test global Q de Cochran non pondéré donne p = **3,03 × 10⁻⁸¹**; l'amplitude pondérée entre la plus haute et la plus basse accuracy vaut **36,88 points**. Les six comparaisons deux à deux utilisent McNemar exact non pondéré et une correction de Holm. Après correction, les comparaisons entre `letter_choice_v1`, `few_shot_v1` et `expert_v1` ne montrent pas de différence statistique; les comparaisons avec `structured_json_v1` restent significatives (p ajustées de Holm < **7,22 × 10⁻³⁹**). Les différences pondérées appariées et leurs IC sont dans `statistics.inferential_tests`.

## Diagnostic des réponses JSON brutes

Le protocole strict exige un objet JSON brut avec une seule clé `answer` et une lettre majuscule proposée. Le score historique reste **204/500 (40,80 %)**, avec **255/500 (51,00 %)** au format attendu et **0 erreur technique**. Les réponses brutes et `ai_correct` n'ont pas été modifiés.

Sur les **245** sorties hors format, `json.loads` ne lit pas le texte brut. Le diagnostic secondaire, conservateur et non officiel, récupère un seul objet JSON contenu dans une clôture Markdown, un objet JSON unique entouré de texte, ou une lettre donnée explicitement après une marque de réponse. Il récupère **165** réponses : **164** objets JSON entourés de Markdown (128 corrects, 36 incorrects) et **1** lettre donnée dans une phrase (correcte). Parmi les 80 autres sorties, **80** sont ininterprétables selon ces règles. Ainsi, **129** réponses correctes non conformes restent des échecs dans le score strict.

| Mesure JSON | Strict initial | Diagnostic secondaire |
| --- | ---: | ---: |
| Bonnes réponses / dénominateur complet | 204/500 (40,80 %) | 333/500 (66,60 %) |
| Accuracy pondérée | 37,84 % [33,40; 42,27] % | 64,60 % [60,60; 68,60] % |
| Réponses interprétables | 255/500 au format strict | 420/500 (strict + récupérées) |
| Accuracy parmi les interprétables | — | 333/420 (79,29 %) |

Les 80 réponses ininterprétables restent incorrectes dans l'accuracy diagnostique sur 500. L'accuracy conditionnelle à 420 réponses interprétables est exposée séparément, car elle est sujette à un biais de sélection. Malgré la récupération, l'accuracy pondérée diagnostique reste **10,12 points** sous le zero-shot; la différence appariée zero-shot moins JSON est **+10,12 points** (IC stratifié à 95 % : **[+6,61; +13,63]**). Le test Q de Cochran diagnostique non pondéré donne p = **2,42 × 10⁻⁹**. Le test de McNemar non pondéré corrigé par Holm est p = **2,20 × 10⁻⁵** pour chacune des trois comparaisons JSON. Ces résultats diagnostiques sont secondaires et exploratoires.

Les raisons observées des échecs stricts sont distinctes :

- **Markdown autour d'un JSON valide** : 164 sorties. Cela explique 164 échecs de format strict, dont 128 réponses correctes récupérables et 36 mauvaises réponses récupérables.
- **Texte explicatif et troncature** : `finish_reason=length` apparaît dans **81/500** sorties JSON, contre 2/500 pour expert, 1/500 pour few-shot et 0/500 pour zero-shot. Parmi les 81, 80 n'ont pas de réponse explicite récupérable; une sortie donne une lettre correcte dans une phrase, mais demeure hors format.
- **Limite de génération** : **82/500** sorties JSON ont `completion_tokens >= max_tokens` (limite configurée : 64). Le signal `finish_reason=length` est de 81; ces deux indicateurs ne sont pas identiques.
- **Lettres** : les 165 lettres récupérées appartiennent aux choix proposés. 36 de ces réponses interprétables choisissent une mauvaise option; aucune lettre hors choix n'a été récupérée. Pour les 80 sorties sans réponse interprétable, la validité de la lettre est indéterminée.
- **Thinking** : les **2 000/2 000** lignes des quatre stratégies rapportent `reasoning_tokens=0`; aucune métadonnée n'est absente ou non nulle. Les textes explicatifs visibles dans certaines réponses JSON sont du contenu ordinaire de la réponse et ne sont pas signalés comme tokens de raisonnement par cette métadonnée.

Les quatre stratégies comptent chacune 500 identifiants uniques; les ensembles d'identifiants et les empreintes d'échantillon sont identiques, et l'ordre des choix est identique question par question. Les métriques diagnostiques, les catégories et les tests appariés sont stockés sous le run `prompt-study-json-diagnostic-v2-20261125` dans `statistics`; ils ne remplacent pas l'évaluation stricte.

## Limites et interprétation

- Les tests de McNemar et Q de Cochran ne pondèrent pas les strates. Leurs p-values sont exploratoires pour ce tirage disproportionné; l'IC stratifié de la différence appariée fournit l'estimation tenant compte du plan.
- La baseline `1/k` est un repère descriptif théorique. Aucun test de significativité contre le hasard n'est calculé.
- L'allocation comporte 141 strates et chaque strate non exhaustive a plusieurs réponses; les strates recensées ont une variance d'échantillonnage nulle. L'IC t stratifié utilise une approximation de Satterthwaite.
- Le diagnostic JSON utilise des règles mécaniques et ne certifie pas l'exactitude d'une interprétation humaine. L'évaluation stricte reste la mesure principale; les scores récupérés sont une analyse secondaire.
- Les latences entre Gemma 3 local et Gemma 4 distant ne mesurent pas uniquement une différence de modèle; réseau, machine, runtime et concurrence diffèrent.
- Les analyses créées pendant la reprise sont append-only. Les runs finaux indiqués ci-dessus sont les versions de référence; les runs antérieurs sont conservés pour l'historique.

## Point manuel restant

- L'interface et les six pages ont passé les contrôles Streamlit en mode fonctionnel; une inspection visuelle finale dans le navigateur WSL reste à faire. Aucun chiffre Gold, aucun benchmark ou appel API n'est requis pour cette revue.
