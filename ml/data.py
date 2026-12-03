"""Jeu d'apprentissage : une ligne par vente d'un seul local (appartement ou maison), lue en lecture seule.

Mêmes règles de base que la vue v_prix_m2_commune : nature « Vente », un seul local, surface > 0.
Les valeurs aberrantes sont écartées pour que l'erreur ne soit pas dominée par des saisies fausses."""
import pandas as pd
import psycopg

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

COLONNES = ["type_local", "valeur", "surface", "pieces", "terrain", "dep", "commune", "lat", "lon", "mois", "lots"]


def lire_base() -> pd.DataFrame:
    """Lecture brute des ventes dans PostgreSQL (rôle lecture seule)."""
    from app.core.config import settings  # import tardif : le nettoyage ci-dessous n'a pas besoin de la base

    with psycopg.connect(settings.conninfo_ro) as conn:
        cur = conn.execute(SQL)
        return pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])


def nettoyer(df: pd.DataFrame, bornes: dict) -> pd.DataFrame:
    """Types, prix au m² et retrait des valeurs aberrantes (bornes de params.yaml, section prepare)."""
    df = df.astype({"valeur": float, "surface": float, "pieces": int, "terrain": float, "lat": float, "lon": float})
    df["prix_m2"] = df["valeur"] / df["surface"]
    ok = (df["prix_m2"].between(bornes["prix_m2_min"], bornes["prix_m2_max"])
          & df["surface"].between(bornes["surface_min"], bornes["surface_max"])
          & (df["pieces"] <= bornes["pieces_max"]))
    return df[ok].reset_index(drop=True)
