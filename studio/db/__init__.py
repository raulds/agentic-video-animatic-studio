from contextlib import contextmanager
from functools import cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from studio.config import settings


@cache
def _sessionmaker() -> sessionmaker[Session]:
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    return sessionmaker(engine, expire_on_commit=False)


@contextmanager
def session():
    """Uma transação: commit no fim, rollback se der erro."""
    with _sessionmaker()() as s, s.begin():
        yield s
