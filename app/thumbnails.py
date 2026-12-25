"""The background job that makes small copies of images."""
import logging
import uuid

from PIL import Image, ImageOps
from rq import Queue
from rq.serializers import JSONSerializer
from sqlalchemy import update
from sqlalchemy.orm import Session

from app import storage
from app.db import get_engine
from app.models import Item

log = logging.getLogger(__name__)
QUEUE = "thumbnails"
MAX_PIXELS = 40_000_000  # a tiny file can unpack into a huge image


def get_queue(cache):
    return Queue(QUEUE, connection=cache, serializer=JSONSerializer)


def enqueue(cache, item_id):
    get_queue(cache).enqueue(make_thumbnails, str(item_id), job_timeout=120)


def make_thumbnails(item_id):
    item_id = uuid.UUID(item_id)
    try:
        _write(item_id)
        status = "ready"
    except Exception:
        log.exception("thumbnails failed for %s", item_id)
        status = "failed"
    with Session(get_engine()) as db:
        found = db.execute(update(Item).where(Item.id == item_id)
                           .values(thumbnails=status)).rowcount
        db.commit()
    if not found:  # the file was deleted while this job was running
        storage.remove(item_id)


def _write(item_id):
    with Image.open(storage.original_path(item_id)) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("image has too many pixels")
        image = ImageOps.exif_transpose(image).convert("RGBA")
    for size in sorted(storage.THUMBNAIL_SIZES, reverse=True):
        image.thumbnail((size, size))
        image.save(storage.thumbnail_path(item_id, size), "WEBP")
