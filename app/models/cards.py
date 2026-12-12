"""
AI Helper Docstring
Purpose: System-agnostic SQLAlchemy ORM models for modular card-based TTRPGs (`GlobalCard` for the seeded + user/DM-shared card library, and `CharacterCard` for per-character card decks). Designed for Draw Steel today and cleanly reusable by Daggerheart, Crows, and other card-driven games without schema rewrites.
Interactions:
- `app.models.character.CharacterRecord`: parent of `CharacterCard` (`ON DELETE CASCADE`).
- `app.services.card_service`: sole writer / authorized reader.
- `app.cli.ingest`: upserts official (`owner_id IS NULL`) `GlobalCard` rows from `data/*/*.json`.
- `app.services.character_io` & `app.services.backup_service`: export/backup `CharacterCard` and user-owned `GlobalCard` rows.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class GlobalCard(TimestampMixin, Base):
    """A catalog card entry — either official seeded rulebook data (`owner_id IS NULL`)
    or a user/DM-authored custom/3rd-party card (`owner_id = user.id`, optionally shared
    read-only across the server via `is_public = True`)."""

    __tablename__ = "global_cards"
    __table_args__ = (
        Index("ix_global_cards_source_type", "source", "card_type"),
        Index("ix_global_cards_source_category", "source", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    # Matches `SheetStyle.value`, e.g. "Draw Steel" (or future "Daggerheart", "Crows").
    source: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    # System-defined card type key, e.g. "ability", "feature", "kit", "perk", "title",
    # "complication", "treasure", "ancestry_trait" (or future "domain", "item").
    card_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # Secondary classification (action type, treasure category, spell vs ability, etc.).
    subtype: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    # Logical origin/group (class name, ancestry, kit, perk group, domain, profession).
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="", index=True)
    title: Mapped[str] = mapped_column(String(140), nullable=False, index=True)
    # Optional integer level or echelon (1..10, or 1..4 for echelon-keyed cards).
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Display cost string ("5 Wrath", "Signature", "Recall 2", "").
    cost: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    # Keyword tags (e.g. ["Magic", "Melee", "Strike", "Weapon"]).
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # System-specific structured card fields (e.g. Draw Steel power roll/tiers/distance/target).
    meta: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Rules text / effect / narrative body rendered as sanitized Markdown.
    body_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Sourcebook or creator reference (e.g. "Draw Steel: Heroes", "Summoner", "Homebrew").
    reference: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    # NULL = seeded system catalog; user UUID = custom/DM/3rd-party card.
    owner_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id"),
        nullable=True,
        index=True,
    )
    # User/DM cards with `is_public=True` are browsable & auto-fillable by all users.
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    def __repr__(self) -> str:
        return (
            f"<GlobalCard {self.title!r} source={self.source!r} "
            f"type={self.card_type!r} owner={self.owner_id}>"
        )


class CharacterCard(TimestampMixin, Base):
    """A card owned by a specific character (either copied from `GlobalCard` or custom).

    Copies are detached from `GlobalCard` (`source_card_id` is a soft pointer with no FK
    cascade) so players can edit cards locally and deleting a catalog card never breaks
    existing character sheets.
    """

    __tablename__ = "character_cards"
    __table_args__ = (
        Index("ix_character_cards_char_zone", "character_id", "zone"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    character_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("characters.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Soft reference to the `GlobalCard.id` this card was copied from (nullable).
    source_card_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    card_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    subtype: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    meta: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    body_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Zone / state ("pinned" / "deck" for Draw Steel; "loadout" / "vault" for Daggerheart;
    # "equipped" / "pack" for Crows).
    zone: Mapped[str] = mapped_column(String(32), nullable=False, default="deck")
    # Optional uses/charges/token counter (consumables, per-respite powers, Daggerheart tokens).
    uses_current: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uses_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    character: Mapped["CharacterRecord"] = relationship(
        "CharacterRecord", back_populates="cards"
    )

    def __repr__(self) -> str:
        return (
            f"<CharacterCard {self.title!r} char={self.character_id} "
            f"type={self.card_type!r} zone={self.zone!r}>"
        )
