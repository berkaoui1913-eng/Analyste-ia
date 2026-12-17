"""
Version Gemini (Google) de l'agent analyste — offre gratuite disponible sur aistudio.google.com
Même fonctionnement que agent.py : le modèle écrit du code, on l'exécute, il voit les résultats.
"""
import os
import time

from google import genai
from google.genai import types

from executeur import ExecuteurPython
from agent import PROMPT_SYSTEME, decrire_donnees

MODELE_GEMINI_PAR_DEFAUT = os.getenv("MODELE_GEMINI", "gemini-3.8-flash")
# Modèles de secours si le modèle choisi est surchargé ou indisponible
MODELES_SECOURS = ["gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash",
                   "gemini-3.5-flash-lite"]
ETAPES_MAX = 15

OUTIL = types.Tool(function_declarations=[types.FunctionDeclaration(
    name="executer_python",
    description=(
        "Exécute du code Python dans un environnement persistant contenant les données de l'utilisateur, "
        "pandas, numpy, matplotlib et les fonctions métier. Renvoie la sortie console, les erreurs "
        "et les graphiques produits (que tu peux voir)."
    ),
    parameters=types.Schema(
        type="OBJECT",
        properties={
            "code": types.Schema(type="STRING", description="Code Python à exécuter."),
            "objectif": types.Schema(type="STRING", description="Ce que ce code cherche à établir (une phrase)."),
        },
        required=["code"],
    ),
)])


class AgentAnalysteGemini:
    def __init__(self, dataframes: dict, cle_api: str | None = None, modele: str = MODELE_GEMINI_PAR_DEFAUT):
        self.client = genai.Client(api_key=cle_api or os.getenv("GEMINI_API_KEY"))
        self.modele = modele
        self.executeur = ExecuteurPython(dataframes)
        self.config = types.GenerateContentConfig(
            system_instruction=PROMPT_SYSTEME + "\n\n" + decrire_donnees(dataframes),
            tools=[OUTIL],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self.historique = []
        self.images_acceptees = True

    def _appel(self, modele):
        return self.client.models.generate_content(model=modele, contents=self.historique, config=self.config)

    def _generer(self):
        """Appelle Gemini avec nouvelles tentatives (surcharge 503/429) et modèles de secours."""
        modeles = [self.modele] + [m for m in MODELES_SECOURS if m != self.modele]
        derniere_erreur = None
        for modele in modeles:
            for tentative in range(3):
                try:
                    reponse = self._appel(modele)
                    self.modele = modele  # on garde le modèle qui fonctionne
                    return reponse
                except Exception as e:
                    derniere_erreur = e
                    msg = str(e)
                    if any(c in msg for c in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500")):
                        time.sleep(2 * (tentative + 1))
                        continue
                    if "404" in msg or "NOT_FOUND" in msg:
                        break  # modèle inexistant : on passe au suivant
                    if self.images_acceptees and ("400" in msg or "INVALID_ARGUMENT" in msg):
                        # Le modèle refuse peut-être les images dans la réponse d'outil : on les retire.
                        self.images_acceptees = False
                        for contenu in self.historique:
                            if contenu.role == "user":
                                contenu.parts = [p for p in contenu.parts if not p.inline_data] or contenu.parts
                        continue
                    raise
        raise RuntimeError(f"Aucun modèle Gemini disponible pour le moment. Dernière erreur : {derniere_erreur}")

    def demander(self, question: str, rappel=None) -> dict:
        rappel = rappel or (lambda e: None)
        self.historique.append(types.Content(role="user", parts=[types.Part.from_text(text=question)]))
        toutes_images, toutes_figures = [], []

        for _ in range(ETAPES_MAX):
            reponse = self._generer()
            contenu = reponse.candidates[0].content
            self.historique.append(contenu)
            parties = contenu.parts or []

            appels = [p.function_call for p in parties if p.function_call]
            textes = [p.text for p in parties if p.text and not getattr(p, "thought", False)]

            if not appels:
                return {"texte": "\n".join(textes), "images": toutes_images, "figures": toutes_figures}
            for t in textes:
                if t.strip():
                    rappel({"type": "pensee", "texte": t})

            retours, images_tour = [], []
            for appel in appels:
                args = dict(appel.args or {})
                code = args.get("code", "")
                rappel({"type": "code", "code": code, "objectif": args.get("objectif", "")})
                r = self.executeur.executer(code)
                rappel({"type": "resultat", **r})
                toutes_images.extend(r["images"])
                toutes_figures.extend(r["figures"])
                images_tour.extend(r["images"])
                retours.append(types.Part.from_function_response(
                    name=appel.name,
                    response={"sortie": r["sortie"] or "(aucune sortie)",
                              "erreur": r["erreur"] or "",
                              "graphiques_interactifs": r["resume_figures"],
                              "graphiques_produits": len(r["images"])}))
            if self.images_acceptees:
                retours += [types.Part.from_bytes(data=png, mime_type="image/png") for png in images_tour]
            self.historique.append(types.Content(role="user", parts=retours))

        return {"texte": "J'ai atteint le nombre maximal d'étapes. Reformule ou précise ta question.",
                "images": toutes_images, "figures": toutes_figures}
