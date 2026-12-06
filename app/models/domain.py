"""
AI Helper Docstring
Purpose: SQLAlchemy ORM rows for the Domains Tracker (`domains`, `domain_cards`, `domain_shares`) covering D&D 2024 Bastions, Level Up A5e Strongholds, Organic Towns settlements, and Custom Domains. Storing each feature/facility/building card as its own relational row (`domain_cards`) with an integer `version` column enables conflict-free collaborative editing via row-level isolation + Optimistic Concurrency Control.
Interactions:
- `app.schemas.domain`: Pydantic v2 validation for `header_stats` and service/API payloads.
- `app.services.domain_service`: sole writer / authorized reader enforcing 4-tier RBAC (`owner`, `edit`, `view`, `none`) and atomic `version` checks.
- `app.services.backup_service`: snapshots/restores all three tables (`BACKUP_VERSION >= 6`).
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


class DomainSheet(TimestampMixin, Base):
    """A Bastion, Stronghold, Town, or Custom Domain tracking sheet."""

    __tablename__ = "domains"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    # Plain string (`bastion`, `stronghold`, `town`, `custom`) so adding future
    # domain types never requires altering a PostgreSQL enum type.
    domain_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="custom", index=True
    )
    location: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    # In-world owner / ruler / faction (distinct from the DonjonDocs account owner_id).
    owner_display: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    # Lore, history, hooks, or overview notes rendered as sanitized Markdown.
    summary_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Ordered list of Pydantic-validated `DomainStatPill` dicts.
    header_stats: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    # Sheet-level visibility: `private` (owner + invited shares) or `public_view`
    # (all authenticated users can view/copy; owner + invited editors can edit).
    visibility: Mapped[str] = mapped_column(
        String(24), nullable=False, default="private", index=True
    )
    # Optimistic concurrency version bumped atomically on every header/stats save.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    def __repr__(self) -> str:
        return (
            f"<DomainSheet {self.name!r} type={self.domain_type!r} "
            f"owner={self.owner_id} visibility={self.visibility!r} v={self.version}>"
        )


class DomainCardGroup(TimestampMixin, Base):
    """Named collapsible card group inside a Domain (e.g. Buildings, Followers, Warfare Units)."""

    __tablename__ = "domain_card_groups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    domain_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("domains.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    icon: Mapped[str] = mapped_column(String(40), nullable=False, default="folder")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:
        return f"<DomainCardGroup {self.name!r} domain={self.domain_id}>"


class DomainCard(TimestampMixin, Base):
    """An individual facility, building, upgrade, follower, unit, or note card."""

    __tablename__ = "domain_cards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    domain_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("domains.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    group_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("domain_card_groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    # Free string so "5", "Level II", "Grade 3", "Tier 1" all display naturally.
    level: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    cost: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    upkeep: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # `active`, `building`, `planned`, `inactive`.
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    body_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Per-card optimistic concurrency version so editing separate cards never collides.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    def __repr__(self) -> str:
        return (
            f"<DomainCard {self.title!r} domain={self.domain_id} "
            f"status={self.status!r} v={self.version}>"
        )


class DomainShare(TimestampMixin, Base):
    """Per-user collaborator invite granting `view` or `edit` access to a Domain."""

    __tablename__ = "domain_shares"
    __table_args__ = (
        UniqueConstraint("domain_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    domain_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("domains.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # `view` (read-only + copy/export) or `edit` (collaborative editing of header & cards).
    permission: Mapped[str] = mapped_column(String(16), nullable=False, default="view")

    def __repr__(self) -> str:
        return (
            f"<DomainShare domain={self.domain_id} user={self.user_id} "
            f"permission={self.permission!r}>"
        )
