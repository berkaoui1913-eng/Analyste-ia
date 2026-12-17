"""
Mode démo : rejoue des analyses complètes sur les données d'exemple, SANS clé API.
Le code de chaque étape est réellement exécuté (les graphiques sont générés en direct) ;
seul le texte de conclusion est pré-rédigé, à partir des chiffres de ces mêmes données.
"""
import time

from executeur import ExecuteurPython

# --------------------------------------------------------------------------- Commercial
ETAPES_COMMERCIAL = [
    ("Explorer les données de ventes", """
ventes["date"] = pd.to_datetime(ventes["date"])
ventes["marge"] = ventes["chiffre_affaires"] - ventes["cout_total"]
print("Période :", ventes.date.min().date(), "→", ventes.date.max().date())
print("Lignes :", len(ventes), "| Clients :", ventes.client.nunique(), "| Produits :", ventes.produit.nunique())
print("CA total :", format_montant(ventes.chiffre_affaires.sum()))
print("Marge brute :", format_montant(ventes.marge.sum()), f"({ventes.marge.sum() / ventes.chiffre_affaires.sum():.1%})")
print("Valeurs manquantes :", int(ventes.isna().sum().sum()))
"""),
    ("Évolution et saisonnalité du chiffre d'affaires", """
mensuel = ventes.groupby(ventes.date.dt.to_period("M")).agg(ca=("chiffre_affaires", "sum"), marge=("marge", "sum"))
mensuel.index = mensuel.index.strftime("%Y-%m")
mensuel["taux_marge"] = mensuel.marge / mensuel.ca * 100
print(mensuel.round(1))
fig = px.bar(mensuel.reset_index(), x="date", y="ca", title="Le CA double entre janvier et décembre, porté par la fin d'année",
             labels={"date": "Mois", "ca": "Chiffre d'affaires"})
fig.update_traces(hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>")
afficher(fig)
"""),
    ("Pareto des produits (règle 80/20)", """
pareto = analyse_pareto(ventes, "produit", "chiffre_affaires")
print(pareto.round(1))
afficher(graphique_pareto(pareto, "chiffre_affaires", titre="3 produits sur 8 font 71 % du CA"))
"""),
    ("Répartition par région", """
reg = ventes.groupby("region").chiffre_affaires.sum().sort_values()
print((reg / reg.sum() * 100).round(1).sort_values(ascending=False))
fig = px.bar(reg.reset_index(), x="chiffre_affaires", y="region", orientation="h",
             title="Lagos pèse plus du tiers des ventes", labels={"chiffre_affaires": "Chiffre d'affaires", "region": ""})
fig.update_traces(hovertemplate="%{y}<br>%{x:,.0f}<extra></extra>")
afficher(fig)
"""),
    ("Concentration et segmentation RFM des clients", """
clients = ventes.groupby("client").chiffre_affaires.sum().sort_values(ascending=False)
print("Top 1 client :", clients.index[0], f"{clients.iloc[0] / clients.sum():.1%}")
print("Top 5 clients :", f"{clients.head(5).sum() / clients.sum():.1%}")
rfm = analyse_rfm(ventes, "client", "date", "chiffre_affaires")
seg = rfm.groupby("Segment", observed=True).agg(clients=("Score", "size"), ca=("Montant", "sum"))
seg["part_ca"] = seg.ca / seg.ca.sum() * 100
print(seg.round(1))
fig = px.bar(seg.reset_index(), x="Segment", y="ca", text="clients",
             title="Les clients « Champions » concentrent l'essentiel du CA",
             labels={"ca": "Chiffre d'affaires", "Segment": "Segment RFM", "clients": "Nombre de clients"})
fig.update_traces(texttemplate="%{text} clients", textposition="outside",
                  hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>")
afficher(fig)
"""),
]

TEXTE_COMMERCIAL = """### Résumé
- **Chiffre d'affaires 2025 : 409,6 M**, pour une marge brute de **98,7 M (24,1 %)**, sur 3 189 ventes, 79 clients et 8 produits.
- **Forte saisonnalité** : le CA passe de 24,3 M en janvier à **52,0 M en décembre** (×2,1) ; novembre et décembre font à eux seuls 23,6 % de l'année.
- **Trois produits font 71 % du CA** : Farine 50kg (33,5 %), Riz 25kg (22,3 %) et Savon carton (15,5 %).
- **Lagos représente 36,7 % des ventes**, Kano seulement 10,6 %.
- **Dépendance client élevée** : le premier client (CLI-064) pèse **32,3 % du CA**, et les 5 premiers 53,2 %.

### Analyse détaillée
**Évolution.** La croissance est régulière au premier semestre, puis s'accélère à partir d'octobre. Le taux de marge reste stable entre 23 et 25 % : la hausse du CA vient des volumes, pas des prix.

**Produits.** Les produits de classe A (farine, riz, savon) portent l'activité. Le sucre et l'eau minérale ne pèsent qu'environ 4 % du CA à eux deux.

**Clients.** La segmentation RFM (récence, fréquence, montant) montre que **18 clients « Champions » génèrent 75,9 % du CA**. À l'inverse, 28 clients « À risque » (achats anciens ou rares) ne pèsent que 3,9 % du CA.

### Points d'attention
- La concentration sur un seul client est un **risque majeur** : son départ ferait perdre près d'un tiers du CA.
- La forte dépendance à la fin d'année exige des stocks et une trésorerie anticipés dès septembre.

### Recommandations
1. **Sécuriser le premier client** par un contrat-cadre, et diversifier la clientèle pour descendre sous 20 % de dépendance.
2. **Relancer les clients « À risque »** par une offre ciblée.
3. **Développer Kano et Ibadan**, sous-représentées par rapport à Lagos.
4. **Préparer le pic de fin d'année** : commandes fournisseurs et financement du stock dès septembre."""

# --------------------------------------------------------------------------- Rentabilité
ETAPES_RENTABILITE = [
    ("Construire le compte de résultat mensuel", """
ventes["date"] = pd.to_datetime(ventes["date"])
ventes["mois"] = ventes.date.dt.strftime("%Y-%m")
cr = ventes.groupby("mois").agg(ca=("chiffre_affaires", "sum"), cout_ventes=("cout_total", "sum"))
ch = charges.set_index("mois")
cr["charges"] = ch.sum(axis=1)
cr["marge_brute"] = cr.ca - cr.cout_ventes
cr["resultat"] = cr.marge_brute - cr.charges
cr["taux_marge_brute"] = cr.marge_brute / cr.ca * 100
cr["taux_marge_nette"] = cr.resultat / cr.ca * 100
print((cr / 1e6).round(2)[["ca", "marge_brute", "charges", "resultat"]])
print("Mois bénéficiaires :", list(cr.index[cr.resultat > 0]))
"""),
    ("Pont du CA au résultat annuel", """
tot = ventes.chiffre_affaires.sum(); cv = ventes.cout_total.sum()
charges_an = charges.drop(columns="mois").sum()
noms = {"salaires": "Salaires", "loyer": "Loyer", "transport_logistique": "Transport", "marketing": "Marketing",
        "electricite_carburant": "Énergie", "amortissements": "Amortissements", "interets_emprunt": "Intérêts"}
resultat = tot - cv - charges_an.sum()
print("Résultat net annuel :", format_montant(resultat), f"({resultat / tot:.1%} du CA)")
afficher(graphique_cascade(["Chiffre d'affaires", "Coût des ventes"] + [noms[c] for c in charges_an.index],
                           [tot, -cv] + list(-charges_an.values),
                           titre="Les charges fixes absorbent toute la marge brute"))
"""),
    ("Marges mensuelles", """
fig = go.Figure()
fig.add_scatter(x=cr.index, y=cr.taux_marge_brute, name="Marge brute (%)", mode="lines+markers")
fig.add_scatter(x=cr.index, y=cr.taux_marge_nette, name="Marge nette (%)", mode="lines+markers")
fig.add_hline(y=0, line_dash="dot", line_color="#999999")
fig.update_layout(title="La marge nette ne devient positive qu'en décembre",
                  yaxis_title="% du chiffre d'affaires", xaxis_title="Mois")
fig.update_traces(hovertemplate="%{x}<br>%{y:.1f} %<extra></extra>")
afficher(fig)
"""),
    ("Seuil de rentabilité et ratios", """
taux_mcv = (tot - cv) / tot
s = seuil_rentabilite(charges_an.sum(), taux_mcv, tot)
for k, v in s.items():
    print(k, ":", round(v, 1) if abs(v) < 1000 else format_montant(v))
print(ratios_financiers(chiffre_affaires=tot, cout_ventes=cv, resultat_net=resultat).to_string(index=False))
"""),
    ("Marge par produit avant et après septembre", """
ventes["periode"] = np.where(ventes.date.dt.month >= 9, "Sept-Déc", "Jan-Août")
mp = ventes.groupby(["produit", "periode"]).apply(
    lambda d: (d.chiffre_affaires.sum() - d.cout_total.sum()) / d.chiffre_affaires.sum() * 100, include_groups=False
).unstack().round(1)
mp["écart (pts)"] = (mp["Sept-Déc"] - mp["Jan-Août"]).round(1)
print(mp.sort_values("écart (pts)"))
"""),
]

TEXTE_RENTABILITE = """### Résumé
- **L'entreprise est déficitaire : résultat net de −18,9 M sur l'année**, soit −4,6 % du CA.
- La **marge brute (24,1 %) est saine**, mais les **charges fixes (117,6 M)** dépassent la marge brute (98,7 M).
- **Seuil de rentabilité : 487,8 M de CA**, soit 78 M (+19 %) de plus que le CA réalisé.
- **Seul décembre est bénéficiaire** (+2,4 M) ; les onze autres mois sont en perte.
- Alerte : la **marge de l'Huile 5L s'effondre à partir de septembre** (hausse du coût fournisseur).

### Analyse détaillée
**Structure des coûts.** Les salaires (53,0 M) représentent à eux seuls 45 % des charges fixes, suivis du loyer (18,0 M) et du transport (14,8 M). Le pont en cascade montre que la marge brute est entièrement absorbée avant même les amortissements et les intérêts.

**Saisonnalité de la rentabilité.** Avec environ 9,8 M de charges fixes par mois, il faut environ 41 M de CA mensuel pour être à l'équilibre. Ce niveau n'est atteint qu'en novembre et décembre, et en novembre la campagne marketing (charges de 11,7 M ce mois-là) efface le bénéfice.

**Huile 5L.** Le coût d'achat a augmenté d'environ 18 % à partir de septembre sans répercussion sur le prix de vente : la marge de ce produit passe de **24,8 % à 13,8 %** (−11 points), alors que celle de tous les autres produits progresse légèrement.

### Points d'attention
- Le déficit est **structurel** : il ne vient pas d'un mauvais mois, mais d'un niveau de charges trop élevé pour le volume d'activité.
- La campagne marketing de novembre (2,4 M) a coïncidé avec le pic de ventes, mais a rendu ce mois déficitaire : son efficacité réelle reste à mesurer.

### Recommandations
1. **Répercuter la hausse du coût de l'Huile 5L** sur le prix de vente, ou renégocier avec le fournisseur.
2. **Augmenter le CA de 19 %** (objectif : 490 M), en priorité sur les produits de classe A et les régions sous-exploitées.
3. **Réduire les charges fixes** de 10 à 15 M : renégociation du loyer, optimisation des tournées de livraison.
4. **Suivre le seuil de rentabilité chaque mois** avec un tableau de bord."""

# --------------------------------------------------------------------------- Comptable
ETAPES_COMPTABLE = [
    ("Vérifier l'équilibre débit / crédit", """
e = ecritures_comptables.copy()
e["date"] = pd.to_datetime(e["date"])
ctrl = controle_equilibre(e, "debit", "credit", "piece")
print("Total débit :", format_montant(ctrl["Total débit"]))
print("Total crédit :", format_montant(ctrl["Total crédit"]))
print("Écart :", format_montant(ctrl["Écart"]))
print("Pièces déséquilibrées :")
print(ctrl["Pièces déséquilibrées"])
"""),
    ("Balance par classe de comptes", """
print(balance_par_classe(e, "compte", "debit", "credit"))
"""),
    ("Rechercher les doublons et les écritures du week-end", """
cles = ["date", "compte", "libelle", "debit", "credit"]
doublons = e[e.duplicated(cles, keep=False)].sort_values(cles)
print("Lignes en double :")
print(doublons[["piece"] + cles])
weekend = e[e.date.dt.dayofweek >= 5]
print("\\nÉcritures passées le week-end :")
print(weekend[["piece", "date", "compte", "libelle", "debit", "credit"]])
"""),
    ("Détecter les montants aberrants", """
e["montant"] = e[["debit", "credit"]].max(axis=1)
e["anomalie"] = detecter_anomalies(e["montant"], seuil=4)
print(e[e.anomalie][["piece", "date", "compte", "libelle", "montant"]])
e["type"] = np.where(e.anomalie, "Montant aberrant", "Normal")
fig = px.scatter(e, x="date", y="montant", color="type", hover_name="libelle",
                 title="Une écriture d'honoraires de 18,5 M sort nettement de la norme",
                 labels={"date": "Date", "montant": "Montant de l'écriture", "type": ""},
                 color_discrete_map={"Normal": "#2E5EAA", "Montant aberrant": "#C8414B"})
fig.update_traces(hovertemplate="%{hovertext}<br>%{x|%d/%m/%Y}<br>%{y:,.0f}<extra></extra>")
afficher(fig)
"""),
]

TEXTE_COMPTABLE = """### Résumé
- **La comptabilité n'est pas équilibrée : écart de 72 000** entre débit et crédit, dû à une seule pièce.
- **4 anomalies** sont détectées sur le 4e trimestre et doivent être vérifiées avant la clôture.

### Analyse détaillée
| Anomalie | Pièce | Détail | Risque |
| --- | --- | --- | --- |
| Écriture déséquilibrée | P0128 (05/12) | Débit client 780 000, crédit vente 708 000 | Erreur de saisie (inversion de chiffres probable) |
| Montant aberrant | P0127, honoraires de conseil (20/11) | 18,5 M payés en trésorerie, très au-dessus des montants habituels | Dépense non justifiée ou fraude |
| Doublon | P0016 et P0129 (13/10) | Même vente de 1 437 996 saisie deux fois | CA et créances surévalués |
| Écriture le week-end | P0126, achat comptant (15/11, un samedi) | Achat payé en trésorerie un jour non ouvré | Opération à justifier |

**Balance.** Les produits (classe 7) s'élèvent à 65,3 M et les charges (classe 6) à 42,6 M sur le trimestre. Le solde clients (classe 4) reste élevé : une partie importante des ventes n'est pas encore encaissée.

### Points d'attention
- Le paiement d'honoraires de 18,5 M représente à lui seul 43 % des charges du trimestre.
- Le doublon gonfle artificiellement le chiffre d'affaires et les créances clients.

### Recommandations
1. **Corriger la pièce P0128** à partir de la facture d'origine.
2. **Obtenir la facture et l'autorisation** des honoraires de 18,5 M avant toute clôture.
3. **Supprimer le doublon** et vérifier qu'il n'a pas été facturé deux fois au client.
4. **Mettre en place un contrôle mensuel automatique** : équilibre, doublons, montants hors norme, écritures hors jours ouvrés."""

# --------------------------------------------------------------------------- Diagnostic global
ETAPES_DIAGNOSTIC = [
    ("Calculer les indicateurs clés", """
ventes["date"] = pd.to_datetime(ventes["date"])
tot = ventes.chiffre_affaires.sum(); cv = ventes.cout_total.sum()
charges_an = charges.drop(columns="mois").sum().sum()
print("CA :", format_montant(tot))
print("Marge brute :", f"{(tot - cv) / tot:.1%}")
print("Résultat net :", format_montant(tot - cv - charges_an))
ctrl = controle_equilibre(ecritures_comptables, "debit", "credit", "piece")
print("Écart comptable :", format_montant(ctrl["Écart"]))
"""),
    ("Tableau de bord mensuel", """
ventes["mois"] = ventes.date.dt.strftime("%Y-%m")
cr = ventes.groupby("mois").agg(ca=("chiffre_affaires", "sum"), cout=("cout_total", "sum"))
cr["charges"] = charges.set_index("mois").sum(axis=1)
cr["resultat"] = cr.ca - cr.cout - cr.charges
fig = go.Figure()
fig.add_bar(x=cr.index, y=cr.ca, name="Chiffre d'affaires", marker_color="#2E5EAA",
            hovertemplate="%{x}<br>CA : %{y:,.0f}<extra></extra>")
fig.add_bar(x=cr.index, y=cr.resultat, name="Résultat", marker_color=np.where(cr.resultat >= 0, "#3A9D6B", "#C8414B"),
            hovertemplate="%{x}<br>Résultat : %{y:,.0f}<extra></extra>")
fig.update_layout(title="Onze mois sur douze sont déficitaires malgré un CA en hausse", barmode="group",
                  xaxis_title="Mois", yaxis_title="Montant")
afficher(fig)
"""),
    ("Poids des produits dans la marge", """
mp = ventes.assign(marge=ventes.chiffre_affaires - ventes.cout_total).groupby("produit").marge.sum().reset_index()
fig = px.pie(mp, names="produit", values="marge", hole=0.55, title="Farine, savon et riz génèrent les deux tiers de la marge brute")
fig.update_traces(textinfo="percent+label", hovertemplate="%{label}<br>%{value:,.0f}<extra></extra>")
afficher(fig)
"""),
]

TEXTE_DIAGNOSTIC = """### Résumé
| Axe | Indicateur | Valeur | Diagnostic |
| --- | --- | --- | --- |
| Commercial | Chiffre d'affaires 2025 | 409,6 M | 🟢 En forte croissance (×2,1 sur l'année) |
| Commercial | Dépendance au 1er client | 32,3 % du CA | 🔴 Risque élevé |
| Financier | Marge brute | 24,1 % | 🟢 Saine |
| Financier | Résultat net | −18,9 M (−4,6 %) | 🔴 Déficit structurel |
| Financier | Seuil de rentabilité | 487,8 M | 🟠 +19 % de CA nécessaire |
| Comptable | Équilibre débit / crédit | Écart de 72 000 | 🔴 À corriger avant clôture |
| Comptable | Anomalies détectées | 4 | 🟠 À justifier |

### Analyse détaillée
L'entreprise **vend de plus en plus, mais ne gagne pas d'argent** : ses charges fixes (117,6 M) dépassent sa marge brute (98,7 M). Seul décembre dégage un bénéfice. Farine, savon et riz génèrent les deux tiers de la marge brute. La comptabilité du 4e trimestre contient des erreurs qui faussent légèrement le résultat et doivent être corrigées.

### Recommandations prioritaires
1. **Répercuter la hausse du coût de l'Huile 5L** sur le prix de vente (marge passée de 24,8 % à 13,8 %).
2. **Réduire les charges fixes de 10 à 15 M** : loyer, logistique.
3. **Diversifier la clientèle** pour réduire la dépendance au premier client.
4. **Corriger la comptabilité** : pièce P0128, doublon, justification des honoraires de 18,5 M.
5. **Piloter chaque mois** le CA, la marge et le seuil de rentabilité avec ce tableau de bord."""

DEMOS = {
    "commercial": (ETAPES_COMMERCIAL, TEXTE_COMMERCIAL),
    "rentabilite": (ETAPES_RENTABILITE, TEXTE_RENTABILITE),
    "comptable": (ETAPES_COMPTABLE, TEXTE_COMPTABLE),
    "diagnostic": (ETAPES_DIAGNOSTIC, TEXTE_DIAGNOSTIC),
}

AVERTISSEMENT = ("\n\n---\n*🎬 Mode démo : les calculs et graphiques ci-dessus ont été exécutés en direct sur les données "
                 "d'exemple ; la conclusion est pré-rédigée. Ajoute une clé API gratuite dans ⚙️ Moteur IA pour "
                 "poser tes propres questions et analyser tes fichiers.*")


class AgentDemo:
    """Même interface que les vrais agents (méthode `demander`), sans appel à une IA."""

    def __init__(self, dataframes: dict, pause: float = 0.6):
        self.executeur = ExecuteurPython(dataframes)
        self.pause = pause

    def demander(self, cle_demo: str, rappel=None) -> dict:
        rappel = rappel or (lambda e: None)
        etapes, texte = DEMOS[cle_demo]
        images, figures = [], []
        for objectif, code in etapes:
            code = code.strip()
            rappel({"type": "code", "code": code, "objectif": objectif})
            time.sleep(self.pause)
            r = self.executeur.executer(code)
            rappel({"type": "resultat", **r})
            images += r["images"]
            figures += r["figures"]
        return {"texte": texte + AVERTISSEMENT, "images": images, "figures": figures}
