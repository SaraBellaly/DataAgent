"""Jeu d'apprentissage : une ligne par vente d'un seul local (appartement ou maison), lue en lecture seule.

Mêmes règles de base que la vue v_prix_m2_commune : nature « Vente », un seul local, surface > 0.
Les valeurs aberrantes sont écartées pour que l'erreur ne soit pas dominée par des saisies fausses."""
import sys
from pathlib import Path

import pandas as pd
import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import settings  # noqa: E402

SQL = """
WITH m AS (
    SELECT id_mutation,
           count(*) FILTER (WHERE type_local IS NOT NULL)                         AS nb_locaux,
           max(type_local) FILTER (WHERE type_local IN ('Appartement', 'Maison')) AS type_local,
           max(valeur_fonciere)                AS valeur,
           max(surface_reelle_bati)            AS surface,
           max(nombre_pieces_principales)      AS pieces,
           coalesce(max(surface_terrain), 0)   AS terrain,
           max(code_departement)               AS dep,
           max(code_commune)                   AS commune,
           max(latitude)                       AS lat,
           max(longitude)                      AS lon,
           extract(month FROM max(date_mutation))::int AS mois,
           max(nombre_lots)                    AS lots
    FROM immo.dvf_mutations
    WHERE nature_mutation = 'Vente'
    GROUP BY id_mutation
)
SELECT type_local, valeur, surface, pieces, terrain, dep, commune, lat, lon, mois, lots
FROM m
WHERE nb_locaux = 1 AND type_local IS NOT NULL
  AND valeur > 0 AND surface > 0 AND pieces > 0 AND lat IS NOT NULL AND lon IS NOT NULL
"""

# Bornes de nettoyage (mêmes ordres de grandeur que les règles de la vue matérialisée)
PRIX_M2_MIN, PRIX_M2_MAX = 500, 30_000
SURFACE_MIN, SURFACE_MAX = 9, 500
PIECES_MAX = 12


def charger() -> pd.DataFrame:
    with psycopg.connect(settings.conninfo_ro) as conn:
        cur = conn.execute(SQL)
        df = pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
    df = df.astype({"valeur": float, "surface": float, "pieces": int, "terrain": float})
    df["prix_m2"] = df["valeur"] / df["surface"]
    ok = (df["prix_m2"].between(PRIX_M2_MIN, PRIX_M2_MAX) & df["surface"].between(SURFACE_MIN, SURFACE_MAX)
          & (df["pieces"] <= PIECES_MAX))
    return df[ok].reset_index(drop=True)
