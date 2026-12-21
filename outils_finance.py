"""
Fonctions métier pré-chargées dans l'environnement de l'agent.
L'agent peut les appeler directement dans le code qu'il écrit.
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

try:
    import plotly.graph_objects as go
    import plotly.io as pio
    from plotly.subplots import make_subplots
    PLOTLY_OK = True
except ImportError:
    PLOTLY_OK = False

PALETTE = ["#2E5EAA", "#E07A2E", "#3A9D6B", "#C8414B", "#7D5BA6", "#8C6D46", "#D45D9A", "#6B7B8C"]

if PLOTLY_OK:
    # Thème visuel commun à tous les graphiques interactifs
    pio.templates["analyste"] = go.layout.Template(layout=go.Layout(
        colorway=PALETTE,
        font=dict(family="Inter, Segoe UI, sans-serif", size=13, color="#2B2B2B"),
        title=dict(font=dict(size=17), x=0.01, xanchor="left"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(showgrid=False, linecolor="#D0D0D0"),
        yaxis=dict(gridcolor="#ECECEC", zeroline=False, separatethousands=True),
        hoverlabel=dict(bgcolor="white", font_size=13),
        legend=dict(orientation="v", x=1.01, xanchor="left", y=1, yanchor="top", title_font_size=12),
        separators=", ",
        margin=dict(l=10, r=10, t=60, b=10),
    ))
    pio.templates.default = "plotly_white+analyste"


def axe_montants(ax, axe="y"):
    """Affiche les montants lisiblement sur un axe : 1,2 Md / 350 M / 12 k."""
    def f(x, _):
        a = abs(x)
        if a >= 1e9: return f"{x/1e9:.1f} Md".replace(".", ",")
        if a >= 1e6: return f"{x/1e6:.0f} M"
        if a >= 1e3: return f"{x/1e3:.0f} k"
        return f"{x:.0f}"
    (ax.yaxis if axe == "y" else ax.xaxis).set_major_formatter(FuncFormatter(f))
    return ax


def _div(a, b):
    try:
        return float(a) / float(b) if b not in (0, None) else np.nan
    except Exception:
        return np.nan


# ---------------------------------------------------------------- Financier
def ratios_financiers(
    chiffre_affaires=None, cout_ventes=None, resultat_exploitation=None,
    resultat_net=None, ebitda=None, actif_total=None, capitaux_propres=None,
    dettes_financieres=None, actif_courant=None, passif_courant=None,
    stocks=None, creances_clients=None, dettes_fournisseurs=None,
    tresorerie=None, achats=None,
):
    """Calcule les ratios clés disponibles selon les valeurs fournies. Retourne un DataFrame."""
    r = {}
    ca = chiffre_affaires
    if ca is not None and cout_ventes is not None:
        r["Marge brute (%)"] = _div(ca - cout_ventes, ca) * 100
    if ca is not None and resultat_exploitation is not None:
        r["Marge d'exploitation (%)"] = _div(resultat_exploitation, ca) * 100
    if ca is not None and ebitda is not None:
        r["Marge EBITDA (%)"] = _div(ebitda, ca) * 100
    if ca is not None and resultat_net is not None:
        r["Marge nette (%)"] = _div(resultat_net, ca) * 100
    if resultat_net is not None and capitaux_propres is not None:
        r["ROE (%)"] = _div(resultat_net, capitaux_propres) * 100
    if resultat_net is not None and actif_total is not None:
        r["ROA (%)"] = _div(resultat_net, actif_total) * 100
    if actif_courant is not None and passif_courant is not None:
        r["Liquidité générale"] = _div(actif_courant, passif_courant)
        if stocks is not None:
            r["Liquidité réduite"] = _div(actif_courant - stocks, passif_courant)
    if dettes_financieres is not None and capitaux_propres is not None:
        r["Gearing (dettes fin. / CP)"] = _div(dettes_financieres, capitaux_propres)
        if tresorerie is not None:
            r["Endettement net / CP"] = _div(dettes_financieres - tresorerie, capitaux_propres)
    if dettes_financieres is not None and ebitda is not None:
        r["Dette nette / EBITDA"] = _div(dettes_financieres - (tresorerie or 0), ebitda)
    if creances_clients is not None and ca is not None:
        r["Délai clients DSO (jours)"] = _div(creances_clients, ca) * 365
    if dettes_fournisseurs is not None and (achats or cout_ventes) is not None:
        r["Délai fournisseurs DPO (jours)"] = _div(dettes_fournisseurs, achats or cout_ventes) * 365
    if stocks is not None and cout_ventes is not None:
        r["Rotation des stocks (jours)"] = _div(stocks, cout_ventes) * 365
    if None not in (stocks, creances_clients, dettes_fournisseurs):
        r["BFR"] = stocks + creances_clients - dettes_fournisseurs
        if ca is not None:
            r["BFR en jours de CA"] = _div(r["BFR"], ca) * 365
    return pd.DataFrame({"Ratio": list(r), "Valeur": [round(v, 2) for v in r.values()]})


def seuil_rentabilite(charges_fixes, taux_marge_sur_cout_variable, chiffre_affaires=None):
    """Seuil de rentabilité (point mort). taux en décimal (ex. 0.35)."""
    seuil = _div(charges_fixes, taux_marge_sur_cout_variable)
    res = {"Seuil de rentabilité": seuil}
    if chiffre_affaires:
        res["Marge de sécurité"] = chiffre_affaires - seuil
        res["Indice de sécurité (%)"] = _div(chiffre_affaires - seuil, chiffre_affaires) * 100
        res["Point mort (jours)"] = _div(seuil, chiffre_affaires) * 365
    return res


def van(taux, flux):
    """Valeur actuelle nette. flux[0] = investissement initial (négatif)."""
    return float(sum(f / (1 + taux) ** t for t, f in enumerate(flux)))


def tri(flux, bas=-0.99, haut=10.0, iterations=200):
    """Taux de rentabilité interne par dichotomie."""
    f_bas, f_haut = van(bas, flux), van(haut, flux)
    if f_bas * f_haut > 0:
        return np.nan
    for _ in range(iterations):
        mid = (bas + haut) / 2
        f_mid = van(mid, flux)
        if f_bas * f_mid <= 0:
            haut = mid
        else:
            bas, f_bas = mid, f_mid
    return (bas + haut) / 2


def taux_croissance(serie):
    """Croissance d'une période à l'autre (%) et TCAM sur la série."""
    s = pd.Series(serie).astype(float)
    var = s.pct_change() * 100
    n = len(s) - 1
    tcam = ((s.iloc[-1] / s.iloc[0]) ** (1 / n) - 1) * 100 if n > 0 and s.iloc[0] > 0 else np.nan
    return var, tcam


# ---------------------------------------------------------------- Commercial
def analyse_pareto(df, col_categorie, col_valeur):
    """Classement ABC / Pareto (80-20). Retourne le tableau avec part cumulée et classe."""
    t = df.groupby(col_categorie)[col_valeur].sum().sort_values(ascending=False).to_frame()
    t["Part (%)"] = t[col_valeur] / t[col_valeur].sum() * 100
    t["Part cumulée (%)"] = t["Part (%)"].cumsum()
    t["Classe"] = np.where(t["Part cumulée (%)"] <= 80, "A", np.where(t["Part cumulée (%)"] <= 95, "B", "C"))
    return t


def analyse_rfm(df, col_client, col_date, col_montant, date_reference=None):
    """Segmentation RFM (Récence, Fréquence, Montant) des clients."""
    d = df.copy()
    d[col_date] = pd.to_datetime(d[col_date])
    ref = pd.to_datetime(date_reference) if date_reference else d[col_date].max() + pd.Timedelta(days=1)
    rfm = d.groupby(col_client).agg(
        Recence=(col_date, lambda x: (ref - x.max()).days),
        Frequence=(col_date, "count"),
        Montant=(col_montant, "sum"),
    )
    for c, asc in [("Recence", False), ("Frequence", True), ("Montant", True)]:
        rang = rfm[c].rank(method="first", ascending=asc)
        rfm[c[0] + "_score"] = pd.qcut(rang, min(4, len(rfm)), labels=False) + 1
    rfm["Score"] = rfm["R_score"] + rfm["F_score"] + rfm["M_score"]
    rfm["Segment"] = pd.cut(rfm["Score"], bins=[0, 5, 8, 10, 12],
                            labels=["À risque", "À développer", "Fidèles", "Champions"])
    return rfm.sort_values("Score", ascending=False)


# ---------------------------------------------------------------- Comptable
def controle_equilibre(df, col_debit="debit", col_credit="credit", col_piece=None):
    """Vérifie que débit = crédit (global, et par pièce si col_piece est fourni)."""
    total_d, total_c = df[col_debit].sum(), df[col_credit].sum()
    res = {"Total débit": total_d, "Total crédit": total_c, "Écart": round(total_d - total_c, 2)}
    if col_piece:
        g = df.groupby(col_piece)[[col_debit, col_credit]].sum()
        g["ecart"] = (g[col_debit] - g[col_credit]).round(2)
        res["Pièces déséquilibrées"] = g[g["ecart"] != 0]
    return res


def balance_par_classe(df, col_compte="compte", col_debit="debit", col_credit="credit"):
    """Balance agrégée par classe de compte (plan SYSCOHADA / PCG : 1er chiffre)."""
    noms = {"1": "Capitaux", "2": "Immobilisations", "3": "Stocks", "4": "Tiers",
            "5": "Trésorerie", "6": "Charges", "7": "Produits", "8": "Autres charges/produits"}
    d = df.copy()
    d["classe"] = d[col_compte].astype(str).str[0]
    b = d.groupby("classe")[[col_debit, col_credit]].sum()
    b["solde"] = b[col_debit] - b[col_credit]
    b.insert(0, "libellé", b.index.map(noms))
    return b


def detecter_anomalies(serie, seuil=3.0):
    """Repère les valeurs aberrantes (méthode du z-score robuste). Retourne un booléen par valeur."""
    s = pd.Series(serie).astype(float)
    med = s.median()
    mad = (s - med).abs().median() or 1e-9
    return ((s - med).abs() / (1.4826 * mad)) > seuil


# ---------------------------------------------------------------- Graphiques
def _cascade_mpl(etiquettes, valeurs, titre="Pont de résultat", total=True):
    """Diagramme en cascade (waterfall), ex. du CA au résultat net."""
    fig, ax = plt.subplots(figsize=(10, 5.5))
    cumul, bas = 0, []
    for v in valeurs:
        bas.append(cumul if v >= 0 else cumul + v)
        cumul += v
    couleurs = [PALETTE[2] if v >= 0 else PALETTE[3] for v in valeurs]
    ax.bar(etiquettes, [abs(v) for v in valeurs], bottom=bas, color=couleurs)
    if total:
        ax.bar(["Total"], [cumul], color=PALETTE[0] if cumul >= 0 else PALETTE[3])
        ax.text(len(valeurs), max(cumul, 0), f"{cumul:,.0f}".replace(",", " "),
                ha="center", va="bottom", fontsize=9, fontweight="bold")
    axe_montants(ax)
    for i, (v, b) in enumerate(zip(valeurs, bas)):
        ax.text(i, b + abs(v), f"{v:,.0f}".replace(",", " "), ha="center", va="bottom", fontsize=9)
    ax.set_title(titre, fontweight="bold")
    ax.axhline(0, color="#999", lw=0.8)
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    return fig


def _pareto_mpl(tableau_pareto, col_valeur, titre="Analyse de Pareto"):
    """Barres + courbe cumulée à partir du résultat de analyse_pareto()."""
    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.bar(tableau_pareto.index.astype(str), tableau_pareto[col_valeur], color=PALETTE[0])
    axe_montants(ax)
    ax2 = ax.twinx()
    ax2.plot(tableau_pareto.index.astype(str), tableau_pareto["Part cumulée (%)"],
             color=PALETTE[1], marker="o")
    ax2.axhline(80, ls="--", color="#999")
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Part cumulée (%)")
    ax.set_title(titre, fontweight="bold")
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    plt.tight_layout()
    return fig


def graphique_cascade(etiquettes, valeurs, titre="Pont de résultat", total=True):
    """Diagramme en cascade (waterfall), ex. du CA au résultat net. Interactif si Plotly est installé."""
    if not PLOTLY_OK:
        return _cascade_mpl(etiquettes, valeurs, titre, total)
    etiquettes, valeurs = list(etiquettes), [float(v) for v in valeurs]
    mesures = ["relative"] * len(valeurs)
    if total:
        etiquettes.append("Résultat")
        valeurs.append(0)
        mesures.append("total")
    fig = go.Figure(go.Waterfall(
        x=etiquettes, y=valeurs, measure=mesures,
        texttemplate="%{delta:,.0f}", textposition="outside",
        increasing=dict(marker=dict(color=PALETTE[2])), decreasing=dict(marker=dict(color=PALETTE[3])),
        totals=dict(marker=dict(color=PALETTE[0])), connector=dict(line=dict(color="#BBBBBB", dash="dot")),
        hovertemplate="%{x}<br>%{delta:,.0f}<extra></extra>",
    ))
    fig.update_layout(title=titre, showlegend=False, height=480)
    return fig


def graphique_pareto(tableau_pareto, col_valeur, titre="Analyse de Pareto"):
    """Barres + courbe cumulée à partir du résultat de analyse_pareto(). Interactif si Plotly est installé."""
    if not PLOTLY_OK:
        return _pareto_mpl(tableau_pareto, col_valeur, titre)
    x = tableau_pareto.index.astype(str)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=x, y=tableau_pareto[col_valeur], name=col_valeur, marker_color=PALETTE[0],
                hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>", secondary_y=False)
    fig.add_scatter(x=x, y=tableau_pareto["Part cumulée (%)"], name="Part cumulée (%)",
                    mode="lines+markers", line=dict(color=PALETTE[1], width=3),
                    hovertemplate="%{x}<br>%{y:.1f} %<extra></extra>", secondary_y=True)
    fig.add_shape(type="line", xref="paper", x0=0, x1=1, yref="y2", y0=80, y1=80,
                  line=dict(dash="dash", color="#999999"))
    fig.update_yaxes(range=[0, 105], title_text="Part cumulée (%)", secondary_y=True, showgrid=False)
    fig.update_layout(title=titre, height=480)
    return fig


def format_montant(x, devise=""):
    """Formate un nombre à la française : 1 234 567,89."""
    s = f"{x:,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} {devise}".strip()
