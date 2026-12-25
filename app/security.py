"""Passwords, login tokens and the limit on failed logins."""
import hashlib
import secrets
import uuid
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import config
from app.db import Cache, Db
from app.models import User

MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60

hasher = PasswordHasher()
# Checked when an email is unknown, so both cases take about the same time.
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(16))
bearer = HTTPBearer(auto_error=False)


def hash_password(password):
    return hasher.hash(password)


def password_matches(user, password):
    try:
        hasher.verify(user.password_hash if user else DUMMY_HASH, password)
    except VerificationError:
        return False
    return user is not None


def _key(token):
    # Redis holds only a hash, so reading Redis doesn't reveal usable tokens.
    return "token:" + hashlib.sha256(token.encode()).hexdigest()


def create_token(cache, user_id):
    token = secrets.token_urlsafe(32)
    cache.set(_key(token), str(user_id), ex=config.token_seconds())
    return token


def delete_token(cache, token):
    cache.delete(_key(token))


def _failures_key(email):
    return "failures:" + hashlib.sha256(email.encode()).hexdigest()


def count_attempt(cache, email):
    """Count an attempt before checking it, so parallel guesses can't slip by."""
    key = _failures_key(email)
    with cache.pipeline() as pipe:
        pipe.incr(key)
        pipe.expire(key, FAILURE_WINDOW, nx=True)
        attempts = pipe.execute()[0]
    if attempts > MAX_FAILURES:
        raise HTTPException(429, "Too many failed logins. Try again later.",
                            headers={"Retry-After": str(max(cache.ttl(key), 1))})


def clear_attempts(cache, email):
    cache.delete(_failures_key(email))


Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def optional_user(credentials: Credentials, db: Db, cache: Cache):
    if credentials is None:
        return None
    user_id = cache.get(_key(credentials.credentials))
    return db.get(User, uuid.UUID(user_id.decode())) if user_id else None


def current_user(user: Annotated[User | None, Depends(optional_user)]):
    if user is None:
        raise HTTPException(401, "Log in first.", headers={"WWW-Authenticate": "Bearer"})
    return user


MaybeUser = Annotated[User | None, Depends(optional_user)]
CurrentUser = Annotated[User, Depends(current_user)]
