# Public readiness roadmap

CloudPilot is an unreleased local preview. This roadmap describes gates, not promises or release dates. See the [engineering roadmap](roadmap.md) and [verification history](PROJECT_STATUS.md).

| Milestone | Acceptance evidence |
| --- | --- |
| Community readiness | Accurate README, contribution and reporting guides, maintainer-approved license |
| Provider verification | Live authorized GitHub import and Google consent verified with test accounts |
| Build isolation | Disposable customer build sandbox, resource limits, scan and digest evidence |
| Release orchestration | Verified health, promotion, rollback and recovery with real isolated workloads |
| Cloud pilot | Explicitly approved AWS plan, IAM, quotas, cost controls and teardown |
| Production readiness | Security, load, accessibility, recovery and support gates reviewed |

## CI review

Existing CI defines secret scanning, dependency audits, lint, type checks, unit tests, migration checks, Compose readiness and browser tests. This is a configuration review, not a fresh successful run. Before release, verify action commit-SHA and image digest pinning, pin audit tooling, review untrusted PR execution and runner isolation, require passing checks through branch protection, and assess dependency update automation. Validate changes in a dedicated CI PR; do not invent pins or enable deployment here.

## Licensing decision

Apache-2.0 is a candidate because it includes an explicit patent grant and permits commercial use; MIT is a simpler alternative. Review ownership, third-party dependencies and notices before choosing. No license is granted by this recommendation.
