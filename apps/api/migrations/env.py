from alembic import context

from cloudpilot.config import Settings
from cloudpilot.database import make_engine
from cloudpilot.models import Base

settings = Settings()
options = {"target_metadata": Base.metadata, "compare_server_default": True}
if context.is_offline_mode():
    context.configure(url=settings.database_url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(settings)
    with engine.connect() as connection:
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
