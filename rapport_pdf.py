"""
Rapport PDF professionnel, généré à partir d'un fichier profilé : page de garde, synthèse, indicateurs,
alertes, graphiques, prévisions, recommandations automatiques et, en option, l'analyse de l'assistant IA.

Utilisation :  pdf_octets = generer_rapport(df, profil, "ventes", horizon=6, analyse_ia=texte_markdown)
"""
import io
import os
import re
import datetime as dt
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np
import pandas as pd

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from outils_finance import PALETTE
from prevision import prevoir, libelle_mois
from tableau_bord import (_serie_temps, beau, cible_prevision, construire_tableau_bord, fmt, pct)

BLEU, BLEU_FONCE, ORANGE, VERT, ROUGE = PALETTE[0], "#16324F", PALETTE[1], PALETTE[2], PALETTE[3]
GRIS = "#5B6B7C"

# --------------------------------------------------------------------------- Polices (DejaVu, livrée avec matplotlib)
_dossier = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
try:
    pdfmetrics.registerFont(TTFont("Texte", os.path.join(_dossier, "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("Texte-Gras", os.path.join(_dossier, "DejaVuSans-Bold.ttf")))
    POLICE, POLICE_GRAS = "Texte", "Texte-Gras"
except Exception:  # repli sur les polices standard du PDF
    POLICE, POLICE_GRAS = "Helvetica", "Helvetica-Bold"

STYLES = {
    "titre": ParagraphStyle("titre", fontName=POLICE_GRAS, fontSize=26, leading=32, textColor=colors.white),
    "sous_titre": ParagraphStyle("sous_titre", fontName=POLICE, fontSize=13, leading=18, textColor=colors.HexColor("#DCE6F0")),
    "h1": ParagraphStyle("h1", fontName=POLICE_GRAS, fontSize=15, leading=20, textColor=colors.HexColor(BLEU_FONCE),
                         spaceBefore=6, spaceAfter=8),
    "h2": ParagraphStyle("h2", fontName=POLICE_GRAS, fontSize=11.5, leading=15, textColor=colors.HexColor(BLEU_FONCE),
                         spaceBefore=8, spaceAfter=4),
    "texte": ParagraphStyle("texte", fontName=POLICE, fontSize=10, leading=14.5, spaceAfter=5),
    "puce": ParagraphStyle("puce", fontName=POLICE, fontSize=10, leading=14, leftIndent=14, bulletIndent=3,
                           spaceAfter=3),
    "legende": ParagraphStyle("legende", fontName=POLICE, fontSize=8.5, leading=11, textColor=colors.HexColor(GRIS),
                              spaceAfter=10),
    "petit": ParagraphStyle("petit", fontName=POLICE, fontSize=8.5, leading=11, textColor=colors.HexColor(GRIS)),
    "kpi_label": ParagraphStyle("kpi_label", fontName=POLICE, fontSize=8.5, leading=11, textColor=colors.HexColor(GRIS),
                                alignment=TA_CENTER),
    "kpi_valeur": ParagraphStyle("kpi_valeur", fontName=POLICE_GRAS, fontSize=15, leading=19,
                                 textColor=colors.HexColor(BLEU_FONCE), alignment=TA_CENTER),
    "kpi_delta": ParagraphStyle("kpi_delta", fontName=POLICE, fontSize=8.5, leading=11, alignment=TA_CENTER),
    "cellule": ParagraphStyle("cellule", fontName=POLICE, fontSize=8.8, leading=11.5),
    "cellule_gras": ParagraphStyle("cellule_gras", fontName=POLICE_GRAS, fontSize=8.8, leading=11.5,
                                   textColor=colors.white),
}


def P(texte, style="texte"):
    return Paragraph(texte, STYLES[style])


def _md_inline(texte: str) -> str:
    """Markdown en ligne -> balises reportlab (gras, italique), texte échappé."""
    t = re.sub("[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\u200D]", "", texte)   # émojis absents de la police
    t = escape(t.strip())
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"`(.+?)`", r"\1", t)
    return t


# --------------------------------------------------------------------------- Graphiques (matplotlib)
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9.5, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": .3, "axes.titleweight": "bold", "axes.titlesize": 11.5,
    "axes.titlelocation": "left", "axes.edgecolor": "#BBBBBB", "axes.prop_cycle": matplotlib.cycler(color=PALETTE),
})
FORMAT = FuncFormatter(lambda x, _: fmt(x))


def _image(fig, largeur=17 * cm):
    tampon = io.BytesIO()
    fig.savefig(tampon, format="png", dpi=190, bbox_inches="tight")
    plt.close(fig)
    tampon.seek(0)
    l, h = fig.get_size_inches()
    return Image(tampon, width=largeur, height=largeur * h / l)


def _graph_evolution(df, date, valeur, titre):
    s, unite = _serie_temps(df, date, valeur)
    if s is None or len(s) < 2:
        return None
    fig, ax = plt.subplots(figsize=(8.6, 3.4))
    x = np.arange(len(s))
    ax.bar(x, s["valeur"], color=BLEU, width=.7, label=beau(valeur) if valeur else "Lignes")
    if len(s) >= 6:
        ax.plot(x, s["valeur"].rolling(3, min_periods=1).mean(), color=ORANGE, lw=2.2,
                label=f"Tendance (moyenne sur 3 {unite}s)")
        ax.legend(frameon=False, loc="upper left", fontsize=8.5)
    pas = max(1, len(s) // 12)
    ax.set_xticks(x[::pas], s["periode"].iloc[::pas], rotation=35, ha="right", fontsize=8)
    ax.yaxis.set_major_formatter(FORMAT)
    ax.grid(axis="x", visible=False)
    ax.set_title(titre)
    return _image(fig)


def _graph_top(df, dim, valeur, titre_valeur, n=10):
    t = (df.groupby(dim)[valeur].sum() if valeur else df[dim].value_counts()).sort_values(ascending=False).head(n)
    if t.empty:
        return None
    t = t.iloc[::-1]
    fig, ax = plt.subplots(figsize=(8.6, max(2.4, .34 * len(t) + .9)))
    barres = ax.barh(t.index.astype(str), t.values, color=BLEU, height=.65)
    ax.bar_label(barres, labels=[fmt(v) for v in t.values], padding=3, fontsize=8, color=GRIS)
    ax.xaxis.set_major_formatter(FORMAT)
    ax.grid(axis="y", visible=False)
    ax.set_title(f"{beau(dim)} : les {len(t)} premiers par {titre_valeur.lower()}" if len(t) > 1 else beau(dim))
    ax.margins(x=.12)
    return _image(fig)


def _graph_prevision(res, titre, libelle):
    hist, prev = res["historique"].tail(24), res["prevision"]
    fig, ax = plt.subplots(figsize=(8.6, 3.4))
    ax.fill_between(prev["periode"], prev["bas"], prev["haut"], color=ORANGE, alpha=.18, lw=0,
                    label="Zone probable (80 %)")
    ax.plot(hist["periode"], hist["valeur"], color=BLEU, lw=2.2, marker="o", ms=3.5, label="Historique")
    ax.plot([hist["periode"].iloc[-1]] + list(prev["periode"]), [hist["valeur"].iloc[-1]] + list(prev["valeur"]),
            color=ORANGE, lw=2.2, ls="--", marker="o", ms=3.5, label="Prévision")
    if (hist["valeur"] < 0).any() or (prev["bas"] < 0).any():
        ax.axhline(0, color="#999999", lw=.8, ls=":")
    ax.yaxis.set_major_formatter(FORMAT)
    ax.set_ylabel(libelle, fontsize=8.5, color=GRIS)
    ax.legend(frameon=False, loc="upper left", fontsize=8.5)
    ax.set_title(titre)
    fig.autofmt_xdate(rotation=30)
    return _image(fig)


def _graph_balance(df, profil):
    compte = next((c for c, r in profil["roles"].items() if r == "compte"), None)
    if not compte:
        return None
    deb, cre = profil["debit"], profil["credit"]
    b = df.assign(classe=df[compte].astype(str).str.extract(r"(\d)")[0]).groupby("classe")[[deb, cre]].sum()
    noms = {"1": "Capitaux", "2": "Immobilisations", "3": "Stocks", "4": "Tiers", "5": "Trésorerie",
            "6": "Charges", "7": "Produits", "8": "Autres"}
    x = np.arange(len(b))
    fig, ax = plt.subplots(figsize=(8.6, 3.3))
    ax.bar(x - .2, b[deb], .4, color=BLEU, label="Débit")
    ax.bar(x + .2, b[cre], .4, color=ORANGE, label="Crédit")
    ax.set_xticks(x, [f"{c} {noms.get(c, '')}" for c in b.index], fontsize=8.5)
    ax.yaxis.set_major_formatter(FORMAT)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, fontsize=8.5)
    ax.set_title("Balance par classe de comptes")
    return _image(fig)


def _graph_stock(df, profil):
    q, seuil = profil.get("quantite"), profil.get("seuil")
    nom = next((c for c, r in profil["roles"].items() if r in ("produit", "identifiant")), None)
    if not (q and seuil and nom):
        return None
    sous = df[df[q] < df[seuil]].assign(manque=lambda d: d[seuil] - d[q]).nlargest(12, "manque").iloc[::-1]
    if sous.empty:
        return None
    fig, ax = plt.subplots(figsize=(8.6, max(2.4, .34 * len(sous) + .9)))
    ax.barh(sous[nom].astype(str), sous[q], color=ROUGE, height=.6, label="Stock actuel")
    ax.scatter(sous[seuil], sous[nom].astype(str), marker="|", s=260, color=BLEU_FONCE, lw=2.5, label="Seuil minimum",
               zorder=3)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    ax.set_title("Articles à réapprovisionner en priorité")
    return _image(fig)


def _graph_charges(df, date, mesures):
    long = df.melt(id_vars=[date], value_vars=mesures, var_name="poste", value_name="montant")
    s = long.groupby([pd.Grouper(key=date, freq="MS"), "poste"])["montant"].sum().unstack(fill_value=0)
    if len(s) < 2:
        return None
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    bas = np.zeros(len(s))
    x = np.arange(len(s))
    for i, c in enumerate(s.columns):
        ax.bar(x, s[c], bottom=bas, color=PALETTE[i % len(PALETTE)], width=.7, label=beau(c))
        bas += s[c].to_numpy()
    ax.set_xticks(x, [libelle_mois(t) for t in s.index], rotation=35, ha="right", fontsize=8)
    ax.yaxis.set_major_formatter(FORMAT)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    ax.set_title("Évolution et composition des charges")
    return _image(fig)


# --------------------------------------------------------------------------- Textes automatiques
def _points_cles(df, profil, tb, res):
    points = []
    dom = profil["domaine_libelle"].lower()
    periode = ""
    if profil.get("periode"):
        a, b = profil["periode"]
        periode = f", du {a:%d/%m/%Y} au {b:%d/%m/%Y}"
    points.append(f"Le fichier contient <b>{fmt(profil['lignes'])} lignes</b> de données de type <b>{dom}</b>{periode}.")
    for k in tb["kpis"][1:4]:
        phrase = f"<b>{escape(k['label'])}</b> : {escape(str(k['valeur']))}"
        if k.get("delta"):
            phrase += f" ({escape(k['delta'])} {escape(k.get('aide') or '')})".replace("  ", " ")
        elif k.get("aide"):
            phrase += f" ({escape(k['aide'])})"
        points.append(phrase + ".")
    if profil["dimensions"] and profil.get("montant") and profil["domaine"] not in ("comptabilite", "rh"):
        dim = profil["dimensions"][0]
        t = df.groupby(dim)[profil["montant"]].sum().sort_values(ascending=False)
        if len(t) and t.sum():
            points.append(f"En tête des {beau(dim).lower()}s : <b>{escape(str(t.index[0]))}</b>, avec "
                          f"{pct(t.iloc[0] / t.sum() * 100)} du total.")
    if res and res.get("ok"):
        prev = res["prevision"]
        fiab = (f", fiabilité estimée ± {pct(res['erreur_test'])}" if res.get("erreur_test") is not None else
                f", fiabilité estimée ± {fmt(res['erreur_test_montant'])} par mois"
                if res.get("erreur_test_montant") is not None else "")
        points.append(f"Prévision sur {len(prev)} mois ({libelle_mois(prev['periode'].iloc[0])} → "
                      f"{libelle_mois(prev['periode'].iloc[-1])}) : <b>{fmt(res['total_prevu'])}</b> attendus, "
                      f"fourchette {fmt(prev['bas'].sum())} à {fmt(prev['haut'].sum())}{fiab}.")
    return points


def _recommandations(tb, res, profil):
    recos = []
    textes = " ".join(t for _, t in tb["alertes"]).lower()
    if "pas équilibrée" in textes or "déséquilibrée" in textes:
        recos.append("Corriger les pièces comptables déséquilibrées à partir des justificatifs d'origine, avant toute clôture.")
    if "rupture" in textes:
        recos.append("Traiter en urgence les articles en rupture de stock pour éviter des ventes manquées.")
    if "seuil minimum" in textes:
        recos.append("Lancer le réapprovisionnement des articles passés sous leur seuil minimum, en commençant par les plus gros écarts.")
    if "dépendance" in textes:
        recos.append("Réduire la dépendance au premier client ou fournisseur : sécuriser la relation par un contrat et diversifier le portefeuille.")
    if "négatif" in textes and profil["domaine"] in ("ventes", "achats"):
        recos.append("Vérifier les lignes à montant négatif (avoirs, retours) et leur justification.")
    if "anormalement" in textes:
        recos.append("Contrôler les valeurs anormalement élevées ou basses signalées : erreur de saisie ou opération exceptionnelle à justifier.")
    if "double" in textes:
        recos.append("Supprimer les lignes en double, qui faussent les totaux.")
    if res and res.get("ok"):
        if "cumul" in res and (res["cumul"]["valeur"] < 0).any():
            recos.append("Le solde projeté devient négatif : anticiper un financement ou décaler certaines dépenses.")
        tm = res.get("tendance_mensuelle")
        if tm is not None and tm < -2:
            recos.append(f"La tendance prévue est à la baisse ({pct(tm)} par mois) : identifier les causes "
                         "(produits, clients, saisonnalité) et préparer un plan d'action.")
        elif tm is not None and tm > 2 and profil["domaine"] == "ventes":
            recos.append("La tendance prévue est à la hausse : anticiper les stocks, les équipes et la trésorerie nécessaires.")
    if "retraite" in textes:
        recos.append("Préparer un plan de succession pour les salariés proches de la retraite (transmission des compétences, recrutements).")
    if "turnover" in textes:
        recos.append("Analyser les causes des départs (entretiens de sortie, salaires, conditions de travail) pour réduire le turnover.")
    if "absentéisme" in textes:
        recos.append("Suivre l'absentéisme par service et identifier ses causes (charge de travail, conditions, santé).")
    if "équité des rémunérations" in textes:
        recos.append("Réaliser un audit des rémunérations femmes/hommes à poste égal et corriger les écarts injustifiés.")
    if "souvent en retard" in textes or "livraisons arrivent en retard" in textes:
        recos.append("Mettre sous surveillance les fournisseurs en retard : pénalités contractuelles, stock de sécurité ou fournisseur de secours.")
    if "déficitaires" in textes:
        recos.append("Trésorerie en baisse depuis 3 mois : accélérer les encaissements clients et reporter les dépenses non urgentes.")
    if profil["qualite"]["score"] < 80:
        recos.append("Améliorer la qualité des données à la source (valeurs manquantes, doublons) pour fiabiliser les analyses.")
    if not recos:
        recos.append("Aucune anomalie majeure n'a été détectée : suivre ces indicateurs chaque mois pour repérer rapidement tout écart.")
    return recos


def _markdown_vers_flux(texte: str):
    """Convertit la réponse de l'assistant (markdown simple) en éléments du PDF."""
    flux, tableau = [], []

    def vider_tableau():
        if not tableau:
            return
        lignes = [l for l in tableau if not re.fullmatch(r"\|?[\s:|-]+\|?", l)]
        cellules = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lignes]
        n = max(len(r) for r in cellules)
        cellules = [r + [""] * (n - len(r)) for r in cellules]
        donnees = [[P(_md_inline(c), "cellule_gras" if i == 0 else "cellule") for c in r] for i, r in enumerate(cellules)]
        t = Table(donnees, colWidths=[17 * cm / n] * n, repeatRows=1)
        t.setStyle(_style_tableau())
        flux.extend([t, Spacer(1, 8)])
        tableau.clear()

    for ligne in texte.splitlines():
        l = ligne.rstrip()
        if l.strip().startswith("|"):
            tableau.append(l)
            continue
        vider_tableau()
        if not l.strip() or re.fullmatch(r"-{3,}|\*{3,}", l.strip()):
            continue
        sans_emoji = re.sub("[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F\u200D]", "", l).strip()
        if re.fullmatch(r"\*\s*[^*].*\*", sans_emoji):   # ligne entière en italique : *texte*
            flux.append(P("<i>" + _md_inline(sans_emoji.strip("* ")) + "</i>", "petit"))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", l)
        puce = re.match(r"^\s*[-*•]\s+(.*)", l)
        num = re.match(r"^\s*(\d+)[.)]\s+(.*)", l)
        if m:
            flux.append(P(_md_inline(m.group(2)), "h2"))
        elif puce:
            flux.append(Paragraph(_md_inline(puce.group(1)), STYLES["puce"], bulletText="•"))
        elif num:
            flux.append(Paragraph(_md_inline(num.group(2)), STYLES["puce"], bulletText=f"{num.group(1)}."))
        else:
            flux.append(P(_md_inline(l)))
    vider_tableau()
    return flux


def _style_tableau():
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(BLEU_FONCE)),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F8")]),
        ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#D5DDE5")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ])


# --------------------------------------------------------------------------- Mise en page
def _page_garde(canvas, doc, infos):
    largeur, hauteur = A4
    canvas.saveState()
    canvas.setFillColor(colors.HexColor(BLEU_FONCE))
    canvas.rect(0, hauteur - 11 * cm, largeur, 11 * cm, fill=1, stroke=0)
    canvas.setFillColor(colors.HexColor("#1F8A7E"))
    canvas.rect(0, hauteur - 11.25 * cm, largeur, .25 * cm, fill=1, stroke=0)
    canvas.setFillColor(colors.HexColor(GRIS))
    canvas.setFont(POLICE, 8.5)
    canvas.drawString(2 * cm, 1.5 * cm, f"Généré le {infos['date']} par Analyste IA · analyste-ia-berkaoui.streamlit.app")
    canvas.restoreState()


def _pied(canvas, doc, infos):
    canvas.saveState()
    largeur, _ = A4
    canvas.setStrokeColor(colors.HexColor("#D5DDE5"))
    canvas.line(2 * cm, 1.6 * cm, largeur - 2 * cm, 1.6 * cm)
    canvas.setFont(POLICE, 8)
    canvas.setFillColor(colors.HexColor(GRIS))
    canvas.drawString(2 * cm, 1.1 * cm, f"Rapport d'analyse · {infos['fichier']}")
    canvas.drawRightString(largeur - 2 * cm, 1.1 * cm, f"Page {doc.page}")
    canvas.restoreState()


def _grille_kpis(kpis):
    cartes = []
    for k in kpis:
        delta = ""
        if k.get("delta"):
            couleur = ROUGE if str(k["delta"]).strip().startswith("-") else VERT
            delta = f'<font color="{couleur}">{escape(k["delta"])}</font>'
        elif k.get("aide"):
            delta = escape(k["aide"])
        cartes.append([P(escape(k["label"]), "kpi_label"), P(escape(str(k["valeur"])), "kpi_valeur"),
                       P(delta, "kpi_delta")])
    lignes = []
    for i in range(0, len(cartes), 4):
        rangee = cartes[i:i + 4] + [[""]] * (4 - len(cartes[i:i + 4]))
        lignes.append([Table([[c] for c in carte], colWidths=[4 * cm]) if carte != [""] else "" for carte in rangee])
    t = Table(lignes, colWidths=[4.25 * cm] * 4)
    fonds = [("BACKGROUND", (j, i), (j, i), colors.HexColor("#F1F5F8"))
             for i, rangee in enumerate(lignes) for j, cellule in enumerate(rangee) if cellule != ""]
    t.setStyle(TableStyle(fonds + [
        ("LINEAFTER", (0, 0), (-2, -1), 3, colors.white), ("LINEBELOW", (0, 0), (-1, -2), 3, colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def generer_rapport(df: pd.DataFrame, profil: dict, nom_table: str, horizon: int = 6,
                    analyse_ia: str | None = None) -> bytes:
    tb = construire_tableau_bord(df, profil)
    cible = cible_prevision(df, profil)
    res = None
    if cible:
        d, date_c, valeur_c, libelle_c, tresorerie = cible
        res = prevoir(d, date_c, valeur_c, horizon, cumul_depuis=float(d[valeur_c].sum()) if tresorerie else None)

    # ---------------------------------------------------------------- Graphiques
    graphes = []
    dom, date, montant, roles = profil["domaine"], profil["date"], profil["montant"], profil["roles"]
    mesures = [c for c, r in roles.items() if r in ("montant", "mesure") and c != "montant_calcule"]
    titre_val = {"ventes": "Chiffre d'affaires", "rh": "Effectif", "stock": "Valeur du stock",
                 "achats": "Montant des achats", "tresorerie": "Flux"}.get(dom, beau(montant) if montant else "Nombre de lignes")
    if dom == "comptabilite" and profil.get("debit"):
        graphes.append(_graph_balance(df, profil))
    elif dom == "charges" and date and len(mesures) >= 3:
        graphes.append(_graph_charges(df, date, mesures))
    elif date and montant and dom not in ("rh", "stock"):
        graphes.append(_graph_evolution(df, date, montant, f"Évolution : {titre_val.lower()}"))
    if dom == "stock":
        graphes.append(_graph_stock(df, profil))
    if dom not in ("comptabilite", "charges"):
        valeur_top = None if dom == "rh" else montant
        for dim in profil["dimensions"][:2]:
            graphes.append(_graph_top(df, dim, valeur_top, titre_val if valeur_top else "Effectif" if dom == "rh"
                                      else "Nombre de lignes"))
    graphes = [g for g in graphes if g is not None]

    infos = {"fichier": profil.get("fichier") or nom_table, "date": dt.date.today().strftime("%d/%m/%Y")}
    tampon = io.BytesIO()
    doc = SimpleDocTemplate(tampon, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm,
                            bottomMargin=2.2 * cm, title=f"Rapport d'analyse - {infos['fichier']}",
                            author="Analyste IA")
    flux = []

    # ---------------------------------------------------------------- Page de garde
    flux += [Spacer(1, 2.2 * cm), P("Rapport d'analyse", "titre"), Spacer(1, 6),
             P(escape(profil["domaine_libelle"]), "sous_titre"), Spacer(1, 4),
             P(f"Fichier analysé : {escape(infos['fichier'])}", "sous_titre")]
    if profil.get("periode"):
        a, b = profil["periode"]
        flux.append(P(f"Période : du {a:%d/%m/%Y} au {b:%d/%m/%Y}", "sous_titre"))
    flux += [Spacer(1, 5.2 * cm), P("Sommaire", "h1")]
    sommaire = ["Synthèse et indicateurs clés"] + (["Analyse graphique"] if graphes else [])
    if res and res.get("ok"):
        sommaire.append("Prévisions")
    sommaire.append("Points d'attention et recommandations")
    if analyse_ia:
        sommaire.append("Analyse de l'assistant IA")
    sommaire.append("Annexe : qualité et structure des données")
    for i, s in enumerate(sommaire, 1):
        flux.append(Paragraph(s, STYLES["puce"], bulletText=f"{i}."))
    flux.append(PageBreak())

    # ---------------------------------------------------------------- Synthèse
    numero = {titre: i for i, titre in enumerate(sommaire, 1)}
    flux.append(P("1. Synthèse et indicateurs clés", "h1"))
    flux.append(_grille_kpis(tb["kpis"]))
    flux.append(Spacer(1, 10))
    flux.append(P("Points clés", "h2"))
    for p_ in _points_cles(df, profil, tb, res):
        flux.append(Paragraph(p_, STYLES["puce"], bulletText="•"))
    if tb["alertes"]:
        flux.append(P("Alertes détectées", "h2"))
        couleurs = {"erreur": ROUGE, "attention": ORANGE, "info": BLEU}
        for niveau, texte in tb["alertes"]:
            flux.append(Paragraph(f'<font color="{couleurs.get(niveau, BLEU)}"><b>■</b></font> {escape(texte)}',
                                  STYLES["puce"]))

    if graphes:
        flux += [PageBreak(), P(f"{numero['Analyse graphique']}. Analyse graphique", "h1")]
        for g in graphes:
            flux += [KeepTogether([g]), Spacer(1, 10)]

    # ---------------------------------------------------------------- Prévisions
    if res and res.get("ok"):
        flux += [PageBreak(), P(f"{numero['Prévisions']}. Prévisions", "h1")]
        libelle = cible[3]
        flux.append(_graph_prevision(res, f"Prévision : {libelle.lower()} sur {horizon} mois", libelle))
        flux.append(P(f"Méthode : {escape(res['methode'])}. Zone colorée : 8 chances sur 10 que la valeur réelle s'y "
                      f"trouve. {escape(res['message'])}", "legende"))
        prev = res["prevision"]
        lignes = [["Mois", "Prévision", "Fourchette basse", "Fourchette haute"]]
        lignes += [[libelle_mois(r.periode), fmt(r.valeur), fmt(r.bas), fmt(r.haut)] for r in prev.itertuples()]
        t = Table([[P(c, "cellule_gras" if i == 0 else "cellule") for c in l] for i, l in enumerate(lignes)],
                  colWidths=[4.25 * cm] * 4, repeatRows=1)
        t.setStyle(_style_tableau())
        flux.append(t)
        if "cumul" in res:
            cum = res["cumul"]
            flux.append(Spacer(1, 8))
            flux.append(P(f"Solde cumulé projeté (depuis le début du fichier) en fin de période : "
                          f"<b>{fmt(cum['valeur'].iloc[-1])}</b> (fourchette {fmt(cum['bas'].iloc[-1])} à "
                          f"{fmt(cum['haut'].iloc[-1])}).", "texte"))

    # ---------------------------------------------------------------- Recommandations
    bloc = [Spacer(1, 12), P(str(numero["Points d'attention et recommandations"]) + ". Points d'attention et recommandations", "h1"),
            P("Recommandations générées automatiquement à partir des règles d'analyse (sans IA).", "petit"),
            Spacer(1, 4)]
    for i, r in enumerate(_recommandations(tb, res, profil), 1):
        bloc.append(Paragraph(escape(r), STYLES["puce"], bulletText=f"{i}."))
    flux.append(KeepTogether(bloc))   # le titre ne reste jamais seul en bas de page

    # ---------------------------------------------------------------- Analyse IA
    if analyse_ia:
        flux += [PageBreak(), P(str(numero["Analyse de l'assistant IA"]) + ". Analyse de l'assistant IA", "h1"),
                 P("Analyse rédigée par l'assistant IA à partir des calculs effectués sur le fichier. "
                   "Les chiffres importants sont à vérifier.", "petit"), Spacer(1, 6)]
        flux += _markdown_vers_flux(analyse_ia)

    # ---------------------------------------------------------------- Annexe
    num = numero["Annexe : qualité et structure des données"]
    noms_roles = {"date": "Date", "montant": "Montant", "cout": "Coût", "quantite": "Quantité", "client": "Client",
                  "produit": "Produit", "lieu": "Lieu", "categorie": "Catégorie", "fournisseur": "Fournisseur",
                  "employe": "Employé", "compte": "Compte", "debit": "Débit", "credit": "Crédit",
                  "identifiant": "Identifiant", "texte": "Texte", "mesure": "Mesure", "indicateur": "Indicateur",
                  "seuil": "Seuil", "annee": "Année"}
    q = profil["qualite"]
    flux += [PageBreak(), P(f"{num}. Annexe : qualité et structure des données", "h1"),
             P(f"Score de qualité des données : <b>{q['score']}/100</b> · {q['doublons']} ligne(s) en double.")]
    if profil["actions"]:
        flux.append(P("Nettoyage effectué automatiquement : " + escape(" ; ".join(profil["actions"])) + "."))
    lignes = [["Colonne", "Rôle détecté", "Valeurs manquantes"]]
    lignes += [[beau(c), noms_roles.get(r, r), pct(q["manquants"].get(c, 0))] for c, r in profil["roles"].items()]
    t = Table([[P(escape(c), "cellule_gras" if i == 0 else "cellule") for c in l] for i, l in enumerate(lignes)],
              colWidths=[7 * cm, 5.5 * cm, 4.5 * cm], repeatRows=1)
    t.setStyle(_style_tableau())
    flux.append(t)

    doc.build(flux, onFirstPage=lambda c, d: _page_garde(c, d, infos), onLaterPages=lambda c, d: _pied(c, d, infos))
    return tampon.getvalue()
