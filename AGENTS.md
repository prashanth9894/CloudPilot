# Working on CloudPilot

Read README.md, docs/PROJECT_STATUS.md, docs/requirements/PRD.md and the applicable design and decision records first. Inspect Git status. Preserve unrelated work. Work in this monorepo and use Windows PowerShell commands. Explain the intended change, develop incrementally, run checks, resolve failures and report any unverified behavior.

- Keep the control plane a modular monolith. Validate inputs at boundaries, inject services and keep handlers thin. Use Alembic for every database change. Test forward and reverse migrations on an isolated disposable database.
- Enforce membership and resource ownership server-side. Never substitute a demonstration identity for authentication. Keep public examples read-only, labeled and separate from customer data.
- Never commit credentials, expose secrets in logs, mount a Docker socket into workloads or execute repository code in the API or queue worker. Builds belong in isolated, disposable builders.
- Default to local Compose. Obtain explicit approval before provisioning AWS, deploying externally, buying domains or subscriptions or incurring costs. No real credentials are needed for the foundation.
- Maintain strict TypeScript and typed Python 3.12. Use lockfiles. Follow docs/development/testing.md. Cover loading, failure, keyboard use and small screens when changing UI.
- Update relevant requirements, diagrams, decisions, tests, CHANGELOG.md and docs/PROJECT_STATUS.md with actual results, unresolved items and the exact next task at every milestone. Record evidence before marking anything done. Never invent results.
