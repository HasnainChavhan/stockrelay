"""Rolling-origin agent for station-level net flow. No future counts as features."""
from functools import lru_cache
from statistics import mean, median


def estimate(series, day, mode):
    # September 1, 2025 is a Monday. Each series begins at index 1.
    if mode == "Last week":
        return series[day - 7]
    if mode == "No change":
        return 0
    weekday = (day - 1) % 7
    if mode == "Weekpart median":
        return round(median(series[i] for i in range(1, day)
                            if ((i - 1) % 7 < 5) == (weekday < 5)))
    # Inverse-distance k-NN regression. Penalize weekends across the workweek
    # boundary and prior days with different station activity a week earlier.
    @lru_cache(maxsize=None)
    def distance(i):
        other = (i - 1) % 7
        return (1 + (day - i) / 14 + 5 * ((other < 5) != (weekday < 5))
                + (other != weekday) + abs(series[day - 7] - series[i - 7]) / 4)

    rows = sorted(range(8, day), key=distance)[:5]
    return round(sum(series[i] / distance(i) for i in rows) / sum(1 / distance(i) for i in rows))


def evaluate(counts, shift):
    cohort = sorted({s for i in range(1, 16) for s in counts[f"{i:02}-{shift}"]})
    work = {i: counts[f"{i:02}-{shift}"] for i in range(1, 31)}
    series = {}
    for s in cohort:
        series[s] = [0]
        for i in work:
            starts, ends = work[i].get(s, (0, 0))
            series[s].append(ends - starts)

    models = ("Last week", "Weekpart median", "5-neighbor regression", "No change")

    def mae(name, dates):
        return mean(abs(estimate(v, i, name) - v[i]) for v in series.values() for i in dates)

    validation = {m: mae(m, range(16, 23)) for m in models}
    selected = min(models, key=validation.get)
    # Selection is frozen before the first held-out day. Prior observations
    # can become available as the simulated clock advances.
    forecasts = {day: {s: estimate(v, day, selected) for s, v in series.items()}
                 for day in range(23, 31)}
    metrics = {"model": selected, "stations": len(cohort), "held_out": 8 * len(cohort),
               "validation": {m: round(v, 4) for m, v in validation.items()},
               "test": {m: round(mae(m, range(23, 31)), 4) for m in models}}
    return forecasts, metrics
