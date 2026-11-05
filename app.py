import os
from functools import lru_cache

import pandas as pd
import plotly.graph_objects as go
from dash import Dash, dcc, html, Input, Output

from api import recommander, usure, perte, nb_tours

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
        html.Li("Le modèle ne gère que 1 ou 2 arrêts, pas de pluie, pas de voiture de sécurité dans cet outil."),
    ], style={"fontSize": "13px", "color": "#444"}),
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


if __name__ == "__main__":
    app.run(debug=os.environ.get("DASH_DEBUG", "1") == "1")