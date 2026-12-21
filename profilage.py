"""
Profilage automatique de n'importe quel fichier de données.

  1. Nettoyage : ligne d'en-tête retrouvée, lignes/colonnes vides supprimées, nombres « à la française »
     (1 234,56 DT) et dates (31/12/2025) convertis.
  2. Rôle de chaque colonne : date, montant, coût, quantité, client, produit, région, catégorie…
  3. Domaine du fichier : ventes, comptabilité, RH, stock, achats, trésorerie ou générique.
  4. Qualité des données : valeurs manquantes, doublons, valeurs aberrantes.

Utilisation :  df_propre, profil = profiler(df_brut, "ventes_2025.xlsx")
"""
import re
import unicodedata
import warnings

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- Vocabulaire
DOMAINES = {
    "ventes": ("Ventes / commercial", ["vente", "ca", "chiffre", "client", "commande", "facture", "produit", "article",
                                       "prix", "quantite", "qte", "remise", "panier", "revenue", "sales", "order",
                                       "customer", "invoice", "canal", "vendeur", "commercial"]),
    "comptabilite": ("Comptabilité", ["debit", "credit", "compte", "journal", "piece", "ecriture", "libelle", "solde",
                                       "lettrage", "exercice", "account", "ledger", "balance", "tva"]),
    "rh": ("Ressources humaines", ["employe", "salarie", "matricule", "salaire", "poste", "departement", "service",
                                   "embauche", "contrat", "absence", "conge", "anciennete", "sexe", "genre", "age",
                                   "employee", "salary", "hire", "grade", "prime"]),
    "stock": ("Stock / inventaire", ["stock", "inventaire", "entrepot", "magasin", "seuil", "reappro", "sku",
                                     "emplacement", "lot", "peremption", "disponible", "warehouse", "inventory",
                                     "reference", "designation", "unite"]),
    "achats": ("Achats / fournisseurs", ["fournisseur", "achat", "bon_commande", "livraison", "delai", "supplier",
                                         "purchase", "reception", "approvisionnement"]),
    "charges": ("Charges / dépenses", ["charge", "depense", "loyer", "amortissement", "interet", "electricite",
                                       "carburant", "marketing", "assurance", "frais", "honoraires", "telecom",
                                       "entretien", "budget", "expense"]),
    "tresorerie": ("Trésorerie / banque", ["banque", "encaissement", "decaissement", "virement", "cheque", "releve",
                                           "tresorerie", "caisse", "operation", "bank", "cash", "paiement"]),
}

ROLES = {  # rôle : mots-clés recherchés dans le nom normalisé de la colonne (ordre = priorité)
    "debit": ["debit"],
    "credit": ["credit"],
    "date": ["date", "jour", "mois", "periode", "day", "month", "datetime", "timestamp", "created", "echeance"],
    "cout": ["cout", "cost", "prix_achat", "pa", "cogs", "achat_ht", "prix_revient"],
    "montant": ["montant", "chiffre_affaires", "ca", "total", "ttc", "ht", "revenue", "sales", "amount", "valeur",
                "salaire", "salary", "solde", "net", "brut", "recette", "depense", "prix", "price", "tarif"],
    "quantite": ["quantite", "qte", "qty", "quantity", "nombre", "nb", "volume", "unites", "stock", "colis"],
    "identifiant": ["id", "code", "num", "numero", "ref", "matricule", "piece", "n", "no", "cle", "key"],
    "client": ["client", "customer", "acheteur", "patient", "beneficiaire"],
    "employe": ["employe", "salarie", "employee", "nom", "prenom", "agent"],
    "fournisseur": ["fournisseur", "supplier", "vendor"],
    "produit": ["produit", "article", "product", "item", "sku", "designation", "libelle_article", "service_vendu"],
    "lieu": ["region", "ville", "pays", "gouvernorat", "zone", "city", "country", "wilaya", "agence", "site",
             "magasin", "entrepot", "delegation"],
    "categorie": ["categorie", "category", "type", "famille", "segment", "canal", "departement", "service",
                  "statut", "status", "poste", "classe", "groupe", "mode", "sexe", "genre"],
    "compte": ["compte", "account"],
    "seuil": ["seuil", "minimum", "min_stock", "alerte"],
    "texte": ["libelle", "description", "commentaire", "remarque", "observation", "note", "adresse", "email",
              "telephone", "tel"],
}
ROLES_DIMENSION = ["produit", "client", "lieu", "categorie", "fournisseur", "employe", "compte"]


def normaliser(nom) -> str:
    """'Chiffre d’Affaires (TTC)' -> 'chiffre_d_affaires_ttc'"""
    s = re.sub(r"['’`]", " ", str(nom))                               # d'embauche -> d embauche
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)                    # OrderDate -> Order_Date
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)                 # HTTPCode -> HTTP_Code
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "colonne"


def _mots(nom_norm: str) -> list:
    return [m for m in nom_norm.split("_") if m]


def _correspond(nom_norm: str, cles: list) -> bool:
    mots = _mots(nom_norm)
    for cle in cles:
        if "_" in cle:
            if cle in nom_norm:
                return True
        elif cle in mots or (len(cle) >= 5 and any(m.startswith(cle) for m in mots)):
            return True
    return False


# --------------------------------------------------------------------------- Nettoyage
def _retrouver_entete(df: pd.DataFrame) -> pd.DataFrame:
    """Fichiers Excel avec un titre au-dessus du tableau : on cherche la vraie ligne d'en-tête."""
    noms = [str(c) for c in df.columns]
    if sum(n.startswith("Unnamed") for n in noms) < len(noms) / 2 or len(df) < 3:
        return df
    meilleure, score_max = None, 0
    for i in range(min(15, len(df))):
        ligne = df.iloc[i]
        score = sum(isinstance(v, str) and v.strip() != "" for v in ligne)
        if score > score_max:
            meilleure, score_max = i, score
    if meilleure is None or score_max < 2:
        return df
    entete = [str(v).strip() if pd.notna(v) else f"colonne_{j + 1}" for j, v in enumerate(df.iloc[meilleure])]
    corps = df.iloc[meilleure + 1:].reset_index(drop=True)
    corps.columns = entete
    return corps


_RE_NOMBRE = re.compile(r"^[+-]?[\d\s.,]+$")


def _vers_nombre(serie: pd.Series):
    """Convertit '1 234,56 DT', '1,234.56', '15%', '(500)' en nombres. Renvoie None si ce n'est pas numérique."""
    s = serie.dropna().astype(str).str.strip()
    s = s[s != ""]
    if s.empty:
        return None
    nettoye = (s.str.replace("\u00a0", " ", regex=False).str.replace("\u202f", " ", regex=False)
                .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
                .str.replace(r"(?i)\s*(dt|tnd|eur|euro|€|\$|usd|mad|dh|da|fcfa|xof|%|dinars?)\s*$", "", regex=True)
                .str.replace(r"(?i)^(dt|tnd|eur|€|\$|usd)\s*", "", regex=True))
    if (nettoye.str.match(_RE_NOMBRE)).mean() < 0.9:
        return None

    # Le séparateur décimal se décide pour TOUTE la colonne, pas valeur par valeur :
    # « 890,000 » vaut 890 si une autre valeur de la colonne s'écrit « 1 250,500 ».
    v = nettoye.str.replace(" ", "", regex=False)
    milliers_espace = nettoye.str.contains(r"\d \d{3}").any()
    virgule_decimale = (milliers_espace or v.str.contains(r",\d{1,2}$|,\d{4,}$").any()
                        or v.str.contains(r"^-?\d{4,},").any() or v.str.contains(r"\.\d{3},").any())
    virgule_milliers = (v.str.count(",") > 1).any() or v.str.contains(r",\d{3}\.").any()
    if virgule_milliers and not virgule_decimale:
        mode = "virgule_milliers"
    elif virgule_decimale or v.str.contains(",").any():
        mode = "virgule_decimale"   # usage français par défaut
    else:
        mode = "point"

    def convertir(x: str):
        x = x.replace(" ", "")
        if mode == "virgule_milliers":
            x = x.replace(",", "")
        elif mode == "virgule_decimale":
            x = x.replace(".", "").replace(",", ".") if "," in x else (x.replace(".", "") if x.count(".") > 1 else x)
        elif x.count(".") > 1:
            x = x.replace(".", "")
        try:
            return float(x)
        except ValueError:
            return np.nan

    valeurs = nettoye.map(convertir)
    if valeurs.notna().mean() < 0.9:
        return None
    resultat = pd.Series(np.nan, index=serie.index, dtype="float64")
    resultat.loc[valeurs.index] = valeurs.astype("float64")
    return resultat


def _vers_date(serie: pd.Series, nom_norm: str):
    s = serie.dropna().astype(str).str.strip()
    s = s[s != ""]
    if s.empty or s.str.len().median() < 6:
        return None
    if not _correspond(nom_norm, ROLES["date"]) and not s.str.contains(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}").mean() > 0.8:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        iso = s.str.match(r"^\d{4}-\d{2}-\d{2}").mean() > 0.8
        dates = pd.to_datetime(serie, errors="coerce", dayfirst=not iso, format="ISO8601" if iso else None)
    return dates if dates.notna().sum() >= 0.8 * len(s) else None


def nettoyer(df: pd.DataFrame):
    """Nettoie un DataFrame brut. Renvoie (df_propre, liste des actions effectuées)."""
    actions = []
    df = _retrouver_entete(df.copy())
    n0, c0 = df.shape
    df = df.dropna(how="all").dropna(axis=1, how="all")
    vides = [c for c in df.columns if str(c).startswith("Unnamed")
             and df[c].astype(str).str.strip().replace("nan", "").eq("").all()]
    df = df.drop(columns=vides)
    if n0 - len(df):
        actions.append(f"{n0 - len(df)} ligne(s) vide(s) supprimée(s)")
    if c0 - df.shape[1]:
        actions.append(f"{c0 - df.shape[1]} colonne(s) vide(s) supprimée(s)")

    # Noms de colonnes propres et uniques
    nouveaux, vus = [], {}
    for c in df.columns:
        n = normaliser(c)
        vus[n] = vus.get(n, 0) + 1
        nouveaux.append(n if vus[n] == 1 else f"{n}_{vus[n]}")
    if nouveaux != list(df.columns):
        actions.append("noms de colonnes normalisés (minuscules, sans accents ni espaces)")
    df.columns = nouveaux

    for c in df.columns:
        col = df[c]
        if pd.api.types.is_numeric_dtype(col) or pd.api.types.is_datetime64_any_dtype(col) or pd.api.types.is_bool_dtype(col):
            continue
        df[c] = col.astype("object").where(col.notna(), None)
        df[c] = df[c].map(lambda v: v.strip() if isinstance(v, str) else v)
        dates = _vers_date(df[c], c)
        if dates is not None:
            df[c] = dates
            actions.append(f"« {c} » converti en dates")
            continue
        nombres = _vers_nombre(df[c])
        if nombres is not None:
            df[c] = nombres
            actions.append(f"« {c} » converti en nombres")
    df = df.reset_index(drop=True)
    return df, actions


# --------------------------------------------------------------------------- Rôles et domaine
def _role(nom: str, serie: pd.Series) -> str:
    n = len(serie)
    if pd.api.types.is_datetime64_any_dtype(serie):
        return "date"
    if pd.api.types.is_bool_dtype(serie):
        return "categorie"
    numerique = pd.api.types.is_numeric_dtype(serie)
    if numerique:
        for role in ("debit", "credit", "cout", "quantite", "seuil", "montant"):
            if _correspond(nom, ROLES[role]):
                return role
        if _correspond(nom, ROLES["identifiant"]) or _correspond(nom, ROLES["compte"]):
            return "identifiant" if not _correspond(nom, ROLES["compte"]) else "compte"
        valeurs = serie.dropna()
        if len(valeurs) >= 20 and (valeurs % 1 == 0).all() and valeurs.nunique() > 0.98 * len(valeurs) \
                and (valeurs.is_monotonic_increasing or valeurs.is_monotonic_decreasing):
            return "identifiant"
        if not valeurs.empty and valeurs.between(1900, 2100).all() and (valeurs % 1 == 0).all() and valeurs.nunique() <= 30:
            return "annee"
        if _correspond(nom, ["age", "anciennete", "taux", "pourcentage", "note", "score", "duree", "delai"]):
            return "indicateur"
        return "mesure"
    # texte
    if _correspond(nom, ROLES["date"]):
        return "texte"
    for role in ("client", "fournisseur", "produit", "lieu", "compte", "employe", "categorie"):
        if _correspond(nom, ROLES[role]):
            return role
    if _correspond(nom, ROLES["identifiant"]):
        return "identifiant"
    if _correspond(nom, ROLES["texte"]):
        return "texte"
    uniques = serie.nunique(dropna=True)
    if uniques <= max(30, 0.05 * n):
        return "categorie"
    if uniques > 0.9 * n:
        return "identifiant"
    return "texte"


def _domaine(colonnes: list, nom_fichier: str):
    fichier = normaliser(nom_fichier.rsplit(".", 1)[0])
    scores = {}
    for d, (_, mots) in DOMAINES.items():
        scores[d] = sum(1 for c in colonnes for m in mots if _correspond(c, [m]))
        scores[d] += 2 * sum(1 for m in mots if _correspond(fichier, [m]))   # le nom du fichier compte double
    debit_credit = {r for c in colonnes for r in ("debit", "credit") if _correspond(c, [r])}
    if {"debit", "credit"} <= debit_credit:
        scores["comptabilite"] += 5
    elif not any(_correspond(c, ["compte", "account", "journal", "ecriture"]) for c in colonnes):
        scores["comptabilite"] = 0   # un simple « libellé » ne fait pas une comptabilité
    meilleur = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[meilleur] == 0:
        return "generique", 0.0
    return meilleur, round(scores[meilleur] / total, 2)


def _choisir(roles: dict, df: pd.DataFrame, role: str, preferes: list = ()):
    candidats = [c for c, r in roles.items() if r == role]
    for p in preferes:
        for c in candidats:
            if _correspond(c, [p]):
                return c
    if not candidats:
        return None
    return max(candidats, key=lambda c: df[c].abs().sum() if pd.api.types.is_numeric_dtype(df[c]) else df[c].notna().sum())


# --------------------------------------------------------------------------- Qualité
VIDES_NORMAUX = ["sortie", "depart", "fin", "remarque", "commentaire", "observation", "note", "complement",
                 "avoir", "remise", "date_fin", "resiliation"]   # colonnes souvent vides par nature


def _qualite(df: pd.DataFrame, roles: dict) -> dict:
    manquants = (df[[c for c in df.columns if not _correspond(c, VIDES_NORMAUX)]].isna().mean() * 100).round(1)
    manquants = manquants[manquants > 0].sort_values(ascending=False)
    try:
        doublons = int(df.duplicated().sum())
    except TypeError:
        doublons = 0
    aberrants = {}
    for c, r in roles.items():
        if r in ("montant", "cout", "quantite", "mesure", "debit", "credit"):
            v = df[c].dropna()
            v = v[v != 0]
            if len(v) >= 20:
                if r in ("montant", "cout", "debit", "credit") and (v > 0).all():
                    v = np.log(v)          # montants très asymétriques : on raisonne en ordre de grandeur
                med = v.median()
                mad = (v - med).abs().median()
                if mad > 0:
                    n = int(((v - med).abs() / (1.4826 * mad) > 4.5).sum())
                    if 0 < n <= max(1, 0.02 * len(v)):   # au-delà de 2 %, c'est la distribution, pas une anomalie
                        aberrants[c] = n
    score = 100 - min(40, manquants.mean() if len(manquants) else 0) - min(30, doublons / max(len(df), 1) * 300) \
        - min(20, sum(aberrants.values()) / max(len(df), 1) * 200)
    return {"manquants": manquants.to_dict(), "doublons": doublons, "aberrants": aberrants,
            "score": int(max(0, round(score)))}


# --------------------------------------------------------------------------- Point d'entrée
def profiler(df_brut: pd.DataFrame, nom_fichier: str = ""):
    """Nettoie le fichier et décrit son contenu. Renvoie (df_propre, profil)."""
    df, actions = nettoyer(df_brut)
    roles = {c: _role(c, df[c]) for c in df.columns}
    domaine, confiance = _domaine(list(df.columns), nom_fichier)
    if domaine == "generique":
        signes = [c for c, r in roles.items() if r in ("montant", "mesure") and (df[c] < 0).mean() > 0.2
                  and (df[c] > 0).mean() > 0.2]
        if signes and any(r == "date" for r in roles.values()):
            domaine, confiance = "tresorerie", 0.5   # entrées et sorties d'argent datées

    dates = [c for c, r in roles.items() if r == "date"]
    secondaires = ["naissance", "sortie", "fin", "prevue", "echeance", "reception", "livraison", "expiration",
                   "peremption", "birth"]
    principales = [c for c in dates if not _correspond(c, secondaires)] or dates
    preferes_date = {"rh": ["embauche", "entree", "hire"], "achats": ["commande", "achat", "facture"]}.get(
        domaine, []) + ["date", "jour", "mois", "operation"]
    date = next((c for p in preferes_date for c in principales if _correspond(c, [p])), principales[0] if principales else None)
    cout = _choisir(roles, df, "cout")
    quantite = _choisir(roles, df, "quantite")
    preferes = {"ventes": ["chiffre_affaires", "ca", "montant", "total", "ttc", "ht", "vente", "revenue"],
                "rh": ["salaire", "net", "brut"], "achats": ["montant", "total", "ttc", "ht"],
                "tresorerie": ["montant", "solde"]}.get(domaine, ["montant", "total", "valeur"])
    montant = _choisir(roles, df, "montant", preferes)

    # Montant calculé quand il n'existe pas : prix × quantité
    prix = next((c for c, r in roles.items() if r == "montant" and _correspond(c, ["prix", "price", "tarif"])), None)
    if quantite and prix and (montant is None or montant == prix):
        df["montant_calcule"] = df[prix] * df[quantite]
        roles["montant_calcule"] = "montant"
        montant = "montant_calcule"
        actions.append(f"montant calculé : {prix} × {quantite}")
    if montant is None and domaine != "comptabilite":
        mesures = [c for c, r in roles.items() if r == "mesure"]
        montant = max(mesures, key=lambda c: df[c].abs().sum()) if mesures else None
    if cout and quantite and montant and _correspond(cout, ["unitaire", "prix_achat", "pa"]) \
            and not _correspond(montant, ["prix", "unitaire"]):
        df["cout_total_calcule"] = df[cout] * df[quantite]
        roles["cout_total_calcule"] = "cout"
        cout = "cout_total_calcule"
        actions.append("coût total calculé : coût unitaire × quantité")

    dimensions = sorted(
        [c for c, r in roles.items() if r in ROLES_DIMENSION and 2 <= df[c].nunique() <= max(500, len(df) // 2)
         and not (r == "employe" and df[c].nunique() > 0.5 * len(df))],
        key=lambda c: (ROLES_DIMENSION.index(roles[c]), df[c].nunique()))

    profil = {
        "fichier": nom_fichier,
        "domaine": domaine,
        "domaine_libelle": DOMAINES[domaine][0] if domaine in DOMAINES else "Données générales",
        "confiance": confiance,
        "lignes": len(df),
        "colonnes": df.shape[1],
        "roles": roles,
        "date": date,
        "montant": montant,
        "cout": cout,
        "quantite": quantite,
        "debit": _choisir(roles, df, "debit"),
        "credit": _choisir(roles, df, "credit"),
        "seuil": _choisir(roles, df, "seuil"),
        "dimensions": dimensions,
        "actions": actions,
        "qualite": _qualite(df, roles),
    }
    if date:
        d = df[date].dropna()
        profil["periode"] = (d.min(), d.max()) if not d.empty else None
    return df, profil


def resumer_profil(nom: str, profil: dict) -> str:
    """Texte court ajouté au prompt de l'agent pour qu'il comprenne le fichier."""
    roles = ", ".join(f"{c} = {r}" for c, r in profil["roles"].items())
    lignes = [f"- `{nom}` : {profil['lignes']} lignes, domaine détecté : {profil['domaine_libelle']}.",
              f"  Rôles des colonnes : {roles}."]
    cles = [f"{k} = `{profil[k]}`" for k in ("date", "montant", "cout", "quantite", "debit", "credit") if profil.get(k)]
    if cles:
        lignes.append("  Colonnes clés : " + ", ".join(cles) + ".")
    q = profil["qualite"]
    if q["manquants"] or q["doublons"]:
        lignes.append(f"  Qualité : {q['doublons']} doublon(s), valeurs manquantes dans "
                      f"{', '.join(list(q['manquants'])[:5]) or 'aucune colonne'}.")
    return "\n".join(lignes)


# --------------------------------------------------------------------------- Lecture
def lire_fichier(nom: str, contenu: bytes) -> dict:
    """Lit un CSV ou un Excel (toutes les feuilles). Renvoie {nom_de_table: DataFrame brut}."""
    import io
    base = normaliser(nom.rsplit(".", 1)[0])
    if nom.lower().endswith((".xlsx", ".xlsm", ".xls")):
        feuilles = pd.read_excel(io.BytesIO(contenu), sheet_name=None)
        feuilles = {f: d for f, d in feuilles.items() if not d.dropna(how="all").empty}
        if len(feuilles) == 1:
            return {base: next(iter(feuilles.values()))}
        return {f"{base}_{normaliser(f)}": d for f, d in feuilles.items()}
    for encodage in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            texte = contenu.decode(encodage)
            break
        except UnicodeDecodeError:
            continue
    echantillon = texte[:5000]
    sep = max([";", ",", "\t", "|"], key=echantillon.count)
    return {base: pd.read_csv(io.StringIO(texte), sep=sep, engine="python", skip_blank_lines=False,
                              on_bad_lines="skip")}
