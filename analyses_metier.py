"""
Analyses métier approfondies, ajoutées au tableau de bord selon le domaine détecté :
  - RH : effectif actif, pyramide des âges, ancienneté, absentéisme, turnover, écart salarial femmes/hommes ;
  - Achats : délais de livraison, retards par fournisseur, concentration des achats (Pareto) ;
  - Trésorerie : encaissements et décaissements mensuels, mois en déficit, principaux postes de dépenses.

Chaque fonction renvoie {"kpis": [...], "figures": [...], "alertes": [...]}.
"""
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from outils_finance import PALETTE, analyse_pareto, graphique_pareto
from profilage import _correspond

JOURS_TRAVAILLES = 220


def _fmt(x, d=0):
    from tableau_bord import fmt
    return fmt(x, d)


def _pct(x):
    from tableau_bord import pct
    return pct(x)


def _kpi(label, valeur, delta=None, aide=None):
    return {"label": label, "valeur": valeur, "delta": delta, "aide": aide}


def _colonne(df, roles, mots, role=None, exclure=()):
    for c in df.columns:
        if role and roles.get(c) != role:
            continue
        if _correspond(c, mots) and not _correspond(c, list(exclure)):
            return c
    return None


def _sexe_col(df):
    return next((c for c in df.columns if c in ("sexe", "genre", "gender", "sex", "civilite")), None)


def _femme(serie):
    s = serie.astype(str).str.strip().str.upper()
    return s.str[0].isin(["F", "W"]) | s.isin(["MME", "MADAME", "MLLE"])


# --------------------------------------------------------------------------- RH
def actifs_rh(df, profil):
    """Masque des salariés encore présents (sans date de sortie passée)."""
    sortie = _colonne(df, profil["roles"], ["sortie", "depart", "fin_contrat", "termination"], role="date")
    if not sortie:
        return pd.Series(True, index=df.index), None
    aujourd_hui = pd.Timestamp.today().normalize()
    return df[sortie].isna() | (df[sortie] > aujourd_hui), sortie


def rh(df, profil):
    roles, out = profil["roles"], {"kpis": [], "figures": [], "alertes": []}
    aujourd_hui = pd.Timestamp.today().normalize()
    actif, sortie = actifs_rh(df, profil)
    a = df[actif]
    sexe = _sexe_col(df)
    salaire = profil.get("montant")

    # Âge
    naissance = _colonne(df, roles, ["naissance", "birth", "ne_le"], role="date")
    age = None
    if naissance:
        age = ((aujourd_hui - a[naissance]).dt.days / 365.25)
    else:
        col_age = next((c for c in df.columns if c in ("age", "ages")), None)
        age = a[col_age] if col_age else None
    if age is not None and age.notna().any():
        out["kpis"].append(_kpi("Âge moyen", f"{age.mean():.1f} ans".replace(".", ",")))
        if sexe:
            tranches = pd.cut(age, [0, 25, 30, 35, 40, 45, 50, 55, 60, 120],
                              labels=["< 25", "25-29", "30-34", "35-39", "40-44", "45-49", "50-54", "55-59", "60 +"],
                              right=False)
            pyr = pd.crosstab(tranches, _femme(a[sexe]).map({True: "Femmes", False: "Hommes"}))
            for c in ("Femmes", "Hommes"):
                if c not in pyr:
                    pyr[c] = 0
            fig = go.Figure()
            fig.add_bar(y=pyr.index.astype(str), x=-pyr["Hommes"], orientation="h", name="Hommes",
                        marker_color=PALETTE[0], customdata=pyr["Hommes"],
                        hovertemplate="%{y} ans<br>Hommes : %{customdata}<extra></extra>")
            fig.add_bar(y=pyr.index.astype(str), x=pyr["Femmes"], orientation="h", name="Femmes",
                        marker_color=PALETTE[1], hovertemplate="%{y} ans<br>Femmes : %{x}<extra></extra>")
            m = int(pyr.values.max()) if pyr.size else 1
            pas = max(1, round(m / 4))
            ticks = list(range(-m, m + 1, pas))
            fig.update_layout(title="Pyramide des âges", barmode="relative", height=400, bargap=.08,
                              xaxis=dict(tickvals=ticks, ticktext=[str(abs(t)) for t in ticks], title="Salariés"))
            out["figures"].append(fig)
        if (age >= 55).mean() > .2:
            out["alertes"].append(("attention", f"{_pct((age >= 55).mean() * 100)} des salariés ont 55 ans ou plus : "
                                                "anticiper les départs à la retraite et la transmission des compétences."))

    # Ancienneté
    embauche = _colonne(df, roles, ["embauche", "entree", "hire", "recrutement"], role="date")
    if embauche:
        anc = (aujourd_hui - a[embauche]).dt.days / 365.25
        out["kpis"].append(_kpi("Ancienneté moyenne", f"{anc.mean():.1f} ans".replace(".", ",")))
        tr = pd.cut(anc, [-1, 1, 3, 5, 10, 100], labels=["< 1 an", "1-3 ans", "3-5 ans", "5-10 ans", "10 ans +"])
        t = tr.value_counts().sort_index().reset_index()
        t.columns = ["tranche", "salaries"]
        fig = px.bar(t, x="tranche", y="salaries", title="Répartition par ancienneté",
                     labels={"tranche": "", "salaries": "Salariés"})
        fig.update_traces(marker_color=PALETTE[2], hovertemplate="%{x}<br>%{y} salariés<extra></extra>")
        fig.update_layout(height=360)
        out["figures"].append(fig)

    # Turnover
    if sortie:
        depuis = aujourd_hui - pd.DateOffset(years=1)
        departs = int(((df[sortie] > depuis) & (df[sortie] <= aujourd_hui)).sum())
        effectif = max(int(actif.sum()), 1)
        taux = departs / (effectif + departs / 2) * 100
        out["kpis"].append(_kpi("Turnover (12 mois)", _pct(taux), aide=f"{departs} départ(s) sur les 12 derniers mois"))
        if taux > 15:
            out["alertes"].append(("attention", f"Turnover élevé ({_pct(taux)} sur 12 mois) : analyser les causes "
                                                "des départs (salaires, conditions, management)."))

    # Absentéisme
    absence = next((c for c in df.columns if "absence" in c and pd.api.types.is_numeric_dtype(df[c])), None)
    if absence:
        taux_abs = a[absence].sum() / (len(a) * JOURS_TRAVAILLES) * 100
        out["kpis"].append(_kpi("Taux d'absentéisme", _pct(taux_abs),
                                aide=f"Base de {JOURS_TRAVAILLES} jours travaillés par an"))
        if taux_abs > 5:
            out["alertes"].append(("attention", f"Taux d'absentéisme de {_pct(taux_abs)}, au-dessus du repère "
                                                "habituel de 4 à 5 %."))

    # Salaires et écart femmes / hommes
    if salaire:
        dept = next((c for c in profil["dimensions"] if _correspond(c, ["departement", "service", "direction"])), None)
        if dept:
            t = a.groupby(dept)[salaire].sum().sort_values().reset_index()
            fig = px.bar(t, x=salaire, y=dept, orientation="h", title="Masse salariale par service",
                         labels={salaire: "Masse salariale", dept: ""})
            fig.update_traces(marker_color=PALETTE[0], hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>")
            fig.update_layout(height=max(300, 40 * len(t) + 110))
            out["figures"].append(fig)
        if sexe:
            f = _femme(a[sexe])
            poste = next((c for c in profil["dimensions"] if _correspond(c, ["poste", "fonction", "grade", "categorie"])
                          and c != sexe), None)
            ecart_brut = (a.loc[~f, salaire].mean() - a.loc[f, salaire].mean()) / a.loc[~f, salaire].mean() * 100
            ecart, aide, precision = ecart_brut, "Écart moyen, tous postes confondus", "tous postes confondus"
            if poste:
                g = a.assign(_f=f).groupby([poste, "_f"])[salaire].mean().unstack()
                g = g.dropna()
                if len(g):
                    poids = a[poste].value_counts().reindex(g.index)
                    ecarts = (g[False] - g[True]) / g[False] * 100
                    ecart, aide, precision = (float((ecarts * poids).sum() / poids.sum()),
                                              "À poste égal (moyenne pondérée)", "à poste égal")
                    t = g.rename(columns={False: "Hommes", True: "Femmes"}).reset_index().melt(
                        id_vars=poste, var_name="Sexe", value_name="Salaire moyen")
                    fig = px.bar(t, x=poste, y="Salaire moyen", color="Sexe", barmode="group",
                                 title="Salaire moyen par poste : femmes et hommes",
                                 color_discrete_map={"Hommes": PALETTE[0], "Femmes": PALETTE[1]},
                                 labels={poste: ""})
                    fig.update_traces(hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>")
                    fig.update_layout(height=380)
                    out["figures"].append(fig)
            out["kpis"].append(_kpi("Écart salarial F/H", _pct(ecart), aide=aide))
            if ecart > 5:
                out["alertes"].append(("attention", f"Les femmes sont payées en moyenne {_pct(ecart)} de moins que les "
                                                    f"hommes, {precision} : vérifier l'équité des rémunérations."))
    return out


# --------------------------------------------------------------------------- Achats
def achats(df, profil):
    roles, out = profil["roles"], {"kpis": [], "figures": [], "alertes": []}
    montant, date = profil.get("montant"), profil.get("date")
    fourn = next((c for c, r in roles.items() if r == "fournisseur"), None)
    prevue = _colonne(df, roles, ["prevue", "prevu", "promise", "attendue", "souhaitee", "planned"], role="date")
    reelle = _colonne(df, roles, ["reception", "livraison", "livre", "recue", "delivery"], role="date",
                      exclure=["prevue", "prevu", "promise", "attendue", "souhaitee", "planned"])
    delai_col = next((c for c in df.columns if _correspond(c, ["delai"]) and pd.api.types.is_numeric_dtype(df[c])), None)

    d = df.copy()
    if date and reelle:
        d["_delai"] = (d[reelle] - d[date]).dt.days
    elif delai_col:
        d["_delai"] = d[delai_col]
    if "_delai" in d:
        out["kpis"].append(_kpi("Délai moyen de livraison", f"{d['_delai'].mean():.1f} jours".replace(".", ",")))
    if prevue and reelle:
        d["_retard"] = (d[reelle] - d[prevue]).dt.days
        livrees = d["_retard"].notna()
        en_retard = d["_retard"] > 0
        taux = en_retard[livrees].mean() * 100
        out["kpis"].append(_kpi("Livraisons en retard", _pct(taux),
                                aide=f"Retard moyen : {d.loc[en_retard, '_retard'].mean():.1f} jours".replace(".", ",")
                                if en_retard.any() else None))
        if fourn:
            g = d[livrees].groupby(fourn).agg(commandes=("_retard", "size"), retard=("_retard", lambda s: (s > 0).mean() * 100),
                                              jours=("_retard", lambda s: s[s > 0].mean() if (s > 0).any() else 0))
            g = g[g["commandes"] >= 5].sort_values("retard")
            if len(g):
                t = g.tail(12).reset_index()
                couleurs = [PALETTE[3] if v > 30 else PALETTE[0] for v in t["retard"]]
                fig = go.Figure(go.Bar(x=t["retard"], y=t[fourn].astype(str), orientation="h", marker_color=couleurs,
                                       customdata=np.stack([t["commandes"], t["jours"]], axis=1),
                                       hovertemplate="%{y}<br>%{x:.0f} % des commandes en retard<br>"
                                                     "%{customdata[0]} commandes · retard moyen %{customdata[1]:.1f} j"
                                                     "<extra></extra>"))
                fig.add_vline(x=30, line_dash="dot", line_color="#999999")
                fig.update_layout(title="Taux de retard par fournisseur (en rouge : plus de 30 %)",
                                  xaxis_title="% des commandes livrées en retard", height=max(320, 32 * len(t) + 120))
                out["figures"].append(fig)
                mauvais = g[g["retard"] > 30]
                if len(mauvais):
                    pires = mauvais["retard"].sort_values(ascending=False)
                    noms = ", ".join(f"{i} ({v:.0f} %)" for i, v in pires.head(5).items())
                    if len(pires) > 5:
                        noms += f" et {len(pires) - 5} autre(s)"
                    out["alertes"].append(("attention", f"Fournisseurs souvent en retard : {noms}. Renégocier les délais "
                                                        "ou prévoir un fournisseur de secours."))
        if taux > 20:
            out["alertes"].append(("attention", f"{_pct(taux)} des livraisons arrivent en retard : risque de rupture "
                                                "et d'arrêt de l'activité."))
    if fourn and montant:
        pareto = analyse_pareto(d, fourn, montant)
        n80 = int((pareto["Part cumulée (%)"] < 80).sum()) + 1
        out["kpis"].append(_kpi("Fournisseurs pour 80 % des achats", f"{min(n80, len(pareto))} sur {len(pareto)}",
                                aide="Concentration des achats (règle des 80/20)"))
        out["figures"].append(graphique_pareto(pareto.head(15), montant,
                                               titre="Concentration des achats par fournisseur"))
    return out


# --------------------------------------------------------------------------- Trésorerie
def tresorerie(df, profil):
    roles, out = profil["roles"], {"kpis": [], "figures": [], "alertes": []}
    montant, date = profil.get("montant"), profil.get("date")
    if not (montant and date):
        return out
    d = df.dropna(subset=[date])
    m = d.set_index(date)[montant]
    mensuel = pd.DataFrame({"Encaissements": m[m > 0].resample("MS").sum(),
                            "Décaissements": -m[m < 0].resample("MS").sum()}).fillna(0)
    if len(mensuel) >= 2:
        from prevision import libelle_mois, mois_incomplets
        if mois_incomplets(d[date])[1]:
            mensuel = mensuel.iloc[:-1]
        mensuel["Flux net"] = mensuel["Encaissements"] - mensuel["Décaissements"]
        x = [libelle_mois(t) for t in mensuel.index]
        fig = go.Figure()
        fig.add_bar(x=x, y=mensuel["Encaissements"], name="Encaissements", marker_color=PALETTE[2],
                    hovertemplate="%{x}<br>Encaissements : %{y:,.0f}<extra></extra>")
        fig.add_bar(x=x, y=mensuel["Décaissements"], name="Décaissements", marker_color=PALETTE[3],
                    hovertemplate="%{x}<br>Décaissements : %{y:,.0f}<extra></extra>")
        fig.add_scatter(x=x, y=mensuel["Flux net"], name="Flux net", mode="lines+markers",
                        line=dict(color=PALETTE[0], width=2.5), hovertemplate="%{x}<br>Flux net : %{y:,.0f}<extra></extra>")
        fig.update_layout(title="Encaissements, décaissements et flux net par mois", barmode="group", height=420,
                          xaxis_type="category")
        out["figures"].append(fig)
        deficits = int((mensuel["Flux net"] < 0).sum())
        out["kpis"].append(_kpi("Mois en déficit", f"{deficits} sur {len(mensuel)}",
                                aide="Mois où les sorties dépassent les entrées"))
        if len(mensuel) >= 3 and (mensuel["Flux net"].iloc[-3:] < 0).all():
            out["alertes"].append(("erreur", "Les 3 derniers mois sont déficitaires : la trésorerie se dégrade, "
                                             "agir sur les encaissements ou les dépenses."))
        out["kpis"].append(_kpi("Décaissements moyens / mois", _fmt(mensuel["Décaissements"].mean())))
    poste = next((c for c in df.columns if roles.get(c) in ("categorie", "texte") and 2 <= df[c].nunique() <= 40
                  and _correspond(c, ["libelle", "categorie", "nature", "poste", "type", "description", "motif"])), None)
    if poste:
        t = (-d.loc[d[montant] < 0].groupby(poste)[montant].sum()).sort_values().tail(10).reset_index()
        if len(t):
            t.columns = [poste, "montant"]
            fig = px.bar(t, x="montant", y=poste, orientation="h", title="Principaux postes de décaissement",
                         labels={"montant": "Décaissements", poste: ""})
            fig.update_traces(marker_color=PALETTE[3], hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>")
            fig.update_layout(height=max(300, 36 * len(t) + 110))
            out["figures"].append(fig)
    return out


ANALYSES = {"rh": rh, "achats": achats, "tresorerie": tresorerie}
