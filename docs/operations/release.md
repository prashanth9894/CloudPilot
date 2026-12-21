# Release and operations checklist

These are future release gates. Local success alone does not authorize deployment.

- [ ] Confirm scope, version, ownership, approvals, changelog, incident contacts and rollback criteria.
- [ ] Reproduce locked builds from a clean checkout. Verify CI, dependency advisories, secret and image scans, and release artifact provenance.
- [ ] Review identity, permissions, rate limits, secure configuration, audit retention, backup encryption and workload isolation.
- [ ] Verify database compatibility with the previous app, restore a backup and rehearse a forward fix. Never use the destructive bootstrap downgrade for recovery.
- [ ] Exercise critical journeys, keyboard access, small screens, tenant denials, performance thresholds, dependency outages, expired previews and cancellation.
- [ ] Confirm alerts for error rate, queue age, failed deployments and costs. Assign a responder and document escalation and recovery objectives.
- [ ] Obtain explicit deployment and spending approval. Review Terraform plan, IAM, budget, region, duration and cleanup ownership.
- [ ] Record previous image digests, release incrementally and verify health. On failure stop promotion, restore verified compatible artifacts, recheck health and record the outcome.
- [ ] Confirm resource cleanup, actual costs, unresolved issues and project status after any demonstration.

## Local incident triage

Check `docker compose ps -a`. Compare API liveness with readiness. If only readiness fails, inspect database and Redis health and migration exit status. If only the web probe fails, check API_ORIGIN and the internal Compose network. If jobs stall, inspect worker ping and logs separately. Correlate with X-Request-ID. Preserve volumes and sanitize any shared output.
