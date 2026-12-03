# Karachi Emergency AI - Project Proposal

**Agentic Emergency Response & Ambulance Dispatch System for Karachi**

## 1. Executive Summary

Karachi Emergency AI is a multi-agent emergency-response platform for the city of Karachi. It covers the time between an emergency being reported and the patient reaching the right hospital. The system decides which ambulance to send, which specialist hospital should receive the patient, and the fastest route on the real Karachi road network.

The Version 1.0 implementation runs on the complete drivable road network of Karachi from OpenStreetMap: 185,005 intersections and 512,031 directed road segments. An operator clicks any point on a 3D map of Karachi and selects one of 16 emergency types (heart attack, stroke, burns, pregnancy and more) or describes the emergency in English or Roman Urdu. Five cooperating AI agents then process the case. The **Triage Agent** classifies it. The **Hospital Agent** picks the best specialist hospital with a utility function. The **Dispatch Agent** sends the fastest free ambulance. The **Routing Agent** plans the route with BFS, UCS, A\* and Greedy Best-First search. The **Fleet Agent** tracks every ambulance. A 3D ambulance then drives the planned route street by street, with turn-by-turn directions, live ETA, and re-routing when a road is closed.

All four search algorithms, the Naive Bayes text classifier and the road-graph structure are written from scratch in Python. PostgreSQL stores hospitals, ambulances, emergencies, dispatches, the full reasoning log of every agent, algorithm comparisons and road closures. The project is an academic implementation of Applied Artificial Intelligence and Data Structures. It is a realistic simulation, not a certified production dispatch system.

## 2. Real-World Problem Statement

Emergency medical response in Karachi faces the following recurring problems:

1. **Wrong-hospital delivery:** Patients are often taken to the nearest hospital, which may not have the specialty they need (cath lab, burns unit, stroke care). A second transfer then wastes the "golden hour".
2. **Slow ambulance selection:** Dispatchers choose an ambulance by memory or straight-line distance. On Karachi's road network, with one-way streets, flyovers and long detours, straight-line distance is a poor guide to real drive time.
3. **No route intelligence:** Drivers depend on local knowledge. A closed road (protest, flooding, construction) is discovered only on arrival, and there is no systematic re-planning.
4. **Unstructured triage:** Callers describe emergencies in mixed English and Roman Urdu ("seene mein dard aur pasina"). Severity and the required specialty must be inferred quickly and consistently.
5. **No fleet visibility:** Without a central model of which ambulances are free, busy or returning, calls go to units that are already engaged, and urgent calls wait.
6. **No audit trail:** Decisions are not recorded with their reasons, so response quality cannot be reviewed or improved.

These problems increase response time and the risk of death or disability, and they make outcomes depend on individual judgement rather than a consistent, explainable policy.

## 3. Proposed Solution and Core Objectives

Karachi Emergency AI provides one decision authority for the whole response chain. It perceives the emergency (location, type, symptoms, danger signs), the fleet (free ambulances per base), the road network (one-way rules, speeds, closures) and traffic (Karachi time of day). It then reasons with rules, a utility function and graph search, and acts: it dispatches, chooses the destination, plans and re-plans the route, and updates the fleet. Every step is logged and explained.

### Core Objectives

- Model Karachi's real drivable road network as a weighted directed graph that respects one-way streets.
- Implement BFS, UCS, A\* and Greedy Best-First search from scratch and compare them on real missions.
- Use an admissible and consistent A\* heuristic, and verify it on every edge of the graph.
- Map 16 emergency types to specialist hospitals of Karachi, with priority (P1-P3), golden time and ambulance unit type (ALS/BLS).
- Choose the destination hospital with a transparent utility function based on real road travel time.
- Dispatch the fastest suitable free ambulance, preferring an ALS unit for critical cases when it is at most 3 minutes further.
- Classify free-text descriptions (English and Roman Urdu) with a Naive Bayes model written from scratch.
- Re-plan live from the ambulance's current position when a road is closed.
- Queue emergencies when every ambulance is busy, and serve them automatically when a unit becomes free.
- Store every decision, route and algorithm run in PostgreSQL for history, replay and analytics.
- Present everything on a 3D map with a game-style ambulance, navigation HUD and an Algorithm Lab.

## 4. Scope and Non-Goals

### In Scope for Version 1.0

- The whole Karachi drivable road network from OpenStreetMap (stored locally)
- 56 real Karachi hospitals with curated specialist centres and departments
- A sample ambulance fleet (182 units: 73 ALS and 109 BLS in the current database) based at those hospitals
- 16 emergency types with priority, golden time, specialty, unit type and first-aid guidance
- Five cooperating agents plus a Coordinator, with a perceive-think-act trace for every step
- BFS, UCS, A\*, Greedy Best-First, multi-goal UCS and reverse-graph UCS
- Time-of-day traffic model (light, normal, rush hour) and optimisation by time or distance
- Road closures with live re-routing
- Naive Bayes triage of English and Roman Urdu text, plus keyword detection of danger signs
- 3D MapLibre map (night, day, satellite), Three.js ambulance, turn-by-turn HUD
- Pages: Live Dispatch, Algorithm Lab, History, Admin, Workflow
- PostgreSQL persistence, JWT login for admin functions, CSV export
- Local Windows deployment through `setup.bat` and `run.bat`

### Explicit Non-Goals

- Real medical diagnosis or treatment decisions (first-aid tips are general public guidance only)
- Integration with real ambulance GPS devices or live Edhi, Chhipa, Aman or 1122 dispatch systems
- Live traffic feeds (traffic is simulated by time of day)
- Real ambulance counts per hospital (the fleet is sample data)
- Turn restrictions and turn penalties in the search graph
- SMS, phone-call or push-notification delivery
- Payment, insurance or electronic health-record integration
- Multi-city operation
- Regulatory approval as a medical dispatch system

Version 1.0 is an academic and technical simulation. A future FYP version may add live GPS and traffic feeds, a turn-restriction-aware graph, travel times learned from completed trips, and hotspot prediction to pre-position ambulances. Each extension needs its own requirements and validation.

## 5. Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Backend language | Python 3.11+ | Agents, search algorithms, NLP, API, persistence |
| Web API | FastAPI + Uvicorn | Request validation, REST endpoints, serving the frontend |
| ORM / driver | SQLAlchemy 2 + psycopg 3 | Database models, transactions, row locks |
| Database | PostgreSQL 14+ (tested with 18) | Durable storage, arrays, JSONB, availability view |
| Numerical | NumPy | Loading the road graph (`.npz`), CSR adjacency, spatial index |
| Security | PBKDF2-SHA256, PyJWT (HS256) | Password hashing and login tokens |
| Frontend | HTML, CSS, JavaScript modules | Live map, Lab, History, Admin, Workflow pages |
| 3D map | MapLibre GL JS 4 | 3D city, buildings, sky, tilt and rotate |
| 3D ambulance | Three.js | Animated ambulance model in a custom WebGL layer |
| Charts | Chart.js | Algorithm comparison and admin analytics |
| Map data | OpenStreetMap, OpenFreeMap tiles, Esri World Imagery | Roads, hospitals, place names, base map, satellite |

## 6. Five-Phase Development Roadmap

| Phase | Duration | Principal Work | Exit Criteria |
|---|---|---|---|
| 1. Requirements and Design | 1 week | Define agents, PEAS, emergency-hospital knowledge base, data model and API contracts | Approved SRS, problem formulation and database design |
| 2. Road Graph and Data Structures | 2 weeks | Download the Karachi OSM road network, build the CSR graph, spatial index, snapping, PostgreSQL schema and seed data | Graph loads with correct node/edge counts; any click snaps to a road |
| 3. AI Search and Agents | 2 weeks | Implement BFS, UCS, A\*, Greedy, multi-goal UCS; Triage, Hospital, Dispatch, Routing and Fleet agents; Naive Bayes | UCS and A\* return equal optimal costs; heuristic consistent on every edge |
| 4. Frontend and Integration | 2 weeks | 3D map, ambulance animation, HUD, Algorithm Lab, History, Admin; connect all endpoints | End-to-end missions run from click to hospital delivery |
| 5. Verification and Reporting | 1 week | Functional, algorithm and API checks, documentation and final report | Testing report, user manual and final report complete |

## 7. Detailed Member Responsibility Matrix

> **Note for the team:** Fill in the real names, roll numbers and division of work below. Each member should list only work they actually did.

| Member | Finalized Role | Artificial Intelligence | Data Structures | Additional Responsibility |
|---|---|---|---|---|
| `[Member 1 name - Roll no.]` | AI Lead | Problem formulation, PEAS, agent design, A\* heuristic, Naive Bayes triage | Road graph (CSR), priority queues used by UCS/A\* | Project coordination |
| `[Member 2 name - Roll no.]` | Search & Backend Lead | BFS, UCS, Greedy, multi-goal and reverse UCS, re-routing | Spatial grid index, snapping, route reconstruction | FastAPI backend, PostgreSQL |
| `[Member 3 name - Roll no.]` | Frontend & UI/UX | - | - | 3D map, ambulance animation, HUD, pages |
| `[Member 4 name - Roll no.]` | Data, Testing & Docs | Emergency-hospital knowledge base | - | Hospital data collection, testing, screenshots, documentation |

### Git and Co-Authoring Workflow

Each member commits only work they actually completed. When one member helps another with code, documentation or testing, the commit includes a `Co-authored-by` trailer for the helper, using their verified GitHub noreply address. This records real help without claiming work that was not done.
