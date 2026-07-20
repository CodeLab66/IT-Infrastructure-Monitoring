# Architecture

## Component view

```mermaid
flowchart LR
    Linux[Linux kernel and procfs] -->|psutil| Collectors[Python collectors]
    Systemd[systemd] -->|safe Bash checker| Collectors
    Targets[DNS TCP ICMP targets] -->|bounded checks| Collectors
    Config[YAML plus environment] --> Agent[Monitoring agent]
    Collectors --> Domain[Immutable domain models]
    Domain --> Agent
    Agent --> Evaluator[Threshold evaluator]
    Evaluator --> Alerts[Alert lifecycle]
    Agent --> Persistence[Transactional persistence]
    Alerts --> Persistence
    Persistence --> DB[(PostgreSQL)]
    Agent --> Logs[Structured JSON logs]
    DB --> Flask[Flask application]
    Flask --> API[REST API]
    Flask --> Dashboard[HTML Canvas dashboard]
    Flask --> Health[DB and agent freshness health]
```

## Collection and alert sequence

```mermaid
sequenceDiagram
    participant Timer as Agent scheduler
    participant C as Isolated collectors
    participant E as Threshold evaluator
    participant A as Alert lifecycle
    participant P as PostgreSQL transaction
    participant W as Flask readers

    Timer->>C: Begin non-overlapping cycle
    C-->>Timer: CollectionResult plus component errors
    Timer->>E: Evaluate immutable measurements
    E-->>Timer: OK warning critical unknown assessments
    Timer->>P: Insert host run metrics and checks
    Timer->>A: Apply breach/recovery counters
    A->>P: Insert/update alerts and events
    P-->>Timer: Commit one atomic cycle
    Timer->>Timer: Emit structured summary and sleep remaining interval
    W->>P: Bounded current/history reads
    P-->>W: Timestamped data and alert history
```

## Relational view

```mermaid
erDiagram
    HOSTS ||--o{ COLLECTION_RUNS : produces
    COLLECTION_RUNS ||--o| SYSTEM_METRICS : contains
    COLLECTION_RUNS ||--o{ DISK_METRICS : contains
    COLLECTION_RUNS ||--o{ SERVICE_CHECKS : contains
    COLLECTION_RUNS ||--o{ NETWORK_CHECKS : contains
    HOSTS ||--o{ ALERTS : experiences
    COLLECTION_RUNS ||--o{ ALERTS : updates
    ALERTS ||--o{ ALERT_EVENTS : records
```

## Dependency direction

Collectors depend on configuration and domain models. Evaluation depends on domain/configuration. Persistence maps domain/evaluation output to SQLAlchemy. Flask depends on persistence queries. The domain layer imports none of Flask, SQLAlchemy, `psutil`, or Bash concerns.

The monitoring agent and Flask web process are separate. Web traffic cannot change collection timing, and a live Flask process does not make a stale agent healthy.
