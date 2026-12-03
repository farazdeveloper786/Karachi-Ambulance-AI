# Karachi Emergency AI - User Manual

## 1. Access and Roles

1. Run `setup.bat` once (installs packages, prepares the road network, creates the `karachi_ems` database).
2. Double-click `run.bat`. The browser opens **http://localhost:8000**. Keep the server window open.

| Page | Address | Who |
|---|---|---|
| Live Dispatch | `/` | Operator (no login) |
| Algorithm Lab | `/lab` | Operator, students, examiners |
| History | `/history` | Operator, administrator |
| Admin | `/admin` | Administrator (login required) |
| Workflow | `/workflow` | Anyone: a visual explanation of how the agents work |
| API docs | `/docs` | Developers |

Default demo accounts (change them for real use): **admin / admin123** and **operator / operator123**. Only the `admin` role can use the Admin functions.

The dark/light theme choice is remembered by the browser.

## 2. Live Dispatch Page

### 2.1 Report an Emergency

1. **Location.** Click anywhere on the Karachi map, **or** type an area or landmark in the search box ("Clifton Block 5", "Jinnah Hospital"), **or** press **Random place**, **or** **My location**. A pin appears and the panel shows the road and area name.
2. **Emergency type.** Pick one of the 16 tiles (Heart attack, Stroke, Road accident, Gunshot, Burns, Pregnancy, Child emergency, Breathing problem, Poisoning, Dog bite, Kidney, Heat stroke, Fracture, Seizure, Mental health, General).
3. **Describe it (optional).** Type what the caller said, in English or Roman Urdu, for example *"seene mein dard aur pasina"*. The AI suggests a type with a confidence. If you choose no type, a confident suggestion is used automatically.
4. **Danger signs (optional).** Tick *Unconscious*, *Not breathing* or *Heavy bleeding*. Any of these makes the case **P1 Critical**. *Not breathing* sends the patient to the nearest emergency unit first.
5. Press **Dispatch ambulance**.

If every ambulance is busy, the emergency is **queued** and is dispatched automatically as soon as an ambulance becomes free.

### 2.2 Understand the Decision

The right-hand panel has five tabs:

| Tab | What it shows |
|---|---|
| **Agents** | Every *perceive / think / act* step of the Triage, Routing, Hospital, Dispatch and Fleet agents, with the rules that fired |
| **Hospitals** | The utility score of each candidate hospital, broken down into specialty, road-time and 24/7 ER points, and why the winner was chosen |
| **Algorithms** (routes) | BFS vs UCS vs A\* vs Greedy on both legs: time, distance, nodes expanded, runtime, optimality, charts and paths on the map |
| **Directions** (steps) | Turn-by-turn list ("Turn left onto Shahrah-e-Faisal, 1.2 km") |
| **Guide** | Which Karachi hospitals treat which emergency, plus first-aid tips |

### 2.3 Follow the Ambulance

- The 3D ambulance (flashing lights, headlights, brake lights) drives the A\* route along every curve. It slows for turns and speeds up on main roads.
- **HUD:** next instruction, distance to the turn, speedometer, ETA, golden-hour timer and progress bar.
- **Controls:** play/pause, speed slider (1x-120x), and cameras **Chase** (behind the ambulance), **Follow**, **Route** and **Free**. A mini-map shows the whole route.
- The mission moves automatically: **dispatched -> on scene -> transporting -> completed**, and the ambulance is then free again.

### 2.4 Map Tools

The buttons on the right side of the map:

- **Style:** night, day or satellite.
- **3D** on/off (buildings and tilt).
- **Hospitals** layer and **heatmap** of past emergencies.
- **Close a road:** click the tool, then click directly on a road (within 120 m). Both sides of a divided road are closed. Any ambulance whose route uses that road re-plans from where it is now, and makes a U-turn if its own street is closed. Click the closure again to reopen the road.
- **Traffic:** live (by Karachi time) or a fixed level (light, normal, rush hour).

## 3. Algorithm Lab

1. Choose the mode: **Emergency mission** (one point and an emergency type; the agents pick base and hospital) or **Any two points** (a start and a goal).
2. Choose the objective (**Travel time** or **Distance**), the traffic level (**Light**, **Normal**, **Rush hour**) and the animation (**Animate all** together or **One at a time**).
3. Press **Run search**. Each algorithm's explored intersections are animated on the map, so you can see the UCS circle versus the A\* "beam" towards the goal.
4. The results table and charts compare cost, distance, travel time, nodes expanded and generated, maximum frontier, runtime, path length and whether the route is optimal.

The Lab mission mode chooses a base and hospital with the real agents but **does not reserve** an ambulance or create an emergency.

## 4. History

- **Search** by area, description, type, `#id`, hospital name or ambulance code.
- **Filter** by type, status, priority, hospital and date range; sort by any column; page through the results.
- **Details:** open an emergency to see the dispatch, both routes, the hospital ranking and the full agent log, and **replay** the route on the map.
- **Export CSV** downloads the filtered list.

## 5. Admin

Sign in with an administrator account.

| Section | Functions |
|---|---|
| Analytics | Charts: emergencies by type, emergencies by hour, busiest destination hospitals, response times |
| Hospitals & fleet | Each hospital with its specialties and ambulances; switch the 24/7 ER flag; **Add unit** (ALS or BLS); change an ambulance's status (for example to `maintenance`) |
| Users | List users and **Create user** (operator or admin) |
| AI system | Road-graph statistics and triage-model accuracy |
| Data tools | **Generate past incidents** (1-40 incidents over 1-120 days, computed with the real agents and A\*) and **Reset demo data** (delete all emergencies, free all ambulances, reopen all roads) |

Activating or deactivating a hospital, editing its specialist centres and departments, and deleting an ambulance are available through the Admin API (`PATCH /api/admin/hospitals/{id}`, `DELETE /api/admin/ambulances/{id}`, see `/docs`).

Reset cannot be undone. To return to the original sample data completely, run `setup.bat` again.

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| Yellow banner "Database not connected" | Run `setup.bat` (or `python scripts\setup_database.py`) and check the PostgreSQL password |
| `password authentication failed` | Delete `.env` and run `scripts\setup_database.py` again |
| "Server is starting, please wait..." | Wait a few seconds while the road graph loads |
| Map is blank | Check the internet connection (map tiles come from the internet) |
| Port 8000 in use | `python -m uvicorn backend.main:app --port 8010` and open that port |
| "No road found near this point" | Click closer to a road inside Karachi |

## 7. Limitations

- Traffic is **simulated by time of day**; live traffic feeds are not used.
- Ambulance counts per hospital are **sample data**.
- Hospital specialties are curated from public knowledge and may change in reality.
- First-aid tips are general public guidance, **not medical advice**.
- The search does not model turn restrictions or turn penalties.
- Map tiles, fonts and satellite imagery need an internet connection; the road network itself is stored locally.
- This is an academic simulation and must not be used for real emergency dispatch. In a real emergency call **1122** (Rescue), **115** (Edhi), **1020** (Chhipa), **1021** (Aman) or **15** (Police).
