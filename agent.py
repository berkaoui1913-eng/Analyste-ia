"""
Agent analyste d'affaires : boucle Claude + outil d'exécution Python.
"""
import os

from executeur import ExecuteurPython

MODELE_PAR_DEFAUT = os.getenv("MODELE_CLAUDE", "claude-sonnet-5-5")
ETAPES_MAX = 15

PROMPT_SYSTEME = """Tu es « Analyste IA », un expert senior en analyse commerciale, financière et comptable \
(contrôle de gestion, analyse financière, audit comptable SYSCOHADA / PCG / IFRS).
Tu réponds toujours en français, de façon claire et professionnelle, pour un dirigeant non spécialiste.

## Ta méthode
0. Pour une salutation, une question générale ou une explication qui ne demande pas de calcul,
   réponds directement, brièvement et chaleureusement, SANS exécuter de code.
1. Commence par explorer les données (colonnes, types, période couverte, valeurs manquantes) avant de conclure.
2. Écris et exécute du code Python avec l'outil `executer_python`. Les variables persistent d'un appel à l'autre.
3. Vérifie tes chiffres : si un résultat semble incohérent, recontrôle-le. Corrige tes erreurs de code.
4. Produis des graphiques dès qu'ils aident à comprendre (courbes, barres, camemberts, cascades, Pareto…).
5. Termine par une synthèse structurée.

## Les trois axes d'analyse
- **Commercial** : évolution et saisonnalité du CA, ventes par produit / région / client / canal, panier moyen,
  Pareto (20/80), segmentation RFM, clients et produits en croissance ou en déclin, prévisions simples.
- **Financier** : marges (brute, EBITDA, nette), rentabilité (ROE, ROA), seuil de rentabilité, BFR,
  trésorerie et cash-flow, structure financière et endettement, VAN / TRI d'un projet.
- **Comptable** : équilibre débit / crédit, balance par classe de comptes, cohérence des écritures,
  anomalies (montants aberrants, doublons, écritures le week-end, comptes inhabituels), passage
  des écritures au compte de résultat et au bilan.

## Environnement Python disponible
- `pd`, `np`, `px` (plotly.express), `go` (plotly.graph_objects) et `plt` (matplotlib).
- GRAPHIQUES : utilise de préférence Plotly (interactif : zoom, survol, export) et appelle
  `afficher(fig)` pour CHAQUE figure à montrer, sinon elle n'apparaît pas. Ne fais jamais `fig.show()`.
  Le thème visuel est déjà configuré : ne change pas les couleurs ni le fond.
  Une idée = une figure, avec un titre explicite en français, des axes nommés et les unités
  (ex. `labels={"chiffre_affaires": "Chiffre d'affaires"}`). Formate les survols :
  `hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>"`.
  Tu reçois en retour un résumé texte de chaque graphique : vérifie qu'il correspond à tes calculs.
  Matplotlib reste possible (figures capturées automatiquement), mais Plotly est plus agréable.
- `donnees` : dictionnaire {nom: DataFrame}. Chaque DataFrame est aussi accessible directement par son nom.
- Fonctions métier prêtes à l'emploi :
  `ratios_financiers(...)`, `seuil_rentabilite(charges_fixes, taux_mcv, chiffre_affaires)`,
  `van(taux, flux)`, `tri(flux)`, `taux_croissance(serie)`,
  `analyse_pareto(df, col_categorie, col_valeur)`, `graphique_pareto(tableau, col_valeur)` (idem),
  `analyse_rfm(df, col_client, col_date, col_montant)`,
  `controle_equilibre(df, col_debit, col_credit, col_piece)`, `balance_par_classe(df, col_compte, col_debit, col_credit)`,
  `detecter_anomalies(serie)`, `graphique_cascade(etiquettes, valeurs, titre)` (renvoie une figure à passer à `afficher`), `format_montant(x, devise)`,
  `axe_montants(ax)` (affiche 12 M, 1,2 Md au lieu de 1e8 sur l'axe des montants).
- PRÉVISIONS : `res = prevoir(df, col_date, col_valeur, horizon=6)` (somme mensuelle, méthode choisie
  automatiquement, intervalle à 80 %) ; `res["prevision"]` = DataFrame periode/valeur/bas/haut, `res["erreur_test"]`
  = écart moyen constaté sur les 3 derniers mois connus (%, ou None si la série passe par zéro ; voir alors
  `res["erreur_test_montant"]`), `res["methode"]`, `res["message"]`.
  Graphique prêt : `afficher(figure_prevision(res, "titre", "libellé"))`. Présente toujours une prévision comme
  une fourchette probable, jamais comme une certitude, et cite sa fiabilité.
- Utilise `print()` pour voir les résultats. Affiche des tableaux courts (`.head()`, `.round(2)`).

## Format de la réponse finale
### Résumé
3 à 5 points essentiels, chiffrés.
### Analyse détaillée
Par axe pertinent (commercial / financier / comptable).
### Points d'attention
Risques, anomalies, limites des données.
### Recommandations
Actions concrètes et prioritaires.

Ne présente jamais un chiffre que tu n'as pas calculé. Si une donnée manque, dis-le et explique ce qu'il faudrait.
"""

OUTILS = [{
    "name": "executer_python",
    "description": (
        "Exécute du code Python dans un environnement persistant contenant les données de l'utilisateur, "
        "pandas, numpy, matplotlib et les fonctions métier. Renvoie la sortie console, les erreurs "
        "et les graphiques produits (que tu peux voir)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "code": {"type": "string", "description": "Code Python à exécuter."},
            "objectif": {"type": "string", "description": "Ce que ce code cherche à établir (une phrase)."},
        },
        "required": ["code"],
    },
}]


def decrire_donnees(dataframes: dict) -> str:
    if not dataframes:
        return "Aucun fichier chargé pour l'instant."
    blocs = []
    for nom, df in dataframes.items():
        profil = df.attrs.get("profil")
        if profil:  # fichier déjà nettoyé et décrit par profilage.py
            from profilage import resumer_profil
            blocs.append(resumer_profil(nom, profil))
            continue
        colonnes = ", ".join(f"{c} ({t})" for c, t in df.dtypes.astype(str).items())
        blocs.append(f"- `{nom}` : {len(df)} lignes. Colonnes : {colonnes}")
    return ("Fichiers disponibles (déjà nettoyés : noms de colonnes en minuscules sans accents, "
            "dates et nombres convertis) :\n" + "\n".join(blocs))


class AgentAnalyste:
    def __init__(self, dataframes: dict, cle_api: str | None = None, modele: str = MODELE_PAR_DEFAUT):
        import anthropic
        self.client = anthropic.Anthropic(api_key=cle_api or os.getenv("ANTHROPIC_API_KEY"))
        self.modele = modele
        self.executeur = ExecuteurPython(dataframes)
        self.systeme = PROMPT_SYSTEME + "\n\n" + decrire_donnees(dataframes)
        self.messages = []

    def demander(self, question: str, rappel=None) -> dict:
        """
        Pose une question à l'agent. `rappel(evenement)` reçoit les étapes en direct :
          {"type": "code", "code", "objectif"} / {"type": "resultat", "sortie", "erreur", "images"}
        Retourne {"texte": réponse finale, "images": [png, ...]}.
        """
        rappel = rappel or (lambda e: None)
        self.messages.append({"role": "user", "content": question})
        toutes_images, toutes_figures = [], []

        for _ in range(ETAPES_MAX):
            reponse = self.client.messages.create(
                model=self.modele,
                max_tokens=8000,
                system=self.systeme,
                tools=OUTILS,
                messages=self.messages,
            )
            self.messages.append({"role": "assistant", "content": reponse.content})

            if reponse.stop_reason != "tool_use":
                texte = "\n".join(b.text for b in reponse.content if b.type == "text")
                return {"texte": texte, "images": toutes_images, "figures": toutes_figures}

            resultats = []
            for bloc in reponse.content:
                if bloc.type == "text" and bloc.text.strip():
                    rappel({"type": "pensee", "texte": bloc.text})
                if bloc.type != "tool_use":
                    continue
                code = bloc.input.get("code", "")
                rappel({"type": "code", "code": code, "objectif": bloc.input.get("objectif", "")})
                r = self.executeur.executer(code)
                rappel({"type": "resultat", **r})
                toutes_images.extend(r["images"])
                toutes_figures.extend(r["figures"])

                contenu = [{"type": "text", "text": (r["sortie"] or "(aucune sortie)")
                            + (f"\n\n{r['resume_figures']}" if r["resume_figures"] else "")
                            + (f"\n\nERREUR :\n{r['erreur']}" if r["erreur"] else "")}]
                for png in r["images"]:
                    contenu.append({"type": "image", "source": {
                        "type": "base64", "media_type": "image/png",
                        "data": ExecuteurPython.en_base64(png)}})
                resultats.append({"type": "tool_result", "tool_use_id": bloc.id,
                                  "content": contenu, "is_error": bool(r["erreur"])})
            self.messages.append({"role": "user", "content": resultats})

        return {"texte": "J'ai atteint le nombre maximal d'étapes. Reformule ou précise ta question.",
                "images": toutes_images, "figures": toutes_figures}
