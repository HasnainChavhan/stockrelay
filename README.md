# StockRelay

**How far does a bike-share operator need to move bikes after the morning rush?**

[Open the live planning desk](https://stockrelay-oslo.onrender.com/) · [View a proposal as JSON](https://stockrelay-oslo.onrender.com/api/plan) · [Inspect the tests](https://github.com/HasnainChavhan/stockrelay/actions/workflows/ci.yml) · [Read the field guide](docs/field-guide.md)

StockRelay translates rider activity and live station reports into proposed bike transfers. A planner can set a movement limit, compare alternatives, inspect individual stations and export a reviewed CSV. No account or API key is required. No dispatch orders are sent.

![StockRelay showing station balances and a proposed 14-route plan for Oslo](docs/desk.png)

## Try the September 24 replay

On 24 September 2025 between 07:00 and 10:00 in Oslo, 253 stations recorded trips. The default policy ignores the first six bikes of net change at each station. That leaves a gap of 232 bikes. The planner can transfer at most 100 bikes, with a straight-line distance limit of 750 metres per transfer.

| Plan | Bikes allocated | Bike-km | Gap covered |
| --- | ---: | ---: | ---: |
| Shortest available lane first | 49 | 25.455 | 21.1% |
| Minimum-cost flow at 750 m | 54 | 30.686 | 23.3% |
| Minimum-cost flow at 1,250 m | 100 | 72.411 | 43.1% |

The two 750 m plans handle different volumes. The optimized plan moves five more bikes and costs more total bike-km. It makes no claim to reduce driving distance. A bike-km means one bike moved one kilometre, independent of how many bikes share a vehicle.

1. Open **Replay**. Select a transfer to see the two stations and their recorded flows.
2. Open **Find minimum radius** under Planning agents. At 1,000 m only 87 bikes fit. At 1,250 m all 100 fit. This is the first feasible limit on the 250 m grid.
3. Preview the proposal. Open **Review & export**, inspect the station pairs, acknowledge the review and download the CSV.
4. Switch to **Forecast** for a prior-day estimate or **Live feed** to plan from actual bike and dock reports.

![The radius agent testing alternative distances for a 100-bike target](docs/advisor.png)

## What the agents do

- **Demand** compares four predictors using time-ordered validation. The selected estimator is frozen for eight days of rolling forecasts. [Forecast code](relay/demand.py)
- **Radius search** uses up to five historical neighbors to choose the first distance to test. It queries a constrained solver, observes feasibility and narrows the interval until it finds the smallest feasible grid point or explains why the goal is impossible. The user decides whether to preview it. [Agent code](relay/advisor.py)
- **Allocation** maximizes moved bikes first and minimizes total bike-metres second. Residual edges can undo an earlier match to open a better combination of routes. An independent check recomputes distances and verifies capacities and totals. [Solver](relay/solver.py) · [Policy](relay/planning.py)

These are bounded statistical and planning agents. No generative model, paid inference service or access to operator systems is needed.

## Forecast evaluation

The first 15 days define the station cohort and train the radius examples. Days 16–22 select the forecaster. Days 23–30 are evaluated in time order using only earlier observations for each prediction. Each shift has 2,128 held-out station windows across 266 stations. Errors are mean absolute errors in net bikes per station per window. Lower is better.

| Estimator | Morning | Evening |
| --- | ---: | ---: |
| Same shift last week | 2.8524 | 3.0235 |
| Weekday/weekend median, selected | **2.1165** | **2.2547** |
| Five-neighbor regression | 2.2307 | 2.3604 |
| Predict zero | 4.2171 | 2.7185 |

The simpler median beat the regression in both windows. Morning error fell 25.8% against the previous-week baseline on this split. These findings cover one month and do not establish operational savings. [Machine-readable evaluation](https://stockrelay-oslo.onrender.com/api/evaluation) · [Evaluation screenshot](docs/evaluation.png)

## Run locally

Use Python 3.12 with system timezone data, or Docker. The repository includes compressed station aggregates so replay and forecast work without network access after installation.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
uvicorn relay.api:app --port 8000
```

```bash
docker build -t stockrelay .
docker run --rm -p 127.0.0.1:8000:8000 stockrelay
```

Open [localhost](http://127.0.0.1:8000). For browser checks, install Chrome and `python -m pip install playwright==1.62.0`, then run `python tests/browser.py` against the local service. CI runs the suite, builds the non-root container, checks readiness and exercises the interface and export at desktop and phone sizes.

## Data and limits

Contains data under the [Norwegian Licence for Open Government Data 2.0](https://data.norge.no/nlod/en/2.0) distributed by [Oslo City Bike](https://oslobysykkel.no/en/open-data). StockRelay aggregates trip endpoints and derives forecasts and transfer proposals. Independent project. No endorsement or operating partnership is implied.

- [September 2025 CSV](https://data.urbansharing.com/oslobysykkel.no/trips/v1/2025/09.csv) · [Operator archive](https://oslobysykkel.no/en/open-data/historical). 138,416 validated trips, 267 stations, 60 shift windows. Starts and ends are counted independently at actual local times.
- [Live GBFS](https://oslobysykkel.no/en/open-data/realtime) supplies current station status and coordinates. A station must be installed, renting, returning and recently reported. Live mode fails closed if the data are unavailable. It never substitutes replay data.
- Net trip changes cannot reveal opening inventory, unserved demand, previous operator moves or actual dispatch outcomes. Replay is a counterfactual. Forecast estimates the same signal. Only live mode uses observed station stock.
- Distance is measured directly between coordinates. No road access, vehicle itinerary, labor hours or traffic assumptions enter the objective. Real operators must check these before acting.

[Operations, test cases and API contract](docs/field-guide.md) · [Source verification run](https://github.com/HasnainChavhan/stockrelay/actions/runs/52551903920) · [Delivery tests](https://github.com/HasnainChavhan/stockrelay/actions/runs/52554557376)

Built by [Mo Hasnen Chavhan](https://github.com/HasnainChavhan).
