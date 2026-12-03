"""
Prix des ventes voisines : variable spatiale des modèles de ml/train.py.

Pour un bien, on cherche les ventes d'entraînement les plus proches (même type de bien) et on résume leur
prix au m². À l'entraînement, chaque vente est retirée de ses propres voisins (aucune fuite de la cible) ;
à l'estimation, on interroge les ventes de l'entraînement. Aucun accès à la base : l'objet est sauvegardé
avec le modèle.
"""
import numpy as np
import pandas as pd
from sklearn.neighbors import KDTree

K_PROCHES, K_LARGE = 10, 200
COLONNES = ["voisins_med5", "voisins_med10", "voisins_med50", "voisins_med200", "voisins_p25", "voisins_p75",
            "voisins_pondere", "voisins_dist10_km", "voisins_dist50_km"]


def _km(lat, lon) -> np.ndarray:
    """Projection plane approchée (France métropolitaine et outre-mer : suffisant pour des voisins)."""
    lat = np.asarray(lat, dtype=float)
    return np.column_stack([np.asarray(lon, dtype=float) * 111.32 * np.cos(np.radians(lat)), lat * 110.57])


class VoisinsPrix:
    def fit(self, df: pd.DataFrame) -> "VoisinsPrix":
        self._groupes = {}
        for type_local, g in df.groupby("type_local"):
            self._groupes[type_local] = {
                "arbre": KDTree(_km(g["lat"], g["lon"])), "prix": g["prix_m2"].to_numpy(float),
                "index": g.index.to_numpy(),
            }
        return self

    def transform(self, df: pd.DataFrame, entrainement: bool = False) -> pd.DataFrame:
        """entrainement=True : les lignes de df sont celles du fit ; chacune est écartée de ses voisins."""
        sortie = pd.DataFrame(index=df.index, columns=COLONNES, dtype=float)
        for type_local, g in df.groupby("type_local"):
            grp = self._groupes[type_local]
            k = K_LARGE + (1 if entrainement else 0)
            dist, idx = grp["arbre"].query(_km(g["lat"], g["lon"]), k=min(k, len(grp["prix"])))
            if entrainement:
                position = pd.Series(np.arange(len(grp["index"])), index=grp["index"]).loc[g.index].to_numpy()
                garde = idx != position[:, None]
                garde[~garde.any(axis=1), -1] = False       # soi-même absent de la liste : on retire le dernier
                idx = idx[garde].reshape(len(g), -1)
                dist = dist[garde].reshape(len(g), -1)
            prix = grp["prix"][idx]
            poids = 1.0 / (dist[:, :50] + 0.05)                       # plus proche = plus de poids (0,05 km de plancher)
            valeurs = {
                "voisins_med5": np.median(prix[:, :5], axis=1), "voisins_med10": np.median(prix[:, :K_PROCHES], axis=1),
                "voisins_med50": np.median(prix[:, :50], axis=1), "voisins_med200": np.median(prix, axis=1),
                "voisins_p25": np.percentile(prix[:, :50], 25, axis=1), "voisins_p75": np.percentile(prix[:, :50], 75, axis=1),
                "voisins_pondere": (prix[:, :50] * poids).sum(axis=1) / poids.sum(axis=1),
                "voisins_dist10_km": dist[:, :K_PROCHES].mean(axis=1), "voisins_dist50_km": dist[:, :50].mean(axis=1),
            }
            for nom, v in valeurs.items():
                sortie.loc[g.index, nom] = v
        return sortie


class PrixParM2:
    """Prédit le prix au m² (en logarithme, plus facile à apprendre) et renvoie le prix du bien : prix_m2 × surface."""

    def __init__(self, regresseur):
        self.regresseur = regresseur

    def fit(self, X, prix):
        self.regresseur.fit(X, np.log(np.asarray(prix, float) / X["surface"].to_numpy(float)))
        return self

    def predict(self, X):
        return np.exp(self.regresseur.predict(X)) * X["surface"].to_numpy(float)
