# GitHub App setup (optional, Phase 6)

## Repository import

Customers start at **Projects → Add new project**. They authorize the GitHub App and can choose or update its repository permissions in GitHub. After changing repository access, return to the wizard and select **Refresh access**. The app uses the signed-in user's installations and excludes suspended and unrelated grants. A user with no installation can choose repositories on GitHub without entering an installation ID in CloudPilot.

The platform operator registers `http://127.0.0.1:3100/api/auth/github/callback` as a GitHub App **callback URL** for the default local origin. Configure the App ID, private key, encryption key and the same app's `GITHUB_CLIENT_SECRET` in the ignored root `.env`. Client ID and the install link come from GitHub's authenticated app metadata. No separate OAuth App is needed. Recreate the API after changing settings. Keep the private key and secret out of chat, logs and frontend configuration.

The legacy project catalog is separate from personal repository import. Never use an installation number alone to authorize a connection. See [GitHub's setup guidance](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/about-the-setup-url).

CloudPilot keeps repository authorization separate from Google sign-in. Until `GITHUB_APP_ID` and `GITHUB_PRIVATE_KEY` are configured, the catalog, branch, and repository-analysis endpoints fail closed with `503`. No live GitHub calls occur by default.

## Minimum permissions when creating a GitHub App

1. **Repository permissions (read-only):**
   - `Contents`: **Read-only** (for fetching `package.json`, `requirements.txt`, or `Dockerfile` snapshots).
   - `Metadata`: **Read-only** (required automatically by GitHub for repository and branch listing).
2. **Subscribe to events:**
   - `Installation` (so uninstalling/deleting revokes CloudPilot access via `POST /api/github/webhook`).
3. **Webhook secret:**
   - Generate a random secret and store it as `GITHUB_WEBHOOK_SECRET` in your ignored local `.env` (never commit it).
4. **Private key:**
   - Download the `.pem` private key and configure `GITHUB_APP_ID` and `GITHUB_PRIVATE_KEY` in `.env`.

## Security rules

- Never commit `.pem` files, webhook secrets, or installation tokens.
- Keep repository access scoped to explicitly selected repositories only.
- CloudPilot never executes repository code or mounts a Docker socket in the API or queue worker; future image builds belong in an isolated ephemeral BuildKit sandbox.
- For local webhook delivery testing against Compose, an approved HTTPS tunnel is required; obtain approval before exposing any local port externally.
