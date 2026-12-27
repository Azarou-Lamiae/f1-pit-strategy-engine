"""Stratégie adaptative : MDP à horizon fini, résolu par récurrence arrière.

État     : (tour, pneu, âge, composés utilisés, état de piste, météo)
Action   : rester en piste, ou rentrer et choisir un composé
Coût     : secondes perdues (usure, rythme, météo, arrêt, trafic)
Position et écarts : calculés pendant la simulation contre des concurrents à plan fixe.

Toutes les valeurs de HYPOTHESES sont des suppositions, pas des mesures.
"""
from functools import lru_cache

import numpy as np

from api import all_laps, usure, perte, nb_tours, max_vie, recommander

PNEUS = ["SOFT", "MEDIUM", "HARD", "INTER"]
PISTE = ["VERT", "VSC", "SC"]
METEO = ["SEC", "PLUIE"]
RESTER = -1
RELAIS_MIN = 5

HYPOTHESES = {
    "p_sc": 0.4,             # au moins une Safety Car dans la course
    "p_vsc": 0.3,            # au moins une Virtual Safety Car
    "p_pluie": 0.15,         # au moins un épisode de pluie
    "duree_sc": 4, "duree_vsc": 2, "duree_pluie": 10,   # tours en moyenne
    "arret_sc": 0.5, "arret_vsc": 0.7,                  # coût d'un arrêt sous neutralisation
    "lent_sc": 0.4, "lent_vsc": 0.3, "lent_pluie": 0.1, # tour plus lent (temps total seulement)
    "slick_sous_pluie": 8.0, "inter_sur_sec": 5.0,      # s perdues par tour
    "max_vie_inter": 40,
    "p_trafic": 0.4, "perte_trafic": 1.5,               # après un arrêt en course normale
}

# temps de référence d'un tour : médiane des tours 2023 du circuit
tour_reference = all_laps.groupby("circuit")["lap_duration"].median()


def parametres(**modifs):
    return {**HYPOTHESES, **{k: v for k, v in modifs.items() if v is not None}}


def rythme(pneu, meteo, avance, h):
    base = {"SOFT": avance, "MEDIUM": avance / 2, "HARD": 0.0, "INTER": 0.0}[pneu]
    if meteo == "PLUIE" and pneu != "INTER":
        base += h["slick_sous_pluie"]
    if meteo == "SEC" and pneu == "INTER":
        base += h["inter_sur_sec"]
    return base


def vie_max(pneu, h):
    return h["max_vie_inter"] if pneu == "INTER" else max_vie[pneu]


def transitions(n, h):
    """Matrices de passage d'un tour au suivant : piste (3x3) et météo (2x2)."""
    debut = lambda p: 1 - (1 - p) ** (1 / n)
    s, v, r = debut(h["p_sc"]), debut(h["p_vsc"]), debut(h["p_pluie"])
    fs, fv, fr = 1 / h["duree_sc"], 1 / h["duree_vsc"], 1 / h["duree_pluie"]
    piste = np.array([[1 - s - (1 - s) * v, (1 - s) * v, s],
                      [fv, 1 - fv, 0],
                      [fs, 0, 1 - fs]])
    meteo = np.array([[1 - r, r], [fr, 1 - fr]])
    return piste, meteo


def regle_respectee(masque):
    # deux composés secs différents, sauf si les pneus pluie ont servi
    return bool(masque & 8) or bin(masque & 7).count("1") >= 2


def cout_arret(circuit, piste, h):
    facteur = {"VERT": 1.0, "VSC": h["arret_vsc"], "SC": h["arret_sc"]}[piste]
    return float(perte[circuit]) * facteur


@lru_cache(maxsize=16)
def _resoudre(circuit, avance, cle):
    h = dict(cle)
    n, u = int(nb_tours[circuit]), float(usure[circuit])
    A = max(vie_max(p, h) for p in PNEUS)
    T_piste, T_meteo = transitions(n, h)
    politique = np.full((n + 1, 4, A, 16, 3, 2), RESTER, dtype=np.int8)
    fin = np.array([0.0 if regle_respectee(m) else np.inf for m in range(16)])

    suivant = None
    for tour in range(n, 0, -1):
        cout = np.array([[rythme(p, w, avance, h) for w in METEO] for p in PNEUS])
        cout = cout[:, None, :] + u * np.arange(A)[None, :, None]        # (pneu, âge, météo)
        cout = np.broadcast_to(cout[:, :, None, None, :], (4, A, 16, 3, 2))
        if tour == n:
            V = cout + fin[None, None, :, None, None]
        else:
            # espérance sur la piste et la météo du tour suivant
            fini = np.where(np.isfinite(suivant), suivant, 1e9)
            E = np.einsum("pamij,si,wj->pamsw", fini, T_piste, T_meteo)
            options = np.full((5, 4, A, 16, 3, 2), np.inf)
            for i, p in enumerate(PNEUS):
                vm = vie_max(p, h)
                options[0, i, :vm - 1] = E[i, 1:vm]                     # rester
            if n - tour >= RELAIS_MIN:
                arret = np.array([cout_arret(circuit, s, h) for s in PISTE])
                arret[0] += h["p_trafic"] * h["perte_trafic"]
                for k in range(4):                                       # rentrer
                    nouveau = E[k, 0][[m | (1 << k) for m in range(16)]]
                    options[k + 1, :, RELAIS_MIN - 1:] = nouveau + arret[None, :, None]
            V = cout + options.min(axis=0)
            V = np.where(V > 1e8, np.inf, V)
            politique[tour] = options.argmin(axis=0) - 1
        suivant = V
    return suivant, politique, n


def resoudre(circuit, avance=-0.2, **modifs):
    h = parametres(**modifs)
    return _resoudre(circuit, avance, tuple(sorted(h.items())))


def depart(valeurs):
    return min(range(3), key=lambda i: valeurs[i, 0, 1 << i, 0, 0])


def conseil(circuit, tour, pneu, age, deux_composes=False, piste="VERT", meteo="SEC",
            avance=-0.2, **modifs):
    """Décision pour un état de course donné."""
    _, politique, n = resoudre(circuit, avance, **modifs)
    h = parametres(**modifs)
    i = PNEUS.index(pneu)
    tour = int(min(max(tour, 1), n))
    age = int(min(max(age, 0), vie_max(pneu, h) - 1))
    masque = 1 << i
    if deux_composes and i < 3:
        masque |= 1 << ((i + 1) % 3)
    a = int(politique[tour, i, age, masque, PISTE.index(piste), METEO.index(meteo)])
    return {"tour": tour, "tours_total": n, "pneu": pneu, "age": age,
            "usure_s": round(float(usure[circuit]) * age, 2),
            "action": "RESTER" if a == RESTER else f"RENTRER -> {PNEUS[a]}"}


def scenario(rng, n, h):
    T_piste, T_meteo = transitions(n, h)
    piste, meteo = [0], [0]
    cum_piste, cum_meteo = T_piste.cumsum(axis=1).tolist(), T_meteo.cumsum(axis=1).tolist()
    for a, b in rng.random((n - 1, 2)).tolist():
        c, d = cum_piste[piste[-1]], cum_meteo[meteo[-1]]
        piste.append(0 if a < c[0] else 1 if a < c[1] else 2)
        meteo.append(0 if b < d[0] else 1)
    return piste, meteo


@lru_cache(maxsize=64)
def reco(circuit, avance):
    return recommander(circuit, avance)   # calcul long : gardé en mémoire


def plan_fixe(circuit, avance, nb_arrets=None):
    r = reco(circuit, avance)
    k = nb_arrets or r["arrets_recommandes"]
    plan = r["strategie_1_arret" if k == 1 else "strategie_2_arrets"]
    arrets, tour = {}, 0
    for (_, duree), (p, _) in zip(plan[:-1], plan[1:]):
        tour += duree
        arrets[tour] = PNEUS.index(p)
    return PNEUS.index(plan[0][0]), arrets


def rouler(circuit, scen, avance, h, pneu, decider, trafic):
    """Temps perdu cumulé à chaque tour. trafic = tirages aléatoires, un par tour."""
    piste, meteo = scen
    u = float(usure[circuit])
    age, masque, total, cumul, arrets = 0, 1 << pneu, 0.0, [], []
    for t in range(len(piste)):
        total += rythme(PNEUS[pneu], METEO[meteo[t]], avance, h) + u * age
        a = RESTER
        if t < len(piste) - 1:
            a = decider(t + 1, pneu, age, masque, piste[t], meteo[t])
        if a == RESTER:
            age += 1
        else:
            total += cout_arret(circuit, PISTE[piste[t]], h)
            if piste[t] == 0 and trafic[t] < h["p_trafic"]:
                total += h["perte_trafic"]
            arrets.append((t + 1, PNEUS[a]))
            pneu, age, masque = a, 0, masque | (1 << a)
        cumul.append(total)
    return np.array(cumul), arrets


def simuler(circuit, scen, avance, h, politique, trafic):
    """MDP, plan fixe et concurrents sur un même scénario."""
    depart_mdp = depart(_resoudre(circuit, avance, tuple(sorted(h.items())))[0])

    def mdp(tour, pneu, age, masque, s, w):
        return int(politique[tour, pneu, min(age, politique.shape[2] - 1), masque, s, w])

    def fixe(nb_arrets=None, decalage=0):
        p0, arrets = plan_fixe(circuit, avance, nb_arrets)
        arrets = {t + decalage: p for t, p in arrets.items()}

        def decider(tour, pneu, age, masque, s, w):
            if w == 1 and pneu != 3:      # tout le monde chausse les pneus pluie
                return 3
            if w == 0 and pneu == 3:
                return 1
            return arrets.get(tour, RESTER)
        return p0, decider

    voitures = {"MDP": (depart_mdp, mdp), "Plan fixe": fixe(),
                "Rival 1 arrêt": fixe(1, -3), "Rival 2 arrêts": fixe(2, 3)}
    return {nom: rouler(circuit, scen, avance, h, p0, d, trafic) for nom, (p0, d) in voitures.items()}


def course_detaillee(circuit, avance=-0.2, graine=0, **modifs):
    """Un scénario tour par tour, avec position et écarts de la voiture MDP."""
    h = parametres(**modifs)
    _, politique, n = resoudre(circuit, avance, **modifs)
    rng = np.random.default_rng(graine)
    scen = scenario(rng, n, h)
    voitures = simuler(circuit, scen, avance, h, politique, rng.random(n))
    rivaux = [k for k in voitures if k.startswith("Rival")]
    lignes = []
    for t in range(n):
        ecarts = [float(voitures[k][0][t] - voitures["MDP"][0][t]) for k in rivaux]
        devant = [-e for e in ecarts if e < 0]
        derriere = [e for e in ecarts if e >= 0]
        lignes.append({"tour": t + 1, "piste": PISTE[scen[0][t]], "meteo": METEO[scen[1][t]],
                       "position": 1 + len(devant),
                       "ecart_devant_s": round(min(devant), 1) if devant else None,
                       "ecart_derriere_s": round(min(derriere), 1) if derriere else None})
    return {"tours": lignes, "arrets": voitures["MDP"][1]}


@lru_cache(maxsize=64)
def _evaluer(circuit, avance, cle, nb_sim, graine):
    h = dict(cle)
    _, politique, n = _resoudre(circuit, avance, cle)
    rng = np.random.default_rng(graine)
    pertes = {k: [] for k in ("MDP", "Plan fixe", "Rival 1 arrêt", "Rival 2 arrêts")}
    positions, temps_neutre = {k: [] for k in ("MDP", "Plan fixe")}, []
    for _ in range(nb_sim):
        scen = scenario(rng, n, h)
        v = simuler(circuit, scen, avance, h, politique, rng.random(n))
        for k in pertes:
            pertes[k].append(v[k][0][-1])
        for k in positions:
            positions[k].append(1 + sum(v[r][0][-1] < v[k][0][-1] for r in pertes if r.startswith("Rival")))
        lent = {0: 0, 1: h["lent_vsc"], 2: h["lent_sc"]}
        temps_neutre.append(sum(1 + lent[s] + h["lent_pluie"] * w for s, w in zip(*scen)))

    reference = float(tour_reference[circuit])
    mdp = np.array(pertes["MDP"])
    res = {}
    for k in ("MDP", "Plan fixe"):
        t = np.array(pertes[k])
        total = reference * np.array(temps_neutre) + t
        res[k] = {"temps_total_min": round(float(total.mean()) / 60, 2),
                  "perte_moyenne_s": round(float(t.mean()), 1),
                  "pire_5pct_s": round(float(np.percentile(t, 95)), 1),
                  "ecart_type_s": round(float(t.std()), 1),
                  "position_moyenne": round(float(np.mean(positions[k])), 2)}
    res["mdp_au_moins_aussi_bon_pct"] = round(float(np.mean(mdp <= np.array(pertes["Plan fixe"]) + 0.05)) * 100)
    return res


def evaluer(circuit, avance=-0.2, nb_sim=500, graine=0, **modifs):
    h = parametres(**modifs)
    return _evaluer(circuit, avance, tuple(sorted(h.items())), nb_sim, graine)


if __name__ == "__main__":
    for c in ["Spa-Francorchamps", "Austin", "Barcelona"]:
        print(c, evaluer(c))
