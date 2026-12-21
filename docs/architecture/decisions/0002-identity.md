# ADR 0002 · Server-owned identity

Accepted for local development on 2026-12-21.

CloudPilot controls session lifetime and revocation in PostgreSQL. Google verifies identity through the authorization-code flow. The canonical issuer and provider subject identify the account. An email match cannot authorize linking. A fresh, explicit link request binds the challenge to its initiating session.

Use a same-origin web gateway with a small route allowlist. Keep client secrets in the API process. Store only digests of session handles, state and PKCE verifiers. Serialize active session updates with row locks. Audit completed mutations in the same transaction. Failed callbacks record a generic failure without provider payloads.

The cost is a database lookup per protected request, plus Redis availability for rate-limited operations. Membership is resolved from the database on each organization access check. Team lifecycle and object-specific permissions must build on that check. Keep example data completely separate.

Real provider settings, TLS termination, access log redaction, trusted client addressing and production retention policy are still required before public rollout.
