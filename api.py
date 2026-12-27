import itertools
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException

app = FastAPI(title="F1 Pit Strategy Engine")

# --- chargement des données ---
all_laps = pd.read_csv("data/laps_2023.csv")
usure = pd.read_csv("data/usure_par_circuit.csv", index_col=0).iloc[:, 0]

c2 = all_laps[(all_laps["lap_number"] > 1) & (~all_laps["is_pit_out_lap"]) & all_laps["lap_duration"].notna()].copy()
c2 = c2[c2["compound"].isin(["SOFT", "MEDIUM", "HARD"])]
med = c2.groupby("circuit")["lap_duration"].transform("median")
c2 = c2[c2["lap_duration"] < med * 1.07]
c2["gc"] = c2["circuit"] + "_" + c2["driver_number"].astype(str)

a = all_laps.sort_values(["circuit", "driver_number", "lap_number"]).copy()
a["gc"] = a["circuit"] + "_" + a["driver_number"].astype(str)
a["prev_dur"] = a.groupby("gc")["lap_duration"].shift(1)
a["prev_lap"] = a.groupby("gc")["lap_number"].shift(1)
base = c2.groupby("gc")["lap_duration"].median()
sorties = a[a["is_pit_out_lap"] & (a["lap_number"] > 2) & (a["prev_lap"] == a["lap_number"] - 1)].copy()
sorties["perte"] = sorties["prev_dur"] + sorties["lap_duration"] - 2 * sorties["gc"].map(base)
sorties = sorties.dropna(subset=["perte"])
sorties = sorties[(sorties["perte"] > 5) & (sorties["perte"] < 40)]
perte = sorties.groupby("circuit")["perte"].median()
nb_tours = all_laps.groupby("circuit")["lap_number"].max()

# --- simulation ---
max_vie = {"SOFT": 35, "MEDIUM": 33, "HARD": 45}
pneus = ["SOFT", "MEDIUM", "HARD"]

def temps_course(strategie, circuit, pit_loss, offset):
    u = usure[circuit]
    total = sum(offset[p] + u * age for p, n in strategie for age in range(n))
    return total + pit_loss * (len(strategie) - 1)

def valide(s):
    return len({p for p, n in s}) >= 2 and all(5 <= n <= max_vie[p] for p, n in s)

def toutes_strategies(nb):
    out = []
    for ps in itertools.product(pneus, repeat=2):
        for t in range(5, nb - 4):
            out.append([(ps[0], t), (ps[1], nb - t)])
    for ps in itertools.product(pneus, repeat=3):
        for t1 in range(5, nb - 9, 2):
            for t2 in range(5, nb - t1 - 4, 2):
                out.append([(ps[0], t1), (ps[1], t2), (ps[2], nb - t1 - t2)])
    return [s for s in out if valide(s)]

def meilleure(circ, nb_arrets, avance):
    n = int(nb_tours[circ])
    off = {"SOFT": avance, "MEDIUM": avance / 2, "HARD": 0.0}
    cc = [s for s in toutes_strategies(n) if len(s) - 1 == nb_arrets]
    return min(cc, key=lambda s: temps_course(s, circ, perte[circ], off))

def recommander(circ, avance=-0.2):
    off = {"SOFT": avance, "MEDIUM": avance / 2, "HARD": 0.0}
    b1, b2 = meilleure(circ, 1, avance), meilleure(circ, 2, avance)
    t1 = temps_course(b1, circ, perte[circ], off)
    t2 = temps_course(b2, circ, perte[circ], off)
    avantage = float(round(abs(t1 - t2), 1))
    return {
        "circuit": circ,
        "avance_soft_s": avance,
        "arrets_recommandes": 1 if t1 < t2 else 2,
        "strategie_1_arret": b1,
        "strategie_2_arrets": b2,
        "avantage_s": avantage,
        "decision": "nette" if avantage >= 8 else "serrée" if avantage >= 3 else "pile ou face",
    }

# --- routes ---
@app.get("/circuits")
def liste_circuits():
    return list(usure.index)

@app.get("/recommandation/{circuit}")
def route_recommandation(circuit: str, avance: float = -0.2):
    if circuit not in usure.index:
        raise HTTPException(status_code=404, detail="Circuit inconnu")
    return recommander(circuit, avance)


@app.get("/mdp/{circuit}")
def route_mdp(circuit: str, tour: int = 1, pneu: str = "MEDIUM", age: int = 0,
              deux_composes: bool = False, piste: str = "VERT", meteo: str = "SEC", avance: float = -0.2):
    from mdp import conseil, PNEUS, PISTE, METEO   # import ici : mdp.py importe api.py
    if circuit not in usure.index:
        raise HTTPException(status_code=404, detail="Circuit inconnu")
    if pneu not in PNEUS or piste not in PISTE or meteo not in METEO:
        raise HTTPException(status_code=422, detail="pneu, piste ou météo inconnus")
    return conseil(circuit, tour, pneu, age, deux_composes, piste, meteo, avance)
