"""Run with: python -m app.worker"""
import logging

from rq import Worker
from rq.serializers import JSONSerializer

from app.db import get_redis
from app.thumbnails import QUEUE

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    Worker([QUEUE], connection=get_redis(), serializer=JSONSerializer).work()
