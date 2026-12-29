"""Integral min-cost transportation with a manual bike budget."""
from collections import Counter
from dataclasses import dataclass
from heapq import heappop, heappush
from math import asin, cos, radians, sin, sqrt


def meters(a, b):
    p, q = radians(a[1]), radians(b[1])
    h = sin((p - q) / 2) ** 2 + cos(p) * cos(q) * sin(radians(a[2] - b[2]) / 2) ** 2
    return round(12_742_000 * asin(sqrt(min(1, h))))


@dataclass(slots=True)
class Edge:
    to: int
    back: int
    room: int
    cost: int


def solve(supply, demand, routes, budget):
    """Maximize quantity, then minimize total bike-metres via residual paths."""
    origins = {s: i + 1 for i, s in enumerate(sorted(supply))}
    targets = {s: i + 1 + len(origins) for i, s in enumerate(sorted(demand))}
    sink = len(origins) + len(targets) + 1
    graph = [[] for _ in range(sink + 1)]

    def connect(u, v, room, cost):
        e = Edge(v, len(graph[v]), room, cost)
        graph[v].append(Edge(u, len(graph[u]), 0, -cost))
        graph[u].append(e)
        return e

    for a, pos in origins.items():
        connect(0, pos, supply[a], 0)
    for b, pos in targets.items():
        connect(pos, sink, demand[b], 0)
    lanes = [(a, b, connect(origins[a], targets[b], budget, d)) for d, a, b in routes]
    potential = [0] * len(graph)
    remaining = budget
    while remaining:
        # Reduced costs keep Dijkstra valid even on reverse arcs.
        dist = [float("inf")] * len(graph)
        prev = [None] * len(graph)
        dist[0] = 0
        queue = [(0, 0)]
        while queue:
            cost, u = heappop(queue)
            if cost != dist[u]:
                continue
            for e in graph[u]:
                if e.room == 0:
                    continue
                candidate = cost + e.cost + potential[u] - potential[e.to]
                if candidate < dist[e.to]:
                    dist[e.to] = candidate
                    prev[e.to] = (u, e)
                    heappush(queue, (candidate, e.to))
        if prev[sink] is None:
            break
        for i, d in enumerate(dist):
            if d < float("inf"):
                potential[i] += d
        path, v, units = [], sink, remaining
        while v:
            v, e = prev[v]
            path.append(e)
            units = min(units, e.room)
        for e in path:
            e.room -= units
            graph[e.to][e.back].room += units
        remaining -= units
    return [(a, b, budget - e.room, e.cost) for a, b, e in lanes if e.room < budget]


def nearest(supply, demand, routes, budget):
    """Baseline for an operator taking the shortest feasible lane first."""
    left, need = supply.copy(), demand.copy()
    moves = []
    for distance, a, b in sorted(routes):
        n = min(left[a], need[b], budget)
        if n:
            moves.append((a, b, n, distance))
            left[a] -= n
            need[b] -= n
            budget -= n
        if not budget:
            break
    return moves


def check(supply, demand, moves, budget, radius, sites):
    """Recompute each route from source coordinates before showing or exporting it."""
    sent, received = Counter(), Counter()
    for a, b, n, d in moves:
        if a not in supply or b not in demand or a == b or type(n) is not int or n < 1:
            raise ValueError("Invalid allocation")
        if meters(sites[a], sites[b]) != d or d > radius:
            raise ValueError("Out-of-range lane")
        sent[a] += n
        received[b] += n
    if sum(sent.values()) > budget or sent - Counter(supply) or received - Counter(demand):
        raise ValueError("Capacity exceeded")
    return {"units": sum(sent.values()), "work": sum(n * d for _, _, n, d in moves)}


def profile(flow, buffer):
    return ({s: int(v)-buffer for s, v in flow.items() if int(v) > buffer},
            {s: -int(v)-buffer for s, v in flow.items() if int(v) < -buffer})


def coverage(sites, supply, demand):
    edges = sorted((d, a, b) for a in supply for b in demand
                   if (d := meters(sites[a], sites[b])) <= 4000)
    return edges
