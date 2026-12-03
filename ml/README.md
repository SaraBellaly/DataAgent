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
- Un fichier joblib dépend de la version de scikit-learn qui l'a écrit : `scikit-learn==1.5.2` est figé,
  et l'outil refuse de charger un modèle écrit avec une autre version.

## Utilisation
```powershell
backend\.venv\Scripts\python ml\train.py        # base démarrée ; réécrit ml/models/
backend\.venv\Scripts\python -m pytest backend\tests\test_estimation.py
```
Dans l'application, l'agent appelle l'outil `estimer_bien` (`backend/app/agent/estimation.py`).
