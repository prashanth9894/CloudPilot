FROM python:3.12-slim AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
WORKDIR /srv/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim AS runtime
WORKDIR /srv/api
ENV PATH="/srv/api/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 pilot
COPY --from=dependencies /srv/api/.venv .venv
COPY apps/api/cloudpilot cloudpilot
COPY apps/api/alembic.ini .
COPY apps/api/migrations migrations
COPY apps/worker /srv/worker
USER pilot
CMD ["uvicorn", "cloudpilot.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM dependencies AS test-deps
RUN uv sync --locked --no-install-project
FROM runtime AS tests
COPY --from=test-deps /srv/api/.venv .venv
COPY apps/api/tests tests
COPY apps/api/pyproject.toml ./
CMD ["python", "-m", "pytest"]
