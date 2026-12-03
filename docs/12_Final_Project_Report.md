# Karachi Emergency AI - Final Project Report

## Abstract

Karachi Emergency AI is an agentic emergency-response and ambulance-dispatch system that runs on the real drivable road network of Karachi (185,005 intersections, 512,031 directed road segments from OpenStreetMap). Five cooperating agents of different textbook types (simple reflex with learning, utility-based, goal-based, problem-solving search and model-based reflex) classify an emergency, select the best specialist hospital, dispatch the fastest suitable ambulance, and plan and re-plan the route. BFS, Uniform-Cost Search, A\* and Greedy Best-First search are implemented from scratch on a CSR graph. The A\* heuristic was verified to be consistent on all 512,031 edges, and A\* returned the same optimal cost as UCS on every test problem while expanding 35-90% fewer nodes. A Naive Bayes classifier written from scratch reads English and Roman Urdu descriptions with 96.2% held-out accuracy. A FastAPI backend, a PostgreSQL database and a MapLibre/Three.js 3D frontend show each decision with its reasons and animate the ambulance street by street.

## 1. Introduction

In a medical emergency, what matters is not only how quickly an ambulance arrives but also whether the patient goes to a hospital that can treat their condition. A heart-attack patient needs a cath lab, a burns patient needs a burns unit, and a stroke patient needs neuro care within the golden hour. In a large city like Karachi, the nearest hospital is often not the right one, and straight-line distance is a poor guide to real drive time.

This project builds an AI system that makes these decisions automatically and explains them. The aims were to:

1. model Karachi's real roads as a search problem;
2. implement and compare uninformed and informed search on that real graph;
3. design cooperating agents that cover the whole response chain; and
4. present the result in a form that operators, students and examiners can see and question.

## 2. Literature and Background Context

- **Intelligent agents (Russell & Norvig).** The PEAS framework, environment properties and the agent types (simple reflex, model-based, goal-based, utility-based, learning) structure the five agents.
- **Search.** BFS and UCS (Dijkstra, 1959) are the uninformed baselines. A\* (Hart, Nilsson & Raphael, 1968) is optimal with an admissible heuristic and never reopens nodes with a consistent one. Greedy Best-First shows the cost of ignoring \(g(n)\).
- **Road-network routing.** Production routers (OSRM, Google) use pre-processed graphs and return a finished route, which is a black box. This project instead runs its own algorithms on the raw OpenStreetMap graph, so every expansion can be measured and visualised.
- **Text classification.** Multinomial Naive Bayes with Laplace smoothing is a strong, explainable baseline for short texts and works well with generated training data in a low-resource language mix (Roman Urdu).
- **Emergency medicine.** The golden-hour concept and specialist-centre routing (trauma, stroke, cardiac, burns) motivate the hospital utility function.

## 3. System Design

The system has three tiers (see `07_System_Architecture_and_Components.md`):

- **Frontend:** five pages (Live Dispatch, Algorithm Lab, History, Admin, Workflow) using MapLibre GL for the 3D city, Three.js for the ambulance and Chart.js for analytics.
- **Backend:** FastAPI with the road graph, the Naive Bayes model and the multi-agent Coordinator held in memory.
- **Data:** PostgreSQL with 8 tables and an availability view (`09_ER_Diagram_and_DB_Schema.md`), plus local OSM data files.

The emergency pipeline is:

```text
report -> Triage Agent -> Routing Agent (snap) -> Hospital Agent (multi-goal UCS + utility)
       -> Dispatch Agent (reverse UCS) -> Fleet Agent (row-locked reservation)
       -> Routing Agent (A* leg 1 + A* leg 2) -> PostgreSQL -> 3D mission
```

Each step is logged as *perceive / think / act* and shown live (explainable AI).

## 4. Data Structures and AI Implementation Highlights

### Data Structures

- **CSR adjacency** for outgoing and incoming edges: six flat arrays instead of hundreds of thousands of Python lists. The incoming CSR is the reversed graph used by the Dispatch Agent.
- **Flat search-state arrays** (`g`, `parent`, `bytearray closed`) indexed by node id.
- **Binary heap with lazy deletion** for UCS, A\*, Greedy and multi-goal UCS; **deque** for BFS.
- **Uniform spatial grid** (250 m cells, roads densified every ~100 m) that snaps any click to the exact nearest point on a road, with a provably safe stopping rule.
- **Set of blocked edges** for O(1) closure checks; **cached weight lists** per traffic level.

### AI Algorithms

- **BFS, UCS, A\*, Greedy** on one shared interface with virtual start and goal costs, so a search can start and end in the middle of a street and respect one-way rules.
- **Admissible, consistent heuristic** \(h(n)=0.995\cdot d_{straight}(n,goal)/v_{max}\), with \(v_{max}\) recomputed for each traffic level.
- **Multi-goal UCS** (patient -> all candidate hospitals) and **reverse UCS** (all bases -> patient) replace up to 14 and 10 separate searches with one each.
- **Live re-routing** with A\* from the ambulance's current mid-street position, including a U-turn when the current street is closed.

### Agent Policies

| Agent | Type | Policy |
|---|---|---|
| Triage | Simple reflex + learning | Condition-action rules; Naive Bayes for free text; danger signs force P1 |
| Hospital | Utility-based | \(U = 50/35/15 + 40(1-t/T_{golden}) + 5\); nearest ER if not breathing |
| Dispatch | Goal-based | Fastest free base by real road time; ALS up to 180 s further for critical cases |
| Routing | Problem-solving | Formulate, search, build a drivable route, re-plan on closure |
| Fleet | Model-based reflex | Ambulance state machine; frees units; serves the queue by priority |

### Realistic Movement

`directions.py` turns a path into a full-geometry polyline with a speed profile: cruise speed by road class and traffic, safe corner speed by turn angle, and 1.7 m/s^2 acceleration and braking. Forward and backward passes make the ETA, speedometer and animation agree. Consecutive segments of the same street are grouped into Google-Maps-style instructions.

## 5. Implemented Metrics and Evaluation

Full results are in `10_Testing_Report_and_QA.md`. Key findings:

| Metric | Result |
|---|---|
| Heuristic consistency | 0 violations on 512,031 edges x 4 weight sets |
| A\* optimality | A\* cost = UCS cost on all 8 Lab problems and 6 mission legs |
| A\* node savings vs UCS | 35-61% (time), 77-90% (distance) |
| BFS route quality | 15-35% slower than optimal |
| Greedy route quality | 19-36% slower than A\*, with only 37-238 nodes expanded |
| A\* runtime | 40-559 ms per city route (pure Python) |
| Naive Bayes accuracy | 96.2% on 448 held-out samples |
| Specialist routing | Heart attack -> NICVD, burns -> Civil Burns Centre, stroke -> Neurospinal Institute |
| Access control | Admin endpoints: 401 without a token, 403 with an operator token |
| Startup | 3.8 s (graph, model and database) |

The system also records, for every mission, ETA versus simulated actual time, distance, nodes explored, algorithm, traffic level and re-route count. These feed the History and Admin analytics.

## 6. Limitations

- Traffic is simulated by time of day; there is no live traffic feed.
- Ambulance numbers are sample data; hospital specialties are curated from public information.
- The graph has no turn restrictions or turn penalties.
- The Naive Bayes training data is generated from templates, and some adult breathing phrases are misclassified (defect D-01).
- Map tiles need internet access.
- There is no automated `pytest` suite yet; verification was done with scripted API and graph checks.
- It is a simulation for teaching and demonstration, not a certified dispatch system.

## 7. Future FYP Roadmap

1. **Live data:** real ambulance GPS and a live traffic feed, with weights updated continuously.
2. **Turn-aware graph:** turn restrictions and turn penalties (edge-based graph).
3. **Learned travel times:** learn edge speeds per hour from completed trips.
4. **Demand prediction:** forecast emergency hotspots by time and area and pre-position ambulances.
5. **Faster search at scale:** contraction hierarchies or ALT landmarks for city-wide multi-request planning.
6. **Better triage:** real anonymised call transcripts, Urdu script support and voice input.
7. **Multi-mission optimisation:** assign several emergencies and ambulances together (assignment problem) instead of one at a time.
8. **Testing:** a full automated test suite and load testing with concurrent dispatches.

## 8. Conclusion

Karachi Emergency AI shows that classical AI techniques (agents, rules, utility functions, uninformed and informed search, and Naive Bayes) can be combined into a realistic, explainable emergency-response system on a real city's road network. The measurements confirm the theory: A\* with a consistent heuristic is exactly as optimal as UCS but explores far fewer intersections; BFS and Greedy are fast but give slower routes; and one multi-goal or reverse search can replace many separate searches. Every decision the system makes is recorded with its reasons, so operators can trust it and examiners can verify it.
