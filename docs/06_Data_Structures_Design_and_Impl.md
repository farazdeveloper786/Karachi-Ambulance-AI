# Karachi Emergency AI - Data Structures Design and Implementation

## 1. Implementation Policy

The road network has 185,005 nodes and 512,031 edges, and a search must finish in well under a second in pure Python. The data structures were therefore chosen for **speed and memory on a large real graph**:

- The graph adjacency is a hand-built **CSR (Compressed Sparse Row)** structure: flat offset and neighbour arrays, not a dictionary of lists.
- Per-node search state (`g`, `parent`, `closed`) uses **flat arrays indexed by node id** (`list`, `bytearray`), not dictionaries.
- Frontiers use the standard **binary heap** (`heapq`) and **double-ended queue** (`collections.deque`). The algorithms that drive them (BFS, UCS, A\*, Greedy, multi-goal UCS) are written from scratch.
- Point-to-road lookup uses a hand-built **uniform spatial grid index**.
- Domain data uses **dictionaries** (knowledge base) and PostgreSQL **arrays and JSONB** (persistent records).

Every structure below lives in `backend/routing/graph.py`, `backend/routing/search.py` or `backend/agents/`.

## 2. `RoadGraph` - CSR Adjacency

### ADT Interface

| Operation | Meaning |
|---|---|
| `RoadGraph(path)` | Load `karachi_roads.npz`, build outgoing and incoming CSR, projection, spatial index |
| `out_off[u] .. out_off[u+1]` | Range of outgoing edges of `u` in `out_edge` / `out_to` |
| `in_off[v] .. in_off[v+1]` | Range of incoming edges of `v` in `in_edge` / `in_from` (reversed graph) |
| `weights(optimize, level)` | Cached edge-cost list for time (per traffic level) or distance |
| `h_scale(optimize, w)` | Admissible heuristic factor for the current weights |
| `edge_coords(e)` | Full curved geometry of an edge in its driving direction |
| `snap(lat, lon)` | Nearest point on any drivable road |
| `origin_options / dest_options(snap, w)` | Virtual start / goal nodes with partial costs |
| `segment_edges(s)` | Forward and backward edge of a geometry segment |

### Construction

```python
order        = argsort(edge_u, stable)               # group edges by tail node
out_off      = [0] + cumsum(bincount(edge_u, n))     # |V|+1 offsets
out_edge     = order                                  # edge ids grouped by tail
out_to       = edge_v[order]                          # head node of each
# the same with edge_v gives in_off / in_edge / in_from
```

### Invariants

- `out_off[0] = 0`, `out_off[n] = m`, and `out_off` is non-decreasing.
- For every position `i` in `out_off[u] .. out_off[u+1]-1`: `edge_u[out_edge[i]] = u` and `out_to[i] = edge_v[out_edge[i]]`.
- Every edge appears exactly once in the outgoing CSR and once in the incoming CSR.
- `seg_fwd[s]` / `seg_bwd[s]` is the forward / backward edge of segment `s`, or -1 when the street is one-way.

### Operations and Complexity

| Operation | Time | Space |
|---|---|---|
| Build CSR | \(O(m\log m)\) (sort) | \(O(n+m)\) |
| Iterate neighbours of `u` | \(O(\deg u)\) | \(O(1)\) |
| Weight list for a new traffic level | \(O(m)\), then cached | \(O(m)\) per level |
| Reverse graph access | \(O(\deg_{in} v)\) | Built once |

A dictionary of lists for 512,031 edges would need hundreds of thousands of small Python list objects. The CSR uses six flat lists, and neighbour iteration is a simple index range.

## 3. Search State Arrays

| Structure | Type | Size | Purpose |
|---|---|---|---|
| `g` | `list[float]` | \(n\) | Best known cost to each node (initialised to `INF`) |
| `parent` | `list[int]` | \(n\) | Edge used to reach each node (-1 = start) |
| `closed` | `bytearray` | \(n\) | 1 byte per node: already expanded |
| `parent` (BFS) | `dict` | visited nodes | BFS visits few nodes, so a dictionary is cheaper than an \(n\)-sized array |

Path reconstruction follows `parent` edges back from the goal (`edge_u[e]` gives the previous node) and reverses the list: \(O(\text{path length})\).

## 4. Frontier Structures

### FIFO Queue (BFS)

`collections.deque`, a double-ended queue with \(O(1)\) `append` and `popleft`. Nodes leave in the order they were discovered, which gives the breadth-first (depth) order.

### Binary Min-Heap Priority Queue (UCS, A\*, Greedy, multi-goal UCS)

Entries are tuples `(priority, g, node)`:

| Algorithm | `priority` |
|---|---|
| UCS | `g` |
| A\* | `g + h` |
| Greedy | `h` |

### Heap Invariants

- Every parent entry is less than or equal to its children, so `heappop` always returns the lowest priority.
- Ties on priority are broken by `g`, then by node id (tuple comparison), so results are deterministic.

### Lazy Deletion

When a cheaper path to `v` is found, a new entry is pushed instead of decreasing the old key. Outdated entries are skipped on pop with `if closed[u]: continue`. This keeps every operation at \(O(\log k)\), where \(k\) is the heap size, without a separate position map.

### Complexity

| Operation | Time |
|---|---|
| `heappush` | \(O(\log k)\) |
| `heappop` | \(O(\log k)\) |
| `heapify` (multi-goal UCS start) | \(O(k)\) |
| Full UCS / A\* | \(O((n+m)\log n)\) worst case |

`max_frontier` (the largest heap size seen) is reported for every run. For example, A\* Clifton -> Gulshan reached 868 entries versus 1,073 for UCS.

## 5. Spatial Grid Index (Snapping)

### Design

- Karachi is divided into square cells of **250 m**.
- Every geometry point of every segment is assigned to its cell. Long straight pieces are **densified** every ~100 m so that no road crosses a cell without an indexed point.
- `_cells` is a dictionary `cell_id -> (start, end)` into a sorted array `_cell_segs` of segment ids.

### `snap(lat, lon)` algorithm

```text
search rings r = 0, 1, 2, ... around the click's cell
    for each new segment in the ring: project the point onto each straight piece,
        keep the closest projection (distance, segment, piece, t)
    stop when best distance <= r * 250 m - 100 m   (no unseen cell can be closer)
return Snap(lat, lon, seg, piece, frac along segment, distance)
```

### Invariants and complexity

- Any point within `r x 250 m - 100 m` of the click is found by ring `r`, so the stopping rule never misses a closer road.
- Typical cost: a few rings and a few dozen segments, which is effectively \(O(1)\) compared with scanning 271,753 segments.

## 6. Agent and Domain Structures

| Structure | Where | Implementation | Purpose |
|---|---|---|---|
| Knowledge base | `knowledge.py` | Nested `dict` | 16 emergency types, specialties, flags, priorities |
| Naive Bayes model | `agents/nlp.py` | `dict` of word counts per class, vocabulary `set` | \(O(\text{tokens})\) prediction |
| Reasoning trace | `agents/base.py` (`Trace`) | Ordered `list` of dicts | Perceive / think / act log, saved to `agent_logs` |
| Hospital ranking | `agents/hospital.py` | `list` sorted by utility | Candidates with score breakdown |
| Blocked edges | `RoadGraph.blocked` | `set[int]` | \(O(1)\) "is this edge closed?" during search |
| Weight cache | `RoadGraph._weights` | `dict` key -> `list[float]` | One weight list per traffic level |
| Hospital snap cache | `Coordinator._snaps` | `dict` | Each hospital snapped once |
| Route | `routing/directions.py` | `dict` of parallel lists | `coords`, `piece_start`, `piece_edge`, speed profile, steps |
| Persistent arrays | PostgreSQL | `TEXT[]`, `INTEGER[]` | Hospital specialties, emergency flags, blocked edge ids |
| Persistent documents | PostgreSQL | `JSONB` | Routes, hospital ranking, agent data |

## 7. Complexity Summary

| Structure / operation | Time | Space |
|---|---|---|
| CSR neighbour scan | \(O(\deg u)\) | \(O(n+m)\) total |
| BFS | \(O(n+m)\) | \(O(n)\) |
| UCS / A\* / Greedy | \(O((n+m)\log n)\) | \(O(n)\) |
| Multi-goal / reverse UCS | \(O((n+m)\log n)\), once for all targets | \(O(n)\) |
| Snap a click | ~\(O(1)\) (few cells) | \(O(\text{points})\) index |
| Blocked-edge test | \(O(1)\) | \(O(\text{closed edges})\) |
| Naive Bayes predict | \(O(\text{tokens}\times\text{classes})\) | \(O(|V_{words}|\times\text{classes})\) |
| Path reconstruction | \(O(\text{path length})\) | \(O(\text{path length})\) |

## 8. Integration Walkthrough (one emergency)

1. The operator clicks the map. The **spatial grid** finds the nearest road and `snap()` returns the segment and fraction along it.
2. The Triage Agent looks up the **knowledge dictionary**, and the **Naive Bayes dictionaries** classify any text.
3. The Hospital Agent runs **multi-goal UCS** on the **outgoing CSR** with a **binary heap** and fills the **hospital ranking list**.
4. The Dispatch Agent runs **reverse UCS** on the **incoming CSR** to get drive times from bases.
5. The Fleet Agent locks one ambulance row in PostgreSQL.
6. The Routing Agent runs **A\*** twice (heap, `g`/`parent`/`closed` arrays, `blocked` set) and **reconstructs** each path from `parent` pointers.
7. `build_route()` turns the edge list into the **route dictionary** (geometry, speed profile, steps), stored as **JSONB**.
8. Every step was appended to the **Trace list**, which is saved row by row in `agent_logs`.
