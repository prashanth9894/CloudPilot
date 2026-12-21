# Threat model and security gates

Local assets are the ignored database password, control-plane schema, browser environment and dependency locks. Optional sign-in adds application sessions and Google credentials. Future assets include repository contents, provider grants, customer secrets, images, deployment authority and logs. Treat the browser, webhooks, repositories and workloads as untrusted.

| Boundary and hazard | Current mitigation | Required before real use |
| --- | --- | --- |
| Public edge, forged identity or abusive traffic | Loopback ports, browser-bound state, origin and CSRF checks, Redis counters and revocation tests | HTTPS edge, per-client throttling, live OIDC consent tests and redacted access logs |
| Data access across organizations | Organization access checks current membership. Session and identity mutations are user-scoped. | Deny by default, authorize every query and action, test all roles and tenant pairs |
| Forged or replayed GitHub deliveries | No webhook receiver | Verify raw body signature, installation binding and unique delivery ID before processing |
| Arbitrary repository code or secret leakage | No execution or socket mounts | Isolated ephemeral BuildKit sandbox, separate credentials, limited network, time, memory, storage and CPU, scan images and redact logs |
| Broker manipulation or repeated jobs | Private Compose network, JSON messages, no customer tasks | Authenticated encrypted transport, restricted broker permissions, idempotent claims and bounded retries |
| Database compromise or migration loss | Generated local credential, private network, test schema separate, explicit downgrade guard | Separate non-superuser application and migration roles, encrypted backups, restoration tests and reviewed rollout |
| Supply chain or accidental disclosure | Locked dependencies, ignored env, scoped build contexts, audit commands, secret scans | Pin approved images and actions by digest, provenance, artifact signing and periodic patch review |
| Unbounded cloud spend | No AWS configuration or AWS client | Approval record, quotas, time limits, budget alerts and verified cleanup |
| Logging and audit integrity | JSON request summaries omit raw paths, queries and bodies | Access-controlled audit stream, secret rotation, retention and incident response tests |

The local database bootstrap user has administrative privileges and Redis uses a trusted local network. Do not expose this Compose setup to customers. Local API docs and dependency details must be restricted at the production edge. Record and triage findings before enabling each integration.
