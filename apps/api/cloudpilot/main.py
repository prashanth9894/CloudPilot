import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import monotonic
from typing import Annotated, cast
from uuid import uuid4

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from cloudpilot.analyzer import router as analyzer_router
from cloudpilot.auth.access import router as access_router
from cloudpilot.auth.routes import router as auth_router
from cloudpilot.builds import router as builds_router
from cloudpilot.config import Settings
from cloudpilot.database import make_engine
from cloudpilot.deployments import router as deployments_router
from cloudpilot.github_catalog import router as github_catalog_router
from cloudpilot.github_oauth import router as github_oauth_router
from cloudpilot.github_webhook import router as github_webhook_router
from cloudpilot.health import DependencyChecks, Health, Readiness
from cloudpilot.operations import router as operations_router
from cloudpilot.projects import router as projects_router
from cloudpilot.recommendations import router as recommendations_router
from cloudpilot.variables import router as variables_router

logger = logging.getLogger("cloudpilot")
logger.setLevel(logging.INFO)
logger.addHandler(logging.StreamHandler())
logger.propagate = False


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = make_engine(settings)
    client = Redis.from_url(
        settings.redis_url,
        socket_timeout=1,
        socket_connect_timeout=1,
        retry=Retry(NoBackoff(), 0),
    )
    app.state.settings = settings
    app.state.redis = client
    app.state.engine = engine
    app.state.checks = DependencyChecks(engine, client)
    try:
        yield
    finally:
        client.close()
        engine.dispose()


app = FastAPI(title="CloudPilot API", version="0.3.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(access_router)
app.include_router(github_webhook_router)
app.include_router(github_catalog_router)
app.include_router(github_oauth_router)
app.include_router(analyzer_router)
app.include_router(projects_router)
app.include_router(deployments_router)
app.include_router(variables_router)
app.include_router(builds_router)
app.include_router(operations_router)
app.include_router(recommendations_router)


@app.middleware("http")
async def request_log(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request_id = uuid4().hex
    request.state.request_id = request_id
    start = monotonic()
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.error(json.dumps({"request_id": request_id, "error": type(exc).__name__}))
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    logger.info(
        json.dumps(
            {
                "request_id": request_id,
                "method": request.method,
                "route": getattr(request.scope.get("route"), "path", "unknown"),
                "status": response.status_code,
                "duration_ms": round((monotonic() - start) * 1000, 1),
            }
        )
    )
    return response


def get_checks(request: Request) -> DependencyChecks:
    return cast(DependencyChecks, request.app.state.checks)


@app.get("/health", tags=["Operations"])
def health() -> Health:
    return Health()


@app.get("/ready", tags=["Operations"], responses={503: {"model": Readiness}})
def readiness(
    response: Response, checks: Annotated[DependencyChecks, Depends(get_checks)]
) -> Readiness:
    report = checks.check()
    if report.status != "ready":
        response.status_code = 503
    return report
