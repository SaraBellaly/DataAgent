# Évaluation de la recherche du mini-RAG

Jeu de référence : 20 questions sur le projet (`evaluation/rag_questions.py`), chacune avec les sections de la documentation qui y répondent. Mesure de la **recherche seule** (sans modèle de langage) : réussite@k = une section attendue parmi les k premiers passages ; MRR@5 = moyenne de 1/rang.

| Représentation | Taille des morceaux | Titres indexés | Morceaux | Réussite@1 | Réussite@3 | MRR@5 |
|---|---|---|---|---|---|---|
| mots | 900 | oui | 267 | 45% | 75% | 0.58 |
| mots_sans_vides | 900 | oui | 267 | 55% | 85% | 0.68 |
| caracteres | 900 | oui | 267 | 50% | 80% | 0.64 |
| hybride | 900 | oui | 267 | 50% | 90% | 0.69 |
| hybride | 500 | oui | 418 | 50% | 85% | 0.68 |
| hybride | 1500 | oui | 186 | 60% | 90% | 0.75 |
| hybride | 900 | non | 267 | 30% | 55% | 0.44 |

**Configuration retenue** : hybride, morceaux d'environ 900 caractères, titres indexés (celle de `backend/app/agent/documentation.py`). Des morceaux de 1 500 caractères font un peu mieux au premier rang, mais doublent le texte envoyé au modèle pour chaque question (quota Groq de 8 000 tokens par minute). **Biais** : la configuration est choisie sur ce même jeu de 20 questions, écrit par l'équipe qui connaît la documentation ; les scores sont donc optimistes.

## Questions manquées (hors des 3 premiers)

- **R03** Pourquoi l'agent ne peut-il pas modifier ou supprimer des données de la base ? : rang > 5 ; premier passage : `README.md › Agent de gestion de base de données : marché immobilier français › Vérification`
- **R18** Quelles sont les limites de l'estimation du prix par apprentissage automatique ? : rang 4 ; premier passage : `docs/compte-rendu.md › Compte rendu : agent d'analyse d'une base PostgreSQL du marché immobilier › 1. Problème, périmètre et architecture`
