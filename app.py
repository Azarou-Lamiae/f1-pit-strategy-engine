import os
from functools import lru_cache

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, dcc, html, Input, Output

from api import recommander, usure, perte, nb_tours
from mdp import PNEUS, HYPOTHESES, conseil, evaluer, course_detaillee

app = Dash(__name__)
server = app.server  # utile plus tard pour Docker / déploiement

COULEURS = {"SOFT": "#e10600", "MEDIUM": "#f5c400", "HARD": "#bbbbbb"}
COULEURS_DECISION = {"nette": "#1a8f3c", "serrée": "#d98000", "pile ou face": "#c0392b"}


@lru_cache(maxsize=512)
def reco_cache(circuit, avance):
    # même circuit + même avance = on ne recalcule pas
    return recommander(circuit, avance)


def charger_backtest():
    try:
        return pd.read_csv("results/backtest_2024.csv")
    except Exception:
        return None


def tableau_backtest():
    df = charger_backtest()
    if df is None:
        return html.P("Fichier results/backtest_2024.csv introuvable.")
    entetes = ["Circuit", "Arrêts réels", "Arrêts modèle", "Bon ?", "Écart (s)", "Avantage 1 vs 2 (s)"]
    lignes = [html.Tr([html.Th(h, style={"textAlign": "left", "padding": "4px 8px"}) for h in entetes])]
    for _, r in df.iterrows():
        lignes.append(html.Tr([
            html.Td(r["circuit"], style={"padding": "4px 8px"}),
            html.Td(int(r["nb_arrets_reel"]), style={"padding": "4px 8px"}),
            html.Td(int(r["nb_arrets_modele"]), style={"padding": "4px 8px"}),
            html.Td("oui" if r["ok"] else "non", style={"padding": "4px 8px"}),
            html.Td(r["ecart_vs_meilleure"], style={"padding": "4px 8px"}),
            html.Td(r["avantage_meilleur_nb_arrets_s"], style={"padding": "4px 8px"}),
        ]))
    return html.Table(lignes, style={"borderCollapse": "collapse", "fontSize": "14px"})


def barre(strategie, nom, fig):
    for pneu, n in strategie:
        fig.add_trace(go.Bar(
            y=[nom], x=[n], orientation="h",
            marker_color=COULEURS[pneu], marker_line_color="white", marker_line_width=2,
            text=f"{pneu} {n}", textposition="inside", insidetextanchor="middle",
            hovertemplate=f"{pneu} : {n} tours<extra></extra>",
            showlegend=False,
        ))



def curseur(ident, texte, valeur):
    return html.Div([html.P(texte), dcc.Slider(
        id=ident, min=0, max=1, step=0.05, value=valeur,
        marks={0: "0 %", 0.5: "50 %", 1: "100 %"})])


def liste(ident, options, valeur):
    return dcc.Dropdown(id=ident, options=options, value=valeur, clearable=False)


def section_mdp():
    return html.Div([
        html.H3("Planificateur adaptatif (MDP)", style={"marginTop": "40px"}),
        html.P("Il redécide à chaque tour selon la Safety Car, la VSC et la pluie. Il utilise le circuit "
               "et l'avance du SOFT choisis plus haut. Les probabilités, le trafic et les concurrents "
               "sont des hypothèses."),
        curseur("p_sc", "Probabilité d'une Safety Car dans la course", HYPOTHESES["p_sc"]),
        curseur("p_vsc", "Probabilité d'une Virtual Safety Car", HYPOTHESES["p_vsc"]),
        curseur("p_pluie", "Probabilité de pluie", HYPOTHESES["p_pluie"]),

        html.H4("État actuel de la course"),
        html.P("Tour"), dcc.Input(id="tour", type="number", min=1, value=25),
        html.P("Âge du pneu (tours)"), dcc.Input(id="age", type="number", min=0, value=20),
        html.P("Pneu"), liste("pneu", PNEUS, "MEDIUM"),
        html.P("Piste"), liste("piste", ["VERT", "VSC", "SC"], "VERT"),
        html.P("Météo"), liste("meteo", ["SEC", "PLUIE"], "SEC"),
        dcc.Checklist(id="deux", options=[{"label": " deux composés secs déjà utilisés", "value": "oui"}], value=[]),
        html.Div(id="conseil", style={"fontSize": "20px", "fontWeight": "bold", "marginTop": "12px"}),

        html.H4("Évaluation sur 500 courses simulées"),
        dcc.Loading(html.Div(id="evaluation")),

        html.H4("Une course tour par tour (contre deux rivaux)"),
        html.P("Numéro du scénario"), dcc.Input(id="graine", type="number", min=0, value=1),
        dcc.Loading(html.Div([html.Div(id="arrets"),
                              dcc.Graph(id="course", config={"displayModeBar": False})])),
    ])


app.layout = html.Div([
    html.H2("F1 Pit Strategy Engine"),
    html.P("À quel tour s'arrêter, avec quels pneus ? Modèle d'usure estimé sur la saison 2023, "
           "testé sur des courses 2024."),

    html.P("Choisis un circuit :"),
    dcc.Dropdown(
        id="circuit",
        options=[{"label": c, "value": c} for c in usure.index],
        value="Spa-Francorchamps",
        clearable=False,
    ),

    html.P("Avance du SOFT sur le HARD (s par tour) :", style={"marginTop": "25px"}),
    dcc.Slider(
        id="avance",
        min=-0.8, max=0, step=0.1, value=-0.2,
        marks={round(-0.1 * i, 1): str(round(-0.1 * i, 1)) for i in range(9)},
    ),
    html.P("Cette avance n'a pas pu être mesurée dans les données : c'est une hypothèse. "
           "Déplace le curseur pour voir si la décision change.",
           style={"fontSize": "13px", "color": "#666"}),

    dcc.Loading(html.Div([
        html.Div(id="resultat", style={"marginTop": "20px", "fontSize": "20px", "fontWeight": "bold"}),
        html.Div(id="infos", style={"fontSize": "14px", "color": "#444", "marginTop": "6px"}),
        dcc.Graph(id="graphique", config={"displayModeBar": False}),
    ])),

    html.H4("Comment lire la décision", style={"marginTop": "30px"}),
    html.Ul([
        html.Li("nette : le modèle prévoit au moins 8 s d'écart entre 1 et 2 arrêts."),
        html.Li("serrée : entre 3 et 8 s."),
        html.Li("pile ou face : moins de 3 s, ce qui est du même ordre que les aléas d'une course."),
    ], style={"fontSize": "14px"}),

    html.H4("Backtest sur des courses 2024 (jamais vues par le modèle)", style={"marginTop": "30px"}),
    tableau_backtest(),
    html.P("Seulement 6 courses, donc un résultat change le score de 17 points. "
           "Silverstone (pluie) et Suzuka (données incomplètes) sont exclus. "
           "La « vraie » stratégie vient d'un ou deux pilotes.",
           style={"fontSize": "13px", "color": "#666"}),

    html.H4("Limites du modèle", style={"marginTop": "30px"}),
    html.Ul([
        html.Li("Le poids d'essence, le trafic et la différence MEDIUM/HARD ne sont pas modélisés."),
        html.Li("Le modèle prédit souvent moins d'arrêts que les équipes (biais constaté en 2023 et 2024)."),
        html.Li("L'usure est probablement surestimée sur certains circuits (Spa notamment)."),
        html.Li("La recommandation du haut ne gère que 1 ou 2 arrêts, sans pluie ni Safety Car (voir le planificateur plus bas)."),
    ], style={"fontSize": "13px", "color": "#444"}),
    section_mdp(),
], style={"maxWidth": "760px", "margin": "40px auto", "fontFamily": "sans-serif", "padding": "0 15px"})


@app.callback(
    Output("resultat", "children"),
    Output("resultat", "style"),
    Output("infos", "children"),
    Output("graphique", "figure"),
    Input("circuit", "value"),
    Input("avance", "value"),
)
def afficher(circuit, avance):
    avance = round(float(avance), 1)  # évite -0.30000000000000004
    r = reco_cache(circuit, avance)

    texte = f"{r['arrets_recommandes']} arrêt(s) recommandé(s), avantage {r['avantage_s']} s : {r['decision']}"
    style = {"marginTop": "20px", "fontSize": "20px", "fontWeight": "bold",
             "color": COULEURS_DECISION[r["decision"]]}
    infos = (f"{int(nb_tours[circuit])} tours · usure {usure[circuit]:.3f} s/tour · "
             f"temps perdu par arrêt {perte[circuit]:.1f} s")

    fig = go.Figure()
    barre(r["strategie_1_arret"], "1 arrêt", fig)
    barre(r["strategie_2_arrets"], "2 arrêts", fig)
    fig.update_layout(
        barmode="stack", xaxis_title="Tours", height=250,
        margin=dict(l=10, r=10, t=10, b=40),
        yaxis=dict(autorange="reversed"),
        plot_bgcolor="white",
    )
    return texte, style, infos, fig


HASARDS = [Input("circuit", "value"), Input("avance", "value"), Input("p_sc", "value"),
           Input("p_vsc", "value"), Input("p_pluie", "value")]


@app.callback(Output("conseil", "children"), *HASARDS,
              Input("tour", "value"), Input("age", "value"), Input("pneu", "value"),
              Input("piste", "value"), Input("meteo", "value"), Input("deux", "value"))
def afficher_conseil(circuit, avance, p_sc, p_vsc, p_pluie, tour, age, pneu, piste, meteo, deux):
    if tour is None or age is None:
        return "Renseigne le tour et l'âge du pneu."
    r = conseil(circuit, tour, pneu, age, bool(deux), piste, meteo, round(float(avance), 1),
                p_sc=p_sc, p_vsc=p_vsc, p_pluie=p_pluie)
    return (f"Tour {r['tour']}/{r['tours_total']} · {pneu} de {r['age']} tours "
            f"(perte d'usure {r['usure_s']} s/tour) : {r['action']}")


@app.callback(Output("evaluation", "children"), *HASARDS)
def afficher_evaluation(circuit, avance, p_sc, p_vsc, p_pluie):
    r = evaluer(circuit, round(float(avance), 1), p_sc=p_sc, p_vsc=p_vsc, p_pluie=p_pluie)
    noms = {"temps_total_min": "Temps final estimé (min)", "perte_moyenne_s": "Temps perdu moyen (s)",
            "pire_5pct_s": "Seuil des 5 % pires cas (s)", "ecart_type_s": "Risque : écart-type (s)",
            "position_moyenne": "Position moyenne (sur 3)"}
    cellule = {"padding": "4px 10px", "textAlign": "left"}
    lignes = [html.Tr([html.Th("", style=cellule), html.Th("MDP", style=cellule), html.Th("Plan fixe", style=cellule)])]
    for k, nom in noms.items():
        lignes.append(html.Tr([html.Td(nom, style=cellule), html.Td(r["MDP"][k], style=cellule),
                               html.Td(r["Plan fixe"][k], style=cellule)]))
    return [html.Table(lignes), html.P(f"Robustesse : le MDP fait au moins aussi bien que le plan fixe "
                                       f"dans {r['mdp_au_moins_aussi_bon_pct']} % des courses.")]


@app.callback(Output("arrets", "children"), Output("course", "figure"), *HASARDS, Input("graine", "value"))
def afficher_course(circuit, avance, p_sc, p_vsc, p_pluie, graine):
    r = course_detaillee(circuit, round(float(avance), 1), int(graine or 0),
                         p_sc=p_sc, p_vsc=p_vsc, p_pluie=p_pluie)
    d = pd.DataFrame(r["tours"])
    fig = go.Figure(go.Scatter(
        x=d["tour"], y=d["position"], mode="lines+markers", line_shape="hv",
        customdata=d[["piste", "meteo", "ecart_devant_s", "ecart_derriere_s"]].fillna("-"),
        hovertemplate="Tour %{x} · P%{y}<br>Piste %{customdata[0]} · %{customdata[1]}"
                      "<br>Devant : %{customdata[2]} s<br>Derrière : %{customdata[3]} s<extra></extra>"))
    fig.update_layout(height=250, xaxis_title="Tours", yaxis=dict(title="Position", autorange="reversed", dtick=1),
                      margin=dict(l=10, r=10, t=10, b=40), plot_bgcolor="white")
    arrets = ", ".join(f"tour {t} ({p})" for t, p in r["arrets"]) or "aucun"
    return f"Arrêts du MDP : {arrets}", fig


if __name__ == "__main__":
    app.run(debug=os.environ.get("DASH_DEBUG", "1") == "1")