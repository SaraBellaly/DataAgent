# Modèles de machine learning

Deux modèles entraînés sur les ventes DVF 2025 (309 804 ventes d'un seul local, appartement ou maison,
après nettoyage : prix de 500 à 30 000 €/m², surface de 9 à 500 m², 12 pièces au plus).

| | A. Régression | B. Classification |
|---|---|---|
| Question | Combien vaut ce bien ? | Ce bien est-il abordable, moyen ou cher (au m²) ? |
| Cible | `valeur_fonciere` (en €, apprise en logarithme) | tercile du prix au m² (seuils : 1 905 et 3 107 €/m², calculés sur l'entraînement) |
| Variables | type, département, surface, pièces, terrain, latitude, longitude, **prix des ventes voisines** (médiane des 10 et des 50 plus proches, quartiles, distance) | les mêmes |
| Modèle retenu | HistGradientBoosting réglé | HistGradientBoosting réglé |

La variable « voisins » résume le prix au m² des ventes d'entraînement les plus proches (même type de bien). À
l'entraînement, chaque vente est retirée de ses propres voisins : sa cible n'entre jamais dans ses variables.
Les réglages (4 combinaisons) sont choisis sur 15 % de l'entraînement, sans toucher au jeu de test.

## Résultats (20 % des ventes, jamais vues à l'entraînement ; graine 42)

**A. Régression**

| Modèle | MAE | Erreur médiane | R² |
|---|---|---|---|
| Référence (prix médian) | 110 900 € | 40,7 % | -0,047 |
| Ridge (linéaire) | 64 852 € | 22,5 % | 0,408 |
| Première version (sans voisins, sans réglage) | 56 845 € | 19,6 % | 0,651 |
| Deuxième version (voisins 10 et 50, réglage) | 50 421 € | 17,4 % | 0,744 |
| **Version finale, coordonnées exactes** | **49 784 €** | **17,1 %** | **0,75** |
| **Version finale, bien au centre de sa commune (outil de l'agent)** | 53 669 € | **18,6 %** | **0,713** |

**B. Classification**

| Modèle | Exactitude | F1 macro |
|---|---|---|
| Référence (classe majoritaire) | 0,332 | 0,166 |
| Régression logistique | 0,711 | 0,711 |
| Première version (sans voisins, sans réglage) | 0,714 | 0,713 |
| Deuxième version (voisins 10 et 50, réglage) | 0,730 | 0,730 |
| **Version finale, coordonnées exactes** | **0,733** | **0,733** |
| **Version finale, bien au centre de sa commune (outil de l'agent)** | **0,714** | **0,714** |

Version finale : voisins à 5, 10, 50 et 200 (médianes, quartiles, moyenne pondérée par la distance), mois et
nombre de lots de la vente, et prédiction du prix au m² multipliée par la surface (variante retenue car meilleure
sur la validation). Les gains sont faibles par rapport à la deuxième version : le plafond vient des données.

Les erreurs de classification sont presque toutes entre niveaux voisins : 98,2 % des biens sont classés dans
le bon niveau ou dans un niveau adjacent, et seulement 1 112 biens sur 61 961 (1,8 %) passent d'« abordable »
à « cher » ou l'inverse. Détail et matrices de confusion : `models/metrics.json`.

## Limites à connaître
- Une seule année (2025) : le modèle estime le prix d'un bien, il ne prévoit pas son évolution.
- L'état du bien, l'étage, la rue et l'année de construction ne sont pas dans DVF : l'erreur médiane
  reste d'environ 17 à 19 %.
- Dans l'agent, le bien est placé au centre des ventes de sa commune (latitude et longitude médianes).
- Le découpage train/test est fait avant le calcul des seuils des niveaux (pas de fuite de données).
- Le registre MLflow (`mlflow.db`, `mlartifacts/`) est local à chaque poste : il n'est pas versionné. Le
  champion servi, lui, est dans Git (`ml/models/`) avec `champion.json` qui renvoie au run d'origine.
- Un fichier joblib dépend de la version de scikit-learn qui l'a écrit : `scikit-learn==1.5.2` est figé,
  et l'outil refuse de charger un modèle écrit avec une autre version.

## Cycle MLOps : Git, DVC, MLflow

Un cycle reproductible et traçable, du premier essai au modèle servi :
**Git** versionne le code et la configuration, **DVC** les données et le pipeline, **MLflow** les essais et
le registre des modèles.

```
data/raw/dvf_2025.csv ──(scripts/load.ps1)──> PostgreSQL
        │ suivi DVC (.dvc)
        ▼
 prepare ──> data/ml/ventes.parquet         (DVC : cache + stockage distant)
        ▼
 train   ──> ml/models/candidat/            (DVC) + run MLflow : paramètres, métriques, modèles
        ▼
 promote ──> seuils + comparaison au champion ──> registre MLflow, alias « champion »
        │                                     └─> ml/models/*.joblib (Git) lus par l'agent
        ▼
 predict ──> models:/dataagent-prix@champion  ──> ml/rapports/prediction_exemple.json
```

| Fichier | Rôle |
|---|---|
| `params.yaml` | tous les paramètres : graine, nettoyage, grille de réglages, seuils de promotion, noms MLflow |
| `dvc.yaml` / `dvc.lock` | étapes, dépendances et sorties ; `dvc.lock` fige l'état exact (empreintes) |
| `data/raw/*.dvc` | petits fichiers de suivi des données brutes (la donnée est dans le cache DVC) |
| `MLproject`, `python_env.yaml` | point d'entrée MLflow Projects (`mlflow run`) |
| `ml/models/champion.json` | run et versions du registre actuellement en service |
| `ml/rapports/promotion.json` | dernière décision de promotion et ses raisons |

**Abstention** (`ml/abstention.py`, étape DVC `abstention`) : seuil de confiance du niveau de prix, réglé sur une
moitié des ventes de test (plus petit seuil atteignant une exactitude de 0,80) et mesuré sur l'autre moitié.
Seuil retenu **0,70** : 60 % des biens décidés, exactitude 0,823 contre 0,713 sans seuil, erreurs abordable ↔ cher
1,43 % contre 2,08 %. Courbe complète : `ml/rapports/abstention.json`.

**Classifieur des questions** (`ml/train_questions.py`, étape DVC `train_questions`) : 3e modèle, 8 catégories,
jeu étiqueté `ml/questions/jeu_questions.tsv` (319 questions). Run MLflow et registre `dataagent-questions`
(alias `champion`) si F1 macro ≥ 0,80 et aucune question légitime bloquée. Rapport : `ml/rapports/questions.json`.

**Règles de promotion** (`params.yaml`, section `promote`) : R² ≥ 0,70, erreur médiane ≤ 20 % et F1 macro
≥ 0,70, mesurés avec le bien au centre de sa commune (cas réel de l'agent), et pas moins bon que le champion
en place (tolérance 0,005). Sinon le champion reste en service et la raison est écrite dans
`ml/rapports/promotion.json`.

**Choix : l'agent lit les fichiers exportés, pas le registre.** L'image Docker de l'application n'embarque
pas MLflow (plusieurs centaines de Mo) et démarre sans serveur de suivi : `promote` copie les fichiers du
champion dans `ml/models/`. Le chargement par alias (`models:/…@champion`) est fait par `ml/predict.py`.
Alternative écartée : charger `models:/dataagent-prix@champion` dans l'API, qui imposerait un serveur MLflow
joignable depuis le conteneur.

## Utilisation
```powershell
# Environnement du cycle ML (séparé de l'application)
python -m venv ml\.venv ; ml\.venv\Scripts\Activate.ps1
pip install -r ml
equirements.txt

# Données : récupérer les données brutes depuis le stockage DVC (ou les télécharger, cf. INSTALL.md)
dvc pull

# Rejouer le pipeline (seules les étapes touchées sont relancées ; prepare exige la base démarrée)
dvc repro
dvc metrics show                  # métriques du champion
dvc exp run -S train.test_size=0.25   # essai avec un autre paramètre, sans toucher params.yaml
dvc exp show                      # comparaison des essais
dvc push                          # partager données et modèles candidats

# Suivi des essais et registre
mlflow ui --backend-store-uri sqlite:///mlflow.db     # http://127.0.0.1:5000
python ml\predict.py                                   # charge le champion par son alias et estime 4 biens
mlflow run . -e cycle --env-manager local              # MLflow Projects : train, promote, predict

# Tests du cycle (données synthétiques, registre temporaire : sans base ni données réelles)
cd ml ; pytest
```
Stockage DVC : `../dvc-stockage-dataagent` (dossier voisin du dépôt). Pour le partager entre membres,
remplacer l'URL par un stockage commun : `dvc remote modify stockage url <chemin réseau, s3://…, gdrive://…>`.

Dans l'application, l'agent appelle l'outil `estimer_bien` (`backend/app/agent/estimation.py`).
