# Delivery roadmap

Each phase requires implemented tests, recorded results, a security review and updated documentation. Later phases describe acceptance gates, not deployed functionality.

| Phase | Requires | Exit evidence |
| --- | --- | --- |
| 0 Planning | Product brief | Goals, scope, stories, costs, exclusions and acceptance criteria recorded |
| 1 Architecture | 0 | Process boundaries, ER diagram, lifecycle, threats and decisions reviewed |
| 2 Design | 0, 1 | Original brand, themes, responsive landing page, dashboard, navigation and reusable controls verified |
| 3 Local foundation | 1, 2 | Reproducible Compose startup, live checks, migrations, tests, CI definition and Windows instructions |
| 4 Identity | 3 | Google OIDC callback validated, session expiry, revocation, logout, CSRF, rate limits, profile and account-linking tests |
| 5 Teams | 4 | Personal workspace, owner/admin/developer/viewer matrix, invites and cross-tenant denial tests |
| 6 GitHub | 5 | Installation scope, repo and branch selection, signed webhook replay and removal tests |
| 7 Projects and analysis | 6 | Configuration and archive flows, static detection fixtures for all initial stacks and unsupported inputs |
| 8 Build pipeline | 7 | Reviewed Dockerfile generation, isolated BuildKit, resource limits, dependency policy and digest provenance |
| 9 Orchestration | 8 | Durable event history, retry, cancellation, reconciliation, streaming progress and fault tests with local adapters |
| 10 Environments | 9 | Isolated preview lifecycle, expiry, secret masking and rotation, manual production promotion |
| 11 Recommendations | 7, 10 | Explainable workload, CPU, memory and cost decisions tested on boundary fixtures |
| 12 Operations | 9–11 | Metrics, logs, notifications, audit events and rollback verified under failure with local adapters |
| 13 AWS integration | 12 and explicit approval | Reviewed Terraform plan, bounded Fargate demonstration, IAM and isolation checks, cost tracking and verified teardown |
| 14 Hardening | 13 | Load, accessibility, security and recovery evidence against agreed release thresholds |
| 15 Release | 14 and explicit approval | Checklist signed off, release and rollback rehearsed, support ownership confirmed |

Commercial plans, custom domains, parallel previews and customer-owned cloud accounts require separate planning.
