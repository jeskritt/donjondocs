"""
AI Helper Docstring
Purpose: Versioned JSON export/import helpers and sanitized download filenames for the Domains Tracker. Ensures imported domains always strip ownership/visibility/shares and validate every header stat pill and card payload before writing.
Interactions:
- `app.schemas.domain`: `DomainCreate`, `DomainCardCreate`, `DomainStatPill`.
- `app.services.domain_service`: calls `build_domain_export` and `parse_domain_import`.
- `app.api.domain_routes` & `app.ui.pages.domains`: use `MAX_IMPORT_BYTES` and `export_domain_filename`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from pydantic import ValidationError

from app.schemas.domain import DomainCardCreate, DomainCreate, DomainStatPill
from app.services._errors import DomainServiceError


DOMAIN_EXPORT_VERSION = 1
MAX_IMPORT_BYTES = 512 * 1024  # 512 KB cap per single-domain export file

_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def export_domain_filename(name: str) -> str:
    """Return a clean, filesystem-safe `.json` download filename for a Domain."""
    slug = _FILENAME_SAFE_RE.sub("_", (name or "").strip()).strip("._-")
    if not slug:
        slug = "domain"
    return f"{slug[:80]}.domain.json"


def build_domain_export(domain_row: Any, card_rows: list[Any]) -> dict[str, Any]:
    """Serialize a Domain and its ordered cards into a portable v1 JSON envelope.

    Intentionally excludes `owner_id`, `visibility`, `shares`, and `version` so
    shared exports never leak account IDs or collaborator rosters.
    """
    stats = [
        DomainStatPill.model_validate(s).model_dump()
        for s in (domain_row.header_stats or [])
    ]
    cards = [
        {
            "title": c.title,
            "category": c.category,
            "level": c.level,
            "cost": c.cost,
            "upkeep": c.upkeep,
            "quantity": c.quantity,
            "status": c.status,
            "body_md": c.body_md,
        }
        for c in card_rows
    ]
    return {
        "kind": "donjondocs_domain",
        "version": DOMAIN_EXPORT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "domain": {
            "name": domain_row.name,
            "domain_type": domain_row.domain_type,
            "location": domain_row.location,
            "owner_display": domain_row.owner_display,
            "summary_md": domain_row.summary_md,
            "header_stats": stats,
        },
        "cards": cards,
    }


def parse_domain_import(raw: Any) -> tuple[DomainCreate, list[DomainCardCreate]]:
    """Validate an uploaded Domain JSON envelope into `(DomainCreate, list[DomainCardCreate])`.

    Always forces `visibility="private"` and `seed_template=False` so imported
    domains preserve their exact cards and never publish automatically.
    """
    if not isinstance(raw, dict):
        raise DomainServiceError("Invalid domain export file: expected a JSON object.", status_code=400)

    version = raw.get("version")
    if not isinstance(version, int) or version < 1 or version > DOMAIN_EXPORT_VERSION:
        raise DomainServiceError(
            f"Unsupported domain export version: {version!r}.",
            status_code=400,
        )

    domain_blob = raw.get("domain")
    if not isinstance(domain_blob, dict):
        raise DomainServiceError("Invalid domain export file: missing 'domain' object.", status_code=400)

    raw_cards = raw.get("cards", [])
    if not isinstance(raw_cards, list):
        raise DomainServiceError("Invalid domain export file: 'cards' must be a list.", status_code=400)

    try:
        # Regenerate stat pill UUIDs on import so IDs are always fresh.
        raw_stats = domain_blob.get("header_stats") or []
        parsed_stats = [
            DomainStatPill(
                label=s.get("label", ""),
                value=s.get("value", ""),
                kind=s.get("kind", "text"),
                unit=s.get("unit", ""),
            )
            for s in raw_stats
            if isinstance(s, dict)
        ]
        domain_create = DomainCreate(
            name=domain_blob.get("name", ""),
            domain_type=domain_blob.get("domain_type", "custom"),
            location=domain_blob.get("location", ""),
            owner_display=domain_blob.get("owner_display", ""),
            summary_md=domain_blob.get("summary_md", ""),
            header_stats=parsed_stats,
            visibility="private",
            seed_template=False,
        )
        cards = [DomainCardCreate.model_validate(c) for c in raw_cards]
    except ValidationError as exc:
        raise DomainServiceError(
            f"Invalid domain export data: {exc.errors()[0].get('msg', 'validation failed')}",
            status_code=400,
        ) from exc

    return domain_create, cards
