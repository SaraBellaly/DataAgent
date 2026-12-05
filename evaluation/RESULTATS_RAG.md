# Évaluation de la recherche du mini-RAG

Jeu de référence : 20 questions sur le projet (`evaluation/rag_questions.py`), chacune avec les sections de la documentation qui y répondent. Mesure de la **recherche seule** (sans modèle de langage) : réussite@k = une section attendue parmi les k premiers passages ; MRR@5 = moyenne de 1/rang.

| Représentation | Taille des morceaux | Titres indexés | Morceaux | Réussite@1 | Réussite@3 | MRR@5 |
|---|---|---|---|---|---|---|
| mots | 900 | oui | 279 | 40% | 70% | 0.54 |
| mots_sans_vides | 900 | oui | 279 | 55% | 80% | 0.67 |
| caracteres | 900 | oui | 279 | 50% | 80% | 0.64 |
| hybride | 900 | oui | 279 | 60% | 85% | 0.73 |
| hybride | 500 | oui | 437 | 50% | 80% | 0.65 |
| hybride | 1500 | oui | 191 | 65% | 90% | 0.76 |
| hybride | 900 | non | 279 | 30% | 55% | 0.45 |

**Configuration retenue** : hybride, morceaux d'environ 900 caractères, titres indexés (celle de `backend/app/agent/documentation.py`). Des morceaux de 1 500 caractères font un peu mieux au premier rang, mais doublent le texte envoyé au modèle pour chaque question (quota Groq de 8 000 tokens par minute). **Biais** : la configuration est choisie sur ce même jeu de 20 questions, écrit par l'équipe qui connaît la documentation ; les scores sont donc optimistes.

## Questions manquées (hors des 3 premiers)

- **R01** Comment installer le projet en une seule commande ? : rang 4 ; premier passage : `INSTALL.md › Guide d'installation pour l'évaluation`
- **R03** Pourquoi l'agent ne peut-il pas modifier ou supprimer des données de la base ? : rang > 5 ; premier passage : `docs/compte-rendu.md › Compte rendu : agent d'analyse d'une base PostgreSQL du marché immobilier › 3. Résultats mesurés › 3.3 Mini-RAG : recherche dans la documentation (extension)`
- **R18** Quelles sont les limites de l'estimation du prix par apprentissage automatique ? : rang 5 ; premier passage : `README.md › Agent de gestion de base de données : marché immobilier français`
