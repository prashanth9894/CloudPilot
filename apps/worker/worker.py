import os
from functools import cache
from uuid import UUID

from celery import Celery
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from cloudpilot.config import Settings
from cloudpilot.database import make_engine
from cloudpilot.rehearsal import advance_rehearsals

app = Celery("cloudpilot", broker=os.environ["REDIS_URL"])
app.conf.update(
    beat_schedule={
        "local-rehearsals": {
            "task": "cloudpilot.advance_rehearsals",
            "schedule": 3.0,
            "options": {"expires": 3},
        }
    },
    accept_content=["json"],
    task_serializer="json",
    task_ignore_result=True,
    task_time_limit=60,
    task_soft_time_limit=50,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
)


@cache
def worker_engine() -> Engine:
    return make_engine(Settings())


def advance_batch() -> int:
    with Session(worker_engine()) as db, db.begin():
        return advance_rehearsals(db)


def rehearse_deployment(
    deployment_id: str, environment_id: str, request_key: str
) -> dict[str, str]:
    """Validate and trace a local rehearsal job without executing repository code."""
    dep = str(UUID(deployment_id))
    env = str(UUID(environment_id))
    req = str(UUID(request_key))
    return {
        "deployment_id": dep,
        "environment_id": env,
        "request_key": req,
        "status": "rehearsed",
    }


app.task(name="cloudpilot.advance_rehearsals")(advance_batch)
app.task(name="cloudpilot.rehearse_deployment", ignore_result=True)(rehearse_deployment)
