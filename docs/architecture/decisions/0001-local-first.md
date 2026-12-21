# ADR 0001 · Local control plane and isolated work

Accepted 2026-12-21 for the foundation.

| Decision | Reason and consequence |
| --- | --- |
| Modular FastAPI monolith with separate worker | One schema and transaction boundary simplify early development. API and worker share dependency locks but run separately. Split packages when there is a second consumer. |
| PostgreSQL 16 with synchronous SQLAlchemy and Alembic | Real constraints and transactional migrations are exercised locally. Short database operations run in synchronous handlers. Monitor thread and pool saturation. |
| Redis and Celery | Simple local broker. Durable orchestration requires an outbox, idempotency and reconciliation before accepting customer jobs. |
| Public example workspace and same-origin readiness route | The UI works without credentials. It has no session or privileged data. Client and server validate the health contract. |
| UI primitives and Playwright inside apps/web | Single npm lock and normal TypeScript module resolution. Extract a shared UI package when a second frontend appears. |
| Local images and one-shot migration | Loopback ports 3100 and 8100 avoid occupied defaults. Named volumes preserve data. Rebuild after source changes. A separate disposable database allows destructive migration tests. |
| Future ECS Fargate and isolated BuildKit | Support per-workload boundaries. Defer infrastructure, cost and IAM decisions to the approved integration phase. |

Revisit process boundaries if independent releases, latency measurements or isolation requirements justify the operational cost.
