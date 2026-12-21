"""Exercise the phase 4 to 5 upgrade on a disposable database only."""

from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from cloudpilot.config import Settings
from cloudpilot.database import make_engine


def verify() -> None:
    settings = Settings()
    if settings.postgres_host != "test-db":
        raise RuntimeError("Use the Compose test profile")
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "5f1341bc7f82")
    engine = make_engine(settings)
    user_id = uuid4()
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO users(id,email,display_name)
            VALUES (:id,'existing@example.org','Existing')"""),
            {"id": user_id},
        )
    command.upgrade(cfg, "d4529a3d1101")
    with engine.connect() as conn:
        role = conn.execute(
            text("""SELECT m.role FROM organizations o JOIN memberships m
          ON m.organization_id=o.id AND m.user_id=o.personal_owner_id
          WHERE o.personal_owner_id=:id"""),
            {"id": user_id},
        ).scalar_one()
        assert role == "owner"
    command.downgrade(cfg, "5f1341bc7f82")
    with engine.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM organizations")) == 0
        assert conn.scalar(text("SELECT count(*) FROM users WHERE id=:id"), {"id": user_id}) == 1
    engine.dispose()
    command.downgrade(cfg, "base")
    print("Existing user backfill and downgrade passed")


if __name__ == "__main__":
    verify()
