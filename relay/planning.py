"""Observation, intervention search and independent constraint checks."""
import gzip
import json
from functools import lru_cache
from hashlib import sha256

from .archive import PATH
from .demand import evaluate
from .feed import live
from .solver import check, meters, nearest, solve

SOURCE_DIGEST = "fa5320fa7553ebf819cf5a5435fd4325c800ff5e404fac12fca4cafd96e3e798"


@lru_cache(maxsize=1)
def archive():
    data = json.loads(gzip.decompress(PATH.with_suffix(".json.gz").read_bytes()))
    if data["sha256"] != SOURCE_DIGEST or len(data["counts"]) != 60:
        raise RuntimeError("Unverified archive")
    return data


@lru_cache(maxsize=2)
def forecast(shift):
    return evaluate(archive()["counts"], shift)


def observe(mode, day, shift):
    if mode == "live":
        sites, rows, updated, excluded = live()
        # Deadband around half of usable capacity. A bike is never allocated
        # to a dock that was not available in this observation.
        flow = {s: (bikes - free) / 2 for s, (bikes, free) in rows.items()}
        return sites, rows, flow, updated, excluded
    data = archive()
    if mode == "forecast":
        flow = forecast(shift)[0][day]
        rows = {}
    else:
        rows = data["counts"][f"{day:02}-{shift}"]
        flow = {s: ends - starts for s, (starts, ends) in rows.items()}
    return {s: data["sites"][s] for s in flow}, rows, flow, None, 0


def plan(mode, day, shift, buffer, radius, budget):
    sites, rows, flow, updated, excluded = observe(mode, day, shift)
    supply = {s: int(n) - buffer for s, n in flow.items() if int(n) > buffer}
    demand = {s: -int(n) - buffer for s, n in flow.items() if int(n) < -buffer}
    # Cache one distance calculation per pair across the agent's tool calls.
    wider = min(4000, radius + 750)
    edges = sorted((d, a, b) for a in supply for b in demand
                   if (d := meters(sites[a], sites[b])) <= wider)
    trace = []

    def evaluate_plan(limit, reach, algorithm, label):
        lanes = [x for x in edges if x[0] <= reach]
        moves = algorithm(supply, demand, lanes, limit)
        result = check(supply, demand, moves, limit, reach, sites)
        trace.append({"tool": label, "radius": reach, "budget": limit, **result})
        return moves, result

    _, baseline = evaluate_plan(budget, radius, nearest, "Nearest first")
    moves, result = evaluate_plan(budget, radius, solve, "Minimum cost")
    if result["units"] < baseline["units"] or (
        result["units"] == baseline["units"] and result["work"] > baseline["work"]
    ):
        raise RuntimeError("Optimizer failed baseline check")
    need = sum(demand.values())
    # The agent observes the binding constraint and probes a feasible change.
    # Proposed changes never silently replace the reviewed policy.
    possible = min(need, sum(supply.values()))
    suggestion = None
    if result["units"] < possible:
        new_budget = min(120, budget + 20) if result["units"] == budget else budget
        new_radius = wider if result["units"] < budget else radius
        if (new_budget, new_radius) != (budget, radius):
            _, alternative = evaluate_plan(new_budget, new_radius, solve, "Probe constraint")
            if alternative["units"] > result["units"]:
                suggestion = trace[-1]

    stations = [{"id": s, "name": v[0], "lat": v[1], "lon": v[2], "flow": flow[s],
                 "balance": supply.get(s, 0) - demand.get(s, 0), "counts": rows.get(s)}
                for s, v in sorted(sites.items())]
    params = dict(mode=mode, day=day, shift=shift, buffer=buffer, radius=radius, budget=budget)
    payload = {"params": params, "stations": stations, "moves": moves, "updated": updated,
               "need": need, "available": sum(supply.values()), "excluded": excluded,
               "baseline": baseline, "suggestion": suggestion, "trace": trace, **result}
    # A content identifier for optimistic concurrency, never an authorization token.
    payload["id"] = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:20]
    return payload
