from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from redis import Redis
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from app import config


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine():
    return create_engine(config.database_url(), pool_pre_ping=True, hide_parameters=True)


@lru_cache
def get_redis():
    return Redis.from_url(config.redis_url(), socket_connect_timeout=3)


def get_session():
    with Session(get_engine()) as session:
        yield session


Db = Annotated[Session, Depends(get_session)]
Cache = Annotated[Redis, Depends(get_redis)]
