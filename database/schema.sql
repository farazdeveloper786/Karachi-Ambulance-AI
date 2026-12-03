-- =====================================================================
--  Karachi Emergency AI - PostgreSQL schema
--  Run:  psql -U postgres -d karachi_ems -f database/schema.sql
--  (setup.bat / scripts/setup_database.py does this automatically)
-- =====================================================================

DROP VIEW  IF EXISTS hospital_availability;
DROP TABLE IF EXISTS algorithm_runs, agent_logs, dispatches, emergencies,
                     ambulances, road_blocks, hospitals, users CASCADE;

-- Operators and admins who can log in to the control room
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE,
    full_name     VARCHAR(120),
    password_hash VARCHAR(255) NOT NULL,
    role          VARCHAR(20)  NOT NULL DEFAULT 'operator'
                  CHECK (role IN ('admin', 'operator')),
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- Real Karachi hospitals (locations verified from OpenStreetMap)
CREATE TABLE hospitals (
    id          SERIAL PRIMARY KEY,
    key         VARCHAR(60)  NOT NULL UNIQUE,
    name        VARCHAR(160) NOT NULL,
    short_name  VARCHAR(60)  NOT NULL,
    area        VARCHAR(120),
    category    VARCHAR(30),                       -- Government / Private / Trust
    lat         DOUBLE PRECISION NOT NULL,
    lng         DOUBLE PRECISION NOT NULL,
    centres     TEXT[] NOT NULL DEFAULT '{}',       -- dedicated specialist centres (e.g. cardiology)
    departments TEXT[] NOT NULL DEFAULT '{}',       -- other specialties available
    general_er  BOOLEAN NOT NULL DEFAULT TRUE,      -- 24/7 general emergency (casualty)
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Ambulance fleet, each based at a hospital
CREATE TABLE ambulances (
    id          SERIAL PRIMARY KEY,
    code        VARCHAR(30) NOT NULL UNIQUE,
    hospital_id INTEGER NOT NULL REFERENCES hospitals(id) ON DELETE CASCADE,
    unit_type   VARCHAR(5)  NOT NULL DEFAULT 'BLS' CHECK (unit_type IN ('ALS', 'BLS')),
    status      VARCHAR(20) NOT NULL DEFAULT 'available'
                CHECK (status IN ('available', 'dispatched', 'on_scene', 'transporting', 'maintenance')),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every reported emergency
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
    ai_type        VARCHAR(30),                     -- what the Naive Bayes model predicted
    ai_confidence  DOUBLE PRECISION,
    status         VARCHAR(20) NOT NULL DEFAULT 'dispatched'
                   CHECK (status IN ('queued', 'dispatched', 'on_scene', 'transporting', 'completed', 'cancelled')),
    reported_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at   TIMESTAMPTZ
);

-- Which ambulance went where, how (algorithm) and the full road paths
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
    route_to_scene          JSONB,                  -- polyline, speed profile, turn-by-turn steps
    route_to_hospital       JSONB,
    hospital_ranking        JSONB,                  -- utility scores of candidate hospitals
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

-- Explainable AI: every perception / decision / action of every agent
CREATE TABLE agent_logs (
    id           SERIAL PRIMARY KEY,
    emergency_id INTEGER NOT NULL REFERENCES emergencies(id) ON DELETE CASCADE,
    seq          INTEGER NOT NULL,
    agent        VARCHAR(40) NOT NULL,
    agent_type   VARCHAR(60),
    step         VARCHAR(20) NOT NULL,              -- perceive / think / act
    message      TEXT NOT NULL,
    data         JSONB,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- BFS vs UCS vs A* vs Greedy comparison results
CREATE TABLE algorithm_runs (
    id              SERIAL PRIMARY KEY,
    dispatch_id     INTEGER REFERENCES dispatches(id) ON DELETE CASCADE,
    leg             VARCHAR(20) NOT NULL,           -- to_scene / to_hospital / lab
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

-- Roads closed by the operator (protest, flooding, construction ...)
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

-- Live availability per hospital (updates automatically as ambulance status changes)
CREATE VIEW hospital_availability AS
SELECT h.id, h.name, h.short_name,
       COUNT(a.id)                                         AS ambulances_total,
       COUNT(a.id) FILTER (WHERE a.status = 'available')   AS ambulances_available,
       COUNT(a.id) FILTER (WHERE a.status = 'available' AND a.unit_type = 'ALS') AS als_available
FROM hospitals h
LEFT JOIN ambulances a ON a.hospital_id = h.id
GROUP BY h.id, h.name, h.short_name;
