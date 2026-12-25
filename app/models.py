import uuid
from datetime import datetime

from sqlalchemy import (BigInteger, CheckConstraint, DateTime, ForeignKey, Index,
                        String, UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())


class Item(Base):
    """A file or a folder. An item with no parent sits at the top level."""

    __tablename__ = "items"
    __table_args__ = (
        # Two items in one folder can't share a name. NULLS NOT DISTINCT makes
        # the rule cover the top level too, where parent_id is null.
        UniqueConstraint("owner_id", "parent_id", "name", name="uq_items_place",
                         postgresql_nulls_not_distinct=True),
        CheckConstraint("kind IN ('file', 'folder')", name="ck_items_kind"),
        CheckConstraint("kind = 'file' OR NOT is_public", name="ck_items_public_file"),
        CheckConstraint("thumbnails IN ('none', 'pending', 'ready', 'failed')",
                        name="ck_items_thumbnails"),
        Index("ix_items_parent_id", "parent_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # RESTRICT: the database itself refuses to delete a folder that has items.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("items.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(255))
    is_public: Mapped[bool] = mapped_column(default=False)
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    content_type: Mapped[str | None] = mapped_column(String(100))
    thumbnails: Mapped[str] = mapped_column(String(10), default="none")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
