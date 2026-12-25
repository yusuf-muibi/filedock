"""Tests use a real PostgreSQL and a real Redis, and empty both every time.

They only run when TEST_DATABASE_URL and TEST_REDIS_URL are set, so they can't
wipe a normal database by accident.
"""
import io
import os
from types import SimpleNamespace

import pytest

for test_name, name in (("TEST_DATABASE_URL", "DATABASE_URL"), ("TEST_REDIS_URL", "REDIS_URL")):
    if not os.environ.get(test_name):
        pytest.exit(f"Set {test_name} to a throwaway service first.", returncode=2)
    os.environ[name] = os.environ[test_name]

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from rq import SimpleWorker  # noqa: E402
from rq.serializers import JSONSerializer  # noqa: E402

from app.db import Base, get_engine, get_redis  # noqa: E402
from app.main import app  # noqa: E402
from app.thumbnails import QUEUE  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "files"))
    for name in ("MAX_UPLOAD_MB", "USER_QUOTA_MB", "TOKEN_HOURS"):
        monkeypatch.delenv(name, raising=False)
    get_redis().flushdb()
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def person(client):
    """Make a person with an account, and shortcuts for what they do."""
    def make(email="ada@example.com"):
        client.post("/users", json={"email": email, "password": PASSWORD})
        reply = client.post("/sessions", json={"email": email, "password": PASSWORD})
        auth = {"Authorization": f"Bearer {reply.json()['token']}"}

        def upload(name="note.txt", data=b"hello", **form):
            return client.post("/files", files={"file": (name, data)}, data=form, headers=auth)

        def folder(name="docs", parent_id=None):
            return client.post("/folders", json={"name": name, "parent_id": parent_id},
                               headers=auth)

        return SimpleNamespace(auth=auth, upload=upload, folder=folder)
    return make


@pytest.fixture
def ada(person):
    return person()


@pytest.fixture
def bob(person):
    return person("bob@example.com")


@pytest.fixture
def run_jobs():
    def run():
        worker = SimpleWorker([QUEUE], connection=get_redis(), serializer=JSONSerializer)
        worker.work(burst=True)
    return run


def picture(width=800, height=400, kind="PNG"):
    data = io.BytesIO()
    Image.new("RGB", (width, height), "teal").save(data, kind)
    return data.getvalue()
