from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text

from app import accounts, config, items
from app.db import Cache, Db

app = FastAPI(title="filedock", version="0.1.0",
              description="File storage with private and public files and thumbnails.")
app.include_router(accounts.router)
app.include_router(items.router)

FORM_SPACE = 64 * 1024  # room for the form fields around a file


@app.middleware("http")
async def limit_body(request: Request, call_next):
    """Refuse a body that is too large before reading any of it."""
    limit = FORM_SPACE
    if request.url.path == "/files":
        limit += config.max_upload_bytes()
    if "transfer-encoding" in request.headers:
        return JSONResponse({"detail": "Send a Content-Length header."}, 411)
    length = request.headers.get("content-length", "0")
    if not length.isdecimal() or int(length) > limit:
        return JSONResponse({"detail": "The request is too large."}, 413)
    return await call_next(request)


@app.exception_handler(RedisError)
async def redis_down(request, error):
    return JSONResponse({"detail": "Logins are unavailable. Try again soon."}, 503)


@app.get("/health", tags=["health"])
def health(db: Db, cache: Cache):
    db.execute(text("SELECT 1"))
    cache.ping()
    return {"status": "ok"}
