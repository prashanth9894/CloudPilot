# Account management and Google sign-in

The local preview starts without external credentials. Open [Account](http://127.0.0.1:3100/account) to see configuration status. The public dashboard never represents an authenticated workspace.

## Optional provider setup

Live Google consent has not been tested. Use this checklist only for an authorized integration test.

1. Use a Google OAuth Web client with the exact redirect URI `http://127.0.0.1:3100/api/auth/callback` for the default Compose origin. If the web address changes, set WEB_ORIGIN to the same origin without a trailing slash and update the redirect URI. Do not mix localhost and 127.0.0.1.
2. Populate GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the ignored root `.env` only. Never paste secrets into source, screenshots or chat. Only the API container receives these settings. Use `docker compose up -d --wait` after changes. Use the built web server for consent tests to avoid development URL logging.
3. Use a browser supporting Secure host cookies on loopback or an approved HTTPS test origin. Never weaken cookie attributes to troubleshoot. Visit Account and continue with a permitted Google test user. Confirm the return to Account, verified email, profile updates, logout and the effect of revoking a second browser.
4. Verify explicit linking with a second Google identity, then disconnect that identity and confirm its sessions disappear. Disconnect removes local access and does not revoke consent in Google. Remove test credentials from the environment after testing and recreate the API service. Disabling the provider stops new sign-ins but does not revoke existing CloudPilot sessions.

## Implemented flow

```mermaid
sequenceDiagram
  actor U as Browser
  participant W as Same-origin web gateway
  participant A as Identity service
  participant P as PostgreSQL
  participant G as Google OIDC
  U->>W: Start sign-in
  W->>A: Begin authorization
  A->>P: Bind one-time state, nonce and PKCE to browser
  A-->>U: Redirect to provider
  U->>G: Consent
  G-->>U: Callback with code and state
  U->>W: Forward callback
  W->>A: Verify browser binding and consume state
  A->>G: Exchange code using verifier
  G-->>A: Identity response
  A->>A: Validate issuer, audience, signature, expiry and nonce
  A->>P: Resolve issuer and subject, rotate session, audit
  A-->>W: Opaque session cookie
  W-->>U: Redirect to validated internal destination
```

- The API uses [Google authentication](https://google-auth.readthedocs.io/en/latest/reference/google.oauth2.id_token.html) for server-side ID token verification and follows the [Google OIDC flow](https://developers.google.com/identity/openid-connect/openid-connect). Fail closed on missing configuration, stale responses, mismatched audience, unverified email or unknown state. Match the provider subject. Never merge accounts by email alone.
- Use a host-only Secure, HttpOnly, SameSite=Lax cookie with Path=/ over HTTPS. Keep only the digest of a random opaque handle server-side. Enforce idle and absolute expiry, rotate on authentication and privilege changes, and revoke server-side on logout.
- Require a session-bound CSRF token and origin verification on state changes. Rate limit callbacks and sensitive actions. Avoid credentials or authorization codes in error text and logs.
- Require fresh authentication and explicit intent to link or disconnect. Preserve a valid sign-in method. A GitHub App installation grants repository access to an organization independently of individual login.
- Check membership and ownership on the server for each resource. Current defaults grant read access to viewers, preview changes to developers, project administration and production promotion to admins, and ownership transfers to owners. These are permission names. Organization owners control role changes, removal and ownership transfers. Admins can invite viewers and developers. Deployment actions are pending. Deny unlisted actions. Prevent removal of the final owner in a transaction.
- Test replay, wrong browser, revocation, expiry, provider failure, CSRF, role changes and tenant isolation using deterministic test doubles only inside tests. Real consent testing needs a separately configured provider.

## Local policy and remaining gates

- A state and PKCE verifier expire after ten minutes. Only their digests are persisted alongside the nonce. Consume them in one PostgreSQL DELETE RETURNING statement and commit before provider calls.
- A CloudPilot session lasts at most seven days with one hour of inactivity. Identity link changes require a session created in the previous five minutes. The identity behind the active session cannot be disconnected. Google access and ID tokens are not persisted.
- Session and challenge cookies use the __Host- prefix. Authenticated writes use a CSRF value derived from the opaque handle. Review the [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) and [CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) during deployment design.
- Local fixed-minute counters permit 60 sign-in or linking starts and 120 callbacks across the instance, plus 30 authenticated writes per user. Redis failures reject these operations. Shared limits need per-client controls and capacity testing before public exposure.
- Signed-in display data comes from the application. The stored email is a snapshot. Reconcile verified address changes, define session and audit retention, validate the real provider flow and rehearse revocation before enrolling customers.
