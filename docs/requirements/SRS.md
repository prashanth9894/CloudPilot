# Software requirements specification

## Functional requirements

| Reference | Contract |
| --- | --- |
| FR01–04 | Next.js presents public onboarding, docs and example workspaces. Protected routes resolve an opaque session and check ownership. Organization access also requires current membership. Never treat a client-selected workspace as authority. |
| FR05–06 | Bind GitHub installation IDs to organizations and provider repository IDs to projects. Scope tokens to the selected installation, verify raw webhook bodies and persist delivery IDs before enqueue. Reject removed access, deleted branches and archived projects. |
| FR07–08 | Inspect bounded snapshots without execution. Detect language, framework, runtime, manifests, dependency locks, package manager, build command, start command and port. Require review of ambiguity. Validate Dockerfiles or generate multi-stage non-root images. Run BuildKit in a disposable sandbox. Scan before pushing an immutable digest. |
| FR09–10 | A request key identifies an attempt per environment. Persist every transition and progress event. Use bounded retries with backoff, timeouts, cancellation checkpoints and reconciliation after worker loss. Keep one production environment and initially one active preview per project. Preview routing, configuration and cleanup are independent. |
| FR11 | Version deterministic rules. Combine framework and workload defaults with observed utilization and budget. Return rationale, valid capacity, estimated hours, region, price assumptions and warnings. Test boundary values and missing telemetry. |
| FR12–13 | Scope logs and metrics by tenant, project and environment. A rollback creates a new attempt referencing the previous successful digest. Preserve failed attempts and verify restoration before success. |
| FR14–15 | Encrypt secrets with scoped keys, supply references at runtime and record rotation metadata. Audit actor, action, target, time, outcome and request ID. Deduplicate notification delivery and retry transient errors. |

## Non-functional requirements

| ID | Target and verification |
| --- | --- |
| N01 Security | Deny by default. Exercise each protected endpoint with missing identity, revoked grants, wrong role and foreign tenant IDs. No credential material in logs or builds. |
| N02 Reliability | Liveness works independently of storage. Dependency outages produce bounded unavailable responses. Test recovery and migration replay against PostgreSQL. Verify backups by restoring into isolation before release. |
| N03 Usability | Test keyboard navigation, visible focus, labels, color-independent status, light and dark themes and mobile widths. Tables may scroll within their own region. Target WCAG 2.2 AA, pending accessibility review. |
| N04 Maintainability | Strict TypeScript and Python checks, reviewed schema migrations, pinned dependencies, deterministic CI and at least 85% statement coverage on the API suite. |
| N05 Performance | Background work must leave API requests responsive. Before release measure p50/p95 read latency, queue delay and resource ceilings with a documented workload and agreed thresholds. |
| N06 Operations | Correlate requests, queue deliveries and release IDs. Define retention, alerts, recovery objectives and incident ownership before storing customer data. |
| N07 Cost | Local startup must require no cloud credentials. All cloud experiments require approval, duration and cleanup verification. |

See [API](../api/README.md) for implemented interfaces and [roadmap](../roadmap.md) for verification gates.
