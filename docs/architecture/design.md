# Component design

## Current request path

1. App Router renders static public pages. Client controls hold ephemeral sample selection and filters. The web app persists the theme preference. Account sessions use separate HTTP-only cookies. Shared components live alongside the single web consumer.
2. TanStack Query polls `/api/ready` every 30 seconds while active. The handler uses a fixed configured origin, rejects redirects, enforces a timeout and decodes the upstream response with Zod. It returns a small allowlisted contract. Unreachable upstreams are different from a reachable API with a failed dependency.
3. FastAPI creates one SQLAlchemy engine and one Redis client at lifespan startup. A dependency provides the readiness service. Synchronous checks run off the async event loop. A zero-row deployment query detects missing bootstrap tables. Redis is probed independently. Neither check writes data.
4. Middleware returns a fresh request ID and logs structured route, method, latency and status. Exception responses hide internals. User data, query strings and credentials stay out of application request logs. Database session scope ends with the request. A future command service must own commit and rollback.
5. The worker independently consumes JSON through Celery with bounded concurrency, prefetch and time limits. The worker health probe uses broker control ping. No release task is registered.

## Account boundary

The Next.js gateway accepts only the supported account paths and methods. It forwards CloudPilot cookies and explicit origin and CSRF headers. It suppresses caching and constrains callback redirects to the account screen. The identity service owns state consumption, provider exchange, account mutation and audit transactions. Membership checks resolve the current database role on each request. See the [identity flow](../security/authentication.md).

## Planned modules

Keep identity, memberships, source integrations, projects, builds, releases and observability behind service APIs. Inject persistence and provider adapters at the composition root. Keep transactions within a service boundary and publish external side effects through a transactional outbox. Durable deployment state belongs in PostgreSQL. Redis delivers work and may redeliver.

```mermaid
stateDiagram-v2
  [*] --> Queued
  Queued --> Analyzing
  Analyzing --> Building
  Building --> Scanning
  Scanning --> Pushing
  Pushing --> Deploying
  Deploying --> Verifying
  Verifying --> Successful
  Successful --> [*]
  Failed --> [*]
  Cancelled --> [*]
```

Every nonterminal state can fail or cancel. A transition uses the expected prior state, a lease and an append-only event in one transaction. Check cancellation before each side effect. Reconcile ambiguous provider responses by attempt ID. Retry transient operations within a bounded budget. An explicit retry after a terminal state gets a new attempt. A rollback also creates an attempt, scoped to a previously successful digest in that environment.

## Workspace lifecycle

Personal workspaces are private. Team changes lock the organization before reading the caller's membership and writing the change. A fresh session is required for ownership transfers. The route records an audit event in the same transaction. Workspace selection is local to the management page and resets on reload. Future project routes must independently verify the selected resource's organization.

```mermaid
sequenceDiagram
  participant Manager
  participant API
  participant DB as PostgreSQL
  participant Recipient
  Manager->>API: Invite registered user
  API->>DB: Lock team and check membership
  API->>DB: Store invitation and audit event
  Recipient->>API: Load workspace directory
  API-->>Recipient: Own pending invitations
  Recipient->>API: Accept invitation
  API->>DB: Lock team and verify recipient and expiry
  API->>DB: Commit membership, consume invite and record audit
```

In-app delivery avoids an email provider and transferable invitation links. Invitations bind to the registered CloudPilot user ID. Registration eligibility can be inferred from an invitation attempt, so review abuse controls and privacy before public release.
