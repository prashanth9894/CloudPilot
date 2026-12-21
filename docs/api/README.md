# API specification · 0.3.0

The API base URL defaults to `http://127.0.0.1:8100`. FastAPI generates [OpenAPI JSON](http://127.0.0.1:8100/openapi.json) and [Swagger UI](http://127.0.0.1:8100/docs) from the typed route definitions. The web account screen uses a same-origin gateway for the authentication endpoints.

| GET path | Status | JSON and meaning |
| --- | --- | --- |
| `/health` | 200 | `{"status":"ok"}` when the API process can respond |
| `/ready` | 200 | `{"status":"ready","postgres":true,"redis":true}` when both probes pass |
| `/ready` | 503 | `{"status":"unavailable","postgres":false,"redis":true}` for a failed database probe. Either or both booleans may be false. |
| Web `/api/ready` | 200 or 503 | Validated fields from the API |
| Web `/api/ready` | 502 | `{"detail":"API unavailable"}` when upstream is unreachable, times out or returns an invalid contract |

API responses include `X-Request-ID` and `Cache-Control: no-store`. Unexpected failures return 500 with a generic detail. Readiness does not prove worker availability or full migration parity. Use Celery ping and Alembic checks separately. Keep health endpoints internal at deployment time. The organization permission endpoint is available on FastAPI.

## Account endpoints

Use the web origin for the routes below. JSON responses are private and uncached. Begin with GET /api/auth/session. Send the configured Origin on all mutations. Signed-in mutations also require the account's session-bound X-CSRF-Token header. Keep the opaque session cookie browser-managed.

| Method | Path | Result |
| --- | --- | --- |
| GET | /api/auth/session | 200 with google_enabled and nullable account. Authenticated response includes display name, email, csrf, fresh, connected identities and active sessions. |
| POST | /api/auth/start | 200 with Google authorization URL and a short-lived challenge cookie. 503 if not configured. |
| GET | /api/auth/callback | Consumes state and verifier, checks Google response, then redirects with 303 to /account or /account?error=signin. |
| PATCH | /api/auth/profile | Send display_name as JSON, 1–120 characters after trimming. Success returns 204. |
| POST | /api/auth/link | 200 with Google authorization URL. Requires recent login. The callback must return to the same session. |
| DELETE | /api/auth/identities/{id} | 204 after disconnecting another linked identity and removing its sessions. Requires recent login. |
| DELETE | /api/auth/sessions/{id} | 204 after revoking another session belonging to the same user. |
| POST | /api/auth/logout | 204 after revocation and cookie removal. |

Authenticated actions return 401 for missing or expired sessions, 403 for wrong origin, CSRF or stale authentication, 404 for unavailable targets, 409 for prohibited current-account actions, 422 for invalid fields and 429 with Retry-After for rate limits. The gateway returns 502 if the API is unreachable.

FastAPI GET /api/v1/organizations/{organization_id}/access returns the current role and permissions for an authenticated member. Unknown organizations and non-membership both yield 404. This endpoint is independent of the example workspace selector.

## Workspaces

GET /api/auth/workspaces requires a session. It returns spaces with membership rosters and the user's invitation inbox. Only managers see outstanding invitations for a team. POST to the same endpoint with JSON, the configured Origin and the current X-CSRF-Token. Success returns 204. Reload the directory after a change.

| action | Additional fields | Rule |
| --- | --- | --- |
| create | name | 1–80 characters. Creator becomes owner. |
| invite | space, email, role | Registered primary email only. Owner can invite admins, developers and viewers. Admins can invite developers and viewers. |
| accept, decline | space, target | Recipient only. Target is an unexpired invitation UUID. |
| cancel | space, target | Team managers can cancel an invitation. |
| role | space, target, role | Owner only. Target is an existing non-owner user UUID. |
| remove | space, target | Owner only. Cannot remove the owner. |
| transfer | space, target | Recent owner sign-in required. The target becomes owner and the initiating owner becomes admin in one transaction. |

The space field is the organization UUID. Personal workspaces reject team mutations. Responses include 401 for signed-out requests, 403 for permission failures, 404 for inaccessible targets, 409 for conflicts and 422 for invalid input.

## GitHub, analysis and projects (local preview)

| Method | Path | Rule and response |
| --- | --- | --- |
| POST | `/api/github/webhook` | Server-to-server signed webhook (`x-hub-signature-256`, `x-github-delivery` UUID, `x-github-event`). Returns `503` if `GITHUB_WEBHOOK_SECRET` is unset/blank, `413` above 1 MiB, `403` on missing/invalid signature, `400` on malformed headers/JSON, `200` `{"accepted": true \| false}` on handled/duplicate/ignored deliveries. No outbound provider calls. |
| GET | `/api/auth/catalog/{organization_id}` | Requires session (`401`), `organization.read` (`404` non-member, `403` denied), and active installation (`409` missing/revoked). Accepts optional `cursor` (1–512 chars). Returns `503` when no catalog provider is configured at runtime, or validated `CatalogPage` when a provider is injected in tests. |
| POST | `/api/analyze` | Stateless bounded static inspection (256 KiB cap) for `package.json`, `requirements.txt`, or `Dockerfile`. Rejects extra fields, non-finite numbers (`NaN`/`Infinity`), unsupported managers, missing start scripts, and invalid ports with `422`. Returns framework, runtime, port, Dockerfile hint, notes, capacity baseline, and optional INR cost estimate. Never executes source code. |
| GET | `/api/v1/organizations/{organization_id}/projects` | Requires session (`401`) and `organization.read` (`404` non-member). Returns organization-scoped projects ordered by `created_at, slug`. |
| POST | `/api/v1/organizations/{organization_id}/projects` | Requires `Origin`, session, `X-CSRF-Token`, and `project.manage` (`admin`/`owner`). Creates a project (`slug`, bounded `config` string map) with `201`, rejects duplicate slugs with `409`, and records `project.created` audit event. |
| PATCH | `/api/v1/organizations/{organization_id}/projects/{project_id}` | Same auth and `project.manage` check. Rejects empty updates (`422`), foreign project IDs (`404`), archived projects (`409`), and duplicate slugs (`409`). Records `project.updated`. |
| POST | `/api/v1/organizations/{organization_id}/projects/{project_id}/archive` | Same auth and `project.manage` check. Sets `archived_at` once (`200`), returns `409` if already archived, and records `project.archived`. |
| GET | `/api/auth/catalog/{organization_id}/repositories/{repository_id}/branches` | Same auth/installation gate as catalog (`401`/`404`/`403`/`409`/`503`). Validates positive `BIGINT` repository ID and returns `CatalogBranchesPage` when `branches_provider` is injected in tests. |
| GET / POST | `/api/v1/organizations/{organization_id}/projects/{project_id}/environments` | List (`organization.read`) or create (`project.manage`, Origin/CSRF) `production` (one per project, non-expiring) or `preview` (optional future `expires_at`) environments. Archived projects return `409`. |
| GET / POST | `.../environments/{environment_id}/deployments` | List (`organization.read`, `limit` 1–50) or queue local rehearsal deployments (`preview.deploy` for preview, `production.promote` for production). Idempotent on `(environment_id, request_key)` (`201` first, `200` replay). Rejects archived projects and expired previews with `409`. |
| POST | `.../deployments/{deployment_id}/cancel` | Cancels non-terminal deployment (`preview.deploy` / `production.promote`); returns `409` if already finished. Records `ReleaseEvent` and audit event. |
| POST | `.../deployments/{deployment_id}/rollback` | Creates a new queued rollback deployment referencing a `successful` deployment with a verified `image_digest` (`409` otherwise). Idempotent on `request_key`. |
| GET | `.../deployments/{deployment_id}/events` | Lists scoped `ReleaseEvent` entries (`organization.read`). |
| GET / PUT / DELETE | `.../environments/{environment_id}/variables[/{name}]` | Encrypted environment secrets (`project.manage`, Origin/CSRF on mutations). AES-GCM with AAD bound to `organization_id:environment_id:name`. Fails closed with `503` without `VARIABLE_KEY`. Plaintext is never returned, logged, or audited. |
| POST | `/api/auth/catalog/{organization_id}/analyze` | Requires session (`401`), `organization.read` (`404`/`403`), and active installation (`409`). Fetches allowlisted manifest (`package.json`, `requirements.txt`, `Dockerfile`, max 32 KiB) via installation-scoped GitHub App client (`503` if unconfigured) and returns the static `Plan`. |
| PUT | `/api/v1/organizations/{organization_id}/projects/{project_id}/repository` | Requires `Origin`, session, `X-CSRF-Token`, `project.manage`, non-archived project (`409`), and active installation (`409`). Stores `github_repository_id`, `github_repository_full_name`, and `github_default_branch` in `Project.config` and audits `project.repository_bound`. |
| POST | `/api/v1/organizations/{organization_id}/projects/{project_id}/builds/validate` | Requires `Origin`, session, `X-CSRF-Token`, and `preview.deploy`. Rejects absent or foreign projects with 404 and archived projects with 409. Runs static Dockerfile checks without executing Docker. |
| GET | `/api/v1/organizations/{organization_id}/summary` | Requires session and `organization.read`. Returns active/archived project counts, environment counts, expired preview count, deployment counts by status, and `github_connected` boolean. |
| GET | `/api/v1/organizations/{organization_id}/notifications` | Requires session and `organization.read`. Returns deduplicated terminal deployment notifications (`successful`, `failed`, `cancelled`). |
| GET | `/api/v1/organizations/{organization_id}/audit` | Requires session and `project.manage`. Returns organization-scoped `AuditEvent` history (secrets/plaintext excluded). |
| POST | `/api/v1/organizations/{organization_id}/previews/cleanup` | Requires `Origin`, session, `X-CSRF-Token`, and `project.manage`. Identifies expired preview environments and records `previews.cleanup_checked`. |
| POST | `/api/v1/recommend` | Stateless deterministic capacity and cost recommendation (`static`, `api`, `ssr`, `worker`, `custom`, optional CPU/memory utilization, INR budget warnings). |
