"""
Search algorithms implemented from scratch on the real Karachi road graph.

Problem formulation (used by the Routing Agent)
-----------------------------------------------
* State        : a road intersection (graph node)
* Initial state: the road point next to the ambulance / accident
                 (virtual start: several first nodes, each with a small start cost)
* Actions      : drive along an outgoing road segment (one-way rules respected)
* Transition   : the segment's end node
* Goal test    : reached a node from which the destination point is on the same road
* Path cost    : travel time in seconds (traffic aware) or distance in metres

Algorithms
----------
* BFS     - fewest road segments, ignores cost        (complete, NOT optimal)
* UCS     - Dijkstra, expands lowest g(n) first       (complete, optimal)
* A*      - expands lowest f(n) = g(n) + h(n);        (complete, optimal with
            h(n) = straight-line distance / max speed   an admissible heuristic)
* Greedy  - expands lowest h(n) only                  (fast, NOT optimal)
"""
from __future__ import annotations

import heapq
import math
import time
from collections import deque
from dataclasses import dataclass, field

INF = float("inf")

ALGORITHMS = {
    "astar": {"name": "A* Search", "short": "A*", "optimal": True, "informed": True,
              "formula": "f(n) = g(n) + h(n)", "complexity": "O(b^d), far fewer nodes with a good h"},
    "ucs": {"name": "Uniform Cost Search", "short": "UCS", "optimal": True, "informed": False,
            "formula": "f(n) = g(n)", "complexity": "O(b^(1+C*/e))"},
    "bfs": {"name": "Breadth-First Search", "short": "BFS", "optimal": False, "informed": False,
            "formula": "FIFO queue, depth order", "complexity": "O(b^d)"},
    "greedy": {"name": "Greedy Best-First", "short": "Greedy", "optimal": False, "informed": True,
               "formula": "f(n) = h(n)", "complexity": "O(b^m) worst case"},
}


@dataclass
class SearchResult:
    algorithm: str
    found: bool = False
    path_edges: list[int] = field(default_factory=list)
    source_node: int = -1
    goal_node: int = -1
    cost: float = INF
    nodes_expanded: int = 0
    nodes_generated: int = 0
    max_frontier: int = 0
    runtime_ms: float = 0.0
    explored: list[int] = field(default_factory=list)


def _reconstruct(G, parent, goal: int) -> tuple[list[int], int]:
    """Follow parent edges back from the goal to a start node."""
    edges: list[int] = []
    node = goal
    get = parent.get if isinstance(parent, dict) else None
    edge_u = G.edge_u
    for _ in range(2_000_000):
        e = get(node, -1) if get else parent[node]
        if e == -1:
            break
        edges.append(e)
        node = edge_u[e]
    edges.reverse()
    return edges, node


def _bfs(G, w, sources, goals, blocked, res, explored):
    off, oedge, oto = G.out_off, G.out_edge, G.out_to
    parent = {s: -1 for s in sources}
    q = deque(sources)
    found = next((s for s in sources if s in goals), None)
    expanded = generated = maxf = 0
    while q and found is None:
        u = q.popleft()
        expanded += 1
        if explored is not None:
            explored.append(u)
        for i in range(off[u], off[u + 1]):
            v = oto[i]
            if v in parent:
                continue
            e = oedge[i]
            if blocked and e in blocked:
                continue
            parent[v] = e
            generated += 1
            if v in goals:          # early goal test (on generation)
                found = v
                break
            q.append(v)
        if len(q) > maxf:
            maxf = len(q)
    res.nodes_expanded, res.nodes_generated, res.max_frontier = expanded, generated, maxf
    if found is not None:
        res.path_edges, res.source_node = _reconstruct(G, parent, found)
        res.goal_node = found
        res.cost = sources[res.source_node] + sum(w[e] for e in res.path_edges) + goals[found]
        res.found = True


def _best_first(mode, G, w, sources, goals, tx, ty, hs, blocked, res, explored):
    """mode 0 = UCS (g), 1 = A* (g + h), 2 = Greedy (h)."""
    n = G.n
    off, oedge, oto = G.out_off, G.out_edge, G.out_to
    nx, ny = G.nx, G.ny
    push, pop, hypot = heapq.heappush, heapq.heappop, math.hypot
    g = [INF] * n
    parent = [-1] * n
    closed = bytearray(n)
    heap: list = []
    for s, c in sources.items():
        if c < g[s]:
            g[s] = c
            h = hypot(nx[s] - tx, ny[s] - ty) * hs if mode else 0.0
            push(heap, (h if mode == 2 else c + h, c, s))
    best_cost, best_goal = INF, -1
    expanded = generated = maxf = 0
    while heap:
        pri, gu, u = pop(heap)
        if closed[u]:
            continue
        if mode != 2 and pri >= best_cost:
            break  # every remaining path costs at least this much -> current best is optimal
        closed[u] = 1
        expanded += 1
        if explored is not None:
            explored.append(u)
        if u in goals:
            total = gu + goals[u]
            if total < best_cost:
                best_cost, best_goal = total, u
            if mode == 2:
                break
        for i in range(off[u], off[u + 1]):
            v = oto[i]
            if closed[v]:
                continue
            e = oedge[i]
            if blocked and e in blocked:
                continue
            ng = gu + w[e]
            if ng < g[v]:
                g[v] = ng
                parent[v] = e
                generated += 1
                if mode == 0:
                    push(heap, (ng, ng, v))
                else:
                    h = hypot(nx[v] - tx, ny[v] - ty) * hs
                    push(heap, (h if mode == 2 else ng + h, ng, v))
        if len(heap) > maxf:
            maxf = len(heap)
    res.nodes_expanded, res.nodes_generated, res.max_frontier = expanded, generated, maxf
    if best_goal >= 0:
        res.path_edges, res.source_node = _reconstruct(G, parent, best_goal)
        res.goal_node = best_goal
        res.cost = best_cost
        res.found = True


def search(algorithm: str, G, w: list[float], sources: dict[int, float], goals: dict[int, float],
           target: tuple[float, float], optimize: str = "time", blocked: set[int] | None = None,
           record: bool = False) -> SearchResult:
    """Run one algorithm. sources/goals map node -> extra start/finish cost."""
    t0 = time.perf_counter()
    res = SearchResult(algorithm=algorithm)
    explored = res.explored if record else None
    blocked = blocked or None
    if algorithm == "bfs":
        _bfs(G, w, sources, goals, blocked, res, explored)
    elif algorithm in ("ucs", "astar", "greedy"):
        tx, ty = G.xy(*target)
        mode = {"ucs": 0, "astar": 1, "greedy": 2}[algorithm]
        _best_first(mode, G, w, sources, goals, tx, ty, G.h_scale(optimize, w), blocked, res, explored)
    else:
        raise ValueError(f"unknown algorithm {algorithm}")
    res.runtime_ms = (time.perf_counter() - t0) * 1000.0
    return res


def ucs_many(G, w: list[float], sources: dict[int, float], targets: dict[object, dict[int, float]],
             reverse: bool = False, blocked: set[int] | None = None, cutoff: float = INF) -> tuple[dict, int]:
    """
    One Uniform Cost Search that reaches MANY goals at once (one-to-many Dijkstra).
    Used by the Hospital Agent (accident -> every candidate hospital) and, on the
    reversed graph, by the Dispatch Agent (every ambulance base -> accident).
    Stops as soon as all target nodes are settled. Returns ({key: cost}, expanded).
    """
    if reverse:
        off, oedge, oto = G.in_off, G.in_edge, G.in_from
    else:
        off, oedge, oto = G.out_off, G.out_edge, G.out_to
    node_targets: dict[int, list] = {}
    for key, opts in targets.items():
        for node, term in opts.items():
            node_targets.setdefault(node, []).append((key, term))
    remaining = set(node_targets)
    dist = [INF] * G.n
    done = bytearray(G.n)
    heap = []
    for s, c in sources.items():
        if c < dist[s]:
            dist[s] = c
            heap.append((c, s))
    heapq.heapify(heap)
    push, pop = heapq.heappush, heapq.heappop
    expanded = 0
    while heap and remaining:
        d, u = pop(heap)
        if done[u]:
            continue
        if d > cutoff:
            break
        done[u] = 1
        expanded += 1
        remaining.discard(u)
        for i in range(off[u], off[u + 1]):
            v = oto[i]
            if done[v]:
                continue
            e = oedge[i]
            if blocked and e in blocked:
                continue
            nd = d + w[e]
            if nd < dist[v]:
                dist[v] = nd
                push(heap, (nd, v))
    out: dict = {}
    for node, lst in node_targets.items():
        if done[node]:
            for key, term in lst:
                c = dist[node] + term
                if c < out.get(key, INF):
                    out[key] = c
    return out, expanded
