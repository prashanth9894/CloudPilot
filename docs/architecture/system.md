# System architecture

## Running locally

```mermaid
flowchart LR
  Browser -->|loopback 3100| Web[Next.js]
  Browser -->|loopback 8100| API[FastAPI]
  Web -->|GET /ready| API
  Web -->|Account gateway| API
  API -.->|Optional OIDC| Google
  API -->|SQLAlchemy| DB[(PostgreSQL)]
  API -->|Health and auth rate limits| R[(Redis)]
  Worker[Celery worker] -->|broker| R
  M[Alembic one-shot] --> DB
  Tests[Compose test profile] --> T[(Disposable PostgreSQL)]
  Tests -->|DB 15| R
```

The browser loads public samples and polls the web application's same-origin endpoint. The web server validates replies from an internal API address. The migration job completes before API startup. Dependency health gates local startup. Neither the broker nor PostgreSQL is published on a host port. Workers have no access to repository credentials and no build tasks yet.

## Target architecture

```mermaid
flowchart TD
  User --> Edge[HTTPS edge and ALB]
  Edge --> Web[Next.js]
  Web --> CP[FastAPI control plane]
  CP --> Identity[Google OIDC]
  CP --> GitHub[GitHub App]
  GitHub -->|signed delivery| CP
  CP --> PG[(PostgreSQL and outbox)]
  PG --> Dispatcher
  Dispatcher --> Broker[(Redis)]
  Broker --> Worker[Celery orchestrator]
  Worker --> PG
  Worker -->|bounded build job| Builder[Disposable isolated BuildKit]
  Builder -->|scanned digest| ECR[Amazon ECR]
  Worker -->|task definition| ECS[ECS Fargate]
  ECS --> ECR
  Edge -->|environment host| ECS
  Worker --> S3[Private artifacts]
  ECS --> CW[CloudWatch]
  CP --> CW
```

The control plane owns authorization and desired state. Build and runtime workloads are separate trust domains. The worker requests isolated builds and never imports application code. IAM roles for orchestration, image publishing, task execution and customer workloads must be separate. No AWS resources are configured in this milestone.

## Proposed deployment sequence

```mermaid
sequenceDiagram
  actor D as Developer
  participant A as API
  participant P as PostgreSQL
  participant Q as Outbox relay and Redis
  participant W as Worker
  participant B as Isolated builder
  participant R as Registry
  participant E as Runtime adapter
  D->>A: Request deployment with idempotency key
  A->>A: Verify session, membership, environment permission
  A->>P: Commit queued attempt and outbox event together
  A-->>D: Attempt ID
  P->>Q: Relay committed event
  Q->>W: Deliver attempt ID
  W->>P: Claim attempt and record analyzing
  W->>B: Build pinned snapshot with limits
  B->>B: Scan candidate image
  alt Policy and build pass
    B->>R: Publish immutable digest
    R-->>W: Image reference
    W->>E: Apply desired task and routing
    W->>E: Check health
    W->>P: Record successful or failed verification
  else Build or policy failure
    W->>P: Record sanitized failure and clean up
  end
  D->>A: Read authorized events and outcome
```

Use adapters with local fakes until the cloud integration gate. Never promote a preview implicitly. Cancellation must stop further transitions, clean up owned resources and retain the previous healthy revision.
