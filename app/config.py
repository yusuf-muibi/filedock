"""Every setting comes from the environment. See .env.example."""
import os
from pathlib import Path

MB = 1024 * 1024


def required(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set. See .env.example.")
    return value


def whole_number(name, default):
    value = int(os.environ.get(name, default))
    if value < 1:
        raise RuntimeError(f"{name} must be at least 1.")
    return value


def database_url():
    url = required("DATABASE_URL")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def redis_url():
    return required("REDIS_URL")


def storage_dir():
    return Path(os.environ.get("STORAGE_DIR", "./data"))


def max_upload_bytes():
    return whole_number("MAX_UPLOAD_MB", 20) * MB


def user_quota_bytes():
    return whole_number("USER_QUOTA_MB", 200) * MB


def token_seconds():
    return whole_number("TOKEN_HOURS", 24) * 3600
