"""
Exécuteur de code Python persistant : l'agent y lance son code,
on capture la sortie texte, les erreurs et les graphiques (Plotly interactifs + Matplotlib).

ATTENTION : exec() n'est PAS un bac à sable de sécurité.
Pour un usage public, exécutez ce code dans un conteneur isolé (Docker, E2B…).
"""
import io
import base64
import traceback
import contextlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import outils_finance

try:
    import plotly.express as px
    import plotly.graph_objects as go
    PLOTLY_OK = True
except ImportError:
    px = go = None
    PLOTLY_OK = False

LIMITE_SORTIE = 8000  # caractères renvoyés au modèle

plt.rcParams.update({
    "figure.dpi": 110,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "axes.prop_cycle": matplotlib.cycler(color=outils_finance.PALETTE),
    "font.size": 10,
    "axes.formatter.limits": (-9, 12),  # pas de notation scientifique (1e8)
})


def resumer_figure(fig) -> str:
    """Description texte d'une figure Plotly, pour que le modèle puisse vérifier ce qu'il a tracé."""
    try:
        titre = fig.layout.title.text or "(sans titre)"
        lignes = [f"Graphique interactif : {titre}"]
        for t in fig.data[:8]:
            x = list(t.x)[:25] if getattr(t, "x", None) is not None else []
            y = list(t.y)[:25] if getattr(t, "y", None) is not None else []
            if not x and getattr(t, "labels", None) is not None:  # camembert
                x, y = list(t.labels)[:25], list(t.values)[:25]
            y = [round(v, 2) if isinstance(v, (int, float)) else v for v in y]
            lignes.append(f"  - {t.type} « {t.name or ''} » : x={x} y={y}")
        return "\n".join(lignes)
    except Exception as e:
        return f"Graphique interactif (résumé indisponible : {e})"


class ExecuteurPython:
    def __init__(self, dataframes: dict | None = None):
        self._a_afficher = []
        self.espace = {"pd": pd, "np": np, "plt": plt, "px": px, "go": go, "afficher": self._afficher}
        for nom in dir(outils_finance):
            if not nom.startswith("_"):
                self.espace[nom] = getattr(outils_finance, nom)
        import prevision
        self.espace["prevoir"] = prevision.prevoir
        self.espace["figure_prevision"] = prevision.figure_prevision
        self.espace["donnees"] = dict(dataframes or {})
        for nom, df in (dataframes or {}).items():
            self.espace[nom] = df

    def _afficher(self, fig):
        """Affiche une figure Plotly (ou Matplotlib) à l'utilisateur."""
        self._a_afficher.append(fig)
        return fig

    def executer(self, code: str) -> dict:
        sortie = io.StringIO()
        erreur = None
        self._a_afficher = []
        plt.close("all")
        try:
            with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(sortie):
                exec(code, self.espace)
        except Exception:
            erreur = traceback.format_exc(limit=3)

        figures, resumes, deja = [], [], set()
        for fig in self._a_afficher:
            if PLOTLY_OK and isinstance(fig, go.Figure) and id(fig) not in deja:
                deja.add(id(fig))
                figures.append(fig.to_json())
                resumes.append(resumer_figure(fig))

        images = []
        for num in plt.get_fignums():
            tampon = io.BytesIO()
            plt.figure(num).savefig(tampon, format="png", bbox_inches="tight")
            images.append(tampon.getvalue())
        plt.close("all")

        texte = sortie.getvalue()
        if len(texte) > LIMITE_SORTIE:
            texte = texte[:LIMITE_SORTIE] + "\n… [sortie tronquée]"
        return {"sortie": texte, "erreur": erreur, "images": images,
                "figures": figures, "resume_figures": "\n".join(resumes)}

    @staticmethod
    def en_base64(png: bytes) -> str:
        return base64.standard_b64encode(png).decode()
