"""
AI Helper Docstring
Purpose: Flat, composable Pydantic v2 schemas for the modular Card System (`GlobalCard*`, `CharacterCard*`, `CardPackEnvelope`) plus structured metadata helpers (`DrawSteelAbilityMeta`, `DrawSteelKitMeta`).
Interactions:
- `app.models.cards.{GlobalCard, CharacterCard}`: ORM targets (`from_attributes=True`).
- `app.services.card_service`: validates inputs and serializes outputs.
- `app.api.card_routes` & `app.api.character_routes`: request/response models.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_tags(value: list[str] | str | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",")]
        return [p for p in parts if p][:30]
    out: list[str] = []
    seen: set[str] = set()
    for item in value:
        tok = str(item).strip()
        if tok and tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok[:40])
    return out[:30]


# ---------------------------------------------------------------------------
# Structured system-specific `meta` helpers (optional typed views over meta)
# ---------------------------------------------------------------------------


class DrawSteelAbilityMeta(BaseModel):
    """Typed view of `card.meta` for Draw Steel ability cards."""

    ability_kind: str = ""  # Signature | Heroic | Free Strike | Kit | Common | Triggered
    action_type: str = ""  # Main Action | Maneuver | Triggered Action | ...
    distance: str = ""
    target: str = ""
    trigger: str = ""
    power_roll: str = ""  # e.g. "Power Roll + Might"
    tier1: str = ""  # <= 11
    tier2: str = ""  # 12-16
    tier3: str = ""  # 17+
    spend: str = ""  # Optional "Spend X Heroic Resource: ..." text
    flavor: str = ""


class DrawSteelKitMeta(BaseModel):
    """Typed view of `card.meta` for Draw Steel Kit / Modifier catalog cards."""

    kit_type: str = ""  # Martial | Caster | Magic | Stormwight | ...
    equipment_text: str = ""
    stamina_bonus: int = 0  # Per echelon
    speed_bonus: int = 0
    stability_bonus: int = 0
    disengage_bonus: int = 0
    melee_damage_bonus: str = ""  # e.g. "+2/+2/+2"
    ranged_damage_bonus: str = ""
    melee_distance_bonus: int = 0
    ranged_distance_bonus: int = 0
    area_bonus: int = 0
    signature_ability_title: str = ""
    flavor: str = ""


class DaggerheartCardMeta(BaseModel):
    """Typed view of `card.meta` for Daggerheart Domain, Subclass, Beastform, and Stance cards."""

    domain: str = ""  # Arcana, Blade, Bone, Codex, Dread, Grace, Midnight, Sage, Splendor, Valor
    recall_cost: int = 0  # Stress marked to move from Vault -> Loadout during danger
    card_kind: str = ""  # Ability | Spell | Grimoire
    hero_class: str = ""  # Subclass parent class
    spellcast_trait: str = ""  # Presence, Instinct, Knowledge, Finesse, Strength, Agility
    tier: int | None = None  # Beastform / Martial Stance tier (1-4)
    token_label: str = ""  # Optional custom token name (e.g. "Favor", "Tokens", "Prayer Dice")
    expansion: str = ""  # Core | Hope & Fear


# ---------------------------------------------------------------------------
# Global Card Library schemas (`global_cards`)
# ---------------------------------------------------------------------------


class GlobalCardBase(BaseModel):
    source: str = Field(..., min_length=1, max_length=80)
    card_type: str = Field(..., min_length=1, max_length=40)
    subtype: str = Field(default="", max_length=60)
    category: str = Field(default="", max_length=80)
    title: str = Field(..., min_length=1, max_length=140)
    level: int | None = Field(default=None, ge=0, le=99)
    cost: str = Field(default="", max_length=60)
    tags: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)
    body_md: str = Field(default="", max_length=20000)
    reference: str = Field(default="", max_length=120)
    is_public: bool = False

    @field_validator("title", "source", "card_type")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("subtype", "category", "cost", "reference")
    @classmethod
    def _strip_optional(cls, v: str) -> str:
        return v.strip()

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, v):
        return _clean_tags(v)


class GlobalCardCreate(GlobalCardBase):
    """Payload to create a user/DM custom card in `global_cards`."""


class GlobalCardUpdate(BaseModel):
    """Partial update for a user/DM-owned card in `global_cards`."""

    card_type: str | None = Field(default=None, min_length=1, max_length=40)
    subtype: str | None = Field(default=None, max_length=60)
    category: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, min_length=1, max_length=140)
    level: int | None = Field(default=None, ge=0, le=99)
    cost: str | None = Field(default=None, max_length=60)
    tags: list[str] | None = None
    meta: dict[str, Any] | None = None
    body_md: str | None = Field(default=None, max_length=20000)
    reference: str | None = Field(default=None, max_length=120)
    is_public: bool | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, v):
        if v is None:
            return None
        return _clean_tags(v)


class GlobalCardOut(GlobalCardBase):
    """Serialized `GlobalCard` row returned by services and REST routes."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Per-Character Card Deck schemas (`character_cards`)
# ---------------------------------------------------------------------------


class CharacterCardBase(BaseModel):
    card_type: str = Field(..., min_length=1, max_length=40)
    subtype: str = Field(default="", max_length=60)
    category: str = Field(default="", max_length=80)
    title: str = Field(..., min_length=1, max_length=140)
    level: int | None = Field(default=None, ge=0, le=99)
    cost: str = Field(default="", max_length=60)
    tags: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)
    body_md: str = Field(default="", max_length=20000)
    zone: str = Field(default="deck", min_length=1, max_length=32)
    uses_current: int | None = Field(default=None, ge=0, le=999)
    uses_max: int | None = Field(default=None, ge=0, le=999)
    is_custom: bool = True
    source_card_id: str | None = None
    sort_order: int = 0

    @field_validator("title", "card_type", "zone")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("subtype", "category", "cost")
    @classmethod
    def _strip_optional(cls, v: str) -> str:
        return v.strip()

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, v):
        return _clean_tags(v)


class CharacterCardCreate(CharacterCardBase):
    """Payload to add a card to a character's deck."""


class CharacterCardUpdate(BaseModel):
    """Partial update for a single card in a character's deck."""

    card_type: str | None = Field(default=None, min_length=1, max_length=40)
    subtype: str | None = Field(default=None, max_length=60)
    category: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, min_length=1, max_length=140)
    level: int | None = Field(default=None, ge=0, le=99)
    cost: str | None = Field(default=None, max_length=60)
    tags: list[str] | None = None
    meta: dict[str, Any] | None = None
    body_md: str | None = Field(default=None, max_length=20000)
    zone: str | None = Field(default=None, min_length=1, max_length=32)
    uses_current: int | None = Field(default=None, ge=0, le=999)
    uses_max: int | None = Field(default=None, ge=0, le=999)
    is_custom: bool | None = None
    sort_order: int | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def _normalize_tags(cls, v):
        if v is None:
            return None
        return _clean_tags(v)


class CharacterCardOut(CharacterCardBase):
    """Serialized `CharacterCard` row returned by services and REST routes."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    character_id: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CardReorderPayload(BaseModel):
    """Ordered list of `CharacterCard.id` values establishing `sort_order`."""

    ordered_ids: list[str] = Field(..., min_length=1)


class CardPackEnvelope(BaseModel):
    """Versioned JSON envelope for importing/exporting DM & 3rd-party custom card packs."""

    version: int = 1
    exported_at: str = ""
    source: str = ""
    cards: list[GlobalCardCreate] = Field(default_factory=list)
