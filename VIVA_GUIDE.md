# Viva guide – Karachi Emergency AI

Use this to explain the project confidently. Every point below matches the code.

---

## 1. One-minute pitch

> "Our system is a **multi-agent AI** that handles an emergency anywhere in Karachi. A **Triage Agent**
> understands the emergency (even from Roman Urdu text, using a Naive Bayes model we wrote ourselves),
> a **Hospital Agent** chooses the best specialist hospital with a **utility function** based on real road
> travel time, a **Dispatch Agent** sends the nearest free ambulance, and a **Routing Agent** solves the
> route as a **search problem** with BFS, UCS, A\* and Greedy on the **real OpenStreetMap road network of
> Karachi**. A **Fleet Agent** keeps the state of every ambulance in PostgreSQL. The 3D ambulance then
> drives the A\* route street by street, and if a road is closed it re-plans live."

---

## 2. Architecture (one emergency)

```
Browser (MapLibre 3D map)                  FastAPI backend (agents)                 PostgreSQL
-------------------------                  ------------------------                 ----------
click location + type  ─────────────────►  Coordinator
                                           ├─ Triage Agent      → specialty, priority, unit
                                           ├─ Routing Agent     → snap point to road
                                           ├─ Hospital Agent    → multi-goal UCS + utility ──► read hospitals
                                           ├─ Dispatch Agent    → reverse UCS from patient ──► read free ambulances
                                           ├─ Fleet Agent       → reserve ambulance (row lock) ► UPDATE ambulances
                                           └─ Routing Agent     → A* leg 1 + A* leg 2 ───────► INSERT emergency,
                                                                                                dispatch, agent_logs
3D ambulance drives leg 1 ◄──── mission (polyline, speed profile, turn-by-turn)
on scene → leg 2 → hospital ──── status updates ─────────► Fleet Agent frees ambulance, serves queue
```

---

## 3. PEAS description

| | |
|---|---|
| **Performance** | Minimum response time (ambulance → patient), correct specialty hospital, minimum total time, every emergency served (queue when busy), fair use of ALS units |
| **Environment** | Karachi road network (≈ OpenStreetMap), hospitals, ambulance fleet, time-of-day traffic, road closures, incoming emergencies |
| **Actuators** | Dispatch an ambulance, choose destination hospital, choose and change the route, update ambulance/mission status, show alerts and directions |
| **Sensors** | Map click / search (location), emergency form + free text (type, symptoms, danger signs), database (hospital specialties, free ambulances), clock (traffic level), simulated ambulance GPS position, road-block reports |

### Environment properties

| Property | Our environment | Why |
|---|---|---|
| Observable | **Partially** | Real traffic is unknown (estimated from time of day); symptoms are reported, not measured |
| Agents | **Multi-agent** (cooperative) | Five agents share one goal: save the patient |
| Deterministic | **Stochastic** | Traffic, road closures and new emergencies change outcomes |
| Episodic | **Sequential** | Today's dispatch decides which ambulances are free for the next call |
| Static | **Dynamic** | Roads get blocked while an ambulance is driving |
| Discrete | **Continuous**, discretised into a graph | Positions are continuous; roads become nodes and edges |

---

## 4. The agents (Russell & Norvig agent types)

| Agent | Type | Perceives | Decides / acts |
|---|---|---|---|
| **Triage Agent** (`agents/triage.py`) | Simple reflex agent + learning element | Selected type, description text, danger signs | Condition–action rules: `IF heart attack THEN cardiology, P1, ALS`; `IF not breathing THEN nearest ER first`. Naive Bayes classifies free text. |
| **Hospital Agent** (`agents/hospital.py`) | Utility-based agent | Hospitals, their specialties, road time from the patient | Computes utility for each candidate and picks the maximum; explains every score |
| **Dispatch Agent** (`agents/dispatch.py`) | Goal-based agent | Free ambulances per base, road time base → patient | Goal = fastest suitable ambulance; prefers ALS for critical cases if ≤ 3 min extra; queues the call if none is free |
| **Routing Agent** (`agents/routing_agent.py`) | Problem-solving (search) agent | Road graph, traffic, closures | Formulates the search problem, runs BFS/UCS/A\*/Greedy, re-plans when a road closes |
| **Fleet Agent** (`agents/fleet.py`) | Model-based reflex agent | Mission events (on scene, transporting, completed) | Keeps an internal state model of every ambulance (`available → dispatched → on_scene → transporting → available`), frees units, auto-dispatches queued emergencies |
| **Coordinator** (`agents/coordinator.py`) | Orchestrator | — | Runs the pipeline, saves every step to `agent_logs` (explainable AI) |

Each agent logs **perceive → think → act** steps; they are shown live in the *Agents* tab and saved in the database.

---

## 5. Routing as a search problem

* **States:** road intersections (graph nodes from OpenStreetMap)
* **Initial state:** the road point nearest to the ambulance / patient. We project the click onto the
  nearest road segment, so the start is a *virtual node*: it can leave towards either end of that street
  (only the allowed direction on one-way streets), each with a small start cost.
* **Actions:** drive along an outgoing road segment (one-way rules respected)
* **Transition model:** the segment's end intersection
* **Goal test:** reached an intersection of the destination street (then a small finishing cost)
* **Path cost:** travel time in seconds = length ÷ (road speed × traffic factor), or distance in metres

The road graph is stored in **CSR format** (offset array + flat neighbour list), which makes Python
search loops fast.

### Algorithms (`routing/search.py`)

| | Frontier | Priority | Complete | Optimal | Notes on Karachi graph |
|---|---|---|---|---|---|
| **BFS** | FIFO queue | depth | Yes | Only if all edges cost the same → **No** here | Fewest road segments, often a slow route through small streets |
| **UCS** | Priority queue | g(n) | Yes | **Yes** | Dijkstra; expands a big circle around the start |
| **A\*** | Priority queue | f(n) = g(n) + h(n) | Yes | **Yes** (admissible h) | Same optimal route as UCS, far fewer expansions |
| **Greedy** | Priority queue | h(n) | No (can loop without closed set) | **No** | Very fast, often a longer route |

**A\* pseudocode**

```
push every start node s with g = start_cost(s), f = g + h(s)
while frontier not empty:
    (f, g, u) = pop lowest f
    if f >= best_total: stop            # nothing better is possible
    if u is closed: continue; close u
    if u is a goal: best_total = min(best_total, g + finish_cost(u))
    for each road u→v (not blocked):
        if g + cost(u,v) < g[v]: g[v] = …; parent[v] = edge; push (g[v] + h(v), g[v], v)
reconstruct the path with parent pointers
```

### Why our heuristic is admissible and consistent

`h(n) = straight_line_distance(n, goal) / v_max` where `v_max` is the highest road speed in the network.
No route can be shorter than the straight line, and no road is faster than `v_max`, so
`h(n) ≤ true remaining time` → **admissible**. For any road u→v: `cost(u,v) ≥ dist(u,v)/v_max ≥ h(u) − h(v)`
(triangle inequality) → **consistent**, so A\* never needs to reopen a node. We multiply by 0.995 to absorb
the small error of the flat-earth projection. In distance mode, `h(n)` is the straight-line distance.

### One search for many goals (efficiency trick)

* The Hospital Agent needs road time to ~12 hospitals. Instead of 12 A\* searches we run **one
  multi-goal UCS** from the patient that stops when all candidate hospitals are settled.
* The Dispatch Agent needs time **from** ~10 ambulance bases **to** the patient. We run **one UCS on the
  reversed graph** starting at the patient — each settled base then has its exact drive time.

---

## 6. Hospital utility function

```
U(h) = specialty points + time points + emergency points
  specialty : dedicated centre 50 | has the department 35 | general ER only 15
              (for "general" emergencies every 24/7 ER gets 35)
  time      : 40 × max(0, 1 − road_time / golden_time)     golden_time clamped to 30–90 min
  24/7 ER   : +5
```

Example – heart attack (golden time 90 min) in Clifton: South City (has cardiology, 5 min) =
35 + 40×(1−5/90) + 5 ≈ **77.8**; NICVD (dedicated cardiac centre, 15 min) = 50 + 40×(1−15/90) ≈ **83.3**
→ NICVD wins, and the UI shows this full breakdown for every candidate.

Rules on top of utility:
* not breathing → **nearest emergency unit** (resuscitation before specialty)
* if the winner has no specialty (no specialist reachable in time) → "stabilise here, then transfer to …"

---

## 7. Naive Bayes triage (`agents/nlp.py`)

* Training text is generated from symptom phrases (English + Roman Urdu) and sentence templates
  (~2,200 examples, 16 classes), 80 % train / 20 % test → accuracy is shown on the Admin page.
* Text → lowercase, Roman Urdu spelling normalisation (`mein/main → me`, `sans → saans` …),
  stop-word removal, unigrams + bigrams.
* `P(class | words) ∝ P(class) · Π P(word | class)`, with Laplace smoothing
  `P(w|c) = (count(w,c) + 1) / (words_in_c + |V|)`, computed in log space, then normalised.
* Keyword rules also detect danger signs (`behosh`, `saans nahi`, `khoon beh raha` …).

---

## 8. Realistic movement (`routing/directions.py`, `frontend/js/motion.js`)

* The route polyline is built from each road segment's **full OSM geometry**, so the ambulance follows
  every curve.
* Speed profile: cruise speed per road (from road class/speed limit and traffic), a lower safe speed at
  every turn depending on the turn angle, and acceleration/braking at 1.7 m/s². A forward and backward
  pass gives the speed at each vertex; the time of each piece uses the accelerate–cruise–brake formula.
  So the ETA, the speedometer and the animation always agree.
* Turn-by-turn steps: consecutive segments of the same street are grouped; the angle between them gives
  "turn left/right", "slight", "sharp" or "U-turn".

---

## 9. Database (PostgreSQL)

`hospitals` 1—* `ambulances`; `emergencies` 1—* `dispatches` (ambulance, base hospital, destination
hospital, algorithm, distances, ETAs, full routes as JSONB, hospital ranking); `emergencies` 1—* `agent_logs`;
`dispatches` 1—* `algorithm_runs`; `road_blocks`; `users`. The view `hospital_availability` counts free
ambulances live. A row lock (`SELECT … FOR UPDATE SKIP LOCKED`) prevents two calls taking the same ambulance.

---

## 10. Likely viva questions

1. **Why is this an agentic system and not just a map?** – It perceives (location, symptoms, fleet, traffic), reasons (rules, utility, search) and acts (dispatch, route, re-route) autonomously, with five agents of different textbook types cooperating.
2. **Why OSM data instead of the OSRM/Google route API?** – Those return a finished route (black box). We need our own BFS/UCS/A\* to run on the real graph.
3. **How big is the graph?** – See *Admin → System* (tens of thousands of intersections, directed edges for one-way streets).
4. **Why does BFS give a worse route?** – It minimises the number of road segments, not time; many short streets beat one long fast road.
5. **UCS and A\* give the same cost – so why A\*?** – Same optimal answer, far fewer nodes expanded (see the Algorithm Lab charts).
6. **When would A\* not be optimal?** – If the heuristic overestimated (e.g. using average speed instead of max speed).
7. **Is Greedy complete?** – Not in general (it can get stuck/loop without a closed set); we keep a closed set so it terminates, but its route is not optimal.
8. **Time complexity of UCS?** – O(b^(1+⌊C\*/ε⌋)); with a binary heap Dijkstra is O((V+E) log V).
9. **What is the branching factor here?** – About 2–3 (intersections have few outgoing roads).
10. **How do you handle one-way streets?** – Directed edges: a two-way street has two edges, a one-way street one.
11. **How do you start from a point in the middle of a street?** – Snap to the nearest road segment, create virtual start/goal costs to both ends (allowed directions only).
12. **How is the hospital chosen?** – Utility function (section 6) using real road time from one multi-goal UCS.
13. **What if no specialist hospital is near?** – Time points drop to zero beyond the golden time, so the nearest ER wins; the agent says "stabilise, then transfer".
14. **What if all ambulances are busy?** – The emergency is queued; when the Fleet Agent frees a unit it automatically dispatches the oldest, most critical queued call.
15. **How does re-routing work?** – Closing a road removes its edges; missions using it call the Routing Agent, which runs A\* from the ambulance's current position (with U-turn if the current street is closed).
16. **How is traffic modelled?** – Each road class gets a speed factor for light / normal / rush hour, chosen from Karachi time.
17. **What does the Naive Bayes "learn"?** – Word frequencies per emergency class; prediction = class with the highest posterior.
18. **Why Laplace smoothing?** – Unseen words would make a probability zero and wipe out the whole product.
19. **Which agent type is the Fleet Agent and why?** – Model-based reflex: it keeps internal state (mission phase per ambulance) and reacts to events with rules.
20. **How do you avoid two dispatches taking one ambulance?** – Database row lock (`FOR UPDATE SKIP LOCKED`) inside a transaction.
21. **Why PostgreSQL arrays and JSONB?** – Specialties are lists (TEXT[]); routes and rankings are nested documents (JSONB) we store and replay.
22. **What is the "golden hour"?** – The time window in which treatment matters most; it drives priority and the hospital time score.
23. **How is the 3D ambulance drawn?** – A Three.js model built from shapes inside a MapLibre custom WebGL layer, positioned every frame from the speed profile.
24. **Limitations?** – Simulated traffic, sample ambulance counts, no turn restrictions/penalties in the search, needs internet for map tiles.
25. **Future work?** – Live GPS/traffic feeds, turn-restriction-aware graph, learning travel times from completed trips, predicting hotspots to pre-position ambulances.
