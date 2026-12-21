"""
Interface web de l'Analyste IA.
Lancement :  python -m streamlit run app.py
"""
import os
import re
import io
import html
import time
import base64
import datetime as dt

import pandas as pd
import streamlit as st

try:
    import plotly.io as pio
except ImportError:
    pio = None

st.set_page_config(page_title="Analyste IA", page_icon="📊", layout="wide",
                   initial_sidebar_state="expanded")

# ------------------------------------------------------------------ Style
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, button, input, textarea { font-family: 'Inter', sans-serif !important; }
#MainMenu, footer, [data-testid="stDecoration"] { visibility: hidden; }
.block-container { max-width: 980px; padding-top: 2rem; padding-bottom: 7rem; }

.hero { text-align: center; padding: 3.5rem 0 1.5rem 0; }
.hero .logo { font-size: 3rem; line-height: 1; }
.hero h1 { font-size: 2.6rem; font-weight: 700; margin: .6rem 0 .3rem 0;
           background: linear-gradient(90deg, #2E5EAA, #7D5BA6 55%, #E07A2E);
           -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.hero p { color: #6B6B6B; font-size: 1.08rem; margin: 0; }
.pastilles { display: flex; gap: .5rem; justify-content: center; flex-wrap: wrap; margin: 1.2rem 0 2rem 0; }
.pastille { background: #EEF2FA; color: #2E5EAA; border-radius: 999px; padding: .3rem .85rem;
            font-size: .85rem; font-weight: 500; }

.stButton > button { border-radius: 14px; border: 1px solid #E6E4DD; background: #FFFFFF;
                     text-align: left; padding: .9rem 1rem; transition: all .15s ease; }
.stButton > button:hover { border-color: #2E5EAA; color: #2E5EAA; transform: translateY(-1px);
                           box-shadow: 0 4px 14px rgba(46,94,170,.10); }
.stButton > button p { font-size: .93rem; }

[data-testid="stChatMessage"] { background: #FFFFFF; border: 1px solid #EEEDE8; border-radius: 16px;
                                padding: 1rem 1.2rem; margin-bottom: .8rem;
                                box-shadow: 0 1px 3px rgba(0,0,0,.03); }
[data-testid="stChatInput"] textarea { font-size: 1rem; }
[data-testid="stSidebar"] { background: #F4F3EE; border-right: 1px solid #E6E4DD; }
[data-testid="stExpander"] { border-radius: 12px; }
.pied { text-align: center; color: #9A9A9A; font-size: .8rem; margin-top: 2rem; }
</style>
""", unsafe_allow_html=True)

SUGGESTIONS = [  # (icône, titre, question, scénario de démo)
    ("📈", "Analyse commerciale",
     "Fais une analyse commerciale complète : évolution du CA, saisonnalité, meilleurs produits, "
     "régions et clients (Pareto), et segmentation RFM des clients.", "commercial"),
    ("💰", "Rentabilité et marges",
     "Analyse la rentabilité : marges brute et nette par mois, pont du CA au résultat net en cascade, "
     "seuil de rentabilité et principaux ratios financiers.", "rentabilite"),
    ("📒", "Contrôle comptable",
     "Contrôle la comptabilité : équilibre débit/crédit, balance par classe, anomalies et écritures suspectes.",
     "comptable"),
    ("🧭", "Diagnostic global",
     "Donne-moi un diagnostic global de l'entreprise (commercial, financier, comptable) avec un tableau de bord "
     "graphique et 5 recommandations prioritaires.", "diagnostic"),
]
CONFIG_GRAPHIQUE = {"displaylogo": False, "locale": "fr",
                    "toImageButtonOptions": {"format": "png", "scale": 2, "filename": "graphique_analyste_ia"}}


# ------------------------------------------------------------------ Données
def nom_variable(nom_fichier: str) -> str:
    base = os.path.splitext(nom_fichier)[0].lower()
    base = re.sub(r"[^a-z0-9_]", "_", base)
    return ("df_" + base) if not base or base[0].isdigit() else base


@st.cache_data(show_spinner="Lecture et analyse du fichier…")
def preparer_fichier(nom: str, contenu: bytes) -> dict:
    """Lit, nettoie et profile un fichier : {table: (DataFrame propre, profil)}."""
    from profilage import lire_fichier, profiler
    return {table: profiler(brut, nom) for table, brut in lire_fichier(nom, contenu).items()}


def assembler(preparations) -> tuple:
    tables, profils = {}, {}
    for prep in preparations:
        for t, (df, p) in prep.items():
            df = df.copy()
            df.attrs["profil"] = p          # l'agent s'en sert pour comprendre le fichier
            tables[t], profils[t] = df, p
    return tables, profils


def lire_fichiers(fichiers) -> tuple:
    return assembler(preparer_fichier(f.name, f.getvalue()) for f in fichiers)


@st.cache_data
def charger_exemples() -> dict:
    """Données d'exemple brutes (utilisées telles quelles par le mode démo)."""
    dossier = os.path.join(os.path.dirname(__file__), "donnees_exemple")
    return {nom_variable(f): pd.read_csv(os.path.join(dossier, f))
            for f in sorted(os.listdir(dossier)) if f.endswith(".csv")}


def exemples_profiles() -> tuple:
    dossier = os.path.join(os.path.dirname(__file__), "donnees_exemple")
    return assembler(preparer_fichier(f, open(os.path.join(dossier, f), "rb").read())
                     for f in sorted(os.listdir(dossier)) if f.endswith(".csv"))


# ------------------------------------------------------------------ Barre latérale
with st.sidebar:
    st.markdown("## 📊 Analyste IA")
    st.caption("Commercial · Financier · Comptable")

    with st.expander("⚙️ Moteur IA", expanded=not st.session_state.get("cle_ok")):
        fournisseur = st.radio("Fournisseur", ["Gemini (gratuit)", "Claude"], horizontal=True,
                               label_visibility="collapsed")
        if fournisseur.startswith("Gemini"):
            cle = st.text_input("Clé API Gemini", type="password", value=os.getenv("GEMINI_API_KEY", ""),
                                help="Gratuite sur aistudio.google.com/apikey")
            modele = st.text_input("Modèle", value=os.getenv("MODELE_GEMINI", "gemini-3.8-flash"))
        else:
            cle = st.text_input("Clé API Anthropic", type="password", value=os.getenv("ANTHROPIC_API_KEY", ""),
                                help="Sur console.anthropic.com")
            modele = st.text_input("Modèle", value=os.getenv("MODELE_CLAUDE", "claude-haiku-5-5"))
        st.caption("🔒 Ta clé reste dans ta session et n'est jamais enregistrée.")
    st.session_state.cle_ok = bool(cle)

    st.markdown("#### 📁 Données")
    fichiers = st.file_uploader("Dépose tes fichiers CSV ou Excel", type=["csv", "xlsx", "xlsm", "xls"],
                                accept_multiple_files=True, label_visibility="collapsed")
    exemples = st.toggle("Utiliser les données d'exemple", value=not fichiers)

dataframes, profils = lire_fichiers(fichiers) if fichiers else (exemples_profiles() if exemples else ({}, {}))

with st.sidebar:
    for nom, df in dataframes.items():
        with st.expander(f"`{nom}` · {profils[nom]['domaine_libelle']} · {len(df):,} lignes".replace(",", " ")):
            st.dataframe(df.head(50), use_container_width=True, height=220)
    st.divider()
    if st.button("✨ Nouvelle conversation", use_container_width=True):
        for k in ("agent", "historique", "signature"):
            st.session_state.pop(k, None)
        st.rerun()


# ------------------------------------------------------------------ Agent
def creer_agent():
    if fournisseur.startswith("Gemini"):
        from agent_gemini import AgentAnalysteGemini
        return AgentAnalysteGemini(dataframes, cle, modele)
    from agent import AgentAnalyste
    return AgentAnalyste(dataframes, cle, modele)


signature = (tuple(sorted(dataframes)), fournisseur, modele, cle)
if st.session_state.get("signature") != signature:
    st.session_state.signature = signature
    st.session_state.historique = []
    st.session_state.agent = creer_agent() if cle else None
historique = st.session_state.historique


# ------------------------------------------------------------------ Affichage
def titre_figure(f, i):
    try:
        t = pio.from_json(f).layout.title.text
        return (t[:28] + "…") if t and len(t) > 30 else (t or f"Graphique {i}")
    except Exception:
        return f"Graphique {i}"


def afficher_graphiques(figures, images, cle_msg):
    elements = [("fig", f) for f in figures if pio] + [("img", im) for im in images]
    if not elements:
        return
    noms = [titre_figure(e, i + 1) if t == "fig" else f"Graphique {i + 1}" for i, (t, e) in enumerate(elements)]
    conteneurs = st.tabs(noms) if len(elements) > 1 else [st.container()]
    for j, (c, (t, e)) in enumerate(zip(conteneurs, elements)):
        with c:
            if t == "fig":
                st.plotly_chart(pio.from_json(e), use_container_width=True,
                                config=CONFIG_GRAPHIQUE, key=f"g_{cle_msg}_{j}")
            else:
                st.image(e, use_container_width=True)


def afficher_etapes(etapes):
    if not etapes:
        return
    with st.expander(f"🔍 Voir le raisonnement ({len(etapes)} étape{'s' if len(etapes) > 1 else ''})"):
        for e in etapes:
            st.markdown(f"**{e.get('objectif') or 'Calcul'}**")
            st.code(e["code"], language="python")
            if e.get("sortie"):
                st.text(e["sortie"][:3000])
            if e.get("erreur"):
                st.error(e["erreur"])


def afficher_message(m, i):
    avatar = "🧑🏾‍💼" if m["role"] == "user" else "📊"
    with st.chat_message(m["role"], avatar=avatar):
        if m["role"] == "assistant":
            afficher_etapes(m.get("etapes"))
        st.markdown(m["texte"])
        afficher_graphiques(m.get("figures", []), m.get("images", []), i)


def ecrire_progressivement(texte):
    for morceau in re.split(r"(\s+)", texte):
        yield morceau
        time.sleep(0.008)


# ------------------------------------------------------------------ Tableau de bord automatique
NOMS_ROLES = {"date": "Date", "montant": "Montant", "cout": "Coût", "quantite": "Quantité", "client": "Client",
              "produit": "Produit", "lieu": "Lieu", "categorie": "Catégorie", "fournisseur": "Fournisseur",
              "employe": "Employé", "compte": "Compte comptable", "debit": "Débit", "credit": "Crédit",
              "identifiant": "Identifiant", "texte": "Texte libre", "mesure": "Mesure", "indicateur": "Indicateur",
              "seuil": "Seuil", "annee": "Année"}


def aller_assistant():
    st.session_state.vue = "💬 Assistant IA"


def afficher_tableau_bord():
    from tableau_bord import construire_tableau_bord
    if not dataframes:
        st.info("👈 Dépose un fichier CSV ou Excel dans la barre latérale : le tableau de bord se crée tout seul.")
        return
    noms = list(dataframes)
    choix = noms[0] if len(noms) == 1 else st.selectbox(
        "Fichier à afficher", noms, format_func=lambda n: f"{n} · {profils[n]['domaine_libelle']}")
    df, p = dataframes[choix], profils[choix]
    try:
        tb = construire_tableau_bord(df, p)
    except Exception as ex:
        st.error(f"Le tableau de bord n'a pas pu être construit pour ce fichier : {ex}")
        return

    st.markdown(f"### {tb['titre']}")
    st.caption(f"{p['lignes']:,} lignes · {p['colonnes']} colonnes · fichier reconnu automatiquement, "
               "sans IA ni clé API".replace(",", " "))

    for i in range(0, len(tb["kpis"]), 4):
        cols = st.columns(4)
        for c, k in zip(cols, tb["kpis"][i:i + 4]):
            c.metric(k["label"], k["valeur"], delta=k["delta"], help=k["aide"])

    for niveau, texte in tb["alertes"]:
        {"erreur": st.error, "attention": st.warning}.get(niveau, st.info)(
            texte, icon={"erreur": "🚨", "attention": "⚠️"}.get(niveau, "ℹ️"))

    figs = tb["figures"]
    if figs:
        st.plotly_chart(figs[0], use_container_width=True, config=CONFIG_GRAPHIQUE, key=f"tb_{choix}_0")
        for i in range(1, len(figs), 2):
            cols = st.columns(2)
            for j, fig in enumerate(figs[i:i + 2]):
                with cols[j]:
                    st.plotly_chart(fig, use_container_width=True, config=CONFIG_GRAPHIQUE, key=f"tb_{choix}_{i + j}")

    afficher_previsions(df, p, choix)

    afficher_bloc_rapport(df, p, choix)

    with st.expander("🔎 Ce que j'ai compris de ton fichier"):
        st.markdown(f"**Type de données détecté :** {p['domaine_libelle']} · "
                    f"**qualité des données :** {p['qualite']['score']}/100")
        if p["actions"]:
            st.markdown("**Nettoyage effectué :** " + " ; ".join(p["actions"]) + ".")
        st.dataframe(pd.DataFrame({
            "Colonne": list(p["roles"]),
            "Rôle détecté": [NOMS_ROLES.get(r, r) for r in p["roles"].values()],
            "Valeurs manquantes": [f"{p['qualite']['manquants'].get(c, 0):.1f} %".replace(".", ",") for c in p["roles"]],
            "Exemple": [str(df[c].dropna().iloc[0]) if df[c].notna().any() else "" for c in p["roles"]],
        }), use_container_width=True, hide_index=True)
    with st.expander("📋 Aperçu des données nettoyées"):
        st.dataframe(df.head(200), use_container_width=True, height=300)

    st.button("💬 Poser une question sur ce fichier à l'assistant IA", on_click=aller_assistant, type="primary")


def afficher_bloc_rapport(df, p, choix):
    st.markdown("#### 📄 Rapport PDF")
    analyses = [m["texte"] for m in st.session_state.get("historique", []) if m["role"] == "assistant"]
    c1, c2 = st.columns([2, 1])
    inclure = c1.checkbox("Inclure la dernière analyse de l'assistant IA", value=bool(analyses),
                          disabled=not analyses, key=f"inclure_ia_{choix}",
                          help="Pose d'abord une question dans l'onglet Assistant IA pour pouvoir l'ajouter.")
    if c2.button("Préparer le rapport", key=f"preparer_pdf_{choix}", use_container_width=True):
        from rapport_pdf import generer_rapport
        with st.spinner("Préparation du rapport…"):
            try:
                st.session_state[f"pdf_{choix}"] = generer_rapport(
                    df, p, choix, st.session_state.get(f"horizon_{choix}", 6),
                    analyses[-1] if inclure and analyses else None)
            except Exception as ex:
                st.error(f"Le rapport n'a pas pu être généré : {ex}")
    if st.session_state.get(f"pdf_{choix}"):
        st.download_button("📥 Télécharger le rapport PDF", st.session_state[f"pdf_{choix}"],
                           f"rapport_{choix}_{dt.date.today():%Y-%m-%d}.pdf", mime="application/pdf",
                           type="primary", key=f"dl_pdf_{choix}")
    st.caption("Page de garde, indicateurs, alertes, graphiques, prévisions et recommandations, prêt à envoyer.")


def afficher_previsions(df, p, choix):
    from prevision import prevoir, figure_prevision, libelle_mois
    from tableau_bord import cible_prevision, fmt, pct
    cible = cible_prevision(df, p)
    if not cible:
        return
    d, date, valeur, libelle, tresorerie = cible
    st.markdown("#### 🔮 Prévisions")
    horizon = st.slider("Horizon de prévision", 3, 12, 6, format="%d mois", key=f"horizon_{choix}")
    solde = float(d[valeur].sum()) if tresorerie else None
    res = prevoir(d, date, valeur, horizon, cumul_depuis=solde)
    if not res["ok"]:
        st.info(res["message"], icon="ℹ️")
        return
    prev = res["prevision"]
    periode = f"{libelle_mois(prev['periode'].iloc[0])} → {libelle_mois(prev['periode'].iloc[-1])}"
    c1, c2, c3 = st.columns(3)
    delta = None
    if res["total_an_passe"]:
        delta = f"{(res['total_prevu'] / res['total_an_passe'] - 1) * 100:+.1f} % vs l'an dernier".replace(".", ",")
    c1.metric(f"{libelle} prévu ({horizon} mois)", fmt(res["total_prevu"]), delta=delta, help=periode)
    if res["tendance_mensuelle"] is not None:
        c2.metric("Tendance par mois", f"{res['tendance_mensuelle']:+.1f} %".replace(".", ","),
                  help="Évolution moyenne prévue d'un mois à l'autre")
    else:
        signe = "+" if res["tendance_montant"] >= 0 else ""
        c2.metric("Tendance par mois", signe + fmt(res["tendance_montant"]),
                  help="Évolution moyenne prévue d'un mois à l'autre, en montant")
    aide_fiab = "Écart moyen constaté quand on prévoit les 3 derniers mois connus sans les regarder"
    if res["erreur_test"] is not None:
        c3.metric("Fiabilité (écart moyen)", f"± {pct(res['erreur_test'])}", help=aide_fiab)
    elif res["erreur_test_montant"] is not None:
        c3.metric("Fiabilité (écart moyen / mois)", f"± {fmt(res['erreur_test_montant'])}", help=aide_fiab)
    else:
        c3.metric("Historique utilisé", f"{res['mois_historique']} mois")
    st.plotly_chart(figure_prevision(res, f"Prévision : {libelle.lower()} sur {horizon} mois", libelle),
                    use_container_width=True, config=CONFIG_GRAPHIQUE, key=f"prev_{choix}")
    if tresorerie and "cumul" in res:
        cum = res["cumul"]
        st.plotly_chart(figure_prevision(res, "Solde cumulé projeté (depuis le début du fichier)", "Solde",
                                         cle="cumul"), use_container_width=True, config=CONFIG_GRAPHIQUE,
                        key=f"prev_cumul_{choix}")
        if (cum["valeur"] < 0).any():
            mois_neg = libelle_mois(cum.loc[cum["valeur"] < 0, "periode"].iloc[0])
            st.error(f"Le solde projeté devient négatif à partir de {mois_neg} : anticiper le financement.", icon="🚨")
        elif (cum["bas"] < 0).any():
            st.warning("Dans le scénario bas, le solde projeté passe sous zéro : surveiller la trésorerie.", icon="⚠️")
    st.caption(f"Méthode : {res['methode']}. Zone colorée : 8 chances sur 10 "
               f"que la valeur réelle s'y trouve. {res['message']}")
    with st.expander("📋 Détail de la prévision"):
        tableau = prev.assign(Mois=prev["periode"].map(libelle_mois))[["Mois", "valeur", "bas", "haut"]]
        tableau.columns = ["Mois", "Prévision", "Fourchette basse", "Fourchette haute"]
        st.dataframe(tableau.round(0), use_container_width=True, hide_index=True)
        st.download_button("📥 Télécharger la prévision (CSV)", tableau.to_csv(index=False, sep=";", decimal=","),
                           f"prevision_{choix}.csv", key=f"dl_prev_{choix}")


vue = st.radio("Vue", ["📊 Tableau de bord", "💬 Assistant IA"], horizontal=True,
               label_visibility="collapsed", key="vue")
if vue.startswith("📊"):
    afficher_tableau_bord()
    st.stop()


# ------------------------------------------------------------------ Conversation
question = st.chat_input("Pose ta question sur tes données…" if cle else "Ajoute ta clé API dans ⚙️ Moteur IA",
                         disabled=not cle)
demo = None
if st.session_state.get("question_attente"):
    question = st.session_state.pop("question_attente")
    demo = st.session_state.pop("demo_attente", None)

if not historique and not question:
    pastilles = "".join(f'<span class="pastille">📄 {html.escape(n)} · {len(d):,} lignes</span>'.replace(",", " ")
                        for n, d in dataframes.items()) or '<span class="pastille">Aucune donnée chargée</span>'
    st.markdown(f"""
    <div class="hero">
      <div class="logo">📊</div>
      <h1>Analyste IA</h1>
      <p>Ton analyste commercial, financier et comptable. Pose une question, il calcule, trace et explique.</p>
    </div>
    <div class="pastilles">{pastilles}</div>
    """, unsafe_allow_html=True)
    if not cle:
        st.info("🎬 **Pas de clé API ? Clique sur une carte pour voir une démo complète**, exécutée en direct sur "
                "les données d'exemple. Pour poser tes propres questions, ajoute une clé gratuite dans "
                "**⚙️ Moteur IA** (barre latérale).")
    cols = st.columns(2)
    for k, (icone, titre, q, scenario) in enumerate(SUGGESTIONS):
        libelle = f"{icone}  **{titre}**" + ("  ·  🎬 démo" if not cle else "") + f"\n\n{q[:85]}…"
        if cols[k % 2].button(libelle, use_container_width=True, key=f"sugg_{k}"):
            st.session_state.question_attente = q
            st.session_state.demo_attente = None if cle else scenario
            st.rerun()
    st.markdown('<div class="pied">Les réponses peuvent contenir des erreurs : vérifie les chiffres importants.</div>',
                unsafe_allow_html=True)

for i, m in enumerate(historique):
    afficher_message(m, i)

if question:
    historique.append({"role": "user", "texte": question})
    afficher_message(historique[-1], len(historique) - 1)

    etapes = []
    with st.chat_message("assistant", avatar="📊"):
        statut = st.status("Analyse en cours…", expanded=False)

        def rappel(e):
            if e["type"] == "code":
                etapes.append({"code": e["code"], "objectif": e["objectif"]})
                statut.update(label=f"⚙️ {e['objectif'] or 'Calcul en cours'}…")
                statut.write(f"✓ {e['objectif'] or 'Calcul'}")
            elif e["type"] == "resultat" and etapes:
                etapes[-1].update(sortie=e["sortie"], erreur=e["erreur"])

        try:
            if demo:
                from demo import AgentDemo
                agent_demo = AgentDemo({n: d.copy() for n, d in charger_exemples().items()})
                res = agent_demo.demander(demo, rappel)
            else:
                res = st.session_state.agent.demander(question, rappel)
            statut.update(label=f"Analyse terminée · {len(etapes)} étape(s)", state="complete")
        except Exception as ex:
            statut.update(label="Erreur", state="error")
            res = {"texte": f"❌ {ex}", "images": [], "figures": []}

        afficher_etapes(etapes)
        st.write_stream(ecrire_progressivement(res["texte"] or "(pas de réponse)"))
        afficher_graphiques(res.get("figures", []), res.get("images", []), len(historique))

    historique.append({"role": "assistant", "texte": res["texte"], "images": res.get("images", []),
                       "figures": res.get("figures", []), "etapes": etapes})

# Sans clé : proposer les autres démos sous la conversation
if not cle and historique:
    st.caption("🎬 Voir une autre démo :")
    cols = st.columns(len(SUGGESTIONS))
    for k, (icone, titre, q, scenario) in enumerate(SUGGESTIONS):
        if cols[k].button(f"{icone} {titre}", use_container_width=True, key=f"autre_demo_{k}"):
            st.session_state.question_attente = q
            st.session_state.demo_attente = scenario
            st.rerun()


# ------------------------------------------------------------------ Export du rapport
def markdown_vers_html(texte):
    sortie, liste = [], False
    for ligne in html.escape(texte).split("\n"):
        ligne = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", ligne)
        m = re.match(r"^(#{1,4})\s+(.*)", ligne)
        puce = re.match(r"^\s*[-*•]\s+(.*)", ligne) or re.match(r"^\s*\d+[.)]\s+(.*)", ligne)
        if puce and not liste:
            sortie.append("<ul>")
            liste = True
        if not puce and liste:
            sortie.append("</ul>")
            liste = False
        if m:
            n = min(len(m.group(1)) + 1, 4)
            sortie.append(f"<h{n}>{m.group(2)}</h{n}>")
        elif puce:
            sortie.append(f"<li>{puce.group(1)}</li>")
        elif ligne.strip():
            sortie.append(f"<p>{ligne}</p>")
    if liste:
        sortie.append("</ul>")
    return "\n".join(sortie)


def rapport_html():
    corps = []
    for m in historique:
        if m["role"] == "user":
            corps.append(f'<div class="q">❓ {html.escape(m["texte"])}</div>')
            continue
        corps.append(markdown_vers_html(m["texte"]))
        for f in m.get("figures", []):
            if pio:
                corps.append(pio.to_html(pio.from_json(f), full_html=False, include_plotlyjs="cdn"))
        for im in m.get("images", []):
            corps.append(f'<img src="data:image/png;base64,{base64.b64encode(im).decode()}">')
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Rapport Analyste IA</title><style>
body{{font-family:Inter,Segoe UI,sans-serif;max-width:960px;margin:40px auto;padding:0 20px;color:#222;line-height:1.6}}
h1{{color:#2E5EAA}} .q{{background:#EEF2FA;border-radius:12px;padding:12px 16px;margin:32px 0 12px;font-weight:600}}
img{{max-width:100%}}</style></head><body>
<h1>📊 Rapport Analyste IA</h1><p>{dt.date.today():%d/%m/%Y}</p>{"".join(corps)}</body></html>"""


if historique:
    with st.sidebar:
        st.download_button("📥 Rapport interactif (.html)", rapport_html(), "rapport_analyste_ia.html",
                           mime="text/html", use_container_width=True)
        md = f"# Rapport Analyste IA — {dt.date.today():%d/%m/%Y}\n\n" + "\n\n".join(
            ("## ❓ " if m["role"] == "user" else "") + m["texte"] for m in historique)
        st.download_button("📝 Rapport texte (.md)", md, "rapport_analyste_ia.md", use_container_width=True)
