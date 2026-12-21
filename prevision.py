"""
Prévisions de séries mensuelles (CA, ventes, charges, trésorerie…), sans bibliothèque supplémentaire.

Méthodes (lissage exponentiel, choisies automatiquement) :
  - Holt-Winters amorti avec saisonnalité sur 12 mois, si l'historique couvre au moins 24 mois ;
  - Holt amorti (niveau + tendance qui s'atténue), sinon.
La méthode retenue est celle qui se trompe le moins sur les derniers mois connus (test de fiabilité).

Utilisation :  res = prevoir(df, "date", "chiffre_affaires", horizon=6)
               res["prevision"] -> DataFrame periode / valeur / bas / haut (intervalle à 80 %)
"""
import itertools

import numpy as np
import pandas as pd

Z80 = 1.2816  # intervalle de confiance à 80 %
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


# --------------------------------------------------------------------------- Préparation
def serie_mensuelle(df: pd.DataFrame, date: str, valeur: str | None = None) -> pd.Series:
    """Somme mensuelle, sans le premier ni le dernier mois s'ils sont incomplets."""
    d = df.dropna(subset=[date])
    if valeur:
        d = d.dropna(subset=[valeur])
    if d.empty:
        return pd.Series(dtype=float)
    g = d.set_index(date).resample("MS")
    s = (g[valeur].sum() if valeur else g.size()).astype(float)
    debut_inc, fin_inc = mois_incomplets(d[date])
    if fin_inc:
        s = s.iloc[:-1]
    if debut_inc and len(s):
        s = s.iloc[1:]
    return s


def mois_incomplets(dates: pd.Series) -> tuple:
    """
    Le premier / le dernier mois du fichier sont-ils incomplets (extraction arrêtée en cours de mois) ?
    On compare avec le rythme habituel du fichier : si, d'habitude, la dernière opération du mois a lieu
    le 30 et que le dernier mois s'arrête le 12, il est incomplet ; s'il s'arrête le 28, il est complet.
    """
    d = pd.Series(pd.to_datetime(dates)).dropna()
    if d.empty:
        return False, False
    mois = d.dt.to_period("M")
    if mois.nunique() < 3:
        dmax, dmin = d.max(), d.min()
        return dmin.day > 3, dmax.day < (dmax + pd.offsets.MonthEnd(0)).day - 2
    dernier_jour = d.groupby(mois).max().dt.day
    premier_jour = d.groupby(mois).min().dt.day
    fin = dernier_jour.iloc[-1] < dernier_jour.iloc[1:-1].median() - 3
    debut = premier_jour.iloc[0] > premier_jour.iloc[1:-1].median() + 3
    return bool(debut), bool(fin)


# --------------------------------------------------------------------------- Modèles
def _holt(y, alpha, beta, phi):
    """Holt amorti. Renvoie (prévisions à un pas, dernier niveau, dernière tendance)."""
    l, b = y[0], (y[min(3, len(y) - 1)] - y[0]) / max(1, min(3, len(y) - 1))
    ajust = np.empty(len(y))
    for t, v in enumerate(y):
        prev = l + phi * b
        ajust[t] = prev
        l_nouv = alpha * v + (1 - alpha) * prev
        b = beta * (l_nouv - l) + (1 - beta) * phi * b
        l = l_nouv
    return ajust, l, b


def _prev_holt(etat, phi, h):
    _, l, b = etat
    return np.array([l + b * sum(phi ** i for i in range(1, k + 1)) for k in range(1, h + 1)])


def _hw(y, alpha, beta, gamma, phi, m=12, multiplicatif=True):
    """Holt-Winters amorti. Renvoie (prévisions à un pas, niveau, tendance, saisons)."""
    s1, s2 = y[:m], y[m:2 * m]
    l = s1.mean()
    b = (s2.mean() - s1.mean()) / m
    saisons = list(s1 / l) if multiplicatif else list(s1 - l)
    ajust = np.empty(len(y))
    for t, v in enumerate(y):
        s = saisons[t]
        prev_l = l + phi * b
        ajust[t] = prev_l * s if multiplicatif else prev_l + s
        l_nouv = alpha * (v / s if multiplicatif else v - s) + (1 - alpha) * prev_l
        b = beta * (l_nouv - l) + (1 - beta) * phi * b
        saisons.append(gamma * (v / l_nouv if multiplicatif else v - l_nouv) + (1 - gamma) * s)
        l = l_nouv
    return ajust, l, b, saisons


def _prev_hw(etat, phi, h, n, m=12, multiplicatif=True):
    _, l, b, saisons = etat
    out = []
    for k in range(1, h + 1):
        tendance = l + b * sum(phi ** i for i in range(1, k + 1))
        s = saisons[n + (k - 1) % m]
        out.append(tendance * s if multiplicatif else tendance + s)
    return np.array(out)


def _ajuster(y, saisonnier):
    """Cherche les meilleurs paramètres (erreur à un pas la plus faible). Renvoie une fonction de prévision."""
    debut = 12 if saisonnier else 2
    meilleur = None
    positif = (y > 0).all()
    grilles = (itertools.product([.1, .2, .3, .5, .7, .9], [.05, .1, .2], [.05, .15, .3], [.85, .95])
               if saisonnier else itertools.product([.1, .2, .3, .4, .5, .7, .9], [.05, .1, .2, .3], [None], [.8, .9, .98]))
    for a, bt, g, phi in grilles:
        if saisonnier:
            etat = _hw(y, a, bt, g, phi, multiplicatif=positif)
        else:
            etat = _holt(y, a, bt, phi)
        err = y[debut:] - etat[0][debut:]
        sse = float(np.sum(err ** 2))
        if meilleur is None or sse < meilleur[0]:
            meilleur = (sse, a, bt, g, phi, etat)
    _, a, bt, g, phi, etat = meilleur
    n = len(y)
    if saisonnier:
        def prevoir_h(h):
            return _prev_hw(etat, phi, h, n, multiplicatif=positif)
    else:
        def prevoir_h(h):
            return _prev_holt(etat, phi, h)
    residus = (y - etat[0])[debut:]
    relatifs = residus / np.where(etat[0][debut:] == 0, np.nan, etat[0][debut:])
    return prevoir_h, residus, relatifs, a


def _erreur_test(y, saisonnier, test=3):
    """Fiabilité : on cache les 3 derniers mois, on les prévoit, on mesure l'écart moyen (%)."""
    if len(y) < (24 + test if saisonnier else 6 + test):
        return None, None
    f, *_ = _ajuster(y[:-test], saisonnier)
    reel, prevu = y[-test:], f(test)
    mae = float(np.mean(np.abs(reel - prevu)))
    if not (y > 0).all():
        return None, mae            # série qui passe par zéro : un pourcentage n'aurait pas de sens
    return float(np.mean(np.abs((reel - prevu) / reel)) * 100), mae


# --------------------------------------------------------------------------- Point d'entrée
def prevoir(df: pd.DataFrame, date: str, valeur: str | None = None, horizon: int = 6,
            cumul_depuis: float | None = None) -> dict:
    """
    Prévoit les `horizon` prochains mois de la somme mensuelle de `valeur` (ou du nombre de lignes).
    `cumul_depuis` : pour une trésorerie, solde actuel à partir duquel projeter le solde cumulé.
    """
    s = serie_mensuelle(df, date, valeur)
    if len(s) < 6:
        return {"ok": False, "message": f"Il faut au moins 6 mois complets d'historique pour prévoir "
                                         f"(ce fichier en contient {len(s)})."}
    y = s.to_numpy(dtype=float)
    candidats = [False] + ([True] if len(y) >= 24 else [])
    erreurs = {c: _erreur_test(y, c) for c in candidats}
    saisonnier = bool(len(candidats) == 2 and erreurs[True][1] is not None and erreurs[False][1] is not None
                      and erreurs[True][1] < erreurs[False][1])
    f, residus, relatifs, alpha = _ajuster(y, saisonnier)
    centre = f(horizon)

    positif = (y >= 0).all() and np.isfinite(relatifs).sum() >= 4
    k = np.arange(1, horizon + 1)
    if positif:
        sigma = float(np.nanstd(relatifs, ddof=1))
        largeur = Z80 * sigma * np.sqrt(1 + (k - 1) * alpha ** 2) * np.abs(centre)
    else:
        sigma = float(np.std(residus, ddof=1))
        largeur = Z80 * sigma * np.sqrt(1 + (k - 1) * alpha ** 2)
    bas, haut = centre - largeur, centre + largeur
    if (y >= 0).all():
        centre, bas = np.maximum(centre, 0), np.maximum(bas, 0)

    periodes = pd.date_range(s.index[-1] + pd.offsets.MonthBegin(1), periods=horizon, freq="MS")
    prev = pd.DataFrame({"periode": periodes, "valeur": centre, "bas": bas, "haut": haut})
    hist = pd.DataFrame({"periode": s.index, "valeur": y})

    total = float(centre.sum())
    positive = bool((y > 0).all())
    an_passe = None
    if positive and len(y) >= 12 + horizon:   # comparaison utile seulement pour une série toujours positive
        an_passe = float(y[-12:-12 + horizon].sum()) if horizon < 12 else float(y[-12:].sum())
    pente = (centre[-1] - y[-1]) / horizon
    tendance = pente / np.mean(np.abs(y[-6:])) * 100 if positive and np.mean(np.abs(y[-6:])) else None

    res = {
        "ok": True, "historique": hist, "prevision": prev,
        "methode": ("Holt-Winters amorti (tendance + saisonnalité sur 12 mois)" if saisonnier
                    else "Holt amorti (niveau + tendance qui s'atténue)"),
        "saisonnier": saisonnier,
        "erreur_test": erreurs[saisonnier][0],
        "erreur_test_montant": erreurs[saisonnier][1],
        "total_prevu": total, "total_an_passe": an_passe,
        "tendance_mensuelle": None if tendance is None else float(tendance),
        "tendance_montant": float(pente),
        "serie_positive": positive,
        "mois_historique": len(y),
        "message": "",
    }
    if not saisonnier and len(y) < 24:
        res["message"] = ("Moins de 24 mois d'historique : la saisonnalité (mois forts et mois faibles) ne peut pas "
                          "encore être apprise ; la prévision suit la tendance récente.")
    if cumul_depuis is not None:
        cumul = cumul_depuis + np.cumsum(centre)
        marge = Z80 * sigma * np.sqrt(np.cumsum(1 + (k - 1) * alpha ** 2)) * (np.abs(centre).mean() if positif else 1)
        res["cumul"] = pd.DataFrame({"periode": periodes, "valeur": cumul, "bas": cumul - marge, "haut": cumul + marge})
    return res


def libelle_mois(t: pd.Timestamp) -> str:
    return f"{MOIS[t.month - 1]} {t.year}"


def figure_prevision(res: dict, titre: str, libelle: str, cle: str = "prevision"):
    """Graphique : historique en trait plein, prévision en pointillés, zone d'incertitude à 80 %."""
    import plotly.graph_objects as go
    from outils_finance import PALETTE
    hist, prev = (None if cle == "cumul" else res["historique"]), res[cle]
    fig = go.Figure()
    survol = "%{x|%b %Y}<br>%{y:,.0f}<extra></extra>"
    fig.add_scatter(x=list(prev["periode"]) + list(prev["periode"][::-1]),
                    y=list(prev["haut"]) + list(prev["bas"][::-1]), fill="toself", fillcolor="rgba(224,122,46,0.18)",
                    mode="lines", line=dict(width=0, color="rgba(224,122,46,0.18)"), hoverinfo="skip",
                    name="Zone probable (80 %)")
    if hist is not None:
        fig.add_scatter(x=hist["periode"], y=hist["valeur"], mode="lines+markers", name="Historique",
                        line=dict(color=PALETTE[0], width=2.5), hovertemplate=survol)
        x = [hist["periode"].iloc[-1]] + list(prev["periode"])
        y = [hist["valeur"].iloc[-1]] + list(prev["valeur"])
    else:
        x, y = list(prev["periode"]), list(prev["valeur"])
    fig.add_scatter(x=x, y=y, mode="lines+markers", name="Prévision",
                    line=dict(color=PALETTE[1], width=2.5, dash="dash"), hovertemplate=survol)
    if cle == "cumul":
        fig.add_hline(y=0, line_dash="dot", line_color="#999999")
    fig.update_layout(title=titre, yaxis_title=libelle, height=420, hovermode="x unified")
    return fig
