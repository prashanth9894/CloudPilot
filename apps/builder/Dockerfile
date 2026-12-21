FROM python:3.12-slim AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv
WORKDIR /srv/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM docker:29-cli AS cli

FROM python:3.12-slim
COPY --from=cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
COPY --from=dependencies /srv/api/.venv /srv/api/.venv
ENV PATH="/srv/api/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10002 builder
WORKDIR /srv/builder
COPY apps/builder/builder.py ./builder.py
USER builder
CMD ["uvicorn", "builder:app", "--host", "0.0.0.0", "--port", "8090", "--no-access-log"]
