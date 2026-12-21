# Business requirements

CloudPilot addresses the time and uncertainty involved in moving a small application from a Git branch to a verifiable release. The first audience is a student or independent developer. A second audience is a team that needs control over production changes and visibility across projects.

| Goal | Evidence to collect during an approved pilot |
| --- | --- |
| Reduce manual deployment work | Elapsed time from repository selection to verified URL, with operator interventions counted |
| Make change risk visible | Successful verified releases divided by finished non-cancelled attempts, grouped by stack and branch |
| Protect customer boundaries | No unauthorized reads or mutations in role and cross-organization tests |
| Recover from failed changes | Time from rollback request to successful health check of the previous digest |
| Help users control cost | Predicted and observed CPU, memory, uptime and costs for a representative workload |

The project owner approves scope, AWS use and release. Developers manage projects and previews. Workspace owners control access and production policy. Operators maintain the control plane and review audit events.

Local development must cost zero in cloud usage. INR 1,000 monthly for AWS testing and about INR 4,000 overall are planning targets, not enforced caps. Before integration, obtain explicit approval for the region, duration, estimated exposure and teardown plan. No domains, paid APIs, subscriptions or paid resources without approval. Billing, quotas, custom domains, multiple concurrent branch previews and customer-owned AWS accounts are later commercial work.
