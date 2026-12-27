# F1 Pit Strategy Engine

**Which lap should a driver pit on, and with which tyres?**

A small decision tool with two levels:

1. **Fixed plan**: estimates tyre wear per circuit from the 2023 season, simulates 1-stop and 2-stop strategies, and tells you which is faster, **and how clear-cut that answer is**. Tested on 2024 races the model never saw.
2. **Adaptive planner (MDP)**: decides again at every lap, depending on the Safety Car, the Virtual Safety Car and rain.

## Key results

- **Tyre wear depends mostly on the circuit.** From 0.017 s/lap (Silverstone) to 0.223 s/lap (Spa). Once the circuit is fixed, SOFT, MEDIUM and HARD wear rates cannot be told apart (the 5-95% bootstrap intervals contain 0).
- **Backtest on 2024 (out of sample): the fixed plan picks the right number of stops in 5 of 6 races.** Wear and pit-stop loss come from 2023 only.
  - 3 of the 6 are clear-cut decisions (8 s or more between 1 and 2 stops: Spa, Baku, Budapest).
  - 2 are coin flips (under 2 s: Austin, Barcelona), so "being right" there means little.
  - 1 is wrong (Monza), but the field itself was split between 1 and 2 stops.
- **Some decisions are robust, others are not.** At Spa the 2-stop wins by about 18 s whatever the assumption on SOFT pace. At Austin the answer flips between 1 and 2 stops depending on it.
- **In simulation, adapting helps.** The MDP loses 3 to 5 s less on average than the fixed plan on the three circuits below.

## Adaptive planner (MDP)

`mdp.py` solves a finite-horizon Markov Decision Process by backward induction.

| Element | Content |
|---|---|
| State | lap, compound, tyre age, compounds used, track status (green / VSC / SC), weather (dry / rain) |
| Action | stay out, or pit for SOFT, MEDIUM, HARD or INTER |
| Cost | expected seconds lost (wear, compound pace, weather, pit stop, traffic) |
| Rule | two different dry compounds, unless INTER tyres were used |

Simulated results (500 races, default assumptions, SOFT advantage -0.2 s). "Time lost" is relative: lower is better.

| Circuit | Mean time lost, MDP / fixed (s) | 95th percentile, MDP / fixed (s) | MDP at least as good |
|---|---|---|---|
| Spa-Francorchamps | 99.4 / 102.6 | 134.2 / 138.6 | 92% |
| Austin | 72.6 / 75.8 | 106.6 / 114.1 | 95% |
| Barcelona | 89.8 / 95.1 | 125.0 / 145.2 | 57% |

These numbers show how the planner behaves **under its own assumptions**. They do not show that it would win real races.

### Assumptions (not measured)

| Assumption | Default |
|---|---|
| At least one Safety Car / VSC / rain spell in a race | 40% / 30% / 15% |
| Mean duration (laps) | 4 / 2 / 10 |
| Pit stop cost under SC / VSC | 50% / 70% of normal |
| Slicks in the rain / INTER on a dry track | +8 s / +5 s per lap |
| Traffic after a green-flag stop | 40% chance of losing 1.5 s |

All of them are in `HYPOTHESES` in `mdp.py`. The three probabilities can be changed with sliders in the app.

The app also replays one race lap by lap, with position and gaps against two scripted rivals (1-stop and 2-stop).

## The SOFT advantage

The data does not show that SOFT is faster than HARD at equal wear, but teams clearly believe it is. So the SOFT pace advantage is a **slider (0 to -0.8 s per lap), not a measurement**. At Austin, the fixed-plan recommendation moves from 1 stop to 2 stops around -0.3 / -0.4 s.

## How it works

1. **Data**: lap and stint data from [OpenF1](https://openf1.org) (free, no key). 22,874 cleaned laps from 21 circuits in 2023.
2. **Wear model**: seconds lost per lap of tyre age, estimated per circuit.
3. **Pit loss**: time lost per stop, estimated per circuit (median 23.3 s over 550 stops).
4. **Fixed plan**: 1-stop and 2-stop strategies are compared, and the fastest is kept.
5. **Adaptive planner**: the MDP above, then simulation of many races to measure risk.
6. **Interface**: Dash app and FastAPI service.

## Backtest of the fixed plan on 2024 races

| Circuit | Real stops | Model stops | Correct | Gap 1 vs 2 stops (s) |
|---|---|---|---|---|
| Spa-Francorchamps | 2 | 2 | yes | 17.6 |
| Austin | 1 | 1 | yes | 1.8 |
| Monza | 2 | 1 | no | 6.6 |
| Barcelona | 2 | 2 | yes | 1.3 |
| Budapest | 2 | 2 | yes | 8.3 |
| Baku | 1 | 1 | yes | 14.4 |

Full table: `results/backtest_2024.csv`.

## Limitations

- **Only 6 races.** One different result changes the score by 17 points. 5/6 could be luck.
- **Races were removed after the fact**: Silverstone 2024 (rain) and Suzuka 2024 (incomplete data, 3 stops, outside the 1-2 stop model). This flatters the score.
- **The "real" strategy comes from one or two drivers**, not the whole grid.
- **On 2023 itself (in sample), the model is right on 11 of 20 circuits.** Every error predicts *fewer* stops than teams actually made, which points to a systematic bias, not noise.
- **The adaptive planner has not been backtested.**
- **Position and gaps do not influence the MDP's decisions.** Traffic is only a random penalty, and rivals follow scripted plans.
- **Not modelled**: fuel load, the difference between MEDIUM and HARD lifespans, red flags, rain intensity. Wear is probably overestimated at some circuits (Spa) because fuel burn is ignored.
- Jeddah, Monaco and Imola are excluded (wear estimate unusable, rain, cancelled).

## Run it

**With Docker**

```bash
docker build -t f1-pit-strategy .
docker run -p 8050:8050 f1-pit-strategy
```

**Without Docker**

```bash
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8050

**API only**

```bash
uvicorn api:app --reload
```

Then open http://127.0.0.1:8000/docs. Examples:

- `/recommandation/Austin?avance=-0.4`
- `/mdp/Austin?tour=25&pneu=MEDIUM&age=20&piste=SC&meteo=SEC`

## Project layout

```
api.py              FastAPI service + fixed-plan engine
app.py              Dash interface
mdp.py              adaptive planner (MDP) and race simulation
analysis.ipynb      data cleaning, wear model, Monte Carlo, backtest
data/               cleaned 2023 laps and wear per circuit
results/            backtest and sensitivity tables
Dockerfile
```

## Data

Lap and stint data from OpenF1. FastF1 was dropped because it now requires a paid F1TV account.
