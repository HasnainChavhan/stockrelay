"""Goal-seeking agent. Learn a first probe from replay data, then verify it."""
from functools import lru_cache
from statistics import median

from .planning import archive, observe
from .solver import check, coverage, profile, solve


def features(supply, demand):
    return [len(supply), len(demand), sum(supply.values())/8, sum(demand.values())/8]


def train():
    """Label historical profiles with minimum feasible 250 m steps per target."""
    cases = []
    for day in range(1, 16):
        for shift in ("am", "pm"):
            sites, _, flow, _, _ = observe("replay", day, shift)
            supply, demand = profile(flow, 6)
            edges = coverage(sites, supply, demand)
            labels = {}
            for step in range(1, 17):
                lanes = [r for r in edges if r[0] <= 250 * step]
                count = sum(m[2] for m in solve(supply, demand, lanes, 120))
                for goal in range(10, 121, 10):
                    if goal <= count:
                        labels.setdefault(str(goal), step)
                if count >= min(120, sum(supply.values()), sum(demand.values())):
                    break
            cases.append({"day": day, "shift": shift, "x": features(supply, demand), "y": labels})
    return {"source": archive()["sha256"], "cases": cases}


@lru_cache(maxsize=1)
def corpus():
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).parent / "neighbors.json").read_text())
    if data["source"] != archive()["sha256"]:
        raise RuntimeError("Training source mismatch")
    return data["cases"]


def propose(sites, supply, demand, goal):
    if goal > min(sum(supply.values()), sum(demand.values())):
        return {"status": "insufficient", "goal": goal, "probes": [],
                "supply": sum(supply.values()), "need": sum(demand.values())}
    x = features(supply, demand)
    cases = [c for c in corpus() if str(goal) in c["y"]]
    cases.sort(key=lambda c: sum((a-b)**2 for a, b in zip(c["x"], x)))
    neighbors = cases[:5]
    step = int(median([c["y"][str(goal)] for c in neighbors])) if neighbors else 8
    edges = coverage(sites, supply, demand)
    lo, hi = 1, 16
    probes, best = [], None
    while lo <= hi:
        radius = step * 250
        lanes = [r for r in edges if r[0] <= radius]
        moves = solve(supply, demand, lanes, goal)
        result = check(supply, demand, moves, goal, radius, sites)
        probes.append({"radius": radius, **result})
        if result["units"] == goal:
            best = radius
            hi = step - 1
        else:
            lo = step + 1
        step = (lo + hi) // 2
    return {"status": "feasible" if best else "unreachable", "radius": best,
            "goal": goal, "probes": probes, "neighbors": len(neighbors)}


if __name__ == "__main__":
    import json
    from pathlib import Path

    Path(__file__).with_name("neighbors.json").write_text(
        json.dumps(train(), sort_keys=True, indent=2) + "\n")
