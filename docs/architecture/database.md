# Control plane schema

Revisions `05e9fc37eb76`, `5f1341bc7f82` and `d4529a3d1101` define this PostgreSQL schema. UUIDs are assigned by SQLAlchemy and record timestamps by the database. Membership uses a composite primary key.

```mermaid
erDiagram
  USERS ||--o{ IDENTITIES : connects
  IDENTITIES ||--o{ AUTH_SESSIONS : authenticates
  AUTH_SESSIONS o|--o{ LOGIN_CHALLENGES : binds
  USERS o|--o{ AUDIT_EVENTS : acts
  IDENTITIES {
    uuid id PK
    uuid user_id FK
    varchar issuer
    varchar subject
    varchar email
    timestamptz created_at
  }
  AUTH_SESSIONS {
    uuid id PK
    uuid identity_id FK
    varchar handle_digest UK
    timestamptz last_seen
    timestamptz expires_at
    timestamptz revoked_at
    timestamptz created_at
  }
  LOGIN_CHALLENGES {
    uuid id PK
    varchar state_digest UK
    varchar verifier_digest
    varchar nonce
    uuid link_session_id FK
    timestamptz expires_at
    timestamptz created_at
  }
  AUDIT_EVENTS {
    uuid id PK
    uuid actor_id FK
    uuid target_id
    varchar action
    varchar request_id
    timestamptz created_at
  }
  USERS o|--o| ORGANIZATIONS : personal
  ORGANIZATIONS ||--o{ INVITATIONS : offers
  USERS ||--o{ INVITATIONS : receives
  INVITATIONS {
    uuid id PK
    uuid recipient_id FK
    uuid organization_id FK
    varchar role
    timestamptz expires_at
    timestamptz created_at
  }
  USERS ||--o{ MEMBERSHIPS : joins
  ORGANIZATIONS ||--o{ MEMBERSHIPS : grants
  ORGANIZATIONS ||--o{ PROJECTS : owns
  PROJECTS ||--o{ ENVIRONMENTS : contains
  ENVIRONMENTS ||--o{ DEPLOYMENTS : records
  USERS {
    uuid id PK
    varchar email UK
    varchar display_name
    timestamptz created_at
  }
  ORGANIZATIONS {
    uuid id PK
    uuid personal_owner_id FK,UK
    varchar slug UK
    varchar name
    timestamptz created_at
  }
  MEMBERSHIPS {
    uuid organization_id PK,FK
    uuid user_id PK,FK
    varchar role
  }
  PROJECTS {
    uuid id PK
    uuid organization_id FK
    varchar slug
    timestamptz archived_at
    timestamptz created_at
  }
  ENVIRONMENTS {
    uuid id PK
    uuid project_id FK
    varchar name
    varchar kind
    timestamptz created_at
  }
  DEPLOYMENTS {
    uuid id PK
    uuid environment_id FK
    uuid request_key
    varchar commit_sha
    varchar image_digest
    varchar status
    timestamptz created_at
  }
```

- Project slugs are unique per organization. Environment names are unique per project. A partial unique index limits each project to one production environment.
- An environment and request key uniquely identify a deployment attempt. History is indexed by environment and creation time. A check constraint limits state names. Transition ordering will be enforced by domain services.
- Membership roles are owner, admin, developer and viewer. Membership lookup by user has a reverse index. Foreign keys prevent orphaning history. Archive a project instead of deleting its releases.
- Follow the environment → project → organization path and join the caller's membership in every authorized query. The organization access endpoint enforces membership. Resource handlers must also check the target project and environment before CRUD. Consider row-level security as defense in depth.
- Provider identities are unique by issuer and subject. Disconnecting an identity cascades to its sessions and their pending link challenges. Audit events retain target UUIDs. Login state is atomically deleted on use. The second migration downgrade drops these four tables and preserves the six original tables. Normalize email before enforcing uniqueness. Email alone cannot identify or link accounts. Later revisions add installation grants, webhook receipts, secret references, outbox, deployment events and rollback provenance.

Revision `d4529a3d1101` gives each existing user a personal organization with a unique owner reference. Team organizations leave it null. New accounts create their personal workspace transactionally. Each organization and recipient pair has at most one pending invitation. Acceptance or cancellation deletes the invitation. Expired invitations are hidden and cleared on the next invite to that team.

Downgrading this revision discards invitations and personal workspaces. References from projects block that deletion. Only exercise this on disposable databases. The bootstrap downgrade drops all six tables. Run it only against the disposable test service. Production changes require a backup, restore rehearsal, backward-compatible expand/contract plan and independent migration privileges.
