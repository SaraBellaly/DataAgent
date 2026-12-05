"""Erreur d'outil commune aux outils de l'agent (sans dépendance à la base : utilisable hors ligne)."""


class ToolError(Exception):
    """Erreur d'outil présentable au modèle et à l'utilisateur (aucun détail interne)."""
