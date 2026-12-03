# Karachi Emergency AI - Graph and Dictionary Specification

## 1. Weighted Directed Road Graph

The Karachi road network is represented as a weighted directed graph

$$
G=(V,E,W),
$$

where \(V\) is the set of road intersections and dead ends, \(E\subseteq V\times V\) is the set of directed road segments, and

$$
W_{\ell,o}:E\rightarrow\mathbb{R}_{\geq 0}
$$

assigns a non-negative cost to every edge for traffic level \(\ell\in\{\text{free},\text{normal},\text{rush}\}\) and objective \(o\in\{\text{time},\text{distance}\}\):

$$
W_{\ell,\text{time}}(e)=\frac{\text{len}(e)}{\text{speed}(e)/3.6\times\phi_\ell(\text{group}(e))}\ \text{s},\qquad
W_{\cdot,\text{distance}}(e)=\text{len}(e)\ \text{m}.
$$

The graph is directed because Karachi has one-way streets and divided roads. A two-way street contributes two edges (forward and backward); a one-way street contributes one.

| Property | Value (current `data/karachi_roads.npz`) |
|---|---|
| Source | OpenStreetMap contributors (ODbL), Geofabrik extract |
| Nodes \(|V|\) | 185,005 |
| Directed edges \(|E|\) | 512,031 |
| Geometry segments | 271,753 (31,475 of them one-way) |
| Geometry points | 733,079 |
| Average out-degree (branching factor) | 2.77 |
| Bounding box | 66.696-67.504 E, 24.748-25.334 N |
| Connectivity | Largest strongly connected component only (every node can reach every other) |

## 2. Node Taxonomy

| Node class | Examples | Purpose |
|---|---|---|
| Intersection node | Junction of Shahrah-e-Faisal and Karsaz Road | Real OSM point used by two or more roads; a decision point for search |
| Dead-end node | End of a residential lane | End point of an OSM way; kept so every street is reachable |
| Virtual start | A clicked accident point in the middle of a street | Not stored in the graph; maps to the end node(s) of the snapped segment with a partial start cost |
| Virtual goal | A hospital gate or patient location | Not stored; maps to the start node(s) of the destination segment with a partial finishing cost |
| Base node | Snapped position of a hospital that owns ambulances | Start of leg 1 (base -> patient) |
| Hospital node | Snapped position of the destination hospital | Goal of leg 2 (patient -> hospital) |

Hospital snaps are cached per hospital by the Coordinator, so a hospital is snapped only once per server run.

## 3. Edge Transition Rules

1. An edge \(u\rightarrow v\) exists only in the directions allowed by OSM: `oneway=yes` (forward), `oneway=-1` (reverse), and motorways and roundabouts are one-way by default.
2. Only drivable road classes are kept: motorway, trunk, primary, secondary, tertiary (and their `_link` ramps), unclassified, residential and living street.
3. Each edge stores its length (m), free-flow speed (km/h), road class, street name, the geometry segment it belongs to, and its direction on that segment (0 forward, 1 backward).
4. A blocked edge (\(e\in B\), from an active road closure) is skipped by every search, so it is removed from \(A(u)\) without rebuilding the graph.
5. All edge weights are non-negative, which UCS and A\* require for optimality.

### Free-flow speed by road class (used when OSM has no `maxspeed`)

| Class | km/h | Class | km/h |
|---|---|---|---|
| motorway | 85 | secondary | 40 |
| motorway_link | 50 | secondary_link | 30 |
| trunk | 60 | tertiary | 34 |
| trunk_link | 40 | tertiary_link | 28 |
| primary | 48 | unclassified | 26 |
| primary_link | 35 | residential | 22 |
| living_street | 12 | | |

## 4. Building the Karachi Graph

`scripts/build_road_graph.py` (Overpass API, tile by tile) or `scripts/build_road_graph_pbf.py` (Geofabrik `.osm.pbf` with `osmium`) builds the graph:

```mermaid
flowchart LR
    A[Download drivable OSM ways<br/>5 x 5 tiles over Karachi bbox] --> B[Find graph nodes:<br/>intersections + way end points]
    B --> C[Split ways into segments<br/>keep full curved geometry]
    C --> D[Create directed edges<br/>respect one-way rules]
    D --> E[Largest strongly connected<br/>component - Kosaraju]
    E --> F[Save compact NumPy arrays<br/>data/karachi_roads.npz]
    F --> G[RoadGraph loads in ~2-3 s<br/>CSR adjacency + spatial index]
```

## 5. Graph Storage Schema (`karachi_roads.npz`)

| Array | Type | Meaning |
|---|---|---|
| `node_lat`, `node_lon` | float | Coordinates of every node |
| `edge_u`, `edge_v` | int | Tail and head node of every directed edge |
| `edge_len` | float | Length in metres |
| `edge_speed` | float | Free-flow speed in km/h |
| `edge_class` | int | Index into `classes` |
| `edge_name` | int | Index into `names` |
| `edge_seg` | int | Geometry segment id |
| `edge_dir` | int | 0 = along the segment geometry, 1 = against it |
| `edge_rev` | int | The opposite edge on the same segment (-1 if one-way) |
| `seg_off`, `seg_lat`, `seg_lon` | int | Segment geometry (offsets + coordinates x 10^6) |
| `names`, `classes` | bytes | Street names and road classes, separated by `\x1f` |
| `meta` | JSON bytes | Source, bounding box, build time, counts |

### In-memory adjacency (CSR, Compressed Sparse Row)

Instead of a Python dictionary of lists, the adjacency is stored as three flat lists, which makes the search loops faster and uses far less memory for 512,031 edges:

```python
# outgoing edges of node u are positions out_off[u] .. out_off[u+1]-1
out_off  = [0, 2, 5, 7, ...]        # length |V| + 1
out_edge = [e0, e1, e2, ...]        # edge id
out_to   = [v0, v1, v2, ...]        # head node of that edge

for i in range(out_off[u], out_off[u + 1]):
    v, e = out_to[i], out_edge[i]   # neighbour and edge id
```

A second CSR (`in_off`, `in_edge`, `in_from`) holds **incoming** edges. This is the reversed graph used by the Dispatch Agent's reverse UCS.

## 6. Knowledge Dictionaries (`backend/knowledge.py`)

### 6.1 Emergency-type dictionary

```python
EMERGENCY_TYPES = {
    "heart_attack": {
        "label": "Heart attack / chest pain",
        "specialty": "cardiology",      # key into SPECIALTIES
        "priority": "P1",               # P1 Critical | P2 Urgent | P3 Standard
        "golden_min": 90,               # golden time in minutes
        "unit": "ALS",                  # preferred ambulance unit
        "why": "...",                   # why this specialty matters
        "first_aid": ["...", "..."],    # tips shown to the operator
        "icon": "heartbeat", "color": "#ef4444",
    },
    ...
}
```

| Key | Label | Specialty | Priority | Golden (min) | Unit |
|---|---|---|---|---|---|
| heart_attack | Heart attack / chest pain | cardiology | P1 | 90 | ALS |
| stroke | Stroke / paralysis | neurology | P1 | 60 | ALS |
| road_accident | Road accident / trauma | trauma | P1 | 60 | ALS |
| gunshot | Gunshot / stab wound | trauma | P1 | 45 | ALS |
| burns | Burns / fire | burns | P1 | 120 | BLS |
| pregnancy | Pregnancy / labour | maternity | P2 | 60 | BLS |
| child | Child emergency | pediatrics | P2 | 60 | BLS |
| breathing | Breathing problem / asthma | pulmonology | P1 | 30 | ALS |
| poisoning | Poisoning / snake bite | toxicology | P1 | 60 | ALS |
| dog_bite | Dog bite (rabies risk) | rabies | P2 | 180 | BLS |
| kidney | Kidney / urinary emergency | nephrology | P2 | 120 | BLS |
| heat_stroke | Heat stroke | emergency | P1 | 30 | BLS |
| fracture | Fracture / fall injury | orthopedics | P2 | 120 | BLS |
| seizure | Seizure / fits | neurology | P1 | 60 | ALS |
| mental_health | Mental health crisis | psychiatry | P2 | 120 | BLS |
| general | General / other emergency | emergency | P3 | 120 | BLS |

Every P1 case is upgraded to an ALS request by the Triage Agent, even when the type's default unit is BLS.

### 6.2 Specialty dictionary

```python
SPECIALTIES = {
    "cardiology": "Cardiac care (cath lab / CCU)",
    "neurology": "Stroke & neuro care",
    "trauma": "Trauma & emergency surgery",
    "burns": "Burns unit",
    "maternity": "Obstetrics & labour room",
    "pediatrics": "Children's emergency",
    "pulmonology": "Chest & respiratory care",
    "toxicology": "Poison control",
    "rabies": "Anti-rabies vaccine & immunoglobulin",
    "nephrology": "Kidney & urology (dialysis)",
    "orthopedics": "Orthopaedics (bones & fractures)",
    "psychiatry": "Psychiatric emergency",
    "emergency": "General emergency (casualty)",
}
```

### 6.3 Hospital record (`data/hospitals.json` -> `hospitals` table)

```json
{
  "key": "nicvd",
  "name": "National Institute of Cardiovascular Diseases (NICVD)",
  "short_name": "NICVD",
  "area": "Rafiqui Shaheed Road, Saddar",
  "category": "Government",
  "lat": 24.852835, "lng": 67.040004,
  "centres": ["cardiology"],
  "departments": [],
  "general_er": false,
  "als": 4, "bls": 2
}
```

`centres` lists dedicated specialist centres (50 utility points), `departments` lists other specialties available (35 points), and `general_er` marks a 24/7 casualty department (+5 points). `als` / `bls` give the number of sample ambulances created at that base by the seed script.

### 6.4 Danger-sign and priority dictionaries

```python
FLAG_LABELS    = {"unconscious": "Unconscious", "not_breathing": "Not breathing",
                  "heavy_bleeding": "Heavy bleeding"}
PRIORITY_LABEL = {"P1": "Critical", "P2": "Urgent", "P3": "Standard"}
```

`FLAG_KEYWORDS` maps each flag to English and Roman Urdu phrases (for example `behosh`, `saans nahi`, `khoon beh raha`) that `detect_flags()` searches for in the description.

## 7. Dynamic Weight Recalculation

Edge weights change with the environment without rebuilding the graph:

1. **Traffic level.** `RoadGraph.weights(optimize, level)` computes one weight list per `(time, level)` and caches it. Switching between light, normal and rush hour simply selects another cached list.
2. **Heuristic scale.** `h_scale()` finds the fastest effective speed \(v_{max}=\max_e \text{len}(e)/W(e)\) under the current weights and returns \(0.995/v_{max}\). The A\* heuristic therefore stays admissible at every traffic level.
3. **Road closures.** Closing a road adds its edge ids (both directions, and the twin carriageway of a divided road) to `G.blocked`. Every search skips those edges. Reopening a road rebuilds `G.blocked` from the remaining active closures.
4. **Snapping.** A spatial grid index (250 m cells, roads densified every ~100 m) finds the nearest road segment for any click. The exact projection onto that segment gives the fraction \(f\) used for virtual start and goal costs.
