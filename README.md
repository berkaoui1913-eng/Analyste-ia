# 📊 Analyste IA — agent d'analyse commerciale, financière et comptable

Un agent IA qui lit tes fichiers (CSV, Excel), **écrit et exécute lui-même le code Python** pour les analyser,
**dessine les courbes et diagrammes**, regarde ses propres graphiques pour vérifier, puis rédige un rapport
avec recommandations.

### ✨ Nouveau : tableau de bord automatique pour n'importe quel fichier

Dépose un fichier CSV ou Excel, **sans clé API** : l'application reconnaît seule le type de données
(ventes, comptabilité, RH, stock, achats, charges, trésorerie), nettoie le fichier (ligne de titre, nombres
« 1 250,500 DT », dates « 31/12/2025 », colonnes vides) et affiche les indicateurs clés, les graphiques
et les alertes adaptés : rupture de stock, comptabilité déséquilibrée, dépendance à un client, doublons…

### 🔮 Prévisions

Dès qu'un fichier contient au moins 6 mois d'historique, le tableau de bord prévoit les 3 à 12 prochains mois
(chiffre d'affaires, achats, charges, trésorerie) avec une **zone probable à 80 %** et une **fiabilité mesurée** :
on prévoit les 3 derniers mois connus sans les regarder, puis on compare avec la réalité. Méthode choisie
automatiquement : Holt amorti, ou Holt-Winters saisonnier dès 24 mois d'historique. Pour la trésorerie,
l'application projette aussi le solde et alerte s'il risque de devenir négatif.

### 📄 Rapport PDF professionnel

Un clic dans le tableau de bord génère un rapport prêt à envoyer à un dirigeant : page de garde, sommaire,
indicateurs clés, points clés, alertes, graphiques, prévisions, recommandations automatiques, et en option
la dernière analyse de l'assistant IA. Une annexe détaille la qualité et la structure des données.

### 🧑‍💼 Analyses métier approfondies

- **RH** : effectif actif, pyramide des âges, ancienneté, turnover, taux d'absentéisme, masse salariale par service,
  écart salarial femmes/hommes à poste égal.
- **Achats** : délai moyen de livraison, taux de retard par fournisseur, concentration des achats (règle des 80/20).
- **Trésorerie** : encaissements et décaissements mensuels, mois en déficit, principaux postes de dépenses.

### 🚀 Essayer en ligne

**👉 [analyste-ia-berkaoui.streamlit.app](https://analyste-ia-berkaoui.streamlit.app)**

- **Sans clé API** : clique sur une carte pour voir une démo complète (analyse commerciale, rentabilité,
  contrôle comptable, diagnostic global), exécutée en direct sur des données d'exemple.
- **Avec une clé Gemini gratuite** ([aistudio.google.com/apikey](https://aistudio.google.com/apikey)) : pose tes
  propres questions et analyse tes fichiers. Utilise une clé gratuite, jamais une clé liée à un moyen de paiement.

## Ce qu'il sait faire

| Axe | Exemples d'analyses |
|---|---|
| **Commercial** | Évolution et saisonnalité du CA, top produits / régions / clients, Pareto 80-20, segmentation RFM, panier moyen, tendances |
| **Financier** | Marges brute / EBITDA / nette, pont de résultat en cascade, seuil de rentabilité, ratios (ROE, liquidité, endettement, BFR, DSO/DPO), VAN / TRI |
| **Comptable** | Équilibre débit / crédit, balance par classe (SYSCOHADA / PCG), pièces déséquilibrées, doublons, montants aberrants, écritures le week-end |
| **Graphiques** | Courbes, barres, camemberts, cascades, Pareto, nuages de points… tout ce que matplotlib sait faire |

## Installation (5 minutes)

```bash
# 1. Python 3.10+ requis
cd analyste-ia
python -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt

# 2. Une clé API, au choix :
#    - Gemini (offre gratuite) : https://aistudio.google.com/apikey
#    - Claude (payant)         : https://console.anthropic.com
#    Tu la colles ensuite dans la barre latérale de l'application.

# 3. Lancer
streamlit run app.py
```

L'interface s'ouvre dans ton navigateur. Des données fictives (`donnees_exemple/`) sont chargées par défaut :
un distributeur avec ses ventes 2025, ses charges mensuelles et ses écritures comptables du 4e trimestre,
avec quelques anomalies cachées que l'agent doit trouver. Pour les régénérer : `python generer_exemples.py`.

## Comment ça marche

```
Question ──► Claude (le cerveau) ──► écrit du code Python ──► executeur.py l'exécute
                ▲                                                   │
                └──── voit la sortie texte + les graphiques ◄───────┘
                         (boucle jusqu'à ~15 étapes)
                                   │
                                   ▼
                     Rapport : Résumé · Analyse · Points d'attention · Recommandations
```

| Fichier | Rôle |
|---|---|
| `app.py` | Interface web Streamlit (chargement des fichiers, chat, affichage des graphiques, export du rapport) |
| `agent.py` | La boucle d'agent et le **prompt système** qui définit l'expertise et la méthode |
| `executeur.py` | Exécute le code de l'agent, capture la sortie et les graphiques |
| `outils_finance.py` | Fonctions métier prêtes à l'emploi (ratios, Pareto, RFM, cascade, contrôles comptables…) |
| `profilage.py` | Reconnaît et nettoie automatiquement n'importe quel fichier |
| `tableau_bord.py` | Construit le tableau de bord adapté au type de données |
| `prevision.py` | Prévisions mensuelles avec zone d'incertitude et test de fiabilité |
| `analyses_metier.py` | Analyses approfondies RH, achats et trésorerie |
| `rapport_pdf.py` | Rapport PDF professionnel (reportlab + graphiques matplotlib) |
| `demo.py` | Mode démo : analyses rejouées sans clé API |
| `generer_exemples.py` | Crée les données d'exemple |

## Personnaliser

- **Ajouter une compétence** : écris une fonction dans `outils_finance.py`, puis cite-la dans `PROMPT_SYSTEME` (`agent.py`).
- **Moteur IA** : choisis « Gemini (gratuit) » ou « Claude » dans la barre latérale (`agent_gemini.py` / `agent.py`).
  Avec l'offre gratuite de Gemini, tes données peuvent servir à Google : évite les données confidentielles.
- **Changer de modèle** : variable `MODELE_CLAUDE` ou champ « Modèle » de l'interface
  (`claude-sonnet-5-5` par défaut ; `claude-opus-5-5` pour des analyses plus poussées, `claude-haiku-5-5` pour économiser).
- **Adapter au métier** : ajoute dans le prompt tes règles (devise, plan comptable, définition d'un « client actif »…).

## ⚠️ Sécurité

`executeur.py` utilise `exec()` : c'est parfait sur ton ordinateur pour tes propres données, mais **ce n'est pas
un bac à sable**. Avant de mettre l'application en ligne pour d'autres utilisateurs, exécute le code dans un
conteneur isolé (Docker, E2B, Modal…).

## Idées pour la suite

1. **Agent critique** : un second agent relit chaque conclusion (biais, corrélation ≠ causalité).
2. **Prévisions** : ajouter des modèles de séries temporelles (Prophet, statsmodels) pour prévoir CA et trésorerie.
3. **Connexion directe** à une base SQL, Google Sheets ou un logiciel comptable.
4. **Rapport PDF / PowerPoint** généré automatiquement avec les graphiques.
5. **Canal WhatsApp** : le dirigeant pose sa question par message vocal et reçoit un graphique.
6. **Veille automatique** : analyse quotidienne et alerte en cas d'anomalie.
