# Karachi Emergency AI - Software Requirements Specification

## 1. Purpose

This Software Requirements Specification (SRS) defines the functional and non-functional requirements of Karachi Emergency AI Version 1.0. The system receives emergency reports anywhere in Karachi, classifies them, selects a destination hospital and an ambulance, plans the route on the real Karachi road network, and simulates and records the mission until the patient reaches the hospital.

The requirements apply to the FastAPI backend (`backend/`), the PostgreSQL database (`database/`), the road-network data (`data/`) and the browser frontend (`frontend/`). Each requirement carries an identifier (FR-xx or NFR-xx) that the testing report (`10_Testing_Report_and_QA.md`) refers to.

## 2. System Users and Role Permissions

| Role | How they access the system | Permissions |
|---|---|---|
| **Operator (control room)** | Opens the web app at `http://localhost:8000`; no login needed for dispatch pages | Report emergencies, watch missions, change mission speed/camera, close and reopen roads, use the Algorithm Lab, browse and export history |
| **Operator account** | Signs in with an `operator` role account | Same as above; an operator token is **refused** (HTTP 403) by admin endpoints |
| **Administrator** | Signs in on the Admin page with an `admin` role account (JWT) | Everything above, plus manage users, hospitals and ambulances, generate demo history, reset the system |
| **AI agents (internal actors)** | Run inside the backend | Triage, Hospital, Dispatch, Routing and Fleet agents, plus the Coordinator, act on behalf of the system and log every step |

Default development accounts (created by `database/seed.sql`, for local demonstration only): `admin / admin123` and `operator / operator123`.

## 3. Finalized Module Ownership and Workflow

| Module | Source location | Responsibility |
|---|---|---|
| Road graph | `backend/routing/graph.py` | Load the Karachi road network, CSR adjacency, traffic weights, spatial index, snapping |
| Search algorithms | `backend/routing/search.py` | BFS, UCS, A\*, Greedy, multi-goal UCS |
| Route builder | `backend/routing/directions.py` | Road-following polyline, speed profile, turn-by-turn steps |
| Traffic model | `backend/routing/traffic.py` | Karachi time-of-day traffic levels and speed factors |
| Agents | `backend/agents/` | Triage, NLP, Hospital, Dispatch, Routing, Fleet, Coordinator |
| Knowledge base | `backend/knowledge.py` | 16 emergency types, specialties, priorities, golden time, first aid |
| API | `backend/api/` | `core`, `missions`, `history`, `lab`, `admin` routers |
| Persistence | `backend/models.py`, `backend/db.py`, `database/schema.sql` | SQLAlchemy models, PostgreSQL schema and seed |
| Frontend | `frontend/` | Live Dispatch, Algorithm Lab, History, Admin, Workflow pages |
| Data scripts | `scripts/` | Road-graph build, OSM places/hospitals, seed generation, database setup |

> **Note for the team:** Add the owner of each module (names from the responsibility matrix in `01_Project_Proposal.md`).

### Git and Co-Authoring Workflow

Each member commits only work they actually completed. Help from another member is recorded with a `Co-authored-by: <name> <verified GitHub noreply address>` trailer on the commit.

## 4. Functional Requirements

### FR-01: Emergency Location Input

The operator shall be able to report an emergency by clicking any point on the Karachi map, by searching an area or landmark by name (`GET /api/places/search`), by choosing a random place, or by using the browser's location. The backend shall accept only coordinates inside Karachi (latitude 24.6-25.3, longitude 66.7-67.6) and shall reverse-geocode the point into a road and area name (`GET /api/places/reverse`).

### FR-02: Emergency Type Selection

The system shall offer 16 emergency types: heart attack, stroke, road accident, gunshot/stab, burns, pregnancy, child emergency, breathing problem, poisoning/snake bite, dog bite, kidney, heat stroke, fracture, seizure, mental-health crisis and general. Each type shall define a required specialty, a default priority (P1 Critical, P2 Urgent, P3 Standard), a golden time in minutes, a preferred unit (ALS/BLS), a reason and first-aid advice (`backend/knowledge.py`, served by `GET /api/meta` and `GET /api/guide`).

### FR-03: AI Text Triage (English and Roman Urdu)

The operator may type a free-text description instead of, or in addition to, choosing a type. The Triage Agent shall classify the text with a Naive Bayes model written from scratch and return the top three types with probabilities (`POST /api/triage`). If no type is selected and the top confidence is at least 0.35, the predicted type shall be used. Otherwise the case shall be treated as a general emergency. If the operator's choice differs from a prediction with confidence of at least 0.6, the operator's choice shall be kept and the disagreement logged.

### FR-04: Danger-Sign Detection and Priority Escalation

The system shall accept the danger signs *unconscious*, *not breathing* and *heavy bleeding*, both from checkboxes and from keywords in the text (for example `behosh`, `saans nahi`, `khoon beh raha`). Any danger sign shall raise the priority to P1. A P1 case shall request an ALS unit. *Not breathing* shall force the nearest emergency unit as the destination (resuscitation first).

### FR-05: Snapping to the Road Network

The Routing Agent shall project the clicked point onto the nearest drivable road segment (not just the nearest intersection) and create a virtual start/goal on that street. It shall respect the street's one-way direction. A point with no road nearby shall be rejected with HTTP 400 "No road found near this point".

### FR-06: Specialist Hospital Selection (Utility-Based)

The Hospital Agent shall build a candidate set: up to 5 nearest dedicated centres, up to 4 hospitals with the department, and up to 5 nearest 24/7 general ERs. It shall measure the real road time to every candidate with **one** multi-goal Uniform Cost Search, and compute a utility for each:

`U = specialty (centre 50 | department 35 | general ER 15) + 40 x max(0, 1 - road_time / golden_time) + 5 if 24/7 ER`

The golden time is clamped to 30-90 minutes. The highest utility wins. When the winner is a general ER, the agent shall advise "stabilise here, then transfer to <best specialist>". The ranking with per-component reasons shall be returned and stored.

### FR-07: Ambulance Dispatch (Goal-Based)

The Dispatch Agent shall consider only bases with at least one free ambulance (the 10 nearest by straight line). It shall measure the real drive time from every base to the patient with **one** Uniform Cost Search on the reversed graph, and choose the fastest. For an ALS request, when the fastest base has no free ALS unit, it shall take an ALS unit from another base if that base is at most 180 s further. For a BLS request, it shall keep ALS units free when a BLS unit is available.

### FR-08: Ambulance Reservation Without Double Dispatch

The Fleet Agent shall reserve one free ambulance of the wanted type (falling back to the other type) using `SELECT ... FOR UPDATE SKIP LOCKED`, and mark it `dispatched` in the same transaction. Two concurrent reports shall never receive the same ambulance.

### FR-09: Route Planning With Search Algorithms

The Routing Agent shall plan both legs of the mission (base -> patient, patient -> hospital) with the selected algorithm (default A\*). BFS, UCS, A\* and Greedy Best-First shall be available. The search shall minimise travel time under the current traffic level (default) or distance.

### FR-10: Algorithm Comparison

For any mission (`GET /api/dispatches/{id}/compare`) and for any two points in the Algorithm Lab (`POST /api/lab/search`), the system shall run BFS, UCS, A\* and Greedy on the same problem and report cost, distance, duration, nodes expanded, nodes generated, maximum frontier, runtime, path length, optimality and extra cost percentage. The results shall be stored in `algorithm_runs`. The Lab shall also return a sample of explored nodes to animate each search.

### FR-11: Drivable Route, Speed Profile and Turn-by-Turn Directions

Each planned route shall contain the full road geometry (every curve), a speed profile (cruise speed per road class and traffic, safe speed at each turn by turn angle, acceleration/braking of 1.7 m/s^2), an ETA that matches the animation, and grouped turn-by-turn steps (left, right, slight, sharp, U-turn).

### FR-12: Mission Lifecycle

A mission shall move through `dispatched -> on_scene -> transporting -> completed`, or to `cancelled` from any active state (`POST /api/dispatches/{id}/status`, `/cancel`). Invalid transitions shall be ignored. On `completed` or `cancelled` the ambulance shall become `available` again. The browser shall save simulation progress (`/progress`) so that a reload resumes the mission.

### FR-13: Road Closure and Live Re-routing

The operator shall be able to close a road by clicking on it (`POST /api/roadblocks`), within 120 m of the road. Both carriageways of a divided road with the same name within 40 m shall be closed together. The response shall list active missions whose route uses a closed edge. For each, the Routing Agent shall re-plan with A\* from the ambulance's current mid-street position (`/reroute`), making a U-turn if the current street itself is closed. Reopening a road (`DELETE /api/roadblocks/{id}`) shall restore its edges.

### FR-14: Emergency Queue

When no ambulance is free, the emergency shall be stored with status `queued` and the hospital decision shown. When an ambulance is freed, the Fleet Agent shall dispatch up to 3 queued emergencies, highest priority and oldest first.

### FR-15: Explainable Agent Trace

Every agent step shall be recorded as *perceive*, *think* or *act* with a message and optional data. It shall be shown live in the Agents tab and saved in `agent_logs`.

### FR-16: History, Search and Export

The History page shall list emergencies with free-text search (area, description, type, `#id`, hospital, ambulance code), filters (type, status, priority, hospital, date range), sorting and pagination (`GET /api/emergencies`). It shall show full details with route replay and agent log (`GET /api/emergencies/{id}`), and export CSV (`/api/emergencies/export.csv`).

### FR-17: Administrator Functions and Analytics

Administrators shall sign in (`POST /api/auth/login`) and, with an admin JWT, shall be able to: list and create users; view and edit hospitals (active flag, specialties); add, edit and delete ambulances; generate 1-40 realistic past incidents over 1-120 days computed with the real agents and A\* (`/api/admin/simulate`); and reset all emergencies and road closures (`/api/admin/reset`). Dashboard statistics (`GET /api/stats`) shall include totals, active and queued missions, fleet availability, average response and total time, and counts by type.

### FR-18: Traffic Model

The system shall choose the traffic level from the current Karachi time (UTC+5): light from 23:00 to 06:00, rush hour from 08:00 to 11:00 and 17:00 to 21:00, otherwise normal. The operator may override it. Each road class shall have a speed factor per level.

### FR-19: Stale Mission Safety Net

A background Fleet monitor shall run every 60 s and complete missions older than `STALE_MISSION_HOURS` (default 3), freeing their ambulances and serving the queue.

## 5. Non-Functional Requirements

### NFR-01: Route Planning Latency

A single A\* route between two points in Karachi shall be computed in under 1 s on a typical laptop. A full emergency (triage, hospital selection, dispatch and two A\* legs) shall respond within a few seconds.

### NFR-02: A\* Heuristic Admissibility and Consistency

The heuristic `h(n) = 0.995 x straight_line(n, goal) / v_max` (time) or `0.995 x straight_line(n, goal)` (distance) shall never overestimate. For every directed edge `u -> v`, `h(u) - h(v) <= cost(u, v)` shall hold, so A\* returns the same optimal cost as UCS.

### NFR-03: Fair and Safe Resource Use

ALS units shall be reserved for critical cases when a BLS unit can serve the call. No ambulance shall be assigned to two missions at once. Queued calls shall be served by priority, then by waiting time.

### NFR-04: Data Durability and Recovery

All emergencies, dispatches, routes (JSONB), agent logs, algorithm runs and road closures shall be stored in PostgreSQL. On restart, active road closures shall be reloaded into the graph and active missions shall resume from their saved progress.

### NFR-05: Security

Passwords shall be stored as PBKDF2-SHA256 hashes with a random salt. Admin endpoints shall require a valid HS256 JWT with role `admin`: a missing token returns 401, an operator token returns 403. Secrets (`DATABASE_URL`, `JWT_SECRET`) shall be read from `.env` and not committed.

### NFR-06: Startup Time

The server shall load the road graph, train the triage model and connect to PostgreSQL in under 10 s. API calls before readiness shall return HTTP 503 with a clear message.

### NFR-07: Usability and Accessibility

The interface shall work in dark and light themes (remembered per browser), be responsive on desktop and tablet, use toasts and loading states, and show status badges with text labels (not colour alone).

### NFR-08: Honesty and Data Licensing

The UI and documentation shall state that ambulance counts are sample data, traffic is simulated, and first-aid tips are general guidance. OpenStreetMap (ODbL), OpenFreeMap and Esri attributions shall be displayed.
