CREATE TABLE workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE experiments (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id),
    title TEXT NOT NULL,
    research_question TEXT NOT NULL,
    decision_objective TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft','ready','running','completed','archived')),
    version INTEGER NOT NULL DEFAULT 1,
    base_seed INTEGER NOT NULL,
    replicates INTEGER NOT NULL,
    config TEXT NOT NULL,
    budget TEXT NOT NULL,
    objectives TEXT NOT NULL,
    population_id TEXT,
    template TEXT,
    cloned_from TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE populations (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    spec TEXT NOT NULL,
    seed INTEGER NOT NULL,
    size INTEGER NOT NULL,
    hash TEXT NOT NULL,
    stats TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1 CHECK (synthetic = 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE scenarios (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    baseline INTEGER NOT NULL DEFAULT 0 CHECK (baseline IN (0,1)),
    parameters TEXT NOT NULL,
    parent_id TEXT,
    sweep TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    UNIQUE (experiment_id, name)
);
CREATE UNIQUE INDEX one_baseline ON scenarios(experiment_id) WHERE baseline = 1;

CREATE TABLE interventions (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    spec TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE hypotheses (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    statement TEXT NOT NULL,
    metric TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('increase','decrease')),
    scenario_id TEXT REFERENCES scenarios(id) ON DELETE SET NULL,
    min_effect REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    population_id TEXT NOT NULL REFERENCES populations(id),
    replicate INTEGER NOT NULL,
    seed INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued','running','paused','completed','cancelled','failed')),
    tick INTEGER NOT NULL DEFAULT 0,
    ticks_total INTEGER NOT NULL,
    agent_policy TEXT NOT NULL,
    conditions_hash TEXT NOT NULL,
    scenario_hash TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    plan TEXT NOT NULL,
    manifest TEXT,
    summary TEXT,
    usage TEXT,
    log_hash TEXT,
    error TEXT,
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE run_ticks (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    tick INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (run_id, tick)
) WITHOUT ROWID;

CREATE TABLE metrics (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value REAL,
    tick INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('observed','heuristic','estimate')),
    created_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE observations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE tournaments (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    objectives TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE reports (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    tournament_id TEXT,
    content TEXT NOT NULL,
    markdown TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);
