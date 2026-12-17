"""Génère des données fictives pour tester l'agent : python generer_exemples.py"""
import os
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
dossier = os.path.join(os.path.dirname(__file__), "donnees_exemple")
os.makedirs(dossier, exist_ok=True)

# ---------------------------------------------------------------- Ventes 2025
produits = {"Riz 25kg": (18000, 14500), "Huile 5L": (9500, 7200), "Sucre 1kg": (900, 650),
            "Lait en poudre": (4200, 3000), "Savon carton": (12000, 8400), "Eau minérale pack": (2500, 1500),
            "Tomate concentrée": (6500, 4600), "Farine 50kg": (26000, 21500)}
regions = ["Lagos", "Abuja", "Port Harcourt", "Ibadan", "Kano"]
poids_region = [0.38, 0.22, 0.16, 0.14, 0.10]
clients = [f"CLI-{i:03d}" for i in range(1, 81)]
poids_clients = rng.pareto(1.3, len(clients)) + 0.1
poids_clients /= poids_clients.sum()
saison = {1: 0.85, 2: 0.80, 3: 0.95, 4: 1.0, 5: 0.95, 6: 0.90, 7: 0.85, 8: 0.90, 9: 1.0, 10: 1.05, 11: 1.20, 12: 1.45}

lignes = []
for date in pd.date_range("2025-01-01", "2025-12-31"):
    for _ in range(rng.poisson(9 * saison[date.month])):
        p = rng.choice(list(produits))
        prix, cout = produits[p]
        prix = round(prix * (1 + 0.004 * (date.month - 1)) * rng.uniform(0.95, 1.05))
        if date.month >= 9 and p == "Huile 5L":  # hausse du coût fournisseur en fin d'année
            cout *= 1.18
        lignes.append({"date": date.date(), "produit": p,
                       "region": rng.choice(regions, p=poids_region),
                       "client": rng.choice(clients, p=poids_clients),
                       "quantite": int(rng.integers(1, 25)), "prix_unitaire": prix,
                       "cout_unitaire": round(cout)})
ventes = pd.DataFrame(lignes)
ventes["chiffre_affaires"] = ventes.quantite * ventes.prix_unitaire
ventes["cout_total"] = ventes.quantite * ventes.cout_unitaire
ventes.to_csv(os.path.join(dossier, "ventes.csv"), index=False)

# ---------------------------------------------------------------- Charges mensuelles
mois = pd.period_range("2025-01", "2025-12", freq="M")
charges = pd.DataFrame({
    "mois": mois.astype(str),
    "salaires": np.round(4_200_000 + np.arange(12) * 40_000),
    "loyer": 1_500_000,
    "transport_logistique": np.round(rng.normal(1_300_000, 150_000, 12)),
    "marketing": np.round(rng.normal(600_000, 200_000, 12)),
    "electricite_carburant": np.round(rng.normal(850_000, 120_000, 12)),
    "amortissements": 700_000,
    "interets_emprunt": 320_000,
})
charges.loc[10, "marketing"] = 2_400_000  # campagne de fin d'année
charges.to_csv(os.path.join(dossier, "charges.csv"), index=False)

# ---------------------------------------------------------------- Écritures comptables (Q4)
ecr = []
piece = 1


def ecrire(date, lignes_ecr, libelle):
    global piece
    for compte, d, c in lignes_ecr:
        ecr.append({"piece": f"P{piece:04d}", "date": date, "compte": compte,
                    "libelle": libelle, "debit": d, "credit": c})
    piece += 1


for date in pd.bdate_range("2025-10-01", "2025-12-31"):
    v = int(rng.integers(300_000, 1_500_000))
    ecrire(date.date(), [(411000, v, 0), (701000, 0, v)], "Vente marchandises")
    if rng.random() < 0.5:
        a = int(rng.integers(200_000, 1_100_000))
        ecrire(date.date(), [(601000, a, 0), (401000, 0, a)], "Achat marchandises")
    if rng.random() < 0.4:
        e = int(rng.integers(200_000, 1_000_000))
        ecrire(date.date(), [(521000, e, 0), (411000, 0, e)], "Encaissement client")

# Anomalies volontaires à détecter
ecrire("2025-11-15", [(601000, 950_000, 0), (521000, 0, 950_000)], "Achat comptant (samedi)")
ecrire("2025-11-20", [(622000, 18_500_000, 0), (521000, 0, 18_500_000)], "Honoraires conseil")
ecrire("2025-12-05", [(411000, 780_000, 0), (701000, 0, 708_000)], "Vente marchandises")  # déséquilibrée
ecr.append({**ecr[30], "piece": f"P{piece:04d}"})  # doublon
ecr.append({**ecr[31], "piece": f"P{piece:04d}"})
pd.DataFrame(ecr).to_csv(os.path.join(dossier, "ecritures_comptables.csv"), index=False)

print(f"OK : {len(ventes)} ventes, 12 mois de charges, {len(ecr)} lignes d'écritures dans {dossier}")
