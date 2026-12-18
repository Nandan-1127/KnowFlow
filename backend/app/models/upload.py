import uuid

from sqlalchemy import BigInteger, Index, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Created, fk, uuid_pk


class Upload(Created, Base):
    """A file a user uploaded. Owned by the user, not by a workspace."""

    __tablename__ = "uploads"
    __table_args__ = (
        UniqueConstraint("storage_key", name="uploads_storage_key_key"),
        Index("ix_uploads_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = fk("users.id")
    storage_key: Mapped[str] = mapped_column(Text, nullable=False)
    original_name: Mapped[str] = mapped_column(Text, nullable=False)  # display only, never part of a path
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)  # chosen by the server from the extension
