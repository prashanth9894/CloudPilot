# Windows installation and local development

## Prerequisites

Install [Git for Windows](https://git-scm.com/download/win) and [Docker Desktop](https://www.docker.com/products/docker-desktop/). Enable virtualization and the Linux container engine. Start Docker Desktop and wait for the engine. Only developer tools outside containers need Node.js 22.13+ with npm, Python 3.12 and uv. Use the Node 22 line for parity with CI. No host PostgreSQL, Redis, standalone Ubuntu distribution, AWS CLI or Terraform is necessary.

```powershell
Set-Location -LiteralPath 'C:\Users\prashanth N\Downloads\CloudPilot'
git --version
docker version
docker compose version
docker info --format '{{.OSType}}'
node --version
npm.cmd --version
python --version
uv python list --only-installed
```

If the default Python differs, install the managed interpreter with `uv python install 3.12 --no-bin`. The API project pins 3.12. Use `npm.cmd` and `npx.cmd` to avoid unsigned PowerShell npm wrappers.

## Start and verify

Read `scripts/setup.ps1` before running it. The process-scoped execution policy below does not change the machine policy. The script writes an ignored local `.env` with a random password once and preserves an existing file. Never use production secrets. Docker images initially download from public registries.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps -a
Invoke-RestMethod http://127.0.0.1:8100/health
Invoke-RestMethod http://127.0.0.1:8100/ready
Invoke-RestMethod http://127.0.0.1:3100/api/ready
docker compose exec -T worker celery -A worker:app inspect ping
```

Expect five healthy services and a migration container that exited with code 0. The optional test database appears after running integration tests. Open [CloudPilot](http://127.0.0.1:3100) or [API docs](http://127.0.0.1:8100/docs). The dashboard accepts Ctrl+K for navigation. Google sign-in is optional and disabled by default. See the [account setup guide](../security/authentication.md).

## Iterate

```powershell
docker compose up -d --build --wait
docker compose logs --tail 60 api worker migrate web
docker compose exec -T api alembic current
docker compose exec -T api alembic check
docker compose --profile test down
```

Use the first command after code changes. The last stops the stack and preserves named volumes. Avoid removing those volumes unless deliberate data destruction has been authorized. Hot reload for web development is optional. Leave Compose running, open `apps/web`, run `npm.cmd ci` and `npm.cmd run dev -- --hostname 127.0.0.1 --port 3101`. The host Next server defaults to port 8100 for API access. Set `$env:API_ORIGIN` to the full API origin if customized.

## Troubleshooting

- If a port is in use, edit WEB_PORT or API_PORT in `.env`. Internal service ports stay fixed. Update local URLs and `$env:E2E_BASE_URL` for browser testing.
- If the engine is unavailable, check Linux container mode and Docker Desktop status. Check Docker's configured backend before troubleshooting an unrelated WSL distribution.
- If the migration fails, review `docker compose logs migrate db`. The password must match the one used when the volume was created. Changing `.env` alone cannot rotate a persisted PostgreSQL account.
- If readiness fails, inspect `docker compose ps -a` and service logs. Never paste raw environment configuration into an issue. Use `config --quiet` to avoid displaying secrets.
- For a clean test database, stop only `docker compose --profile test stop test-db` after the suite. Its in-memory data is disposable.

## Git ownership on this workstation

The sandbox created the empty repository under its own account. Windows Git may report dubious ownership in an interactive terminal. For this known local checkout only, verify the current directory and owner, then scope the exception to the individual Git command. This leaves global configuration unchanged.

```powershell
Get-Location
Get-Acl -LiteralPath .git | Select-Object Owner
git -c "safe.directory=C:/Users/prashanth N/Downloads/CloudPilot" status --short --branch
```

Use the same command prefix for other Git operations in this checkout if needed. Never trust arbitrary repositories or wildcard paths.
