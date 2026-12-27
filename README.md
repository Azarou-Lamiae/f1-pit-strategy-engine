\# F1 Pit Strategy Engine



\*\*Which lap should a driver pit on, and with which tyres?\*\*



A small decision tool that estimates tyre wear per circuit from the 2023 season, simulates 1-stop and 2-stop strategies, and tells you which is faster, \*\*and how confident that answer is\*\*. Tested on 2024 races the model never saw.



!\[Screenshot](docs/screenshot.png)



\## Key results



\- \*\*Tyre wear depends mostly on the circuit.\*\* From 0.017 s/lap (Silverstone) to 0.223 s/lap (Spa). Once the circuit is fixed, SOFT, MEDIUM and HARD wear rates cannot be told apart (the 5-95% bootstrap intervals contain 0).

\- \*\*Backtest on 2024 (out of sample): the model picks the right number of stops in 5 of 6 races.\*\* Wear and pit-stop loss come from 2023 only.

&#x20; - 3 of the 6 are clear-cut decisions (8 s or more between 1 and 2 stops: Spa, Baku, Budapest).

&#x20; - 2 are coin flips (under 2 s: Austin, Barcelona), so "being right" there means little.

&#x20; - 1 is wrong (Monza), but the field itself was split between 1 and 2 stops.

\- \*\*Some decisions are robust, others are not.\*\* At Spa the 2-stop wins by about 18 s whatever the assumptions. At Austin the answer flips between 1 and 2 stops depending on an assumption we cannot measure (see below).



\## The assumption you can play with



The data does not show that SOFT is faster than HARD at equal wear, but teams clearly believe it is. So the SOFT pace advantage is a \*\*slider (0 to -0.8 s per lap), not a measurement\*\*. At Austin, the recommendation moves from 1 stop to 2 stops around -0.3 / -0.4 s. The interface makes this visible.



\## How it works



1\. \*\*Data\*\*: lap and stint data from \[OpenF1](https://openf1.org) (free, no key). 22,874 cleaned laps from 21 circuits in 2023.

2\. \*\*Wear model\*\*: seconds lost per lap of tyre age, estimated per circuit.

3\. \*\*Pit loss\*\*: time lost per stop, estimated per circuit (median 23.3 s over 550 stops).

4\. \*\*Simulation\*\*: every valid 1-stop and 2-stop strategy is evaluated, and the fastest is kept.

5\. \*\*Uncertainty\*\*: the exploration in the notebook adds random safety cars and per-stint noise (Monte Carlo) to see if a decision survives randomness.

6\. \*\*Interface\*\*: Dash app (menu, slider, strategy chart). A FastAPI service exposes the same engine.



\## Adaptive planner (MDP)

`mdp.py` solves a finite-horizon Markov Decision Process by backward induction: at every lap, stay out or pit, and which compound.

- **State**: lap, compound, tyre age, compounds used, track status (green / VSC / Safety Car), weather (dry / rain).
- **Evaluation**: 500 simulated races, MDP against the fixed plan and two rivals: expected race time, worst 5%, standard deviation, average position.
- **Interface**: new section in the Dash app, and `GET /mdp/{circuit}` in the API.

**Everything about Safety Cars, VSC, rain, traffic and rivals is an assumption, not a measurement** (see `HYPOTHESES` in `mdp.py`). Traffic is only a random time penalty after a stop. Position and gaps are computed against two scripted rivals and do not influence the MDP's decisions.

## Backtest on 2024 races



| Circuit | Real stops | Model stops | Correct | Gap 1 vs 2 stops (s) |

|---|---|---|---|---|

| Spa-Francorchamps | 2 | 2 | yes | 17.6 |

| Austin | 1 | 1 | yes | 1.8 |

| Monza | 2 | 1 | no | 6.6 |

| Barcelona | 2 | 2 | yes | 1.3 |

| Budapest | 2 | 2 | yes | 8.3 |

| Baku | 1 | 1 | yes | 14.4 |



Full table: `results/backtest\_2024.csv`.



\## Limitations



\- \*\*Only 6 races.\*\* One different result changes the score by 17 points. 5/6 could be luck.

\- \*\*Races were removed after the fact\*\*: Silverstone 2024 (rain) and Suzuka 2024 (incomplete data, 3 stops, outside the 1-2 stop model). This flatters the score.

\- \*\*The "real" strategy comes from one or two drivers\*\*, not the whole grid.

\- \*\*On 2023 itself (in sample), the model is right on 11 of 20 circuits.\*\* Every error predicts \*fewer\* stops than teams actually made, which points to a systematic bias, not noise.

\- \*\*Not modelled\*\*: fuel load, traffic, the difference between MEDIUM and HARD lifespans, rain, red flags. Wear is probably overestimated at some circuits (Spa) because fuel burn is ignored.

\- \*\*The SOFT advantage is an assumption\*\*, not a measurement.

\- The backtest and the top recommendation ignore Safety Cars and rain; only the adaptive planner models them, and it has not been backtested.

\- Jeddah, Monaco and Imola are excluded (wear estimate unusable, rain, cancelled).



\## Run it



\*\*With Docker\*\*



```bash

docker build -t f1-pit-strategy .

docker run -p 8050:8050 f1-pit-strategy

```



Open http://127.0.0.1:8050



\*\*Without Docker\*\*



```bash

pip install -r requirements.txt

python app.py

```



\*\*API only\*\*



```bash

uvicorn api:app --reload

```



Then open http://127.0.0.1:8000/docs. Example: `/recommandation/Austin?avance=-0.4`



\## Project layout



```

api.py              FastAPI service + simulation engine

app.py              Dash interface

mdp.py              adaptive planner (MDP) and race simulation

analysis.ipynb      data cleaning, wear model, Monte Carlo, backtest

data/               cleaned 2023 laps and wear per circuit

results/            backtest and sensitivity tables

Dockerfile

```



\## Data



Lap and stint data from OpenF1. FastF1 was dropped because it now requires a paid F1TV account.

