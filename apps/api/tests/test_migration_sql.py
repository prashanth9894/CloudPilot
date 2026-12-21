from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config


def test_downgrade_renders_offline_sql(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "offline-test")
    api = Path(__file__).resolve().parents[1]
    output = StringIO()
    config = Config(str(api / "alembic.ini"), output_buffer=output)
    config.set_main_option("script_location", str(api / "migrations"))
    command.downgrade(config, "856625fd7347:d4529a3d1101", sql=True)
    sql = output.getvalue()
    assert "ALTER TABLE deployments DROP COLUMN source_id" in sql
    assert "DROP TABLE github_installations" in sql
    assert "ALTER TABLE deployments DROP COLUMN rehearsal" in sql
