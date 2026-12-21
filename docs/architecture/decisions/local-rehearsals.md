# Local rehearsal scheduling

Accepted for single-worker local Compose on 2026-12-21.

```mermaid
flowchart LR
  API -->|queue or cancel| PostgreSQL
  Beat -->|every three seconds| Redis --> Worker
  Worker -->|lock rows and commit stages with events| PostgreSQL
  Projects -->|poll active rehearsals| API
  BrowserTest -->|disposable stack only| Projects
  BrowserTest -.->|interrupt and restart disposable container| Worker
```

PostgreSQL stores pending work so a broker interruption delays progress without losing the request. One embedded scheduler sends short-lived ticks. Each tick selects up to 50 active simulation rows with SKIP LOCKED. Cancellation locks the same deployment. A rolled-back transaction leaves the prior stage intact. Separate ticks can advance consecutive stages, so elapsed time is approximate. Use a single separate scheduler before scaling workers.

The image_digest field holds a synthetic rehearsal reference prefixed with `rehearsal:`. Never pass that reference to an image registry or cloud provider. The optional builder must use isolated disposable infrastructure and has no access to the host Docker socket.
