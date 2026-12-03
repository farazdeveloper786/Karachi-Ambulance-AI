# Karachi Emergency AI - AI Algorithms Documentation

## 1. Search Model

All route search runs on the Karachi road graph \(G=(V,E,W)\) described in `04_Graph_and_Dictionary_Spec.md`. Every algorithm in `backend/routing/search.py` shares one interface:

```python
search(algorithm, G, w, sources, goals, target, optimize="time", blocked=None, record=False) -> SearchResult
```

- `sources`: `{node: start_cost}`, the virtual start (one or two nodes of the snapped street).
- `goals`: `{node: finish_cost}`, the virtual goal.
- `w`: the edge-weight list for the current objective and traffic level.
- `blocked`: the set of closed edge ids, skipped during expansion.
- `record=True`: keeps the order in which nodes were expanded, for the Algorithm Lab animation.

`SearchResult` reports `found`, `path_edges`, `cost`, `nodes_expanded`, `nodes_generated`, `max_frontier`, `runtime_ms` and `explored`. The path is rebuilt by following `parent[node] = edge` pointers back from the goal.

| Algorithm | Frontier | Priority | Complete | Optimal |
|---|---|---|---|---|
| BFS | FIFO queue (`collections.deque`) | depth | Yes (finite graph) | No (only for equal edge costs) |
| UCS | Binary heap (`heapq`) | \(g(n)\) | Yes | Yes |
| A\* | Binary heap | \(f(n)=g(n)+h(n)\) | Yes | Yes (consistent \(h\)) |
| Greedy Best-First | Binary heap | \(h(n)\) | Yes here (closed set, finite graph) | No |

## 2. Breadth-First Search

### Pseudocode

```text
BFS(G, sources, goals, blocked):
    parent <- {s: NONE for s in sources}
    queue  <- FIFO(sources)
    if some s in sources is a goal: return path(s)
    while queue not empty:
        u <- queue.pop_front()                 # expand
        for each edge e = (u -> v) in out(u):
            if v in parent or e in blocked: continue
            parent[v] <- e                     # generate
            if v in goals: return path(v)      # early goal test on generation
            queue.push_back(v)
    return FAILURE
```

### Properties

- **Complete:** yes; the graph is finite and strongly connected.
- **Optimal:** only when all edges cost the same. On Karachi roads it minimises the *number* of road segments, so it often takes many short streets instead of one fast main road.
- **Time / space:** \(O(|V|+|E|)\) in the worst case. In tree terms \(O(b^d)\) with \(b\approx 2.77\).
- **Measured:** BFS routes were 15-35% slower than the optimal route on four test routes across Karachi.

## 3. Uniform-Cost Search

### Pseudocode

```text
UCS(G, w, sources, goals, blocked):
    g[*] <- INF; parent[*] <- NONE; closed[*] <- false
    for (s, c) in sources: g[s] <- c; heap.push((c, c, s))
    best <- INF; best_goal <- NONE
    while heap not empty:
        (pri, g_u, u) <- heap.pop_min()
        if closed[u]: continue
        if pri >= best: break                  # no cheaper path can remain
        closed[u] <- true
        if u in goals and g_u + goals[u] < best:
            best <- g_u + goals[u]; best_goal <- u
        for each edge e = (u -> v), v not closed, e not blocked:
            if g_u + w[e] < g[v]:
                g[v] <- g_u + w[e]; parent[v] <- e
                heap.push((g[v], g[v], v))
    return path(best_goal), best
```

Because goals carry a finishing cost, the search does not stop at the first goal it reaches. It stops when the cheapest frontier entry can no longer beat the best complete path (`pri >= best`). This keeps the result exactly optimal with virtual goals.

### Properties

- **Complete and optimal** for non-negative edge costs (Dijkstra's algorithm).
- **Time:** \(O((|V|+|E|)\log|V|)\) with a binary heap; in tree terms \(O(b^{1+\lfloor C^*/\varepsilon\rfloor})\).
- It expands a roughly circular region around the start, so it expands many nodes away from the goal.

### Multi-goal UCS and reverse UCS (`ucs_many`)

- **Hospital Agent:** one UCS from the patient that stops when all candidate hospitals (up to 14) are settled, instead of up to 14 separate searches.
- **Dispatch Agent:** one UCS on the **reversed graph** (`in_off/in_edge/in_from`) starting at the patient. Each settled base then has its exact drive time *to* the patient, so up to 10 bases cost one search.

## 4. A\* Search

### Pseudocode

```text
ASTAR(G, w, sources, goals, target, blocked):
    same as UCS, but the heap key is f(n) = g(n) + h(n)
    push (g(s) + h(s), g(s), s) for every source s
    on relaxation push (g(v) + h(v), g(v), v)
    stop when popped f >= best complete cost

h(n) = hypot(x_n - x_t, y_n - y_t) * h_scale
h_scale = 0.995 / v_max      (time:      v_max = max_e len(e) / w(e) under current traffic)
h_scale = 0.995              (distance)
```

Coordinates \((x,y)\) are metres in a local equirectangular projection centred on Karachi, which makes the heuristic a cheap `math.hypot`.

### Properties

- **Admissible:** no road path is shorter than the straight line, and no road is faster than \(v_{max}\), so \(h(n)\le h^*(n)\). The factor 0.995 absorbs the small error of the flat projection.
- **Consistent:** for every edge \(u\rightarrow v\), \(w(u,v)\ge \text{dist}(u,v)/v_{max}\ge h(u)-h(v)\) by the triangle inequality. A\* therefore never needs to reopen a closed node.
- **Verified:** the consistency inequality was checked on all 512,031 edges at the light, normal and rush traffic levels and in distance mode, with **0 violations** (see `10_Testing_Report_and_QA.md`).
- **Optimal:** on every test route A\* returned exactly the same cost as UCS.
- **Efficient:** it expanded 35-61% fewer intersections than UCS in time mode and 77-90% fewer in distance mode.

## 5. Greedy Best-First Search

Greedy uses the same code path with priority \(h(n)\) only and stops at the first goal popped. It keeps a closed set, so it always terminates on this finite graph, but the route is not optimal. In the mission comparison below Greedy expanded only 37-238 nodes but produced routes 19-36% slower than A\*.

## 6. Agent Reasoning Algorithms

### 6.1 Triage Agent: condition-action rules

```text
IF type = T                         THEN specialty = T.specialty, priority = T.priority
IF danger sign present AND priority != P1 THEN priority = P1
IF priority = P1 OR T.unit = ALS    THEN unit = ALS ELSE unit = BLS
IF not_breathing                    THEN nearest emergency unit first
```

### 6.2 Naive Bayes text classifier (`backend/agents/nlp.py`)

- **Training data:** generated from symptom phrases in English and Roman Urdu combined with sentence templates, 16 classes. 80% train / 20% held out.
- **Pre-processing:** lowercase, Roman Urdu spelling normalisation (`mein/main -> me`, `sans -> saans`), stop-word removal, unigrams and bigrams.
- **Model:** \(P(c\mid w_1..w_n)\propto P(c)\prod_i P(w_i\mid c)\), computed in log space and normalised to probabilities.
- **Laplace smoothing:** \(P(w\mid c)=\dfrac{\text{count}(w,c)+1}{\text{words}(c)+|V|}\), so an unseen word does not make the whole product zero.
- **Measured accuracy:** **96.2%** on 448 held-out samples (printed at every server start).

### 6.3 Hospital Agent: utility function

$$
U(h)=\underbrace{S(h)}_{50\,|\,35\,|\,15}+\underbrace{40\max\!\left(0,1-\frac{t_{road}(h)}{T_{golden}}\right)}_{\text{time}}+\underbrace{5\cdot[\text{24/7 ER}]}_{\text{casualty}},\quad T_{golden}\in[30,90]\text{ min}
$$

\(S(h)\) is 50 for a dedicated centre, 35 for a department and 15 for a general ER only. For a `general` emergency every ER gets 35. The maximum score is 95.

### 6.4 Dispatch Agent: goal test

Goal: a suitable unit reaches the patient as soon as possible. Choose \(\arg\min_b t_{road}(b\rightarrow p)\) over bases with a free ambulance. For an ALS request, accept a base with ALS up to 180 s slower than the fastest base.

## 7. Default A\* Trace (live example)

Heart attack at Clifton (24.8138 N, 67.0299 E), normal traffic, run through `POST /api/lab/mission`:

1. **Triage Agent:** heart attack -> cardiology, P1 Critical, ALS unit, golden time 90 min.
2. **Routing Agent:** the pin is snapped to the nearest drivable road.
3. **Hospital Agent:** one multi-goal UCS gives road times to all candidates. NICVD (dedicated cardiac centre) scores 50 + 34.3 (13 min by road) = **84.3** and is chosen.
4. **Dispatch Agent:** one reverse UCS gives drive times from free bases. **South City Hospital** is the fastest base.
5. **Routing Agent:** plans both legs (South City -> patient, patient -> NICVD) with each algorithm:

| Algorithm | Total time (both legs) | Nodes expanded | Optimal |
|---|---|---|---|
| BFS | 1,033 s (17.2 min) | 8,263 | No |
| UCS | 884 s (14.7 min) | 9,791 | Yes |
| **A\*** | **884 s (14.7 min)** | **4,976** | **Yes** |
| Greedy | 1,203 s (20.1 min) | 136 | No |

A\* gives the same optimal mission time as UCS while expanding about half as many intersections, which is why the system uses A\* for live dispatch.
