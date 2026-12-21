"""Advance local simulations without fetching source or producing images."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from cloudpilot.models import Deployment, Environment, Project, ReleaseEvent

NEXT = {
    "queued": "analyzing",
    "analyzing": "building",
    "building": "scanning",
    "scanning": "pushing",
    "pushing": "deploying",
    "deploying": "verifying",
    "verifying": "successful",
}


def advance_rehearsals(db: Session) -> int:
    """Caller commits each batch together with its release events."""
    rows = db.execute(
        select(Deployment, Environment, Project)
        .join(Environment, Deployment.environment_id == Environment.id)
        .join(Project, Environment.project_id == Project.id)
        .where(Deployment.rehearsal.is_(True), Deployment.status.in_(tuple(NEXT)))
        .order_by(Deployment.created_at, Deployment.id)
        .limit(50)
        .with_for_update(of=Deployment, skip_locked=True)
    ).all()
    now = datetime.now(UTC)
    for job, env, project in rows:
        stage = NEXT[job.status]
        reason = ""
        if project.archived_at:
            reason = "project archived"
        elif env.expires_at and env.expires_at.replace(tzinfo=UTC) <= now:
            reason = "environment expired"
        elif job.operation == "rollback":
            source = db.get(Deployment, job.source_id) if job.source_id else None
            if not (
                source
                and source.rehearsal
                and source.environment_id == env.id
                and source.status == "successful"
                and source.image_digest
                and source.image_digest == job.image_digest
            ):
                reason = "invalid rehearsal source"
            elif job.status == "queued":
                stage = "deploying"
        if reason:
            stage = "failed"
        job.status = stage
        if stage in {"successful", "failed"}:
            job.finished_at = now
        if stage == "successful" and job.operation != "rollback":
            # Deliberately invalid as an OCI digest.
            job.image_digest = f"rehearsal:{job.id}"
        message = f"Local simulation: {stage}" + (f" ({reason})" if reason else "")
        db.add(ReleaseEvent(deployment_id=job.id, message=message))
    return len(rows)
