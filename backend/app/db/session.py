from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


def make_session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = create_engine(
        settings.database_url, pool_pre_ping=True, connect_args={"connect_timeout": 3}
    )
    return sessionmaker(engine, expire_on_commit=False)
