# Karachi Emergency AI - ER Diagram and PostgreSQL Schema

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    USERS {
        int id PK
        varchar username UK
        varchar full_name
        varchar password_hash
        varchar role "admin | operator"
        timestamptz created_at
    }
    HOSPITALS {
        int id PK
        varchar key UK
        varchar name
        varchar short_name
        varchar area
        varchar category "Government | Private | Trust"
        float lat
        float lng
        text_array centres
        text_array departments
        bool general_er
        bool is_active
        timestamptz created_at
    }
    AMBULANCES {
        int id PK
        varchar code UK
        int hospital_id FK
        varchar unit_type "ALS | BLS"
        varchar status "available | dispatched | on_scene | transporting | maintenance"
        timestamptz updated_at
    }
    EMERGENCIES {
        int id PK
        float lat
        float lng
        varchar area_name
        varchar road_name
        varchar emergency_type
        varchar priority "P1 | P2 | P3"
        text description
        text_array flags
        varchar ai_type
        float ai_confidence
        varchar status "queued | dispatched | on_scene | transporting | completed | cancelled"
        timestamptz reported_at
        timestamptz completed_at
    }
    DISPATCHES {
        int id PK
        int emergency_id FK
        int ambulance_id FK
        int base_hospital_id FK
        int destination_hospital_id FK
        varchar algorithm
        varchar optimize "time | distance"
        varchar traffic_level
        float distance_to_scene_m
        float eta_to_scene_s
        float distance_to_hospital_m
        float eta_to_hospital_s
        int nodes_explored
        jsonb route_to_scene
        jsonb route_to_hospital
        jsonb hospital_ranking
        varchar status
        smallint sim_phase
        float sim_progress_s
        float actual_to_scene_s
        float actual_to_hospital_s
        int reroute_count
        timestamptz dispatched_at
        timestamptz arrived_scene_at
        timestamptz arrived_hospital_at
        timestamptz completed_at
    }
    AGENT_LOGS {
        int id PK
        int emergency_id FK
        int seq
        varchar agent
        varchar agent_type
        varchar step "perceive | think | act"
        text message
        jsonb data
        timestamptz created_at
    }
    ALGORITHM_RUNS {
        int id PK
        int dispatch_id FK "NULL for Lab runs"
        varchar leg "to_scene | to_hospital | lab"
        varchar algorithm
        float cost
        float distance_m
        float duration_s
        int nodes_expanded
        int nodes_generated
        int max_frontier
        float runtime_ms
        int path_edges
        bool is_optimal
        timestamptz created_at
    }
    ROAD_BLOCKS {
        int id PK
        int segment_id
        int_array edge_ids
        float lat
        float lng
        varchar road_name
        varchar reason
        bool active
        timestamptz created_at
        timestamptz removed_at
    }

    HOSPITALS ||--o{ AMBULANCES : "is base of"
    EMERGENCIES ||--o{ DISPATCHES : "is served by"
    AMBULANCES |o--o{ DISPATCHES : "drives"
    HOSPITALS |o--o{ DISPATCHES : "base hospital"
    HOSPITALS |o--o{ DISPATCHES : "destination hospital"
    EMERGENCIES ||--o{ AGENT_LOGS : "explained by"
    DISPATCHES |o--o{ ALGORITHM_RUNS : "compared in"
```

`USERS` and `ROAD_BLOCKS` are independent entities. `ROAD_BLOCKS.edge_ids` refers to edge ids of the in-memory road graph, not to a table.

| Relationship | Cardinality | Delete rule |
|---|---|---|
| Hospital -> Ambulance | 1 : N | `ON DELETE CASCADE` |
| Emergency -> Dispatch | 1 : N (normally 1) | `ON DELETE CASCADE` |
| Ambulance -> Dispatch | 0..1 : N | `ON DELETE SET NULL` (history is kept) |
| Hospital -> Dispatch (base, destination) | 0..1 : N | `ON DELETE SET NULL` |
| Emergency -> Agent log | 1 : N | `ON DELETE CASCADE` |
| Dispatch -> Algorithm run | 0..1 : N | `ON DELETE CASCADE` |

## 2. Complete PostgreSQL DDL

The authoritative file is `database/schema.sql` (run automatically by `setup.bat` / `scripts/setup_database.py`).

```sql
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE,
    full_name     VARCHAR(120),
    password_hash VARCHAR(255) NOT NULL,
    role          VARCHAR(20)  NOT NULL DEFAULT 'operator' CHECK (role IN ('admin', 'operator')),
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE hospitals (
    id          SERIAL PRIMARY KEY,
    key         VARCHAR(60)  NOT NULL UNIQUE,
    name        VARCHAR(160) NOT NULL,
    short_name  VARCHAR(60)  NOT NULL,
    area        VARCHAR(120),
    category    VARCHAR(30),
    lat         DOUBLE PRECISION NOT NULL,
    lng         DOUBLE PRECISION NOT NULL,
    centres     TEXT[] NOT NULL DEFAULT '{}',
    departments TEXT[] NOT NULL DEFAULT '{}',
    general_er  BOOLEAN NOT NULL DEFAULT TRUE,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ambulances (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(30) NOT NULL UNIQUE,
    hospital_id INTEGER NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    unit_type   VARCHAR(5)  NOT NULL DEFAULT 'BLS' CHECK (unit_type IN ('ALS', 'BLS')),
    status      VARCHAR(20) NOT NULL DEFAULT 'available'
                CHECK (status IN ('available', 'dispatched', 'on_scene', 'transporting', 'maintenance')),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE emergencies (
    id             SERIAL PRIMARY KEY,
    lat            DOUBLE PRECISION NOT NULL,
    lng            DOUBLE PRECISION NOT NULL,
    area_name      VARCHAR(200),
    road_name      VARCHAR(160),
    emergency_type VARCHAR(30) NOT NULL,
    priority       VARCHAR(3)  NOT NULL CHECK (priority IN ('P1', 'P2', 'P3')),
    description    TEXT,
    flags          TEXT[] NOT NULL DEFAULT '{}',
    ai_type        VARCHAR(30),
    ai_confidence  DOUBLE PRECISION,
    status         VARCHAR(20) NOT NULL DEFAULT 'dispatched'
                   CHECK (status IN ('queued', 'dispatched', 'on_scene', 'transporting', 'completed', 'cancelled')),
    reported_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at   TIMESTAMPTZ
);

CREATE TABLE dispatches (
    id                      SERIAL PRIMARY KEY,
    emergency_id            INTEGER NOT NULL REFERENCES emergencies(id) ON DELETE CASCADE,
    ambulance_id            INTEGER REFERENCES ambulances(id) ON DELETE SET NULL,
    base_hospital_id        INTEGER REFERENCES hospitals(id) ON DELETE SET NULL,
    destination_hospital_id INTEGER REFERENCES hospitals(id) ON DELETE SET NULL,
    algorithm               VARCHAR(20) NOT NULL,
    optimize                VARCHAR(10) NOT NULL DEFAULT 'time',
    traffic_level           VARCHAR(10),
    distance_to_scene_m     DOUBLE PRECISION,
    eta_to_scene_s          DOUBLE PRECISION,
    distance_to_hospital_m  DOUBLE PRECISION,
    eta_to_hospital_s       DOUBLE PRECISION,
    nodes_explored          INTEGER,
    route_to_scene          JSONB,
    route_to_hospital       JSONB,
    hospital_ranking        JSONB,
    status                  VARCHAR(20) NOT NULL DEFAULT 'dispatched'
                            CHECK (status IN ('dispatched', 'on_scene', 'transporting', 'completed', 'cancelled')),
    sim_phase               SMALLINT NOT NULL DEFAULT 0,
    sim_progress_s          DOUBLE PRECISION NOT NULL DEFAULT 0,
    actual_to_scene_s       DOUBLE PRECISION,
    actual_to_hospital_s    DOUBLE PRECISION,
    reroute_count           INTEGER NOT NULL DEFAULT 0,
    dispatched_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    arrived_scene_at        TIMESTAMPTZ,
    arrived_hospital_at     TIMESTAMPTZ,
    completed_at            TIMESTAMPTZ
);

CREATE TABLE agent_logs (
    id           SERIAL PRIMARY KEY,
    emergency_id INTEGER NOT NULL REFERENCES emergencies(id) ON DELETE CASCADE,
    seq          INTEGER NOT NULL,
    agent        VARCHAR(40) NOT NULL,
    agent_type   VARCHAR(60),
    step         VARCHAR(20) NOT NULL,
    message      TEXT NOT NULL,
    data         JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE algorithm_runs (
    id              SERIAL PRIMARY KEY,
    dispatch_id     INTEGER REFERENCES dispatches(id) ON DELETE CASCADE,
    leg             VARCHAR(20) NOT NULL,
    algorithm       VARCHAR(20) NOT NULL,
    cost            DOUBLE PRECISION,
    distance_m      DOUBLE PRECISION,
    duration_s      DOUBLE PRECISION,
    nodes_expanded  INTEGER NOT NULL,
    nodes_generated INTEGER NOT NULL,
    max_frontier    INTEGER NOT NULL,
    runtime_ms      DOUBLE PRECISION NOT NULL,
    path_edges      INTEGER NOT NULL,
    is_optimal      BOOLEAN,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE road_blocks (
    id         SERIAL PRIMARY KEY,
    segment_id INTEGER NOT NULL,
    edge_ids   INTEGER[] NOT NULL,
    lat        DOUBLE PRECISION NOT NULL,
    lng        DOUBLE PRECISION NOT NULL,
    road_name  VARCHAR(160),
    reason     VARCHAR(120),
    active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    removed_at TIMESTAMPTZ
);

CREATE INDEX idx_ambulances_hospital_status ON ambulances (hospital_id, status);
CREATE INDEX idx_emergencies_reported ON emergencies (reported_at DESC);
CREATE INDEX idx_emergencies_status ON emergencies (status);
CREATE INDEX idx_emergencies_type ON emergencies (emergency_type);
CREATE INDEX idx_dispatches_emergency ON dispatches (emergency_id);
CREATE INDEX idx_dispatches_status ON dispatches (status);
CREATE INDEX idx_agent_logs_emergency ON agent_logs (emergency_id, seq);
CREATE INDEX idx_road_blocks_active ON road_blocks (active);

CREATE VIEW hospital_availability AS
SELECT h.id, h.name, h.short_name,
       COUNT(a.id)                                                                AS ambulances_total,
       COUNT(a.id) FILTER (WHERE a.status = 'available')                          AS ambulances_available,
       COUNT(a.id) FILTER (WHERE a.status = 'available' AND a.unit_type = 'ALS')  AS als_available
FROM hospitals h
LEFT JOIN ambulances a ON a.hospital_id = h.id
GROUP BY h.id, h.name, h.short_name;
```

### Seed data (`database/seed.sql`)

| Table | Rows created by the seed |
|---|---|
| `users` | 2 (`admin`, `operator`; PBKDF2 hashes) |
| `hospitals` | 56 real Karachi hospitals with OSM-verified coordinates and curated specialties |
| `ambulances` | 179 (71 ALS, 108 BLS) based at those hospitals; the administrator can add more (the current database holds 182) |

`seed.sql` is generated from `data/hospitals.json` by `scripts/generate_seed.py`. Running `setup.bat` again resets the database to this clean sample data.

## 3. Startup Hydration Rules

1. `db.init_engine()` connects with `DATABASE_URL` from `.env`. If it fails, the app still serves the map and Lab search, and the UI shows a "Database not connected" banner.
2. Every `road_blocks` row with `active = TRUE` is loaded, and its `edge_ids` are added to `RoadGraph.blocked`, so closures survive a restart.
3. Hospitals and free-ambulance counts are read **per request** (`Coordinator.hospitals_state`), never cached, so availability is always current.
4. Active missions (`dispatches.status IN ('dispatched','on_scene','transporting')`) are returned by `/api/missions/active` with `sim_phase` and `sim_progress_s`, so the browser resumes each ambulance where it stopped.
5. The Fleet monitor runs every 60 s and completes missions older than `STALE_MISSION_HOURS` (default 3 h). It frees their ambulances and serves the queue.

## 4. Transaction and Integrity Rules

| Rule | Mechanism |
|---|---|
| One ambulance cannot be dispatched twice | `SELECT ... FOR UPDATE SKIP LOCKED` on the chosen ambulance inside the dispatch transaction |
| Emergency, dispatch and agent logs are saved together | One session, single `COMMIT` at the end of `new_emergency` |
| Valid enumerations | `CHECK` constraints on role, unit type, ambulance status, priority, emergency and dispatch status |
| Unique identities | `UNIQUE` on `users.username`, `hospitals.key`, `ambulances.code` |
| Live availability | `hospital_availability` view, plus the same aggregate query in the Coordinator |
| History is never orphaned | Deleting an ambulance or hospital sets dispatch references to `NULL` instead of deleting the history |
