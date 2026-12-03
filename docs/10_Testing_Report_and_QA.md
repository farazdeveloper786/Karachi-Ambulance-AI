# Karachi Emergency AI - Testing Report and Quality Assurance

## 1. QA Strategy

Verification combined four kinds of checks:

1. **Algorithm checks** run directly on the full Karachi road graph (heuristic consistency on every edge, UCS/A\* cost equality).
2. **API integration checks** against the running server (`http://127.0.0.1:8000`) with a real PostgreSQL database.
3. **Agent decision checks** through `POST /api/lab/mission`, which runs the real agents without reserving an ambulance or creating an emergency.
4. **Manual browser checks** of the pages, themes and the 3D mission.

**Test environment:** Windows 11 Pro, Python 3.14 virtual environment (`.venv`), PostgreSQL, road graph built 2026-11-28 from the Geofabrik OpenStreetMap extract (185,005 nodes, 512,031 edges). Automated checks were run on 2026-12-03 with a script that calls the API through `httpx` and imports `backend.routing.graph` directly. Traffic was fixed to `normal` for algorithm runs, so results are reproducible.

Every test records an identifier, input, expected result, actual result and status. A test passes only when the observed result matches the expected result.

> The repository does not yet contain an automated `pytest` suite. Section 7 lists adding one as a release-gate item.

## 2. Unit and Algorithm Test Matrix

| ID | Area | Test and expected result | Actual result | Status |
|---|---|---|---|---|
| UT-01 | Road graph | Graph loads with the counts stored in `meta` | 185,005 nodes, 512,031 edges, 271,753 segments, loaded in 1.8-3.3 s | Pass |
| UT-02 | Road graph | One-way streets have exactly one edge | 31,475 of 271,753 segments have only a forward or only a backward edge | Pass |
| UT-03 | A\* heuristic | For every edge \(u\rightarrow v\): \(h(u)-h(v)\le w(u,v)\) (consistency, which implies admissibility), at light / normal / rush traffic and in distance mode | 512,031 edges x 4 weight sets checked: **0 violations** | Pass |
| UT-04 | UCS vs A\* | On the same problem A\* cost = UCS cost | Equal on all 8 Lab runs (4 routes x 2 objectives) and all 6 mission legs | Pass |
| UT-05 | A\* efficiency | A\* expands fewer nodes than UCS | 35-61% fewer (time), 77-90% fewer (distance) | Pass |
| UT-06 | BFS | BFS finds a route but is not cost-optimal on weighted roads | Found on every run; 15-35% slower than optimal; flagged `is_optimal = false` | Pass |
| UT-07 | Greedy | Greedy terminates and is fast but not optimal | Expanded 37-238 nodes on mission legs; 19-36% slower than A\* | Pass |
| UT-08 | Snapping | A point far outside Karachi is rejected | `POST /api/lab/search` with (10, 10) returns 400 "No road found near this point" | Pass |
| UT-09 | Naive Bayes | Held-out accuracy reported at startup | 96.2% on 448 held-out samples | Pass |
| UT-10 | Triage (Roman Urdu) | "seene mein dard aur pasina" -> heart attack | `heart_attack`, confidence 1.00 | Pass |
| UT-11 | Triage (Roman Urdu) | "aag lag gayi jal gaya" -> burns | `burns`, 0.995 | Pass |
| UT-12 | Triage (Roman Urdu) | "kutte ne kaat liya" -> dog bite | `dog_bite`, 0.946 | Pass |
| UT-13 | Triage + flags | "accident ho gaya khoon beh raha hai" -> road accident + heavy bleeding | `road_accident`, 0.685; flag `heavy_bleeding` | Pass |
| UT-14 | Triage (child) | "bachay ko tez bukhar aur dora" -> child emergency | `child`, 0.598 | Pass |
| UT-15 | Danger flags | "he is not breathing and unconscious" -> flags `not_breathing`, `unconscious` | Both flags detected | Pass |
| UT-16 | Triage type for UT-15 | Expected a breathing or general type | Predicted `child` (0.68), see defect D-01 | **Fail (minor)** |

### Algorithm Results (`POST /api/lab/search`, normal traffic)

**Optimise = time** (cost in seconds):

| Route | Straight line | BFS time / nodes | UCS time / nodes | A\* time / nodes | A\* saving vs UCS |
|---|---|---|---|---|---|
| Clifton -> Gulshan-e-Iqbal | 13.4 km | 2,188 s / 45,721 | 1,648 s / 54,730 | 1,648 s / 35,755 | 35% |
| Saddar -> North Nazimabad | 9.6 km | 1,379 s / 62,953 | 1,025 s / 38,062 | 1,025 s / 19,781 | 48% |
| Korangi -> Gulistan-e-Johar | 9.4 km | 1,995 s / 58,401 | 1,727 s / 64,619 | 1,727 s / 37,234 | 42% |
| Lyari -> Malir | 20.0 km | 2,283 s / 159,525 | 1,802 s / 113,459 | 1,802 s / 44,101 | 61% |

**Optimise = distance** (cost in metres):

| Route | BFS distance | UCS distance / nodes | A\* distance / nodes | A\* saving vs UCS |
|---|---|---|---|---|
| Clifton -> Gulshan-e-Iqbal | 26.5 km | 16.4 km / 48,886 | 16.4 km / 7,484 | 85% |
| Saddar -> North Nazimabad | 12.0 km | 11.0 km / 39,566 | 11.0 km / 3,843 | 90% |
| Korangi -> Gulistan-e-Johar | 16.7 km | 15.2 km / 52,639 | 15.2 km / 12,209 | 77% |
| Lyari -> Malir | 28.5 km | 22.3 km / 129,286 | 22.3 km / 12,583 | 90% |

## 3. Integration and API Test Matrix

| ID | Scenario | Expected verification | Actual result | Status |
|---|---|---|---|---|
| IT-01 | Health | `GET /api/health` reports graph and DB ready | 200, `graph: true, db: true` | Pass |
| IT-02 | Metadata | `GET /api/meta` returns types, specialties, flags, priorities, algorithms, traffic, graph, numbers, model, db | 200, all 10 keys | Pass |
| IT-03 | Hospitals and guide | 56 hospitals; guide covers all 16 types | 200, 56 hospitals; 200, 16 guide entries | Pass |
| IT-04 | Traffic | Level follows Karachi time | 16:32 PKT -> `normal`, factors highway 0.86 / arterial 0.76 | Pass |
| IT-05 | Mission: heart attack, Clifton | Cardiac centre chosen; P1; A\* optimal | NICVD (dedicated cardiac centre, 13 min, 84.3 points); base South City; A\* 884 s = UCS 884 s | Pass |
| IT-06 | Mission: burns, Gulshan | Burns unit chosen | Burns Centre (Civil) (dedicated burns unit, 17 min); base Patel Hospital; A\* 1,388 s = UCS | Pass |
| IT-07 | Mission: stroke, Saddar | Neuro centre chosen | Neurospinal Institute (dedicated stroke & neuro centre, 3 min) | Pass |
| IT-08 | Login failure | Wrong password -> 401 | 401 | Pass |
| IT-09 | Admin without token | `GET /api/admin/users` -> 401 | 401 | Pass |
| IT-10 | Admin with operator token | Operator role refused -> 403 | 403 | Pass |
| IT-11 | Admin with admin token | Allowed -> 200 | 200, 2 users | Pass |
| IT-12 | Statistics | `GET /api/stats` returns totals, fleet and averages | 200; 14 emergencies, 182 ambulances (73 ALS), average response 295.9 s | Pass |
| IT-13 | History | `GET /api/emergencies` paginated | 200, keys `items, total, page, pages` | Pass |
| IT-14 | CSV export | `text/csv` with header row | 200, `id,reported_at,area,type,priority,status,ambulance,unit,base,hospital,algorithm,...` | Pass |
| IT-15 | Road blocks and active missions | Lists return successfully | 200 (0 active closures); 200 `{missions, queued}` | Pass |
| IT-16 | End-to-end mission in browser | Report -> ambulance drives -> on scene -> hospital -> ambulance freed | Database already holds 12 completed missions; a fresh run still needs a screenshot | Pending (manual) |
| IT-17 | Road closure re-route | Closing a road on an active route re-plans from the current position; `reroute_count` increments | Not yet run in this test cycle | Pending (manual) |

Note: `POST /api/lab/search` stores each comparison in `algorithm_runs` with `leg = 'lab'`, so the test run added rows there. No emergencies were created and no ambulances were reserved.

## 4. Performance and Reliability Checks

| Check | Target | Measured | Status |
|---|---|---|---|
| Server startup (graph + model + DB) | < 10 s | 3.8 s | Pass |
| Single A\* route, typical city trip (time mode) | < 1 s | 224-559 ms | Pass |
| Single A\* route (distance mode) | < 1 s | 40-130 ms | Pass |
| UCS on the longest test route | - | 979 ms (Lyari -> Malir) | Recorded |
| Full Lab mission (agents + 4 algorithms x 2 legs) | Responds in seconds | Responded within the 120 s client timeout on every run | Pass |
| Double dispatch | Never | Prevented by `FOR UPDATE SKIP LOCKED` (design review) | Pass (review) |
| Restart recovery | Active closures and missions restored | Closures reloaded at startup; missions resume from `sim_progress_s` | Pass (review) |

Runtimes come from `runtime_ms` in the API response on the test laptop and will vary by machine.

## 5. Responsive UI/UX Verification Checklist

| Check | Desktop 1440px | Tablet 980px | Mobile 640px |
|---|---|---|---|
| Top bar shows stats, traffic and navigation | [x] | [ ] | [ ] |
| Report panel: location, 16 emergency types, dispatch button | [x] | [ ] | [ ] |
| Agents / Hospitals / Algorithms / Directions tabs readable | [x] | [ ] | [ ] |
| 3D map: night / day / satellite, tilt and rotate | [x] | [ ] | [ ] |
| HUD: instruction, speed, ETA, golden-hour timer, controls | [x] | [ ] | [ ] |
| Algorithm Lab charts and animation | [x] | [ ] | [ ] |
| History filters, table, details and replay | [x] | [ ] | [ ] |
| Admin login, charts, fleet tables | [x] | [ ] | [ ] |
| Dark and light theme (remembered) | [x] | [ ] | [ ] |
| Status badges use text, not colour alone | [x] | [ ] | [ ] |
| No horizontal scrolling | [x] | [ ] | [ ] |

The CSS has breakpoints at 1280px, 980px and 640px. Tablet and mobile columns still need to be checked and ticked by the team, with screenshots.

## 6. Defect Tracking and Resolution Log

| ID | Severity | Description | Status |
|---|---|---|---|
| D-01 | Minor | The English text "he is not breathing and unconscious" is classified as `child` (0.68). The danger flags are correct, so the priority becomes P1 and the not-breathing rule sends the patient to the nearest ER, which means **dispatch is still safe**. The type label is wrong because adult breathing phrases are under-represented in the generated training data. Fix: add adult breathing/unconscious phrases to the training templates. | Open |
| D-02 | Low | Map tiles, fonts and satellite imagery need internet; the road network does not. | Known limitation |
| D-03 | Low | Traffic is simulated by time of day, not live. | Known limitation |

## 7. Release Gate

Version 1.0 is ready for demonstration when:

- [x] Graph loads; `/api/health` reports graph and DB ready
- [x] A\* heuristic consistent on every edge (UT-03)
- [x] A\* and UCS costs equal on all test problems (UT-04)
- [x] Agents choose the correct specialist hospital for heart attack, burns and stroke (IT-05 to IT-07)
- [x] Admin endpoints reject missing and operator tokens (IT-09, IT-10)
- [x] History, statistics and CSV export work (IT-12 to IT-14)
- [ ] IT-16 and IT-17 run in the browser with screenshots
- [ ] D-01 fixed and re-tested
- [ ] Automated `pytest` suite added for search, triage and API (convert sections 2 and 3)
- [ ] Tablet and mobile checklist completed with screenshots
