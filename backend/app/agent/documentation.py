"""
Mini-RAG sur la documentation du projet : outil chercher_documentation de l'agent.

Questions visées : « comment installer ? », « pourquoi l'agent ne peut-il rien supprimer ? »,
« d'où viennent les données ? », « quelle est la fiabilité de l'estimation ? »… Les réponses viennent des
passages retrouvés, cités avec leur source ; le modèle n'invente pas la documentation.

1. Découpage (chunking) : chaque fichier Markdown est coupé par section (titres #, ##, ###) ; une section
   trop longue est recoupée par paragraphes en morceaux d'environ TAILLE_CIBLE caractères, avec un
   chevauchement (le dernier paragraphe du morceau précédent) pour ne pas couper une idée en deux. Les
   blocs de code restent entiers. Chaque morceau garde son chemin de titres (« INSTALL.md › 6. Démarrage
   › 6.1 Lancer le conteneur »), indexé avec le texte.
2. Représentation : vecteurs TF-IDF (scikit-learn), sans accents ni majuscules, mots et bigrammes. Choix
   mesuré contre les n-grammes de caractères et la combinaison des deux (evaluation/rag_eval.py).
3. Recherche : similarité cosinus entre la question et les morceaux ; les k meilleurs au-dessus d'un seuil
   sont renvoyés au modèle, avec leur source.
L'index est construit une fois, en mémoire (environ 250 morceaux), au premier appel.
"""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from app.ressources import dossier_documentation

# Racine des documents : DOCS_DIR (image Docker), paquet installé, ou dépôt (cf. app/ressources.py)
RACINE = dossier_documentation()
DOCUMENTS = [
    "README.md", "INSTALL.md", "docs/securite.md", "docs/sources.md", "docs/compte-rendu.md",
    "ml/README.md", "backend/README.md", "evaluation/README.md", "Bellaly-Atata_Projet11.md",
]
TAILLE_CIBLE = 900        # caractères par morceau (environ 200 à 250 tokens)
TAILLE_MIN = 80           # un morceau plus court est rattaché au suivant
K_DEFAUT = 3            # réussite@3 de 85 % sur le jeu de référence (evaluation/RESULTATS_RAG.md)
SEUIL_SCORE = 0.08        # en dessous : passage jugé sans rapport avec la question
EXTRAIT_MAX = 1000       # 3 passages tiennent dans la limite d'un résultat d'outil (3 500 caractères)

_TITRE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
_CLOTURE = re.compile(r"^\s*(```|~~~)")


@dataclass(frozen=True)
class Morceau:
    source: str           # fichier relatif à la racine
    titres: tuple[str, ...]
    texte: str

    @property
    def reference(self) -> str:
        return " › ".join((self.source, *self.titres))


def _nettoyer_titre(titre: str) -> str:
    return re.sub(r"\\(.)", r"\1", titre).strip("* ").strip()


def _sections(texte: str) -> list[tuple[tuple[str, ...], str]]:
    """(chemin de titres, contenu) pour chaque section ; les titres dans un bloc de code sont ignorés."""
    sections: list[tuple[tuple[str, ...], list[str]]] = [((), [])]
    pile: list[tuple[int, str]] = []
    dans_code = False
    for ligne in texte.splitlines():
        if _CLOTURE.match(ligne):
            dans_code = not dans_code
        m = None if dans_code else _TITRE.match(ligne)
        if m:
            niveau = len(m.group(1))
            pile = [(n, t) for n, t in pile if n < niveau] + [(niveau, _nettoyer_titre(m.group(2)))]
            sections.append((tuple(t for _, t in pile), []))
        else:
            sections[-1][1].append(ligne)
    return [(titres, "\n".join(lignes).strip()) for titres, lignes in sections if "\n".join(lignes).strip()]


def _paragraphes(texte: str) -> list[str]:
    """Paragraphes séparés par une ligne vide ; un bloc de code reste un seul paragraphe."""
    blocs: list[str] = []
    courant: list[str] = []
    dans_code = False
    for ligne in texte.splitlines():
        if _CLOTURE.match(ligne):
            dans_code = not dans_code
        if not ligne.strip() and not dans_code:
            if courant:
                blocs.append("\n".join(courant))
                courant = []
        else:
            courant.append(ligne)
    if courant:
        blocs.append("\n".join(courant))
    return blocs


def _limiter(para: str, taille: int) -> list[str]:
    """Un paragraphe trop long (grand tableau, long bloc de code) est recoupé ligne par ligne ; la première
    ligne (en-tête du tableau, ouverture du bloc) est répétée pour que chaque partie reste lisible."""
    if len(para) <= taille * 1.5:
        return [para]
    lignes = para.splitlines()
    entete = lignes[0] + "\n" if lignes[0].startswith(("|", "```", "~~~")) else ""
    parties, courant = [], ""
    for ligne in lignes[1:] if entete else lignes:
        if courant and len(courant) + len(ligne) > taille:
            parties.append(entete + courant.rstrip())
            courant = ""
        courant += ligne + "\n"
    if courant.strip():
        parties.append(entete + courant.rstrip())
    return parties


def decouper(texte: str, source: str, taille: int = TAILLE_CIBLE) -> list[Morceau]:
    """Découpe un document Markdown en morceaux d'environ `taille` caractères, section par section."""
    morceaux: list[Morceau] = []
    for titres, contenu in _sections(texte):
        courant: list[str] = []
        for para in (p for bloc in _paragraphes(contenu) for p in _limiter(bloc, taille)):
            if courant and sum(len(p) for p in courant) + len(para) > taille:
                morceaux.append(Morceau(source, titres, "\n\n".join(courant)))
                # Chevauchement : le dernier paragraphe est repris, s'il n'est pas trop long
                courant = [courant[-1]] if len(courant[-1]) < taille // 3 else []
            courant.append(para)
        if courant:
            texte_final = "\n\n".join(courant)
            if len(texte_final) < TAILLE_MIN and morceaux and morceaux[-1].titres == titres:
                morceaux[-1] = Morceau(source, titres, morceaux[-1].texte + "\n\n" + texte_final)
            else:
                morceaux.append(Morceau(source, titres, texte_final))
    return morceaux


# Mots vides français (sans accents : le vectoriseur les retire avant de comparer)
MOTS_VIDES = frozenset([
    "a", "au", "aux", "avec", "ce", "ces", "cet", "cette", "dans", "de", "des", "du", "elle", "en", "est", "et",
    "etre", "eux", "il", "ils", "je", "la", "le", "les", "leur", "leurs", "lui", "ma", "mais", "me", "meme",
    "mes", "moi", "mon", "ne", "nos", "notre", "nous", "on", "ou", "par", "pas", "pour", "qu", "que", "quel",
    "quelle", "quelles", "quels", "qui", "sa", "se", "ses", "si", "son", "sont", "sur", "ta", "te", "tes", "toi",
    "ton", "tu", "un", "une", "vos", "votre", "vous", "y", "d", "l", "s", "n", "c", "j", "m", "t", "qu", "est-ce",
    "comment", "pourquoi", "quoi", "faut", "peut", "faire", "fait", "ete", "sont", "avoir", "a-t-il", "a-t-elle",
    "il-y"
])

MODES = ("mots", "mots_sans_vides", "caracteres", "hybride")


def _vectoriseur(mode: str) -> TfidfVectorizer:
    if mode == "caracteres":
        return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), strip_accents="unicode",
                               lowercase=True, sublinear_tf=True)
    vides = list(MOTS_VIDES) if mode in ("mots_sans_vides", "hybride") else None
    return TfidfVectorizer(analyzer="word", ngram_range=(1, 2), strip_accents="unicode", lowercase=True,
                           sublinear_tf=True, token_pattern=r"(?u)\b\w\w+\b", stop_words=vides)


class Index:
    """mode : mots, mots_sans_vides, caracteres, ou hybride (moyenne des scores mots sans vides + caractères,
    qui retrouve aussi « installer » pour « installation »)."""

    def __init__(self, morceaux: list[Morceau], mode: str = "hybride", titres: bool = True):
        if not morceaux:
            raise ValueError("Aucun document à indexer.")
        if mode not in MODES:
            raise ValueError(f"Mode inconnu : {mode}")
        self.morceaux = morceaux
        # Le chemin de titres est indexé avec le texte : « Sécurité › Rôles » aide à retrouver la section
        textes = [(" ".join(m.titres) + "\n" if titres else "") + m.texte for m in morceaux]
        modes = ("mots_sans_vides", "caracteres") if mode == "hybride" else (mode,)
        self.vectoriseurs = [_vectoriseur(m) for m in modes]
        self.matrices = [v.fit_transform(textes) for v in self.vectoriseurs]

    def scores(self, question: str):
        # Cosinus : les vecteurs TF-IDF sont normés (L2), le produit scalaire suffit
        total = sum(linear_kernel(v.transform([question]), m).ravel()
                    for v, m in zip(self.vectoriseurs, self.matrices, strict=True))
        return total / len(self.vectoriseurs)

    def chercher(self, question: str, k: int = K_DEFAUT, seuil: float = SEUIL_SCORE) -> list[tuple[Morceau, float]]:
        scores = self.scores(question)
        ordre = scores.argsort()[::-1][:k]
        return [(self.morceaux[i], float(scores[i])) for i in ordre if scores[i] >= seuil]


def charger_corpus(racine: Path = RACINE, documents: list[str] = DOCUMENTS) -> list[Morceau]:
    morceaux = []
    for nom in documents:
        chemin = racine / nom
        if chemin.exists():
            morceaux += decouper(chemin.read_text(encoding="utf-8"), nom)
    return morceaux


@lru_cache(maxsize=1)
def index() -> Index:
    return Index(charger_corpus())


def search_documentation(question: str, k: int = K_DEFAUT) -> list[dict[str, Any]]:
    """Outil de l'agent : passages de la documentation les plus proches de la question, avec leur source."""
    question = " ".join(str(question).split())[:500]
    if len(question) < 3:
        return []
    k = max(1, min(int(k or K_DEFAUT), 8))
    return [{"source": m.reference, "score": round(score, 3),
             "extrait": m.texte if len(m.texte) <= EXTRAIT_MAX else m.texte[:EXTRAIT_MAX] + " […]"}
            for m, score in index().chercher(question, k)]
