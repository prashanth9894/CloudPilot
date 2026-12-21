from typing import Literal

from pydantic import BaseModel
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import Engine, select
from sqlalchemy.exc import SQLAlchemyError

from cloudpilot.models import Deployment


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    postgres: bool
    redis: bool


class DependencyChecks:
    def __init__(self, engine: Engine, redis: Redis) -> None:
        self.engine = engine
        self.redis = redis

    def check(self) -> Readiness:
        try:
            with self.engine.connect() as conn:
                conn.execute(select(Deployment.id).limit(0))
            database_ok = True
        except SQLAlchemyError:
            database_ok = False
        try:
            redis_ok = bool(self.redis.ping())
        except RedisError:
            redis_ok = False
        return Readiness(
            status="ready" if database_ok and redis_ok else "unavailable",
            postgres=database_ok,
            redis=redis_ok,
        )
