import logging
import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import AfterValidator, BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import config, storage, thumbnails
from app.db import Cache, Db
from app.models import Item, User
from app.security import CurrentUser, MaybeUser

log = logging.getLogger(__name__)
router = APIRouter(tags=["files and folders"])


def clean_name(name):
    name = name.strip()
    if not name or len(name) > 255 or name in (".", ".."):
        raise ValueError("a name needs 1 to 255 characters")
    if "/" in name or "\\" in name or not name.isprintable():
        raise ValueError("a name can't contain slashes or control characters")
    return name


Name = Annotated[str, AfterValidator(clean_name)]


class NewFolder(BaseModel):
    name: Name
    parent_id: uuid.UUID | None = None


class Changes(BaseModel):
    """Only the fields that are sent are changed."""
    model_config = ConfigDict(extra="forbid")
    name: Name = ""
    parent_id: uuid.UUID | None = None
    is_public: bool = False


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    parent_id: uuid.UUID | None
    kind: str
    name: str
    is_public: bool
    size: int
    content_type: str | None
    thumbnails: str
    created_at: datetime


class Page(BaseModel):
    items: list[ItemOut]
    next_offset: int | None


def lock_owner(db, user):
    """Make one person's changes take turns, so checks stay true until commit."""
    db.execute(select(User.id).where(User.id == user.id).with_for_update())


def own_item(db, user, item_id):
    item = db.scalar(select(Item).where(Item.id == item_id, Item.owner_id == user.id))
    if item is None:
        raise HTTPException(404, "Not found.")
    return item


def check_parent(db, user, parent_id):
    if parent_id is None:
        return
    parent = db.scalar(select(Item).where(Item.id == parent_id, Item.owner_id == user.id))
    if parent is None or parent.kind != "folder":
        raise HTTPException(422, "The parent folder doesn't exist.")


def commit_or_409(db):
    try:
        db.commit()
    except IntegrityError as error:
        if getattr(error.orig.diag, "constraint_name", None) != "uq_items_place":
            raise
        raise HTTPException(409, "That folder already has an item with this name.")


@router.post("/folders", status_code=201, response_model=ItemOut)
def create_folder(body: NewFolder, user: CurrentUser, db: Db):
    lock_owner(db, user)
    check_parent(db, user, body.parent_id)
    folder = Item(owner_id=user.id, parent_id=body.parent_id, kind="folder", name=body.name)
    db.add(folder)
    commit_or_409(db)
    return folder


@router.post("/files", status_code=201, response_model=ItemOut)
def upload(file: UploadFile, user: CurrentUser, db: Db, cache: Cache,
           parent_id: Annotated[uuid.UUID | None, Form()] = None,
           is_public: Annotated[bool, Form()] = False):
    try:
        name = clean_name(file.filename or "")
    except ValueError as error:
        raise HTTPException(422, f"Bad file name: {error}.")
    if file.size > config.max_upload_bytes():
        raise HTTPException(413, "The file is too large.")
    content_type = storage.detect_type(file.file)
    if content_type is None:
        raise HTTPException(415, "Send an image, a PDF, a zip or Office file, or UTF-8 text.")

    lock_owner(db, user)
    check_parent(db, user, parent_id)
    used = db.scalar(select(func.coalesce(func.sum(Item.size), 0))
                     .where(Item.owner_id == user.id))
    if used + file.size > config.user_quota_bytes():
        raise HTTPException(413, "This would go over your storage limit.")

    is_image = content_type in storage.IMAGE_TYPES
    item = Item(id=uuid.uuid4(), owner_id=user.id, parent_id=parent_id, kind="file",
                name=name, is_public=is_public, size=file.size, content_type=content_type,
                thumbnails="pending" if is_image else "none")
    db.add(item)
    # Save to disk first: a row must never point at a file that isn't there.
    storage.save(item.id, file.file)
    try:
        commit_or_409(db)
    except BaseException:
        storage.remove(item.id)
        raise
    if is_image:
        try:
            thumbnails.enqueue(cache, item.id)
        except Exception:
            log.exception("could not queue thumbnails for %s", item.id)
            item.thumbnails = "failed"
            db.commit()
    return item


@router.get("/items", response_model=Page)
def list_items(user: CurrentUser, db: Db, parent_id: uuid.UUID | None = None,
               limit: Annotated[int, Query(ge=1, le=100)] = 20,
               offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0):
    if parent_id is not None and own_item(db, user, parent_id).kind != "folder":
        raise HTTPException(422, "That item isn't a folder.")
    rows = db.scalars(select(Item)
                      .where(Item.owner_id == user.id, Item.parent_id == parent_id)
                      .order_by(Item.kind.desc(), Item.name, Item.id)
                      .limit(limit + 1).offset(offset)).all()
    return Page(items=rows[:limit], next_offset=offset + limit if len(rows) > limit else None)


@router.get("/items/{item_id}", response_model=ItemOut)
def show_item(item_id: uuid.UUID, user: CurrentUser, db: Db):
    return own_item(db, user, item_id)


@router.patch("/items/{item_id}", response_model=ItemOut)
def change_item(item_id: uuid.UUID, body: Changes, user: CurrentUser, db: Db):
    lock_owner(db, user)
    item = own_item(db, user, item_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("is_public") and item.kind == "folder":
        raise HTTPException(422, "Only files can be public.")
    if "parent_id" in changes:
        check_parent(db, user, changes["parent_id"])
        # Walk up from the new parent: meeting this item would make a loop.
        above = changes["parent_id"]
        while above is not None:
            if above == item.id:
                raise HTTPException(422, "A folder can't be moved inside itself.")
            above = db.scalar(select(Item.parent_id).where(Item.id == above))
    for field, value in changes.items():
        setattr(item, field, value)
    commit_or_409(db)
    return item


@router.delete("/items/{item_id}", status_code=204)
def delete_item(item_id: uuid.UUID, user: CurrentUser, db: Db):
    lock_owner(db, user)
    item = own_item(db, user, item_id)
    is_file = item.kind == "file"
    if db.scalar(select(Item.id).where(Item.parent_id == item.id).limit(1)):
        raise HTTPException(409, "Empty the folder first.")
    db.delete(item)
    db.commit()
    if is_file:
        storage.remove(item_id)
    return Response(status_code=204)


@router.get("/files/{item_id}/content", response_class=FileResponse)
def download(item_id: uuid.UUID, user: MaybeUser, db: Db,
             size: Literal["100", "250", "500"] | None = None):
    item = db.get(Item, item_id)
    allowed = item is not None and item.kind == "file" and (
        item.is_public or (user is not None and item.owner_id == user.id))
    if not allowed:  # the same answer whether it's private or missing
        raise HTTPException(404, "Not found.")
    headers = {"X-Content-Type-Options": "nosniff",
               "Cache-Control": "no-cache" if item.is_public else "private, no-store"}
    if size is None:
        path, media_type, name = storage.original_path(item.id), item.content_type, item.name
    else:
        if item.thumbnails != "ready":
            raise HTTPException(409 if item.thumbnails == "pending" else 404,
                                f"No thumbnail. Status: {item.thumbnails}.")
        path = storage.thumbnail_path(item.id, int(size))
        media_type, name = "image/webp", f"{item.name}.{size}.webp"
    if not path.is_file():
        log.error("missing on disk: %s", path)
        raise HTTPException(404, "Not found.")
    # Only plain images open in the browser. Everything else downloads.
    inline = media_type in storage.IMAGE_TYPES
    return FileResponse(path, media_type=media_type, filename=name, headers=headers,
                        content_disposition_type="inline" if inline else "attachment")
