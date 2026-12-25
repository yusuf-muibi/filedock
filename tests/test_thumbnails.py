import io

import pytest
from PIL import Image

from app import storage, thumbnails
from tests.conftest import picture


def get(client, item, auth, size=None):
    return client.get(f"/files/{item['id']}/content", params={"size": size} if size else {},
                      headers=auth)


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "GIF", "WEBP"])
def test_images_get_three_thumbnails(client, ada, run_jobs, kind):
    item = ada.upload("pic", picture(kind=kind)).json()
    assert item["thumbnails"] == "pending"
    assert get(client, item, ada.auth, 100).status_code == 409
    run_jobs()
    for size in storage.THUMBNAIL_SIZES:
        reply = get(client, item, ada.auth, size)
        assert reply.headers["content-type"] == "image/webp"
        assert Image.open(io.BytesIO(reply.content)).size == (size, size // 2)


def test_small_images_are_not_stretched(client, ada, run_jobs):
    item = ada.upload("pic", picture(50, 20)).json()
    run_jobs()
    assert Image.open(io.BytesIO(get(client, item, ada.auth, 500).content)).size == (50, 20)


def test_private_thumbnails_are_private_too(client, ada, bob, run_jobs):
    item = ada.upload("pic", picture()).json()
    run_jobs()
    assert get(client, item, bob.auth, 100).status_code == 404


def test_text_has_no_thumbnails(client, ada):
    item = ada.upload().json()
    assert item["thumbnails"] == "none"
    assert get(client, item, ada.auth, 100).status_code == 404


def test_a_broken_image_fails_but_still_downloads(client, ada, run_jobs):
    data = picture()[:60]
    item = ada.upload("pic", data).json()
    run_jobs()
    assert client.get(f"/items/{item['id']}", headers=ada.auth).json()["thumbnails"] == "failed"
    assert get(client, item, ada.auth).content == data


def test_images_with_too_many_pixels_are_refused(client, ada, run_jobs, monkeypatch):
    monkeypatch.setattr(thumbnails, "MAX_PIXELS", 1000)
    item = ada.upload("pic", picture()).json()
    run_jobs()
    assert client.get(f"/items/{item['id']}", headers=ada.auth).json()["thumbnails"] == "failed"


def test_deleting_before_the_job_runs_leaves_nothing(client, ada, run_jobs):
    item = ada.upload("pic", picture()).json()
    client.delete(f"/items/{item['id']}", headers=ada.auth)
    run_jobs()
    assert not storage.original_path(item["id"]).parent.exists()


def test_deleting_while_the_job_runs_leaves_nothing(client, ada, run_jobs, monkeypatch):
    item = ada.upload("pic", picture()).json()
    real = thumbnails._write

    def write_then_delete(item_id):
        client.delete(f"/items/{item['id']}", headers=ada.auth)
        folder = storage.original_path(item_id).parent
        folder.mkdir()
        storage.original_path(item_id).write_bytes(picture())
        real(item_id)

    monkeypatch.setattr(thumbnails, "_write", write_then_delete)
    run_jobs()
    assert not storage.original_path(item["id"]).parent.exists()


def test_upload_survives_a_queue_failure(client, ada, monkeypatch):
    def broken(*args):
        raise ConnectionError
    monkeypatch.setattr(thumbnails, "enqueue", broken)
    reply = ada.upload("pic", picture())
    assert (reply.status_code, reply.json()["thumbnails"]) == (201, "failed")
