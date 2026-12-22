# Changelog

## Unreleased — community readiness

- Clarified local preview limitations and repaired README encoding.
- Added security reporting, community standards, issue and PR templates, contributor onboarding and public readiness roadmap. No runtime changes or new test results. License decision remains pending.

- Show GitHub callback errors only after confirming that the workspace is disconnected. Clear stale callback warnings when leaving the import flow.

## GitHub authorization configuration · 2026-12-21

- Reloaded the API and verified GitHub App discovery, local callback configuration and service readiness. Live browser consent and token exchange remain pending.

## Repository-first import · 2026-12-21

- Made Add new project the entry point for GitHub import. Added project search, account filtering, repository pagination, empty repository guidance and an explicit local rehearsal action. Preserved empty project creation.
- Removed installation number entry and customer-facing credential instructions. Discover the GitHub App registration server-side, restrict the catalog to user grants and verify the reviewed commit before queuing.
- Added an index.html starter plan and loaded existing Dockerfiles for editing. Verified 120 API and 27 web tests. Live user authorization requires the app owner's callback and secret configuration.

## Concurrency and local build evidence · 2026-12-21

- Verified concurrent worker locking, cancellation, workspace-scoped OAuth callbacks and permission checks at preview creation.
- Pinned wizard reviews and downloads to commits. Rejected changed branches, incomplete preview evidence and mismatched projects. Cleared stale review state on workspace and branch changes.
- Fixed builder packaging and removed fabricated image IDs. Verified deterministic scratch OCI exports, independent deployment names and bounded stage summaries. The isolated customer runtime remains pending.

## Rehearsal recovery · 2026-12-21

- Verified recovery after forcibly stopping the disposable worker mid-rehearsal. The desktop recovery and uninterrupted mobile checks both passed with complete ordered event histories.

## Signed-in browser verification · 2026-12-21

- Added a disposable Compose stack and PowerShell runner for signed-in rehearsal checks. Both desktop and mobile passed with a local provider fixture and the actual worker.

## Local deployment rehearsals · 2026-12-21

- Added scheduled rehearsal progression, event refresh and simulated rollback. Removed the host Docker socket from the optional builder.
- Verified 111 API tests, 25 web tests and 18 browser checks. See [project status](docs/PROJECT_STATUS.md) for coverage and outstanding live checks.

## 0.4.0 (unreleased local increment) — Phases 6–12 local backend & Phase 7 analyzer UI · 2026-12-21

- Completed local GitHub App webhook (`POST /api/github/webhook`), fail-closed catalog & branch contracts (`GET /api/auth/catalog/{organization_id}` and `/repositories/{repository_id}/branches`), and passed optional `GITHUB_WEBHOOK_SECRET` (default empty) through `compose.yaml`.
- Hardened and mounted bounded static analysis (`POST /api/analyze`) with strict JSON constant rejection (`NaN`/`Infinity`), 256 KiB payload cap, type checks, and 13 unit tests.
- Added and mounted Projects CRUD/archive (`/api/v1/organizations/{organization_id}/projects`), Environments/Deployments/Cancel/Rollback/ReleaseEvents (`deployments.py`), and AES-GCM encrypted Environment Variables (`variables.py`, AAD-bound, masked reads, fail-closed `503` without `VARIABLE_KEY`).
- Added JSON-only, no-shell `cloudpilot.rehearse_deployment` Celery task in `apps/worker/worker.py`.
- Added `/analyze` Next.js page, bounded same-origin `/api/analyze` proxy, header link, and 3 Vitest tests.
- Wired optional `VARIABLE_KEY` (default empty, fail-closed) in `compose.yaml`.
- Added allowlisted `/api/v1/organizations/[...path]` proxy, typed `projects.ts` client, authenticated `/projects` page (`ProjectsManager` for projects, environments, rehearsal deployments, cancel, rollback, release events, and masked encrypted variables), header link, and Vitest tests (`19/19` passing across 8 files; TypeScript & ESLint clean).
- Verified in Docker Compose test profile (PostgreSQL 16 + Redis 7.4): `alembic check` clean, full downgrade/backfill passed, **99/99** API tests passed in 22.27s (**96.10%** statement coverage). Ruff clean across API/tests/worker, strict mypy clean across 22 source files.
- Added credential-ready GitHub App client (`github_app.py`: RS256 JWT, short-lived installation tokens, repo/branch listing, bounded manifest fetch), setup guide (`docs/security/github-app.md`), `GITHUB_APP_ID`/`GITHUB_PRIVATE_KEY` Compose pass-through (default empty, fail-closed `503`), `POST /api/auth/catalog/{organization_id}/analyze`, and `PUT .../projects/{project_id}/repository` binding (zero schema migration).
- Added Phase 8 isolated build policy & promotion gate (`builds.py`: `BuildRunner` protocol, Dockerfile static policy validator, immutable `sha256:` digest & critical-scan gate, `POST .../builds/validate`).
- Added `GitHubPicker` component in `/projects`, extended web proxy allowlists for catalog/branches/analyze/repository binding, and added unit tests (`91/91` non-integration API tests, Ruff clean, strict mypy clean across 24 files, `21/21` web Vitest tests).
- Verified Phases 6–8 in Docker Compose test profile (**105/105** passed in 24.13s, **94.33%** coverage, Alembic clean) and rebuilt live runtime (`db`, `redis`, `worker`, `api`, `web` all healthy).
- Added and mounted Phase 12 Operations API (`operations.py`: `/summary`, `/notifications`, `/audit`, `/previews/cleanup`), Phase 11 deterministic Recommendations API (`recommendations.py`: `POST /api/v1/recommend`), and authenticated `/operations` web UI (`OperationsPanel` + proxy allowlist).
- Expanded `test_github_app_unit.py` edge-case error/bounds coverage.
- Verified locally: **94/94** non-integration API tests passed (14 deselected), Ruff clean across API/tests/worker, **22/22** web Vitest tests passed (10 files).
- Added `/api/v1/recommend` web proxy, `RecommenderPanel` on `/analyze`, `Check expired previews` button on `/operations`, `/operations` nav link, and Playwright E2E spec `apps/web/tests/e2e/analyze.spec.ts`.
- Added Netlify-style GitHub OAuth user connection (`github_oauth.py`, reversible migration `a1b2c3d4e5f6` `github_connections` table with AES-GCM encrypted tokens), repo/branch browser, file tree & code preview, bounded 25 MiB ZIP download, 1-click auto-analysis, and `deploy-local` bridge.
- Added separate opt-in `builder` Compose profile (`apps/builder/builder.py`, `apps/builder/Dockerfile`) isolating Docker image builds and loopback preview containers from `api` and `worker`.
- Added `DeployWizard` UI inside `/projects` (Connect GitHub → Pick repo → Inspect files & download ZIP → Edit & download Dockerfile → Deploy locally) and unit tests (`97/97` non-integration API tests passing, Ruff clean).
- Aligned formatting across the entire repo with CI (`ruff format`: 47/47 files clean; `prettier --check .`: clean; ESLint `--max-warnings=0`, TypeScript, and 23/23 Vitest tests passing).

## 0.3.0 — Workspaces · 2026-12-21

- Added personal workspace backfill and creation, team creation and a private workspace selector.
- Added seven-day in-app invitations, membership management and confirmed ownership transfer.
- Added isolated migration checks for a pre-existing user and tests for expired, duplicate and unauthorized invitations.

## 0.2.0 — Local account integration · 2026-12-21

- Added optional Google OpenID Connect, browser-bound PKCE challenges, HTTP-only sessions, CSRF and origin checks, Redis rate limits and account audit events.
- Added profile editing, explicit account linking, disconnection, session management and the same-origin account page.
- Added a membership-scoped permissions endpoint, role tests and a reversible four-table migration.
- The public dashboard remains a demonstration. Real Google consent validation is pending.

## 0.1.0 — Local preview · 2026-12-21

- Added the project handbook, phase gates and architecture decisions.
- Added Next.js landing page, guide, example workspace, deployment filtering, activity charts and live dependency health.
- Added FastAPI liveness and readiness, typed PostgreSQL persistence, bootstrap migration and independent Redis-backed Celery process.
- Added Windows setup, Compose runtime and disposable integration profile, quality checks, browser tests and CI configuration.
- Identity, customer workloads and AWS remain deferred.
