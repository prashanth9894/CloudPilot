# Test strategy

## Local image evidence

From the repository root, run these checks with a local Docker default context supporting OCI export.

```powershell
Push-Location apps/api
try {
    $env:CP_TEST_OCI = '1'
    uv run --locked python -m pytest -p no:cacheprovider ../builder
    if ($LASTEXITCODE -ne 0) { throw 'Builder checks failed' }
} finally {
    Remove-Item Env:CP_TEST_OCI -ErrorAction SilentlyContinue
    Pop-Location
}
```

The opt-in smoke test builds a fixed scratch image twice without cache or networking and verifies the manifest, config and layer hashes. It never starts the image or accepts repository input. The four builder unit tests stub Docker calls. Neither suite certifies isolation for customer code or a successful vulnerability scan.

## Signed-in deployment rehearsals

Run `.\scripts\test-rehearsals.ps1` from the repository root with Docker Compose supporting `!override`, web dependencies and Playwright Chromium installed. Keep loopback port 3310 free. The script builds a uniquely named Compose project with temporary PostgreSQL and Redis storage, runs desktop and mobile tests and removes the project in a finally block. The normal stack can stay running.

The browser intercepts the Google authorization navigation and returns the local challenge to the callback. Only the disposable API mounts the matching test exchange. The application handles state, session cookies, CSRF, workspace permissions and all deployment requests. The actual Celery worker advances the queue. This test cannot establish whether live Google consent or token validation works.

Desktop and mobile intercept the GitHub wizard endpoints with fixture responses to verify keyboard review, pinned downloads, unavailable builder state and branch failure recovery. The desktop test uses the host Docker CLI to select exactly one worker by disposable project and service labels. After the analyzing event it kills that container, reloads history twice across a four-second outage and restarts the worker. The mobile test runs uninterrupted. Both require one queue event followed by all seven simulation stages in order, persistent cancellation and two completed releases eligible for rollback after reload.

This exercises process loss between committed stages. The PostgreSQL savepoint test separately covers rollback of an uncommitted stage. The normal `npm.cmd run e2e` suite stays independent of this fixture.

Run from the repository root after Windows setup. In PowerShell check each exit code, especially when running commands in sequence. CI fails on the first failed check.

## Backend

```powershell
Push-Location apps/api
uv sync --locked
uv run --locked ruff check . ../worker
uv run --locked ruff format --check . ../worker
uv run --locked mypy
uv run --locked python -m pytest -m "not integration"
uv export --locked --no-dev --no-emit-project -o "$env:TEMP\cloudpilot-runtime.txt" --quiet
uvx pip-audit --require-hashes --disable-pip -r "$env:TEMP\cloudpilot-runtime.txt"
Pop-Location
docker compose run --rm --build tests
docker compose --profile test stop test-db
```

The test service always targets the disposable test-db PostgreSQL service and Redis DB 15. Run one suite at a time. The suite upgrades, checks metadata drift, drops the bootstrap schema, upgrades again and runs all tests. Never point it at a persistent database. Tests cover success, outages, redaction, foreign keys, role/status checks, scoped uniqueness and duplicate requests. Coverage must be at least 85%. Test new invariants with positive and negative cases.

To generate a new migration, first apply existing revisions to test-db. Rebuild tests after changes to metadata. From the root on Windows use the following with Docker Desktop file sharing enabled.

```powershell
docker compose run --rm --build tests alembic upgrade head
docker compose run --rm -v "${PWD}/apps/api/migrations:/srv/api/migrations" tests alembic revision --autogenerate -m "describe change"
```

Review SQL, names, indexes, upgrade, downgrade and data preservation. Format and run the full suite before applying migrations to development. Alembic cannot infer every change. Inspect constraints manually.

## Frontend

```powershell
docker compose up -d --build --wait
Push-Location apps/web
npm.cmd ci
npm.cmd audit --audit-level=high
npm.cmd run lint
npm.cmd run typecheck
npm.cmd run format:check
npm.cmd test
npx.cmd playwright install chromium --only-shell
npm.cmd run e2e
Pop-Location
```

Compose builds the standalone production artifact. Vitest covers the server contract and React Testing Library interaction. Chromium uses desktop and touch-enabled mobile viewports. Test navigation, command search, theme persistence, role-based selectors, focus return, empty filters, recovery and real readiness. Inspect screenshots and failure traces in `apps/web/test-results`. Browser tests and local fixtures must never contact real identity, GitHub or cloud services.

## Gates

The workflow in `.github/workflows/ci.yml` scans Git history with Gitleaks and checks dependencies, builds and browser flows. For local scans after the first commit run `docker run --rm --network none -v "${PWD}:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.0 git --redact /repo`. A clean scan does not replace code review. Add tests for CSRF, identity, authorization, concurrency, retries, resource limits, accessibility and rollback as those features are introduced.

## Phase 4 checks

The API suite runs with test-only provider responses. It tests issuer and subject uniqueness, browser binding, one-time state, claims checks, session deadlines, account ownership, CSRF, rate limits, profile edits, link changes, audit recording and membership removal. Tests do not contact Google. The browser suite covers the public account page, loading, service recovery, rejected anonymous edits and cancelled callbacks. Component tests exercise signed-in controls using isolated fixtures. The production image includes no fixture sign-in route.

Live provider consent, certificate retrieval and successful callback delivery through a real browser remain separate integration gates. Follow the [optional setup checklist](../security/authentication.md) only with approval.

## Phase 5 checks

The Compose suite seeds a phase 4 user in test-db, upgrades to phase 5, checks for exactly one personal owner membership and verifies rollback preserves the user. It then recreates the latest schema and exercises team permissions, lifecycle and expiry. Component tests use signed-in fixtures to verify workspace selection and role confirmation. Chromium verifies the signed-out boundary. A live two-account Google walkthrough remains pending.
