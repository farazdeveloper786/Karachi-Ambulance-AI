# Karachi Emergency AI - UML, Operational Flow, and Call Flow

## 1. Use Case Diagram

```mermaid
flowchart LR
    Operator[Control-room Operator]
    Admin[Administrator]
    Agents[AI Agents<br/>internal actors]

    subgraph System[Karachi Emergency AI]
        Report((Report emergency<br/>click / search / describe))
        Triage((Classify text<br/>English / Roman Urdu))
        Watch((Watch mission<br/>3D ambulance + HUD))
        Explain((View agent reasoning,<br/>hospital ranking, directions))
        Compare((Compare BFS / UCS / A* / Greedy))
        Block((Close / reopen road))
        Reroute((Re-route ambulance))
        Lab((Algorithm Lab))
        History((Search history,<br/>replay, export CSV))
        Login((Sign in))
        Fleet((Manage hospitals<br/>and ambulances))
        Users((Manage users))
        Sim((Generate demo history /<br/>reset system))
        Analytics((View analytics))
        Queue((Queue and auto-serve<br/>emergencies))
    end

    Operator --> Report
    Operator --> Triage
    Operator --> Watch
    Operator --> Explain
    Operator --> Compare
    Operator --> Block
    Operator --> Lab
    Operator --> History
    Admin --> Login
    Admin --> Fleet
    Admin --> Users
    Admin --> Sim
    Admin --> Analytics
    Admin --> History
    Agents --> Reroute
    Agents --> Queue
    Block -.->|triggers| Reroute
```

Operators run the live dispatch and the analysis tools without signing in. Administrators sign in to change the fleet, users and data. The agents act automatically: they re-route after a closure and dispatch queued calls when an ambulance becomes free.

## 2. Class Diagram

```mermaid
classDiagram
    class Trace {
        +entries: list
        +add(agent, step, message, data)
    }
    class Agent {
        +name: str
        +agent_type: str
        +perceive(msg, data)
        +think(msg, data)
        +act(msg, data)
    }
    class TriageAgent {
        +model: NaiveBayes
        +classify(text) dict
        +run(etype, description, flags) dict
    }
    class HospitalAgent {
        +choose(decision, acc, hospitals, router) dict
    }
    class DispatchAgent {
        +choose(decision, acc, hospitals, router) dict
    }
    class RoutingAgent {
        +G: RoadGraph
        +level: str
        +optimize: str
        +snap(lat, lng, label) Snap
        +times_from(src, targets) dict
        +times_to(dst, origins) dict
        +plan(a, b, algorithm) dict
        +compare(a, b, algorithms) list
        +reroute(route, vertex, lat, lng, b, speed, label) dict
    }
    class FleetAgent {
        +reserve(db, hospital_id, unit) Ambulance
        +transition(db, dispatch, status, sim_s) bool
    }
    class Coordinator {
        +G: RoadGraph
        +model: NaiveBayes
        +new_emergency(db, lat, lng, type, text, flags) dict
        +update_status(db, dispatch, status, sim_s) dict
        +serve_queue(db) list
        +release_stale(db, hours) int
        +mission_payload(dispatch) dict
    }
    class NaiveBayes {
        +accuracy: float
        +predict_proba(text) list
    }
    class RoadGraph {
        +n: int
        +m: int
        +out_off / out_edge / out_to
        +in_off / in_edge / in_from
        +blocked: set
        +weights(optimize, level) list
        +h_scale(optimize, w) float
        +snap(lat, lon) Snap
        +origin_options(snap, w) dict
        +dest_options(snap, w) dict
    }
    class Snap {
        +lat, lon: float
        +seg, piece: int
        +frac, dist: float
    }
    class SearchResult {
        +algorithm: str
        +found: bool
        +path_edges: list
        +cost: float
        +nodes_expanded: int
        +nodes_generated: int
        +max_frontier: int
        +runtime_ms: float
    }

    Agent <|-- TriageAgent
    Agent <|-- HospitalAgent
    Agent <|-- DispatchAgent
    Agent <|-- RoutingAgent
    Agent <|-- FleetAgent
    Agent --> Trace : logs to
    TriageAgent --> NaiveBayes
    RoutingAgent --> RoadGraph
    RoutingAgent ..> SearchResult : search()
    RoadGraph ..> Snap : snap()
    Coordinator --> TriageAgent
    Coordinator --> HospitalAgent
    Coordinator --> DispatchAgent
    Coordinator --> RoutingAgent
    Coordinator --> FleetAgent
    HospitalAgent ..> RoutingAgent : times_from()
    DispatchAgent ..> RoutingAgent : times_to()
```

ORM classes in `backend/models.py` (`User`, `Hospital`, `Ambulance`, `Emergency`, `Dispatch`, `AgentLog`, `AlgorithmRun`, `RoadBlock`) mirror the tables in `09_ER_Diagram_and_DB_Schema.md`.

## 3. System Operational Flowchart

```mermaid
flowchart TD
    A([Operator clicks a point in Karachi]) --> B[Choose emergency type and/or type a description<br/>tick danger signs]
    B --> C[POST /api/emergencies]
    C --> D[Triage Agent: rules + Naive Bayes<br/>specialty, priority, unit]
    D --> E[Routing Agent: snap point to road]
    E --> F[Hospital Agent: multi-goal UCS + utility<br/>choose hospital]
    F --> G{Dispatch Agent:<br/>free ambulance?}
    G -- No --> Q[Emergency QUEUED<br/>hospital decision shown]
    G -- Yes --> H[Reverse UCS: fastest base<br/>ALS preference rule]
    H --> I[Fleet Agent: reserve ambulance<br/>row lock]
    I --> J[Routing Agent: A* leg 1 base to patient<br/>A* leg 2 patient to hospital]
    J --> K[Save emergency, dispatch, routes, agent log]
    K --> L[3D ambulance drives leg 1]
    L --> M{Road closed<br/>on route?}
    M -- Yes --> N[Re-route with A* from current position] --> L
    M -- No --> O[On scene -> transporting<br/>drive leg 2]
    O --> P[Completed: ambulance freed]
    P --> R{Queued<br/>emergencies?}
    R -- Yes --> S[Fleet Agent dispatches oldest,<br/>most critical call] --> L
    R -- No --> T([Done])
    Q -.->|ambulance freed| S
```

## 4. End-to-End Call Flow

```mermaid
sequenceDiagram
    actor Op as Operator
    participant UI as Browser (dashboard.js)
    participant API as FastAPI /api/emergencies
    participant C as Coordinator
    participant T as Triage Agent
    participant R as Routing Agent
    participant H as Hospital Agent
    participant D as Dispatch Agent
    participant F as Fleet Agent
    participant DB as PostgreSQL

    Op->>UI: Click map, choose "Heart attack", Dispatch
    UI->>API: POST {lat, lng, type, description, flags, algorithm, optimize, traffic}
    API->>C: new_emergency(...)
    C->>T: run(type, description, flags)
    T-->>C: specialty=cardiology, P1, ALS, golden 90 min
    C->>R: snap(lat, lng)
    R-->>C: Snap (road segment, fraction)
    C->>DB: INSERT emergency (status queued)
    C->>DB: SELECT hospitals + free ambulance counts
    C->>H: choose(decision, snap, hospitals, router)
    H->>R: times_from(accident, candidates)  [one multi-goal UCS]
    R-->>H: road time per hospital
    H-->>C: chosen hospital + utility ranking
    C->>D: choose(decision, snap, hospitals, router)
    D->>R: times_to(accident, bases)  [one reverse UCS]
    R-->>D: drive time per base
    D-->>C: base + unit (ALS/BLS)
    C->>F: reserve(base, unit)
    F->>DB: SELECT ... FOR UPDATE SKIP LOCKED; UPDATE status='dispatched'
    C->>R: plan(base, accident, A*) and plan(accident, hospital, A*)
    R-->>C: legs: polyline, speed profile, steps, ETA, search stats
    C->>DB: INSERT dispatch (routes JSONB, ranking), INSERT agent_logs; COMMIT
    C-->>API: mission + trace + search exploration
    API-->>UI: 200 JSON
    UI->>Op: Agents tab, hospital ranking, 3D ambulance starts leg 1
    loop every few seconds
        UI->>API: POST /dispatches/{id}/progress
    end
    UI->>API: POST /dispatches/{id}/status on_scene, then transporting
    UI->>API: POST /dispatches/{id}/status completed
    API->>F: transition(completed) -> ambulance available
    API->>C: serve_queue()
    C-->>UI: new missions for queued emergencies (if any)
```
