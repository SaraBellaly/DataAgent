"""Étape prepare : extrait les ventes de PostgreSQL, les nettoie et les fige dans data/ml/ventes.parquet.

Le fichier est suivi par DVC (dvc push l'envoie au stockage distant) : l'entraînement se rejoue ensuite sur
n'importe quel poste après dvc pull, sans base de données.
Lancement : python ml/prepare.py   (base démarrée)   — ou   dvc repro prepare
"""
from config import DONNEES, charger_params

from data import lire_base, nettoyer


def main() -> None:
    params = charger_params()
    brut = lire_base()
    df = nettoyer(brut, params["prepare"])
    DONNEES.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(DONNEES, index=False)
    print(f"{len(brut):,} ventes lues, {len(df):,} retenues après nettoyage -> {DONNEES}".replace(",", " "))


if __name__ == "__main__":
    main()
