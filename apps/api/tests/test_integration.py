import os
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cloudpilot.main import app
from cloudpilot.models import (
    Deployment,
    Environment,
    Membership,
    Organization,
    Project,
    ReleaseEvent,
    User,
)
from cloudpilot.rehearsal import advance_rehearsals

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.getenv("RUN_INTEGRATION") != "1", reason="use Compose test profile"),
]


def test_dependencies() -> None:
    with TestClient(app) as client:
        assert client.get("/ready").json() == {"status": "ready", "postgres": True, "redis": True}


def test_worker_contention_and_cancellation() -> None:
    with TestClient(app), Session(app.state.engine) as owner:
        org = Organization(name="Contention", slug=uuid.uuid4().hex)
        owner.add(org)
        owner.flush()
        project = Project(organization_id=org.id, slug="worker")
        owner.add(project)
        owner.flush()
        env = Environment(project_id=project.id, name="test", kind="preview")
        owner.add(env)
        owner.flush()
        jobs = [
            Deployment(environment_id=env.id, request_key=uuid.uuid4(), commit_sha=c * 40)
            for c in "ab"
        ]
        owner.add_all(jobs)
        owner.flush()
        ids = [job.id for job in jobs]
        owner.commit()
        try:
            with Session(app.state.engine) as first, Session(app.state.engine) as second:
                locked = owner.get_one(Deployment, ids[0], with_for_update=True)
                locked.status = "cancelled"
                locked.finished_at = datetime.now(UTC)
                owner.add(ReleaseEvent(deployment_id=locked.id, message="Cancelled"))
                owner.flush()
                # The first worker must skip the uncommitted cancellation.
                assert advance_rehearsals(first) == 1
                first.flush()
                assert advance_rehearsals(second) == 0
                owner.commit()
                first.commit()
                assert advance_rehearsals(second) == 1
                second.commit()
            assert [job.status for job in jobs] == ["cancelled", "building"]
            for job, expected in zip(
                jobs,
                [["Cancelled"], ["Local simulation: analyzing", "Local simulation: building"]],
                strict=True,
            ):
                assert (
                    list(
                        owner.scalars(
                            select(ReleaseEvent.message)
                            .where(ReleaseEvent.deployment_id == job.id)
                            .order_by(ReleaseEvent.created_at)
                        )
                    )
                    == expected
                )
        finally:
            owner.rollback()
            owner.execute(delete(ReleaseEvent).where(ReleaseEvent.deployment_id.in_(ids)))
            owner.execute(delete(Deployment).where(Deployment.id.in_(ids)))
            owner.delete(env)
            owner.flush()
            owner.delete(project)
            owner.flush()
            owner.delete(org)
            owner.commit()


def test_control_plane_constraints() -> None:
    with TestClient(app), Session(app.state.engine) as session:
        user = User(email="test@example.org", display_name="Tester")
        first = Organization(name="A", slug="a")
        second = Organization(name="B", slug="b")
        session.add_all([user, first, second])
        session.flush()
        project = Project(organization_id=first.id, slug="site")
        session.add_all(
            [
                project,
                Project(organization_id=second.id, slug="site"),
                Membership(organization_id=first.id, user_id=user.id, role="owner"),
            ]
        )
        session.flush()
        env = Environment(project_id=project.id, name="prod", kind="production")
        session.add(env)
        session.flush()
        key = uuid.uuid4()
        deployment = Deployment(environment_id=env.id, request_key=key, commit_sha="a" * 40)
        session.add(deployment)
        session.flush()
        assert deployment.status == "queued"
        # Run the PostgreSQL locking query and simulate an interrupted transaction.
        savepoint = session.begin_nested()
        assert advance_rehearsals(session) == 1
        session.flush()
        assert deployment.status == "analyzing"
        savepoint.rollback()
        assert deployment.status == "queued"
        for invalid in [
            Membership(organization_id=second.id, user_id=user.id, role="invalid"),
            Project(organization_id=first.id, slug="site"),
            Environment(project_id=project.id, name="other", kind="production"),
            Deployment(environment_id=env.id, request_key=key, commit_sha="b" * 40),
            Deployment(
                environment_id=env.id, request_key=uuid.uuid4(), commit_sha="c" * 40, status="bad"
            ),
            Project(organization_id=uuid.uuid4(), slug="orphan"),
        ]:
            with pytest.raises(IntegrityError), session.begin_nested():
                session.add(invalid)
                session.flush()
