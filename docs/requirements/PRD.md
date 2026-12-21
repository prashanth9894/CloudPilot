# Product requirements

Local rehearsals must remain distinguishable from real releases. They must respect cancellation, expiry and project archival. Rollback must reuse a successful rehearsal from the same environment. Simulation success provides no evidence of a real build, scan or deployment.

An interrupted local rehearsal must resume from the last committed stage after worker restart. Each transition must appear once in the ordered event history. A cancelled rehearsal must remain cancelled.

## First experience

An anonymous visitor can read the product overview, follow a sample release and check local dependencies. The dashboard is a read-only example with no account privileges. There are no credential forms until real sign-in is available. The first authenticated release should take a developer from a permitted GitHub repository to a healthy preview and an explicitly promoted production release.

## User stories and acceptance criteria

The module IDs map to the [software specification](SRS.md). See [project status](../PROJECT_STATUS.md) for delivered work and outstanding live provider checks.

| ID | As a user, I want to… | Acceptance example |
| --- | --- | --- |
| 01 | assess CloudPilot before signing in | Landing page explains features and workflow. Documentation and dashboard links work on mobile and desktop. |
| 02 | sign in and control linked accounts | Google identity creates one account. I can edit my profile, disconnect a provider safely, sign out or revoke another session. |
| 03 | collaborate without exposing other workspaces | A new user gets a personal workspace. Invites to registered accounts appear in the recipient’s workspace inbox and expire in seven days. The last owner cannot be removed and a viewer cannot write. |
| 04 | diagnose deployment performance | Select a project and status, inspect a failed release and reset an empty result. Health distinguishes real checks from sample data. Eventually show utilization and authorized actions. |
| 05 | connect only selected repositories | GitHub App shows permitted private and public repos and branches. A duplicate signed delivery triggers one job. |
| 06 | configure a project once | Create and edit an owned project, set environment options and archive it. Archived projects reject new work. |
| 07 | review build assumptions | For Node.js, React, Next.js, Python, FastAPI and existing Dockerfiles, show detected settings and explicitly report unsupported inputs. |
| 08 | obtain a reproducible image | Review generated or validated instructions. Isolated build emits logs, scan result and immutable digest. Failed policy blocks promotion. |
| 09 | track and control deployment | Jobs expose progress, retries and cancellation. Timeout produces an actionable failure and redelivery cannot duplicate resources. |
| 10 | test changes safely | An expiring branch preview has its own URL and configuration. Production changes only after authorized manual promotion. |
| 11 | choose affordable capacity | Workload, CPU, memory, assumptions, cost and budget conflicts are explained without a paid AI service. |
| 12 | monitor a running app | Authorized users see build and runtime logs, CPU, memory, availability, duration and errors with timestamps and missing-data indicators. |
| 13 | recover a service | Choose an earlier verified digest for the same environment, confirm the action, verify health and retain history. |
| 14 | manage secrets | Authorized users can rotate a masked, encrypted environment secret. Plaintext never appears in reads, logs or audit records. |
| 15 | know who changed production | Success and failure notifications are deduplicated. Membership, security and deployment actions have an audit trail. |
| 16 | expand commercially later | Billing and plan enforcement stay outside the initial release. |

## Experience rules

Projects opens on a searchable list. Add new project guides the user through GitHub authorization, repository selection, then branch and build review. The customer never enters installation numbers, client IDs or secrets. Unavailable repositories, missing commits and stale reviews need actionable messages. A rehearsal must be labeled before submission. Empty project creation remains available separately.

Repository review must identify the exact commit used for analysis, file previews and downloads. When the branch moves after review, the wizard must require a fresh review before building. Only an active preview in the authorized workspace may receive a local build. The control plane must reject incomplete builder evidence.

Use original graphics and accessible, responsive controls. Show progress, failure, unavailable capabilities and empty data honestly. All visible actions must work. Confirm destructive mutations. Require authentication, server-side permissions and auditability before connecting real data.
