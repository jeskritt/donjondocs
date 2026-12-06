"""
AI Helper Docstring
Purpose: Pydantic v2 schemas for the Domains Tracker (Bastions, Strongholds, Towns, Custom Domains). Covers customizable header stat pills, individual feature/building cards, tiered sharing permissions, optimistic concurrency (`expected_version`), and API/service response DTOs.
Interactions:
- `app.services.domain_service`: validates create/update payloads and builds response objects.
- `app.services.domain_templates`: constructs starter `DomainStatPill` and `DomainCardCreate` definitions.
- `app.api.domain_routes`: request/response validation for `/api/domains`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


DomainType = Literal[
    "bastion",
    "stronghold",
    "town",
    "mcdm_stronghold",
    "mcdm_kingdom",
    "custom",
]
DomainVisibility = Literal["private", "public_view"]
DomainSharePermission = Literal["view", "edit"]
DomainEffectiveAccess = Literal["owner", "edit", "view"]
DomainCardStatus = Literal["active", "building", "planned", "inactive"]
DomainStatKind = Literal["text", "counter"]

DOMAIN_TYPE_LABELS: dict[str, str] = {
    "bastion": "D&D 2024 Bastion",
    "stronghold": "Level Up A5e Stronghold",
    "town": "Organic Towns Settlement",
    "mcdm_stronghold": "MCDM: Strongholds & Followers",
    "mcdm_kingdom": "MCDM: Kingdoms & Warfare",
    "custom": "Custom Domain",
}

DOMAIN_TYPE_SHORT_LABELS: dict[str, str] = {
    "bastion": "Bastion",
    "stronghold": "A5e Stronghold",
    "town": "Town",
    "mcdm_stronghold": "S&F Stronghold",
    "mcdm_kingdom": "K&W Domain",
    "custom": "Custom",
}

DOMAIN_CARD_GROUP_PRESETS: tuple[tuple[str, str], ...] = (
    ("Facilities", "apartment"),
    ("Buildings", "location_city"),
    ("Upgrades", "upgrade"),
    ("Followers & Retainers", "groups"),
    ("Units (Warfare)", "military_tech"),
    ("Officers & Titles", "workspace_premium"),
    ("Domain Powers & Features", "bolt"),
    ("Factions & Intrigue", "handshake"),
    ("Notes & Events", "menu_book"),
)

DOMAIN_CARD_STATUS_LABELS: dict[str, str] = {
    "active": "Active",
    "building": "Under Construction",
    "planned": "Planned",
    "inactive": "Inactive",
}


def _clean_text(value: str | None) -> str:
    return (value or "").strip()


class DomainStatPill(BaseModel):
    """One customizable header stat chip (either free text or a `+/-` integer counter)."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    label: str = Field(min_length=1, max_length=40)
    value: str | int = ""
    kind: DomainStatKind = "text"
    unit: str = Field(default="", max_length=20)

    @field_validator("id", mode="before")
    @classmethod
    def _ensure_id(cls, v: object) -> str:
        s = str(v).strip() if v is not None else ""
        return s or str(uuid.uuid4())

    @field_validator("label", "unit", mode="before")
    @classmethod
    def _strip_fields(cls, v: object) -> str:
        return str(v).strip() if v is not None else ""

    @model_validator(mode="after")
    def _normalize_value(self) -> "DomainStatPill":
        if self.kind == "counter":
            try:
                self.value = int(str(self.value).strip() or "0")
            except (TypeError, ValueError):
                self.value = 0
        else:
            self.value = str(self.value).strip() if self.value is not None else ""
        return self


class DomainCreate(BaseModel):
    """Payload for creating a new Domain tracking sheet."""

    name: str = Field(min_length=1, max_length=120)
    domain_type: DomainType = "custom"
    location: str = Field(default="", max_length=160)
    owner_display: str = Field(default="", max_length=160)
    summary_md: str = ""
    header_stats: list[DomainStatPill] | None = None
    visibility: DomainVisibility = "private"
    seed_template: bool = True

    @field_validator("name", "location", "owner_display", mode="before")
    @classmethod
    def _strip_meta(cls, v: object) -> str:
        return _clean_text(str(v) if v is not None else "")


class DomainUpdate(BaseModel):
    """Optimistically locked header/stats update for a Domain."""

    expected_version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    domain_type: DomainType | None = None
    location: str | None = Field(default=None, max_length=160)
    owner_display: str | None = Field(default=None, max_length=160)
    summary_md: str | None = None
    header_stats: list[DomainStatPill] | None = None

    @field_validator("name", "location", "owner_display", mode="before")
    @classmethod
    def _strip_optional(cls, v: object) -> str | None:
        if v is None:
            return None
        return _clean_text(str(v))


class DomainVisibilityUpdate(BaseModel):
    """Owner/admin-only visibility change (`private` <-> `public_view`)."""

    visibility: DomainVisibility


class DomainStatAdjust(BaseModel):
    """Atomic increment/decrement request for a `counter` header stat pill."""

    delta: int = Field(ge=-1000000, le=1000000)


class DomainCardGroupCreate(BaseModel):
    """Payload for creating a named card group inside a Domain."""

    name: str = Field(min_length=1, max_length=80)
    icon: str = Field(default="folder", max_length=40)

    @field_validator("name", "icon", mode="before")
    @classmethod
    def _strip_group_fields(cls, v: object) -> str:
        return _clean_text(str(v) if v is not None else "") or "folder"


class DomainCardGroupUpdate(BaseModel):
    """Payload for renaming or changing the icon of a Domain card group."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=40)

    @field_validator("name", "icon", mode="before")
    @classmethod
    def _strip_opt_group(cls, v: object) -> str | None:
        if v is None:
            return None
        return _clean_text(str(v))


class DomainCardGroupReorder(BaseModel):
    """Ordered list of group IDs for persisting group display order."""

    group_ids: list[str] = Field(default_factory=list)


class DomainCardGroupOut(BaseModel):
    """Serialized card group returned by services and REST routes."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    domain_id: str
    name: str
    icon: str
    sort_order: int


class DomainCardCreate(BaseModel):
    """Payload for adding a card to a Domain."""

    group_id: str | None = None
    title: str = Field(min_length=1, max_length=140)
    category: str = Field(default="", max_length=60)
    level: str = Field(default="", max_length=40)
    cost: str = Field(default="", max_length=80)
    upkeep: str = Field(default="", max_length=80)
    quantity: int = Field(default=1, ge=0, le=999999)
    status: DomainCardStatus = "active"
    body_md: str = ""

    @field_validator("title", "category", "level", "cost", "upkeep", mode="before")
    @classmethod
    def _strip_fields(cls, v: object) -> str:
        return _clean_text(str(v) if v is not None else "")


class DomainCardUpdate(BaseModel):
    """Optimistically locked update for an existing Domain card."""

    expected_version: int = Field(ge=1)
    group_id: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=140)
    category: str | None = Field(default=None, max_length=60)
    level: str | None = Field(default=None, max_length=40)
    cost: str | None = Field(default=None, max_length=80)
    upkeep: str | None = Field(default=None, max_length=80)
    quantity: int | None = Field(default=None, ge=0, le=999999)
    status: DomainCardStatus | None = None
    body_md: str | None = None

    @field_validator("title", "category", "level", "cost", "upkeep", mode="before")
    @classmethod
    def _strip_optional(cls, v: object) -> str | None:
        if v is None:
            return None
        return _clean_text(str(v))


class DomainCardReorder(BaseModel):
    """Ordered list of card IDs to persist drag-and-drop or preset sort order."""

    card_ids: list[str] = Field(default_factory=list)


class DomainCardMove(BaseModel):
    """Move a card into a target group (or None for Ungrouped) and persist target group order."""

    card_id: str
    target_group_id: str | None = None
    target_card_ids: list[str] = Field(default_factory=list)


class DomainShareUpsert(BaseModel):
    """Invite or update a collaborator by exact username (case-insensitive)."""

    username: str = Field(min_length=1, max_length=50)
    permission: DomainSharePermission = "view"

    @field_validator("username", mode="before")
    @classmethod
    def _strip_username(cls, v: object) -> str:
        return _clean_text(str(v) if v is not None else "")


class DomainShareOut(BaseModel):
    """Collaborator invite entry returned to Domain owners/admins."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    domain_id: str
    user_id: str
    username: str = ""
    permission: DomainSharePermission


class DomainCardOut(BaseModel):
    """Serialized card returned by services and REST routes."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    domain_id: str
    group_id: str | None = None
    title: str
    category: str
    level: str
    cost: str
    upkeep: str
    quantity: int
    status: DomainCardStatus
    body_md: str
    sort_order: int
    version: int
    updated_by_id: str | None = None
    updated_by_username: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DomainSummaryOut(BaseModel):
    """Summary card representation used on `/domains` and `GET /api/domains`."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    owner_username: str = ""
    name: str
    domain_type: DomainType
    location: str
    owner_display: str
    visibility: DomainVisibility
    version: int
    card_count: int = 0
    share_count: int = 0
    my_permission: DomainEffectiveAccess = "view"
    updated_by_username: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DomainDetailOut(BaseModel):
    """Full Domain payload including header stats, ordered cards, and owner-only shares."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    owner_username: str = ""
    name: str
    domain_type: DomainType
    location: str
    owner_display: str
    summary_md: str
    header_stats: list[DomainStatPill] = Field(default_factory=list)
    visibility: DomainVisibility
    version: int
    my_permission: DomainEffectiveAccess = "view"
    updated_by_id: str | None = None
    updated_by_username: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    groups: list[DomainCardGroupOut] = Field(default_factory=list)
    cards: list[DomainCardOut] = Field(default_factory=list)
    shares: list[DomainShareOut] = Field(default_factory=list)
