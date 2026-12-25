from app import security
from app.db import get_redis
from tests.conftest import PASSWORD


def log_in(client, password=PASSWORD, email="ada@example.com"):
    return client.post("/sessions", json={"email": email, "password": password})


def test_sign_up_log_in_and_log_out(client, ada):
    assert client.get("/users/me", headers=ada.auth).json()["email"] == "ada@example.com"
    assert client.delete("/sessions", headers=ada.auth).status_code == 204
    assert client.get("/users/me", headers=ada.auth).status_code == 401


def test_sign_up_never_returns_the_password(client):
    reply = client.post("/users", json={"email": "a@example.com", "password": PASSWORD})
    assert reply.status_code == 201
    assert set(reply.json()) == {"id", "email"}


def test_an_email_can_only_be_used_once_whatever_the_case(client, ada):
    reply = client.post("/users", json={"email": "ADA@example.com", "password": PASSWORD})
    assert reply.status_code == 409


def test_bad_email_and_short_password_are_refused(client):
    for body in ({"email": "nope", "password": PASSWORD},
                 {"email": "a@example.com", "password": "short"}):
        assert client.post("/users", json=body).status_code == 422


def test_wrong_password_and_unknown_email_look_the_same(client, ada):
    wrong = log_in(client, "not the password")
    unknown = log_in(client, email="who@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_sixth_failed_login_is_blocked_even_with_the_right_password(client, ada):
    for _ in range(5):
        assert log_in(client, "wrong password").status_code == 401
    blocked = log_in(client)
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= security.FAILURE_WINDOW


def test_a_good_login_resets_the_count(client, ada):
    for _ in range(2):
        for _ in range(4):
            log_in(client, "wrong password")
        assert log_in(client).status_code == 201


def test_tokens_expire_and_are_not_stored_as_they_are(client, ada, monkeypatch):
    monkeypatch.setenv("TOKEN_HOURS", "2")
    token = log_in(client).json()["token"]
    keys = [k.decode() for k in get_redis().keys("token:*")]
    assert not any(token in key for key in keys)
    assert any(7100 < get_redis().ttl(key) <= 7200 for key in keys)


def test_requests_without_a_real_token_are_refused(client):
    for headers in ({}, {"Authorization": "Bearer made-up"}, {"Authorization": "Basic abc"}):
        assert client.get("/items", headers=headers).status_code == 401
