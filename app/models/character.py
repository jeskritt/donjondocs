"""
AI Helper Docstring
Purpose: The primary SQLAlchemy ORM Character entity defining instances of characters owned by users.
Interactions:
- Contains the JSON blob of active logic state used by the builders.
"""

import uuid
from typing import Optional

from sqlalchemy import String, Boolean, Enum, JSON, ForeignKey, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin
from app.rule_systems import SheetStyle

def generate_uuid() -> str:
    return str(uuid.uuid4())

class CharacterRecord(TimestampMixin, Base):
    """User Character model.
    Stores the serialized representation of a user's character sheet.
    """

    __tablename__ = "characters"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=generate_uuid,
    )
    name: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    style: Mapped[SheetStyle] = mapped_column(
        Enum(SheetStyle), nullable=False,
    )
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    
    # JSON column for dynamic schema dumping
    character_data: Mapped[dict] = mapped_column(
        JSON, nullable=False, default=dict
    )
    phb_style: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false(),
    )

    # Relationships
    owner: Mapped["User"] = relationship(
        "User", back_populates="characters"
    )
    # Cascade is ORM-side (not passive_deletes) so deleting a character
    # always wipes its addons regardless of whether the DB enforces the
    # FK ON DELETE CASCADE — matches the User→characters pattern at
    # `app/models/user.py:56` and works under in-memory SQLite tests
    # where PRAGMA foreign_keys is off by default.
    allies: Mapped[list["CharacterAlly"]] = relationship(
        "CharacterAlly", back_populates="character", cascade="all, delete-orphan",
    )
    notes: Mapped[list["CharacterNote"]] = relationship(
        "CharacterNote", back_populates="character", cascade="all, delete-orphan",
    )
    cards: Mapped[list["CharacterCard"]] = relationship(
        "CharacterCard", back_populates="character", cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Character '{self.name}' ({self.style.value})>"
