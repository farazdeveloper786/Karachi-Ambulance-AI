# Karachi Emergency AI - System Architecture and Components

## 1. Architectural Overview

Karachi Emergency AI is a three-tier web application running on one machine:

1. **Presentation tier:** static HTML/CSS/JavaScript pages served by FastAPI at `/`, `/lab`, `/history`, `/admin` and `/workflow`. They use MapLibre GL (3D map), Three.js (3D ambulance) and Chart.js (charts).
2. **Application tier:** a FastAPI application (`backend/main.py`) holding the road graph, the trained triage model and the multi-agent Coordinator in memory. It exposes a REST API under `/api`.
3. **Data tier:** PostgreSQL (`karachi_ems` database) for durable records, plus local data files (`data/karachi_roads.npz`, `hospitals.json`, `karachi_places.json`).

On startup (`lifespan`) the server loads the road graph, trains Naive Bayes, loads place names, connects to PostgreSQL, re-applies active road closures and starts the Fleet monitor loop. Until loading finishes, every `/api/*` call except `/api/health` returns HTTP 503.

```mermaid
flowchart TB
    subgraph Browser["Browser (frontend/)"]
        UI[Live Dispatch - index.html<br/>dashboard.js]
        LAB[Algorithm Lab - lab.html]
        HIS[History - history.html]
        ADM[Admin - admin.html]
        WF[Workflow - workflow.html]
        MAP[map3d.js - MapLibre GL]
        AMB[ambulance3d.js - Three.js]
        MOT[motion.js - speed-profile animation]
    end

    subgraph API["FastAPI backend (backend/)"]
        CORE[api/core.py]
        MIS[api/missions.py]
        HIST[api/history.py]
        LABAPI[api/lab.py]
        ADMAPI[api/admin.py + security.py]
        COORD[agents/coordinator.py]
        subgraph Agents
            TRI[Triage + NLP]
            HOS[Hospital]
            DIS[Dispatch]
            ROU[Routing]
            FLE[Fleet]
        end
        subgraph Routing["routing/"]
            GR[graph.py - CSR graph, snap]
            SE[search.py - BFS/UCS/A*/Greedy]
            DI[directions.py - route, speed, steps]
            TR[traffic.py]
        end
        KB[knowledge.py]
        PL[places.py]
        MON[Fleet monitor loop - 60 s]
    end

    subgraph Data
        PG[(PostgreSQL<br/>karachi_ems)]
        NPZ[(karachi_roads.npz)]
        JS[(hospitals.json<br/>karachi_places.json)]
    end

    UI & LAB & HIS & ADM -->|fetch /api| CORE & MIS & HIST & LABAPI & ADMAPI
    MIS --> COORD
    COORD --> TRI & HOS & DIS & ROU & FLE
    ROU --> GR & SE & DI & TR
    TRI --> KB
    GR --> NPZ
    PL --> JS
    COORD & HIST & ADMAPI & FLE --> PG
    MON --> COORD
```

## 2. Component-Based Architecture

| Component | Files | Responsibility |
|---|---|---|
| Application shell | `main.py`, `config.py`, `api/state.py` | Startup, settings from `.env`, shared in-memory state, readiness guard, static files |
| Database access | `db.py`, `models.py` | SQLAlchemy engine/session, ORM models mirroring `database/schema.sql` |
| Security | `security.py` | PBKDF2-SHA256 hashing, JWT creation/verification, `require_admin` dependency |
| Knowledge base | `knowledge.py` | Emergency types, specialties, flags, first aid, emergency phone numbers |
| Places | `places.py` | Area search and reverse geocoding from OSM place names (Nominatim as an online fallback) |
| Road graph | `routing/graph.py` | CSR graph, traffic weights, heuristic scale, spatial index, snapping, virtual start/goal |
| Search | `routing/search.py` | BFS, UCS, A\*, Greedy, `ucs_many` |
| Directions | `routing/directions.py` | Polyline, corner speeds, accelerate-cruise-brake timing, turn-by-turn steps |
| Traffic | `routing/traffic.py` | Karachi clock and traffic factors |
| Agents | `agents/*.py` | Triage (+ `nlp.py`), Hospital, Dispatch, Routing, Fleet, base `Agent`/`Trace` |
| Coordinator | `agents/coordinator.py` | Runs the pipeline, saves traces, serves the queue, releases stale missions |
| Frontend core | `js/api.js`, `js/ui.js` | API client with token, theme, toasts, shared UI helpers |
| Live dispatch UI | `js/dashboard.js`, `map3d.js`, `ambulance3d.js`, `motion.js` | Map, agent panels, HUD, animation, re-routing |
| Lab / History / Admin UI | `js/lab.js`, `js/history.js`, `js/admin.js` | Algorithm visualisation, history and replay, administration |
| Data scripts | `scripts/*.py`, `setup.bat`, `run.bat` | Build the graph, fetch OSM places/hospitals, generate seed, create the database |

## 3. Module Boundary Rules

1. **Agents never talk to the browser directly.** API routers call the Coordinator or an agent and return JSON.
2. **Only the Routing Agent runs searches** for missions. The Hospital and Dispatch agents ask it for road times (`times_from`, `times_to`); they never use straight-line distance for the final decision.
3. **Only the Fleet Agent changes ambulance status** (`reserve`, `transition`), so the ambulance state machine is enforced in one place.
4. **The road graph is read-only at runtime** except for `G.blocked`, which only the road-block endpoints and startup change.
5. **Every agent step goes through `Trace`.** The Coordinator persists it to `agent_logs`; nothing else writes that table.
6. **`models.py` mirrors `database/schema.sql`.** Schema changes are made in SQL first.
7. **Admin endpoints depend on `require_admin`**, and secrets come only from `.env`.
8. **Search exploration data** (explored nodes) is sent to the browser for animation but never stored in the database.

## 4. REST API Endpoint Specification

Interactive documentation is available at `http://localhost:8000/docs` (Swagger UI).

### Core (`api/core.py`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Graph, database and error status (works before readiness) |
| GET | `/api/meta` | Emergency types, specialties, flags, priorities, algorithms, traffic, graph stats, emergency numbers, triage-model accuracy |
| GET | `/api/traffic` | Current traffic level, label, Karachi time and factors |
| GET | `/api/hospitals` | All hospitals with live ambulance availability |
| GET | `/api/guide` | Emergency type -> specialist hospitals guide (16 entries) |
| GET | `/api/places/search?q=` | Search an area or landmark |
| GET | `/api/places/reverse?lat=&lng=` | Road and area name of a point |
| POST | `/api/triage` | Classify free text: top types, confidence, danger flags |

### Missions (`api/missions.py`)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/emergencies` | Report an emergency: runs all agents and returns the mission with both routes, or `queued` |
| GET | `/api/missions/active` | Missions on the road and whether any emergency is queued |
| GET | `/api/missions/{dispatch_id}` | One mission with routes |
| POST | `/api/dispatches/{id}/status` | `on_scene` / `transporting` / `completed`; frees the ambulance and serves the queue |
| POST | `/api/dispatches/{id}/progress` | Save simulation phase and progress (resume after reload) |
| POST | `/api/dispatches/{id}/reroute` | Re-plan a leg from the ambulance's current position |
| POST | `/api/dispatches/{id}/cancel` | Cancel the mission |
| GET | `/api/dispatches/{id}/compare` | BFS vs UCS vs A\* vs Greedy on both legs (stored in `algorithm_runs`) |
| GET | `/api/roadblocks` | Active road closures with their geometry |
| POST | `/api/roadblocks` | Close the road at a point; returns affected missions |
| DELETE | `/api/roadblocks/{id}` | Reopen a road |

### History (`api/history.py`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/emergencies` | Search, filter (type, status, priority, hospital, dates), sort, paginate |
| GET | `/api/emergencies/export.csv` | Same filters as CSV |
| GET | `/api/emergencies/{id}` | Full details: dispatch, routes, ranking, agent log |
| GET | `/api/stats` | Dashboard statistics and analytics |

### Algorithm Lab (`api/lab.py`)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/lab/search` | Any two points, selected algorithms, explored nodes for animation |
| POST | `/api/lab/mission` | Whole emergency in the Lab: agents choose base and hospital (nothing reserved), all algorithms on both legs |

### Authentication and Admin (`api/admin.py`)

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/api/auth/login` | - | Username/password -> JWT |
| GET | `/api/auth/me` | Token | Current user |
| GET / POST | `/api/admin/users` | Admin | List / create users |
| GET | `/api/admin/hospitals` | Admin | Hospitals with fleet details |
| PATCH | `/api/admin/hospitals/{id}` | Admin | Edit a hospital (active flag, specialties) |
| POST | `/api/admin/hospitals/{id}/ambulances` | Admin | Add an ambulance |
| PATCH / DELETE | `/api/admin/ambulances/{id}` | Admin | Edit or delete an ambulance |
| POST | `/api/admin/simulate` | Admin | Generate 1-40 realistic past incidents |
| POST | `/api/admin/reset` | Admin | Delete all emergencies, free ambulances, reopen roads |
