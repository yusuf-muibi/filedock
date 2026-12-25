"""Files on disk. Paths come from ids, never from names that people send."""
import codecs
import shutil

from app import config

THUMBNAIL_SIZES = (100, 250, 500)
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


def original_path(item_id):
    return config.storage_dir() / str(item_id) / "original"


def thumbnail_path(item_id, size):
    return config.storage_dir() / str(item_id) / f"{size}.webp"


def save(item_id, source):
    path = original_path(item_id)
    path.parent.mkdir(parents=True)
    try:
        with path.open("xb") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
    except BaseException:
        remove(item_id)
        raise


def remove(item_id):
    shutil.rmtree(config.storage_dir() / str(item_id), ignore_errors=True)


def detect_type(source):
    """Work out the type from the bytes. What the sender claims is ignored."""
    source.seek(0)
    head = source.read(16)
    source.seek(0)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    if head.startswith(b"PK\x03\x04"):
        return "application/zip"  # also covers docx, xlsx and pptx
    return "text/plain" if _is_text(source) else None


def _is_text(source):
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        while chunk := source.read(64 * 1024):
            if b"\x00" in chunk:
                return False
            decoder.decode(chunk)
        decoder.decode(b"", final=True)
        return True
    except UnicodeDecodeError:
        return False
    finally:
        source.seek(0)
