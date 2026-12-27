# Architecture overview

SociMorrow is an open-source AI Decision Lab for multi-agent decision experimentation. This page
describes how the parts fit together. Details: [engine spec](engine-spec.md) (the design
document), [engine models](../engine/models.md), [engine Python API](../engine/api.md),
[lab API](../lab/api.md), [methodology](../lab/methodology.md), [providers](../providers.md),
[legacy pipeline](../legacy.md).

It is one Flask process, one SQLite database and a small pool of run threads, for one trusted
operator.

## Components

```mermaid
flowchart LR
    UI["Web UI (Vue 3)"]
    Demo["Static browser demo<br/>(JS port, no backend)"]

    subgraph Server["Flask backend (one process)"]
        Sec["security.py<br/>host, origin, login, rate limits"]
        API["api/lab.py<br/>/api/lab"]
        Svc["lab/services.py"]
        Analysis["analytics, tournament,<br/>report, exports"]
        Runs["lab/runs.py<br/>RunManager (threads)"]
        Engine["app/engine<br/>simulation core"]
        Prov["app/providers<br/>offline, openai, anthropic,<br/>gemini, ollama"]
    end

    DB[("SQLite<br/>lab/store.py")]
    Files[("events/*.jsonl<br/>checkpoints/*.json")]
    LLM(["Model server<br/>(only if selected)"])

    UI -->|HTTP| Sec --> API --> Svc
    Svc --> DB
    Svc --> Analysis
    Svc --> Runs
    Runs --> Engine
    Runs --> DB
    Runs --> Files
    Runs -->|"LLM agents only"| Prov
    Analysis -->|"report narrative only"| Prov
    Prov -.-> LLM

    subgraph Legacy["Optional legacy integration (off by default)"]
        LApi["/api/graph, /api/simulation,<br/>/api/report"]
        LSvc["app/services<br/>ontology, graph, report agent"]
        Oasis["OASIS subprocess<br/>(camel-oasis)"]
        Zep(["Zep Cloud"])
        LLLM(["LLM API"])
        LApi --> LSvc --> Oasis
        LSvc --> Zep
        LSvc --> LLLM
        Oasis --> LLLM
    end

    UI -->|"/legacy pages"| Sec
    Sec --> LApi
```

* `app/engine` uses the standard library and numpy only. It imports neither Flask nor any legacy
  package.
* `app/lab` is the domain layer and has no Flask code; `app/api/lab.py` is the HTTP surface.
* The legacy pipeline derives from [MiroFish](https://github.com/666ghj/MiroFish) and uses
  [OASIS](https://github.com/camel-ai/oasis) by CAMEL-AI. It does not share data with the lab.
  When it is disabled its routes answer `503`.
* The browser demo (`frontend/public/demo/`) reimplements a
  [reduced part](../../frontend/public/demo/README.md) of the engine and never calls the backend.

## Experiment workflow

```mermaid
sequenceDiagram
    actor Op as Operator
    participant API as /api/lab
    participant Svc as LabService
    participant DB as SQLite
    participant RM as RunManager
    participant E as SimulationEngine

    Op->>API: POST /workspaces, /experiments
    API->>Svc: validate
    Svc->>DB: store design (a template also adds population, scenarios, hypotheses)
    Op->>API: POST populations, scenarios, hypotheses
    Svc->>DB: population snapshot and hash
    Op->>API: POST /experiments/{id}/runs
    Svc->>DB: queued runs with frozen inputs (scenarios x replicates)
    Svc->>RM: submit
    API-->>Op: 202 with run ids
    loop each run
        RM->>DB: claim run (running)
        RM->>E: same population snapshot, seed = base_seed + replicate
        loop each tick
            E-->>RM: events
            RM->>DB: tick metrics and progress
        end
        RM->>DB: final metrics, summary, manifest
    end
    Op->>API: GET /runs/{id}, /events (polling)
    Op->>API: POST /tournaments
    Svc->>DB: rank scenarios over shared seeds
    Op->>API: POST /reports
    Svc->>DB: report citing run and metric ids
    Op->>API: GET /experiments/{id}/export
```

A run is used in comparisons only while it matches the current population, experiment
configuration, engine version and scenario definition. Editing any of these leaves earlier runs
stored but stale.

## Run lifecycle

States as stored by the lab (`runs.status`):

```mermaid
stateDiagram-v2
    [*] --> queued : runs created
    queued --> running : claimed by a worker
    queued --> paused : pause
    queued --> cancelled : cancel
    running --> paused : pause (next tick)
    running --> completed : all ticks done
    running --> cancelled : cancel, or budget exceeded
    running --> failed : error
    running --> queued : restart, checkpoint exists
    running --> failed : restart, no checkpoint
    paused --> queued : resume
    paused --> cancelled : cancel
    completed --> [*]
    cancelled --> [*]
    failed --> [*]
```

A pause or cancel request on a running run is reported in `requested` until it takes effect. A
graceful shutdown checkpoints active runs and leaves them to be recovered at the next start. The
engine used directly from Python has its own statuses (`pending, running, paused, completed,
cancelled, failed`).

Experiments have a separate status: `draft`, `ready` (population and baseline exist), `running`,
`completed`, `archived`.

## Data model

From `backend/app/lab/migrations/`; only key columns are shown.

```mermaid
erDiagram
    workspaces ||--o{ experiments : contains
    experiments ||--o{ populations : has
    experiments ||--o{ scenarios : has
    experiments ||--o{ hypotheses : has
    experiments ||--o{ runs : has
    experiments ||--o{ tournaments : has
    experiments ||--o{ reports : has
    scenarios ||--o{ interventions : has
    scenarios ||--o{ runs : "executed as"
    scenarios |o--o{ hypotheses : targets
    populations ||--o{ runs : "used by"
    runs ||--o{ run_ticks : records
    runs ||--o{ metrics : yields
    runs ||--o{ observations : yields
    tournaments |o..o{ reports : "cited by (no foreign key)"

    workspaces {
        text id PK
        text name
    }
    experiments {
        text id PK
        text workspace_id FK
        text status
        int base_seed
        int replicates
        json config
        json objectives
        text population_id "active population"
    }
    populations {
        text id PK
        text experiment_id FK
        int seed
        text hash
        json snapshot
    }
    scenarios {
        text id PK
        text experiment_id FK
        int baseline "at most one per experiment"
        json parameters
        text parent_id
    }
    interventions {
        text id PK
        text scenario_id FK
        int position
        json spec
    }
    hypotheses {
        text id PK
        text metric
        text direction
        real min_effect
        text scenario_id FK
    }
    runs {
        text id PK
        text scenario_id FK
        text population_id FK
        int seed
        text status
        json plan "frozen inputs"
        json manifest
        text log_hash
    }
    run_ticks {
        text run_id PK
        int tick PK
        json data
    }
    metrics {
        text id PK
        text run_id FK
        text name
        real value
        text kind "observed, heuristic, estimate"
    }
    observations {
        text id PK
        text run_id FK
        text kind
        json data
    }
    tournaments {
        text id PK
        json objectives
        json result
    }
    reports {
        text id PK
        text tournament_id
        json content
        text markdown
    }
```

`run_`, `met_` and `obs_` ids cited by tournaments and reports resolve at
`/api/lab/evidence/<id>`.

## Trust boundaries

Network clients, language-model output, simulated agent text and uploaded documents are
untrusted. Agents have no tools: a decision is an action (`post`, `reply`, `endorse`, `ignore`),
a stance and a text. See the [security audit](../security/audit-v1.md).
