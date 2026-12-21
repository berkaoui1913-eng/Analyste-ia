"""
Tableau de bord automatique : à partir d'un fichier profilé (profilage.py), choisit les indicateurs clés (KPI),
les graphiques et les alertes adaptés au domaine détecté. Aucune IA, aucune clé API.

Utilisation :  tb = construire_tableau_bord(df, profil)
               tb["kpis"]     -> [{"label", "valeur", "delta", "aide"}]
               tb["figures"]  -> [figures Plotly]
               tb["alertes"]  -> [(niveau, texte)]   niveau ∈ {"erreur", "attention", "info"}
"""
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

import outils_finance  # applique le thème visuel commun des graphiques  # noqa: F401
from outils_finance import PALETTE

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
SURVOL = "%{x}<br>%{y:,.0f}<extra></extra>"


def fmt(x, decimales=0) -> str:
    """Nombre lisible à la française : 1,25 M · 845 k · 12 345."""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    a = abs(x)
    if a >= 1e9:
        s = f"{x / 1e9:.2f} Md"
    elif a >= 1e6:
        s = f"{x / 1e6:.2f} M"
    elif a >= 1e5:
        s = f"{x / 1e3:.0f} k"
    else:
        s = f"{x:,.{decimales}f}".replace(",", " ")
    return s.replace(".", ",")


def pct(x) -> str:
    return "—" if x is None or np.isnan(x) else f"{x:.1f} %".replace(".", ",")


NOMS_CALCULES = {"montant_calcule": "Montant (prix × quantité)", "cout_total_calcule": "Coût total"}


def beau(nom: str) -> str:
    """'chiffre_affaires' -> 'Chiffre affaires'"""
    return NOMS_CALCULES.get(nom, str(nom).replace("_", " ").strip().capitalize())


def _frequence(dates: pd.Series):
    jours = (dates.max() - dates.min()).days
    if jours <= 62:
        return "D", "jour"
    if jours <= 200:
        return "W-MON", "semaine"
    if jours <= 3 * 365:
        return "MS", "mois"
    return "QS", "trimestre"


def _serie_temps(df, date, valeur=None, agg="sum"):
    d = df.dropna(subset=[date])
    if d.empty:
        return None, None
    freq, unite = _frequence(d[date])
    g = d.set_index(date).resample(freq)
    s = (g[valeur].agg(agg) if valeur else g.size()).rename("valeur").reset_index()
    if freq == "MS":
        s["periode"] = s[date].map(lambda t: f"{MOIS[t.month - 1]} {t.year}")
    elif freq == "QS":
        s["periode"] = s[date].map(lambda t: f"T{(t.month - 1) // 3 + 1} {t.year}")
    else:
        s["periode"] = s[date].dt.strftime("%d/%m/%Y")
    return s, unite


def _evolution(df, date, valeur, titre, libelle, agg="sum"):
    s, unite = _serie_temps(df, date, valeur, agg)
    if s is None or len(s) < 2:
        return None, None
    fig = px.bar(s, x="periode", y="valeur", title=titre, labels={"periode": "", "valeur": libelle})
    fig.update_traces(marker_color=PALETTE[0], hovertemplate=SURVOL)
    if len(s) >= 6:  # moyenne mobile pour lire la tendance
        fig.add_scatter(x=s["periode"], y=s["valeur"].rolling(3, min_periods=1).mean(), mode="lines",
                        name="Tendance (moyenne 3 " + unite + "s)", line=dict(color=PALETTE[1], width=3),
                        hovertemplate=SURVOL)
    fig.update_layout(height=400, xaxis_type="category")
    return fig, (s, unite)


def _delta(serie_unite, dates):
    """Variation de la dernière période complète par rapport à la précédente."""
    if not serie_unite:
        return None, None, None
    s, unite = serie_unite
    v = s["valeur"].to_numpy()
    date_max = dates.max()
    if unite == "mois":
        from prevision import mois_incomplets
        incomplet = mois_incomplets(dates)[1]
    else:
        debut = s.iloc[-1, 0]
        fin = {"trimestre": debut + pd.offsets.QuarterEnd(0)}.get(unite, date_max)
        incomplet = date_max < fin - pd.Timedelta(days=2)
    i = -2 if incomplet else -1   # dernière période incomplète : on prend la précédente
    if len(v) < abs(i) + 1 or v[i - 1] == 0:
        return None, None, None
    return (v[i] - v[i - 1]) / abs(v[i - 1]) * 100, unite, v[i]


def _top(df, dim, valeur, titre_valeur, n=10, agg="sum"):
    if valeur:
        t = df.groupby(dim, dropna=True)[valeur].agg(agg).sort_values(ascending=False)
    else:
        t = df[dim].value_counts()
    if t.empty:
        return None, None
    total = t.sum()
    part = t.iloc[0] / total * 100 if total else np.nan
    t = t.head(n).iloc[::-1].reset_index()
    t.columns = [dim, "valeur"]
    t[dim] = t[dim].astype(str)
    titre = f"Top {min(n, len(t))} {beau(dim).lower()} par {titre_valeur.lower()}"
    fig = px.bar(t, x="valeur", y=dim, orientation="h", title=titre,
                 labels={"valeur": titre_valeur, dim: ""})
    fig.update_traces(marker_color=PALETTE[0], hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>")
    fig.update_layout(height=max(320, 34 * len(t) + 110))
    return fig, part


def _repartition(df, dim, valeur, titre_valeur, agg="sum"):
    t = (df.groupby(dim)[valeur].agg(agg) if valeur else df[dim].value_counts()).reset_index()
    t.columns = [dim, "valeur"]
    fig = px.pie(t, names=dim, values="valeur", hole=0.55, title=f"Répartition par {beau(dim).lower()}")
    fig.update_traces(textinfo="percent+label", hovertemplate="%{label}<br>%{value:,.0f}<extra></extra>")
    fig.update_layout(height=380, showlegend=False)
    return fig


# --------------------------------------------------------------------------- Construction
def construire_tableau_bord(df: pd.DataFrame, profil: dict) -> dict:
    dom, date, montant = profil["domaine"], profil["date"], profil["montant"]
    roles, dims = profil["roles"], list(profil["dimensions"])
    kpis, figures, alertes = [], [], []
    n = len(df)
    df_complet = df
    if dom == "rh":
        from analyses_metier import actifs_rh
        actif, sortie = actifs_rh(df, profil)
        if sortie:
            df = df[actif]   # les indicateurs RH portent sur les salariés encore présents

    def kpi(label, valeur, delta=None, aide=None):
        kpis.append({"label": label, "valeur": valeur, "delta": delta, "aide": aide})

    libelles = {"ventes": "Chiffre d'affaires", "rh": "Masse salariale", "stock": "Valeur du stock",
                "achats": "Montant des achats", "charges": "Total des charges", "tresorerie": "Solde des opérations"}
    lib_montant = libelles.get(dom, beau(montant) if montant else "Valeur")

    # ---------------------------------------------------------------- Comptabilité
    if dom == "comptabilite" and profil.get("debit") and profil.get("credit"):
        deb, cre = profil["debit"], profil["credit"]
        td, tc = df[deb].sum(), df[cre].sum()
        kpi("Total débit", fmt(td))
        kpi("Total crédit", fmt(tc))
        ecart = td - tc
        kpi("Écart débit / crédit", fmt(ecart, 2), aide="Doit être égal à zéro")
        if abs(ecart) > 0.005:
            alertes.append(("erreur", f"La comptabilité n'est pas équilibrée : écart de {fmt(ecart, 2)} entre débit et crédit."))
        piece = next((c for c, r in roles.items() if r == "identifiant" and "piece" in c), None)
        if piece:
            kpi("Pièces comptables", fmt(df[piece].nunique()))
            g = df.groupby(piece)[[deb, cre]].sum()
            deseq = g[(g[deb] - g[cre]).abs() > 0.005]
            if len(deseq):
                alertes.append(("erreur", f"{len(deseq)} pièce(s) déséquilibrée(s) : {', '.join(map(str, deseq.index[:5]))}."))
        compte = next((c for c, r in roles.items() if r == "compte"), None)
        if compte:
            classes = df[compte].astype(str).str.extract(r"(\d)")[0]
            b = df.assign(classe=classes).groupby("classe")[[deb, cre]].sum().reset_index()
            noms = {"1": "1 Capitaux", "2": "2 Immobilisations", "3": "3 Stocks", "4": "4 Tiers", "5": "5 Trésorerie",
                    "6": "6 Charges", "7": "7 Produits", "8": "8 Autres"}
            b["classe"] = b["classe"].map(lambda c: noms.get(c, c))
            fig = go.Figure()
            fig.add_bar(x=b["classe"], y=b[deb], name="Débit", marker_color=PALETTE[0], hovertemplate=SURVOL)
            fig.add_bar(x=b["classe"], y=b[cre], name="Crédit", marker_color=PALETTE[1], hovertemplate=SURVOL)
            fig.update_layout(title="Balance par classe de comptes", barmode="group", height=400)
            figures.append(fig)
        if date:
            fig, _ = _evolution(df.assign(_mvt=df[deb]), date, "_mvt", "Volume des écritures (débit) dans le temps", "Débit")
            if fig:
                figures.append(fig)

    # ---------------------------------------------------------------- Charges en colonnes (format « large »)
    mesures = [c for c, r in roles.items() if r in ("montant", "mesure") and c != "montant_calcule"]
    if dom == "charges" and len(mesures) >= 3:
        total = df[mesures].sum()
        kpi("Total des charges", fmt(total.sum()))
        kpi("Premier poste", beau(total.idxmax()), aide=f"{fmt(total.max())} · {pct(total.max() / total.sum() * 100)}")
        if date:
            kpi("Moyenne par période", fmt(df[mesures].sum(axis=1).mean()))
            long = df.melt(id_vars=[date], value_vars=mesures, var_name="poste", value_name="montant")
            long["poste"] = long["poste"].map(beau)
            s = long.groupby([pd.Grouper(key=date, freq="MS"), "poste"])["montant"].sum().reset_index()
            s["periode"] = s[date].map(lambda t: f"{MOIS[t.month - 1]} {t.year}")
            fig = px.bar(s, x="periode", y="montant", color="poste", title="Évolution et composition des charges",
                         labels={"periode": "", "montant": "Montant", "poste": "Poste"})
            fig.update_traces(hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>")
            fig.update_layout(height=440, xaxis_type="category")
            figures.append(fig)
        t = total.sort_values().reset_index()
        t.columns = ["poste", "montant"]
        t["poste"] = t["poste"].map(beau)
        fig = px.bar(t, x="montant", y="poste", orientation="h", title="Poids de chaque poste de charges",
                     labels={"montant": "Montant", "poste": ""})
        fig.update_traces(marker_color=PALETTE[0], hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>")
        figures.append(fig)
        montant = None  # déjà traité

    # ---------------------------------------------------------------- Montant principal
    evo = None
    if montant and dom != "comptabilite":
        total = df[montant].sum()
        if dom == "tresorerie":
            entrees, sorties = df.loc[df[montant] > 0, montant].sum(), df.loc[df[montant] < 0, montant].sum()
            kpi("Encaissements", fmt(entrees))
            kpi("Décaissements", fmt(sorties))
            kpi("Flux net", fmt(entrees + sorties))
            if date:
                d = df.dropna(subset=[date]).sort_values(date)
                d = d.assign(cumul=d[montant].cumsum())
                fig = px.line(d, x=date, y="cumul", title="Évolution du solde cumulé",
                              labels={date: "", "cumul": "Solde cumulé"})
                fig.update_traces(line_color=PALETTE[0], hovertemplate="%{x|%d/%m/%Y}<br>%{y:,.0f}<extra></extra>")
                fig.add_hline(y=0, line_dash="dot", line_color="#999999")
                figures.append(fig)
        elif dom == "stock":
            kpi("Valeur du stock", fmt(total))
        elif dom == "rh":
            kpi(lib_montant, fmt(total))
            kpi(f"{beau(montant)} moyen", fmt(df[montant].mean()))
        elif dom == "generique":
            kpi(f"{beau(montant)} moyen", fmt(df[montant].mean(), 2))
        else:
            kpi(lib_montant, fmt(total))

        if date and dom not in ("tresorerie", "rh", "stock"):
            fig, evo = _evolution(df, date, montant, f"Évolution de : {lib_montant.lower()}", lib_montant)
            if fig:
                figures.append(fig)
                var, unite, valeur = _delta(evo, df[date])
                if var is not None:
                    kpi(f"Dernier {unite} complet", fmt(valeur),
                        delta=f"{var:+.1f} %".replace(".", ","), aide=f"par rapport au {unite} précédent")

        if dom in ("ventes", "achats") and profil.get("cout"):
            marge = total - df[profil["cout"]].sum()
            kpi("Marge brute", fmt(marge), aide=pct(marge / total * 100 if total else np.nan) + " du chiffre d'affaires")

    # ---------------------------------------------------------------- Indicateurs propres au domaine
    if dom in ("ventes", "achats"):
        cli = next((c for c in dims if roles[c] in ("client", "fournisseur")), None)
        if cli:
            kpi("Clients" if dom == "ventes" else "Fournisseurs", fmt(df[cli].nunique()))
        if montant:
            kpi("Montant moyen par ligne", fmt(df[montant].mean()))
        if montant and (df[montant] < 0).any():
            alertes.append(("attention", f"{int((df[montant] < 0).sum())} ligne(s) avec un montant négatif (avoirs ou retours ?)."))
    if dom == "rh":
        emp = next((c for c, r in roles.items() if r in ("identifiant", "employe")), None)
        kpi("Effectif actif", fmt(df[emp].nunique() if emp else len(df)))
        sexe = next((c for c in df.columns if c in ("sexe", "genre", "gender", "sex")), None)
        if sexe:
            f = df[sexe].astype(str).str.upper().str[0].isin(["F", "W"]).mean() * 100
            kpi("Part des femmes", pct(f))
    if dom == "stock":
        kpi("Articles", fmt(n))
        if profil.get("quantite"):
            q = profil["quantite"]
            kpi("Quantité totale", fmt(df[q].sum()))
            ruptures = int((df[q] <= 0).sum())
            if ruptures:
                alertes.append(("erreur", f"{ruptures} article(s) en rupture de stock (quantité nulle)."))
            if profil.get("seuil"):
                sous = df[(df[q] < df[profil["seuil"]]) & (df[q] > 0)]
                kpi("Sous le seuil d'alerte", fmt(len(sous)))
                if len(sous):
                    alertes.append(("attention", f"{len(sous)} article(s) sous le seuil minimum : à réapprovisionner."))
                    nom = next((c for c, r in roles.items() if r in ("produit", "identifiant")), None)
                    if nom:
                        t = sous.assign(manque=sous[profil["seuil"]] - sous[q]).nlargest(12, "manque").iloc[::-1]
                        fig = go.Figure()
                        fig.add_bar(y=t[nom].astype(str), x=t[q], orientation="h", name="Stock actuel",
                                    marker_color=PALETTE[3], hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>")
                        fig.add_scatter(y=t[nom].astype(str), x=t[profil["seuil"]], mode="markers", name="Seuil minimum",
                                        marker=dict(symbol="line-ns-open", size=18, color=PALETTE[0], line_width=3),
                                        hovertemplate="%{y}<br>Seuil : %{x:,.0f}<extra></extra>")
                        fig.update_layout(title="Articles à réapprovisionner en priorité",
                                          height=max(320, 32 * len(t) + 120))
                        figures.append(fig)

    # ---------------------------------------------------------------- Analyses métier approfondies
    from analyses_metier import ANALYSES
    if dom in ANALYSES:
        try:
            extra = ANALYSES[dom](df_complet, profil)
            kpis += extra["kpis"]
            figures += extra["figures"]
            alertes += extra["alertes"]
        except Exception as ex:  # une analyse avancée ne doit jamais casser le tableau de bord
            alertes.append(("info", f"Analyse approfondie indisponible pour ce fichier ({ex})."))

    # ---------------------------------------------------------------- Classements et répartitions
    agg = "mean" if dom == "generique" else "sum"
    if dom == "rh":
        valeur_top, titre_valeur = None, "Effectif"
    elif montant:
        valeur_top = montant
        titre_valeur = lib_montant if dom != "generique" else f"{beau(montant)} moyen"
    else:
        valeur_top, titre_valeur = None, "Nombre de lignes"
    if dom != "comptabilite":
        petites = sorted([c for c in dims if 2 <= df[c].nunique() <= 8], key=lambda c: df[c].nunique())
        camembert = petites[0] if petites and len(dims) > 1 else None
        candidats = [c for c in dims if c != camembert and not (dom == "achats" and roles[c] == "fournisseur")]
        for dim in candidats[:2]:
            fig, part = _top(df, dim, valeur_top, titre_valeur, agg=agg)
            if fig:
                figures.append(fig)
                if roles[dim] in ("client", "fournisseur") and part and part > 25:
                    alertes.append(("attention", f"Forte dépendance : le premier {roles[dim]} représente {pct(part)} du total."))
        if camembert:
            figures.append(_repartition(df, camembert, valeur_top, titre_valeur, agg=agg))

    # ---------------------------------------------------------------- Fichier sans date ni catégorie
    if not figures or (dom == "generique" and len(figures) < 3):
        for c in [c for c, r in roles.items() if r in ("mesure", "montant", "indicateur")][:3 - len(figures)]:
            fig = px.histogram(df, x=c, nbins=30, title=f"Distribution de {beau(c).lower()}", labels={c: beau(c)})
            fig.update_traces(marker_color=PALETTE[0])
            figures.append(fig)
            kpi(f"{beau(c)} moyen", fmt(df[c].mean(), 2))

    # ---------------------------------------------------------------- Qualité des données
    q = profil["qualite"]
    kpis.insert(0, {"label": "Lignes analysées", "valeur": fmt(n), "delta": None,
                    "aide": f"Qualité des données : {q['score']}/100"})
    if q["doublons"]:
        alertes.append(("attention", f"{q['doublons']} ligne(s) en double."))
    for c, v in list(q["manquants"].items())[:3]:
        if v >= 5:
            alertes.append(("info", f"« {beau(c)} » : {pct(v)} de valeurs manquantes."))
    for c, k in q["aberrants"].items():
        alertes.append(("attention", f"« {beau(c)} » : {k} valeur(s) anormalement élevée(s) ou basse(s) à vérifier."))

    titre = f"{profil['domaine_libelle']}"
    if profil.get("periode"):
        a, b = profil["periode"]
        titre += f" · du {a:%d/%m/%Y} au {b:%d/%m/%Y}"
    return {"titre": titre, "kpis": kpis[:12], "figures": figures[:8], "alertes": alertes}


# --------------------------------------------------------------------------- Prévisions
def cible_prevision(df: pd.DataFrame, profil: dict):
    """Quelle série prévoir pour ce fichier ? Renvoie (df, colonne date, colonne valeur, libellé, trésorerie?) ou None."""
    dom, date, montant, roles = profil["domaine"], profil["date"], profil["montant"], profil["roles"]
    if not date or dom in ("comptabilite", "rh", "stock"):
        return None
    mesures = [c for c, r in roles.items() if r in ("montant", "mesure") and c != "montant_calcule"]
    if dom == "charges" and len(mesures) >= 3:
        return df.assign(_total=df[mesures].sum(axis=1)), date, "_total", "Total des charges", False
    if not montant:
        return df, date, None, "Nombre de lignes", False
    libelles = {"ventes": "Chiffre d'affaires", "achats": "Montant des achats", "tresorerie": "Flux net mensuel",
                "charges": "Total des charges"}
    return df, date, montant, libelles.get(dom, beau(montant)), dom == "tresorerie"
