import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import config, storage
from tests.conftest import picture


def saved_folders():
    root = config.storage_dir()
    return list(root.iterdir()) if root.exists() else []


def test_upload_and_download_give_the_same_bytes(client, ada):
    item = ada.upload("note.txt", "héllo".encode()).json()
    assert (item["name"], item["size"], item["content_type"]) == ("note.txt", 6, "text/plain")
    reply = client.get(f"/files/{item['id']}/content", headers=ada.auth)
    assert reply.content == "héllo".encode()
    assert reply.headers["content-disposition"].startswith("attachment")
    assert reply.headers["x-content-type-options"] == "nosniff"


def test_private_files_look_missing_to_everyone_else(client, ada, bob):
    url = f"/files/{ada.upload().json()['id']}/content"
    private = client.get(url, headers=bob.auth)
    missing = client.get(f"/files/{uuid.uuid4()}/content", headers=bob.auth)
    assert private.status_code == missing.status_code == client.get(url).status_code == 404
    assert private.json() == missing.json()


def test_public_files_open_without_a_login_until_made_private(client, ada):
    item_id = ada.upload(is_public="true").json()["id"]
    assert client.get(f"/files/{item_id}/content").content == b"hello"
    client.patch(f"/items/{item_id}", json={"is_public": False}, headers=ada.auth)
    assert client.get(f"/files/{item_id}/content").status_code == 404


def test_nobody_can_see_change_or_delete_another_persons_item(client, ada, bob):
    public = ada.upload(is_public="true").json()["id"]
    folder = ada.folder().json()["id"]
    for item_id in (public, folder):
        url = f"/items/{item_id}"
        assert client.get(url, headers=bob.auth).status_code == 404
        assert client.patch(url, json={"name": "x"}, headers=bob.auth).status_code == 404
        assert client.delete(url, headers=bob.auth).status_code == 404
    assert client.get("/items", params={"parent_id": folder}, headers=bob.auth).status_code == 404
    assert bob.upload(parent_id=folder).status_code == 422
    assert client.get("/items", headers=bob.auth).json()["items"] == []


def test_the_type_comes_from_the_bytes_not_the_name(ada):
    assert ada.upload("cat.png", b"<script>alert(1)</script>").json()["content_type"] == "text/plain"
    assert ada.upload("notes.txt", picture()).json()["content_type"] == "image/png"


@pytest.mark.parametrize("data", [b"\x7fELF\x02\x01\x01\x00", b"\xff\xfe\x00a", b"abc\x00"])
def test_unknown_types_are_refused(ada, data):
    assert ada.upload(data=data).status_code == 415
    assert saved_folders() == []


def test_text_split_across_a_read_boundary_is_still_text(ada):
    data = b"a" * (64 * 1024 - 1) + "é".encode()
    assert ada.upload(data=data).status_code == 201


@pytest.mark.parametrize("name", ["../../etc/passwd", "a\\b", "..", "x" * 256])
def test_dangerous_names_are_refused(ada, name):
    assert ada.folder(name).status_code == 422


def test_size_limits(ada, client, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    assert ada.upload(data=b"a" * (config.MB + 1)).status_code == 413
    assert ada.upload(data=b"a" * (2 * config.MB)).status_code == 413
    assert ada.upload(data=b"a" * config.MB).status_code == 201
    big = client.post("/users", content=b"{" + b" " * 70_000)
    assert big.status_code == 413


def test_a_body_without_a_length_is_refused(client, ada):
    reply = client.post("/files", content=iter([b"a", b"b"]), headers=ada.auth)
    assert reply.status_code == 411


def test_quota_holds_when_uploads_arrive_together(ada, monkeypatch):
    monkeypatch.setenv("USER_QUOTA_MB", "1")
    data = b"a" * (400 * 1024)
    with ThreadPoolExecutor(6) as pool:
        replies = list(pool.map(lambda n: ada.upload(f"{n}.txt", data).status_code, range(6)))
    assert sorted(replies) == [201, 201, 413, 413, 413, 413]
    assert len(saved_folders()) == 2


def test_names_are_unique_in_each_folder(ada, client):
    folder = ada.folder().json()["id"]
    assert ada.upload("a.txt").status_code == 201
    assert ada.upload("a.txt").status_code == 409  # the top level counts too
    assert ada.upload("a.txt", parent_id=folder).status_code == 201
    assert len(saved_folders()) == 2  # the refused upload left nothing behind


def test_lists_show_folders_first_and_page(ada, client):
    for name in ("b.txt", "a.txt"):
        ada.upload(name)
    ada.folder("z")
    first = client.get("/items", params={"limit": 2}, headers=ada.auth).json()
    assert [i["name"] for i in first["items"]] == ["z", "a.txt"]
    second = client.get("/items", params={"limit": 2, "offset": first["next_offset"]},
                        headers=ada.auth).json()
    assert [i["name"] for i in second["items"]] == ["b.txt"]
    assert second["next_offset"] is None


def test_rename_and_move_change_only_what_was_sent(ada, client):
    folder = ada.folder().json()["id"]
    item_id = ada.upload(is_public="true").json()["id"]
    url = f"/items/{item_id}"
    moved = client.patch(url, json={"parent_id": folder}, headers=ada.auth).json()
    assert (moved["parent_id"], moved["name"], moved["is_public"]) == (folder, "note.txt", True)
    back = client.patch(url, json={"parent_id": None, "name": "new.txt"}, headers=ada.auth).json()
    assert (back["parent_id"], back["name"]) == (None, "new.txt")


def test_a_folder_cannot_go_inside_itself(ada, client):
    top = ada.folder("top").json()["id"]
    low = ada.folder("low", ada.folder("mid", top).json()["id"]).json()["id"]
    for target in (top, low):
        reply = client.patch(f"/items/{top}", json={"parent_id": target}, headers=ada.auth)
        assert reply.status_code == 422


def test_folders_stay_private_and_files_cannot_be_parents(ada, client):
    folder, item = ada.folder().json()["id"], ada.upload().json()["id"]
    assert client.patch(f"/items/{folder}", json={"is_public": True},
                        headers=ada.auth).status_code == 422
    assert ada.upload("b.txt", parent_id=item).status_code == 422


def test_delete_removes_the_file_and_full_folders_are_kept(ada, client):
    folder = ada.folder().json()["id"]
    item = ada.upload(parent_id=folder).json()["id"]
    assert client.delete(f"/items/{folder}", headers=ada.auth).status_code == 409
    assert client.delete(f"/items/{item}", headers=ada.auth).status_code == 204
    assert not storage.original_path(item).exists()
    assert client.delete(f"/items/{folder}", headers=ada.auth).status_code == 204


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
