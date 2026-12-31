from alembic import context
from sqlalchemy import create_engine, pool

from api.settings import Settings
from memory.chat import Preference, Turn  # noqa: F401
from tools.chat_limits import AnalysisLease, ChatQuota  # noqa: F401
from tools.database import Base
from tools.documents import Document  # noqa: F401
from tools.model_experiment import ModelAssignment  # noqa: F401
from tools.overtime import Export, OvertimeResult  # noqa: F401
from tools.telemetry import TraceOutbox  # noqa: F401

url = Settings().database_dsn()

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
