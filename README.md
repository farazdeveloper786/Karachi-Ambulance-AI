# Karachi Emergency AI

**AI-based agentic emergency response and ambulance dispatch system for Karachi.**

Click anywhere in Karachi and choose the emergency (heart attack, stroke, burns, pregnancy and 12 more). Five cooperating AI agents then decide which ambulance to send, which **specialist hospital** should receive the patient (for example heart attack → NICVD / Tabba Heart / KIHD, burns → Civil Hospital Burns Centre), and the fastest route on the **real Karachi road network**. A 3D ambulance then drives that route street by street on a 3D map, like a game, with turn-by-turn directions, live ETA and siren lights.

## Key Capabilities

| Area | What you get |
|---|---|
| Real roads | The whole Karachi drivable road network from OpenStreetMap (185,005 intersections, 512,031 directed segments): one-way streets, curves, street names |
| Search algorithms | **BFS, UCS, A\*, Greedy Best-First**, written from scratch and run on the real road graph (path, cost, nodes explored, runtime) |
| Agents | Triage (simple reflex + learning), Hospital (utility-based), Dispatch (goal-based), Routing (search), Fleet (model-based) |
| Disease → hospital | 16 emergency types mapped to specialist hospitals of Karachi, with fallback to the nearest emergency unit and an explanation |
| 3D map | MapLibre GL 3D city (night / day / satellite), 3D buildings, sky, tilt and rotate |
| Game-style ambulance | Three.js 3D ambulance: flashing red/blue lights, rolling wheels, brake lights, headlights; speeds up on main roads and slows down for turns |
| Navigation HUD | Turn-by-turn instruction, distance to turn, speedometer, ETA, golden-hour timer, progress bar, play/pause, 1×–120× speed, chase/follow/route cameras, mini-map |
| Live re-routing | Close any road during a mission → the Routing Agent re-plans from the ambulance's current position |
| Traffic | Time-of-day traffic model for Karachi (rush hour 8–11 am and 5–9 pm) |
| AI text triage | Type symptoms in English or Roman Urdu ("seene mein dard aur pasina") → Naive Bayes classifier (96.2% held-out accuracy) detects the emergency |
| Database | PostgreSQL: hospitals, ambulances, emergencies, dispatches, users, agent logs, algorithm runs, road blocks |
| Pages | Live map, Algorithm Lab, History (filters, search, CSV, route replay), Admin (analytics, fleet, users), Workflow |
| UI | Dark/light theme (remembered), responsive, toasts, loading states, status badges |

## System Architecture

```text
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

Detailed diagrams: [System Architecture](docs/07_System_Architecture_and_Components.md) and [UML and Call Flow](docs/08_UML_UseCase_Class_Flow_CallFlow.md).

## Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+ · FastAPI · Uvicorn · SQLAlchemy 2 · psycopg 3 · NumPy · PyJWT |
| Database | PostgreSQL 14+ (tested with 18) |
| Frontend | HTML, CSS, JavaScript modules · MapLibre GL JS 4 · Three.js · Chart.js · Tabler icons |
| Map data | OpenStreetMap (roads, hospitals, place names) · OpenFreeMap vector tiles · Esri World Imagery (satellite) |

## Team Division

> Fill in the real names and roll numbers. Each member lists only work they actually did.

| Member | Role | Main work |
|---|---|---|
| `[Member 1 name - Roll no.]` | AI Lead | Problem formulation, PEAS, agent design, A\* heuristic, Naive Bayes triage |
| `[Member 2 name - Roll no.]` | Search & Backend Lead | BFS, UCS, Greedy, multi-goal/reverse UCS, re-routing, FastAPI, PostgreSQL |
| `[Member 3 name - Roll no.]` | Frontend & UI/UX | 3D map, ambulance animation, HUD, pages |
| `[Member 4 name - Roll no.]` | Data, Testing & Docs | Hospital data, testing, screenshots, documentation |

### Detailed Ownership

See the responsibility matrix in [Project Proposal §7](docs/01_Project_Proposal.md) and the module table in [SRS §3](docs/02_SRS_Requirements.md).

### Git and Co-Authoring Workflow

Each member commits only work they actually completed. When a member helps with someone else's code, documentation or testing, the commit records that help with a trailer:

```text
Co-authored-by: <helper name> <verified GitHub noreply address>
```

## Directory Map

```text
Karachi-Ambulance-AI/
├─ backend/
│  ├─ main.py               FastAPI app (API + serves the frontend)
│  ├─ config.py  db.py      settings, PostgreSQL connection
│  ├─ models.py             SQLAlchemy models (mirror database/schema.sql)
│  ├─ knowledge.py          emergency types → specialty, priority, golden time, first aid
│  ├─ places.py             area search / reverse geocoding (OSM place names)
│  ├─ security.py           password hashing (PBKDF2) + JWT login
│  ├─ routing/
│  │  ├─ graph.py           road graph (CSR adjacency), snapping a click to the exact road point
│  │  ├─ search.py          BFS, UCS, A*, Greedy, multi-goal UCS
│  │  ├─ directions.py      road-following polyline, speed profile, turn-by-turn steps
│  │  ├─ traffic.py         Karachi time-of-day traffic model
│  │  └─ geo.py             haversine, bearing
│  ├─ agents/
│  │  ├─ triage.py          Triage Agent (simple reflex + learning)
│  │  ├─ nlp.py             Naive Bayes text classifier (from scratch)
│  │  ├─ hospital.py        Hospital Agent (utility-based)
│  │  ├─ dispatch.py        Dispatch Agent (goal-based)
│  │  ├─ routing_agent.py   Routing Agent (problem-solving search, re-routing)
│  │  ├─ fleet.py           Fleet Agent (model-based reflex)
│  │  └─ coordinator.py     runs the agents in order, saves everything
│  └─ api/                  REST endpoints (missions, history, lab, admin, core)
├─ frontend/                index.html (live map), lab.html, history.html, admin.html, workflow.html, css/, js/
├─ database/                schema.sql, seed.sql
├─ data/                    karachi_roads.npz, hospitals.json, karachi_places.json, osm_hospitals.json
├─ scripts/                 build_road_graph.py, fetch_places.py, generate_seed.py, setup_database.py
├─ docs/                    proposal, requirements, design, testing, manual and final report (12 documents)
├─ setup.bat  run.bat       one-click setup and start
├─ VIVA_GUIDE.md            theory + likely viva questions
└─ requirements.txt
```

## Local Setup

### Prerequisites

- Windows 10/11
- **Python 3.11 or newer** (python.org, tick *Add to PATH*)
- **PostgreSQL 14 or newer** (postgresql.org); remember the password you set for the `postgres` user
- Internet connection for map tiles (the road network is stored locally)

### Easiest: one-click (Windows)

1. Double-click **`setup.bat`**. It:
   * creates a virtual environment and installs the packages,
   * downloads the Karachi road network (only once, needs internet),
   * asks for your PostgreSQL password and creates the `karachi_ems` database, tables and sample data.
2. Double-click **`run.bat`**. The browser opens **http://localhost:8000**.

> Running `setup.bat` again resets the database to the clean sample data.

### Backend (manual / VS Code)

```powershell
cd Karachi-Ambulance-AI
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python scripts\build_road_graph.py      # only if data\karachi_roads.npz is missing
python scripts\setup_database.py        # asks for the PostgreSQL password, writes .env
python -m uvicorn backend.main:app --port 8000
```

Then open http://localhost:8000. In VS Code choose *Python: Select Interpreter → .venv*.
Interactive API documentation: http://localhost:8000/docs

### Frontend

No build step. FastAPI serves the static frontend (`frontend/`) at `/`, `/lab`, `/history`, `/admin` and `/workflow`. MapLibre, Three.js and Chart.js load from CDNs.

### Database

PostgreSQL database `karachi_ems`. To set it up by hand (pgAdmin / psql):

```powershell
psql -U postgres -c "CREATE DATABASE karachi_ems"
psql -U postgres -d karachi_ems -f database\schema.sql
psql -U postgres -d karachi_ems -f database\seed.sql
```

Then copy `.env.example` to `.env` and put your password in `DATABASE_URL`. Schema details: [ER Diagram and DB Schema](docs/09_ER_Diagram_and_DB_Schema.md).

### Demo accounts and workspaces

Default logins created by `database/seed.sql` (change them for real use):

| Username | Password | Role |
|---|---|---|
| `admin` | `admin123` | Admin page: analytics, fleet, users, data tools |
| `operator` | `operator123` | Operator (admin endpoints are refused) |

The Live Dispatch, Algorithm Lab, History and Workflow pages need no login.

## How to use

1. **Live map**: click a point (or search an area, or *Random place*), pick the emergency type (or just describe it), optionally tick danger signs, press **Dispatch ambulance**.
2. Watch the **Agents** tab: every perception, rule and decision of each agent.
3. **Hospitals** tab: utility score of every candidate hospital and why the winner was chosen.
4. **Algorithms** tab: BFS vs UCS vs A\* vs Greedy on the same mission (table, charts, paths on the map).
5. **Directions** tab: Google-Maps-style turn-by-turn list.
6. Use the HUD: pause, speed slider, **Chase** (game camera behind the ambulance), Follow, Route, Free.
7. Map tools (right side): night / day / satellite, 3D on/off, hospitals, heatmap, **close a road**.
8. **Algorithm Lab**: pick any two points and watch the four searches explore Karachi.
9. **History**: filters, search, CSV export, details with route replay and the full agent log.
10. **Admin**: analytics charts, hospitals & ambulance fleet, users, demo-history generator, reset.

Full guide: [User Manual](docs/11_User_Manual.md).

## Main API endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/emergencies` | Report an emergency → runs all agents → mission with both routes |
| GET | `/api/missions/active` | Missions currently on the road |
| POST | `/api/dispatches/{id}/status` | on_scene / transporting / completed (frees the ambulance) |
| POST | `/api/dispatches/{id}/reroute` | Re-plan from the ambulance's current position |
| GET | `/api/dispatches/{id}/compare` | BFS vs UCS vs A* vs Greedy for both legs |
| POST | `/api/lab/search` | Any two points, all algorithms, explored nodes for animation |
| GET/POST/DELETE | `/api/roadblocks` | Close / reopen roads |
| GET | `/api/emergencies` | History with filters, search, pagination (`/export.csv` for CSV) |
| GET | `/api/stats` | Dashboard statistics |
| GET | `/api/hospitals`, `/api/guide` | Hospitals with live availability, disease → hospital guide |
| POST | `/api/auth/login` | JWT login; `/api/admin/*` needs an admin token |

All endpoints: [System Architecture §4](docs/07_System_Architecture_and_Components.md).

## Documentation Index

| # | Document | Contents |
|---|---|---|
| 01 | [Project Proposal](docs/01_Project_Proposal.md) | Problem, objectives, scope, stack, roadmap, team matrix |
| 02 | [SRS Requirements](docs/02_SRS_Requirements.md) | Roles, 19 functional and 8 non-functional requirements |
| 03 | [Problem Formulation & State Space](docs/03_Problem_Formulation_State_Space.md) | PEAS, environment properties, formal search problem, mission state machine |
| 04 | [Graph & Dictionary Spec](docs/04_Graph_and_Dictionary_Spec.md) | Karachi road graph, CSR storage, knowledge dictionaries, dynamic weights |
| 05 | [AI Algorithms](docs/05_AI_Algorithms_Documentation.md) | BFS, UCS, A\*, Greedy, heuristic proof, Naive Bayes, utility, live trace |
| 06 | [Data Structures](docs/06_Data_Structures_Design_and_Impl.md) | CSR graph, heaps, search arrays, spatial grid, complexity |
| 07 | [System Architecture](docs/07_System_Architecture_and_Components.md) | Components, module rules, full REST API |
| 08 | [UML & Call Flow](docs/08_UML_UseCase_Class_Flow_CallFlow.md) | Use case, class, flowchart and sequence diagrams |
| 09 | [ER Diagram & DB Schema](docs/09_ER_Diagram_and_DB_Schema.md) | ER diagram, PostgreSQL DDL, seed, hydration and integrity rules |
| 10 | [Testing Report & QA](docs/10_Testing_Report_and_QA.md) | Algorithm, API and performance results, defects, release gate |
| 11 | [User Manual](docs/11_User_Manual.md) | Step-by-step use of every page |
| 12 | [Final Project Report](docs/12_Final_Project_Report.md) | Abstract, design, evaluation, limitations, future work |
| - | [Viva Guide](VIVA_GUIDE.md) | Theory summary and 25 likely viva questions |

## Data and honesty notes

* Roads, hospital names/locations and place names: © OpenStreetMap contributors (ODbL).
* Map tiles: OpenFreeMap (OpenMapTiles schema). Satellite: © Esri, Maxar, Earthstar Geographics.
* Hospital specialties are curated from public knowledge; **ambulance counts are sample data**.
* Live traffic feeds are not freely available, so traffic is **simulated by time of day**.
* First-aid tips are general public guidance, not medical advice.
* Map tiles and fonts need an internet connection; the road network itself is stored locally.

## Troubleshooting

| Problem | Fix |
|---|---|
| Yellow banner "Database not connected" | Run `setup.bat` (or `scripts\setup_database.py`) and check the PostgreSQL password |
| `password authentication failed` | Delete `.env` and run `scripts\setup_database.py` again |
| Road download is slow or times out | The road network is already included (`data\karachi_roads.npz`). To rebuild it: run `scripts\build_road_graph.py` again (finished tiles are cached in `data\osm_cache`), or download `pakistan-latest.osm.pbf` from download.geofabrik.de, `pip install osmium`, and run `scripts\build_road_graph_pbf.py <file>` |
| Port 8000 in use | `python -m uvicorn backend.main:app --port 8010` and open that port |
| Map is blank | Check the internet connection (map tiles come from the internet) |
