"""
AI Helper Docstring
Purpose: Automation pipeline for parsing JSON game data catalogs (Weapons, Armor, Classes, Skills, Items, Attributes, Spells, Abilities, Combat Maneuvers, Destinies) into global lookup tables. Extracts armor AC stats (base_ac, dex_cap, is_shield) when not explicitly supplied.
Interactions:
- `app.models.char_sheet.py`: Uses `GlobalClass` and other `Global*` ORM models for upserts.
- `app.database.py`: Establishes its own async pipeline when run via CLI (`python -m app.cli.ingest data/`).
"""

import asyncio
import glob
import json
import os
import sys

from sqlalchemy import String, select

from app.config import get_settings
from app.database import async_session_factory, engine, Base
from app.schemas.char_sheet_global import SheetStyle
from app.models.cards import GlobalCard
from app.models.char_sheet import (
    GlobalAbility,
    GlobalClass,
    GlobalAttribute,
    GlobalSkill,
    GlobalItem,
    GlobalWeapon,
    GlobalArmor,
    GlobalCombatManeuver,
    GlobalSpell,
    GlobalDestiny,
)
from app.services.inventory_helpers import parse_armor_stats  # noqa: F401 (re-exported for callers)

_ATTR_ALIAS = {
    "strength": "STR", "str": "STR",
    "dexterity": "DEX", "dex": "DEX",
    "constitution": "CON", "con": "CON",
    "intelligence": "INT", "int": "INT",
    "wisdom": "WIS", "wis": "WIS",
    "charisma": "CHA", "cha": "CHA",
    "vigor": "VIG", "vig": "VIG",  # Ultramodern5 optional 7th attribute
    # Carbon 2185 attributes
    "technology": "TEC", "tec": "TEC",
    "people": "PEO", "peo": "PEO",
    # Shadowrun: Anarchy 2.0 attributes
    "agility": "AGI", "agi": "AGI",
    "willpower": "WIL", "wil": "WIL",
    "logic": "LOG", "log": "LOG",
}


def normalize_attribute(value: str | None) -> str | None:
    """Convert a full attribute name ('Dexterity') or existing alias to a 3-letter code."""
    if value is None:
        return None
    v = value.strip().lower()
    return _ATTR_ALIAS.get(v, value.strip())


_JSON_KIND_TO_MODEL = {
    "attributes": GlobalAttribute,
    "skills": GlobalSkill,
    "weapons": GlobalWeapon,
    "armor": GlobalArmor,
    "equipment": GlobalItem,
    "items": GlobalItem,
    "spells": GlobalSpell,
    "abilities": GlobalAbility,
    "shadow_amps": GlobalAbility,
    "classes": GlobalClass,
    "combat_maneuvers": GlobalCombatManeuver,
    "destinies": GlobalDestiny,
    "cards": GlobalCard,
}


def _cache_key_for(ModelCls, row_or_dict) -> str:
    """Return the idempotent upsert key for a seeded catalog row.

    Most `Global*` tables key on `(name, reference)` so entries from different
    source books or 3rd-party publishers in the same system coexist cleanly on
    name collisions. `GlobalCard` keys on `(card_type, category, title)` so
    same-named traits/abilities across ancestries or classes upsert
    independently without colliding.
    """
    if ModelCls is GlobalCard:
        if isinstance(row_or_dict, dict):
            return "|".join((
                str(row_or_dict.get("card_type", "")).strip().lower(),
                str(row_or_dict.get("category", "")).strip().lower(),
                str(row_or_dict.get("title", "")).strip().lower(),
            ))
        return "|".join((
            str(getattr(row_or_dict, "card_type", "")).strip().lower(),
            str(getattr(row_or_dict, "category", "")).strip().lower(),
            str(getattr(row_or_dict, "title", "")).strip().lower(),
        ))
    if isinstance(row_or_dict, dict):
        return f"{row_or_dict['name']}||{str(row_or_dict.get('reference') or '').strip()}"
    return f"{row_or_dict.name}||{str(getattr(row_or_dict, 'reference', '') or '').strip()}"


async def _load_existing_by_name(session, ModelCls, style: SheetStyle) -> dict[str, object]:
    """Preload all seeded (`owner_id IS NULL`) rows for a (Model, style) in one query.

    Avoids issuing one SELECT per catalog row (hundreds of remote DB round-trips
    when reseeding against hosted Postgres like Supabase).
    """
    stmt = select(ModelCls).where(
        ModelCls.source == style.value,
        ModelCls.owner_id.is_(None),
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {_cache_key_for(ModelCls, row): row for row in rows}


def _upsert_cached_row(
    session,
    ModelCls,
    style: SheetStyle,
    parsed_row: dict,
    existing_by_name: dict[str, object],
) -> str:
    """Upsert one seeded row using the preloaded `existing_by_name` cache."""
    key = _cache_key_for(ModelCls, parsed_row)
    obj = existing_by_name.get(key)
    if obj is not None:
        for k, v in parsed_row.items():
            setattr(obj, k, v)
        return "updated"
    parsed_row["source"] = style.value
    obj = ModelCls(**parsed_row)
    session.add(obj)
    existing_by_name[key] = obj
    return "inserted"


async def ingest_json_file(session, filepath: str) -> dict[str, int]:
    """Ingest a rich JSON rulebook catalog file (`{"style", "kind", "items": [...]}`).

    Non-string values on string-typed ORM columns (e.g. structured dicts/lists
    on `GlobalAbility.features` or `GlobalItem.effects`) are JSON-serialized
    automatically so rich catalog metadata round-trips cleanly.
    """
    with open(filepath, "r", encoding="utf-8") as f:
        payload = json.load(f)

    if not isinstance(payload, dict) or "items" not in payload:
        print(f"Skipping malformed JSON catalog {filepath}")
        return {"inserted": 0, "updated": 0}

    style = SheetStyle(payload["style"])
    kind = str(payload.get("kind", "")).strip().lower()
    ModelCls = _JSON_KIND_TO_MODEL.get(kind)
    if ModelCls is None:
        print(f"Skipping unknown JSON catalog kind {kind!r} in {filepath}")
        return {"inserted": 0, "updated": 0}

    valid_cols = {c.name: c for c in ModelCls.__table__.columns}
    existing_by_name = await _load_existing_by_name(session, ModelCls, style)
    counts = {"inserted": 0, "updated": 0}
    print(f"Ingesting {os.path.basename(filepath)} ({kind}) as {style.value}...")

    for raw in payload["items"]:
        required_key = "title" if ModelCls is GlobalCard else "name"
        if not isinstance(raw, dict) or not raw.get(required_key):
            continue
        parsed_row: dict = {}
        for k, v in raw.items():
            if k not in valid_cols or k in {"id", "source", "owner_id", "created_at", "updated_at"}:
                continue
            if k == "attribute" and ModelCls is GlobalSkill and isinstance(v, str):
                parsed_row[k] = normalize_attribute(v)
            elif isinstance(v, (dict, list)) and isinstance(valid_cols[k].type, String):
                parsed_row[k] = json.dumps(v, ensure_ascii=False)
            elif v is not None and isinstance(valid_cols[k].type, String) and not isinstance(v, str):
                # Postgres / asyncpg strictly rejects ints for VARCHAR columns (SQLite hides this).
                parsed_row[k] = str(v)
            else:
                parsed_row[k] = v

        if "reference" in valid_cols and not parsed_row.get("reference"):
            parsed_row["reference"] = ""

        # For JSON armor rows that supply numeric `base_ac` directly (e.g. SRA2
        # flat armor ratings), preserve it rather than running 5e AC regex parsing.
        if ModelCls is GlobalArmor and "base_ac" not in parsed_row and parsed_row.get("armor_class"):
            base_ac, dex_cap, is_shield = parse_armor_stats(
                parsed_row.get("type"),
                parsed_row.get("armor_class"),
                raw.get("max_dex"),
            )
            parsed_row["base_ac"] = base_ac
            parsed_row["dex_cap"] = dex_cap
            parsed_row["is_shield"] = is_shield

        # Handle optional `supersedes_reference` (string or list of strings) so updated
        # rulebook editions cleanly replace superseded seeded rows in-place on re-ingest
        # without leaving duplicate entries behind in existing databases.
        raw_sup = raw.get("supersedes_reference")
        if raw_sup and ModelCls is not GlobalCard:
            sup_refs = [raw_sup] if isinstance(raw_sup, str) else list(raw_sup)
            new_key = _cache_key_for(ModelCls, parsed_row)
            for old_ref in sup_refs:
                old_key = f"{parsed_row['name']}||{str(old_ref or '').strip()}"
                if old_key != new_key and old_key in existing_by_name:
                    old_obj = existing_by_name.pop(old_key)
                    if new_key not in existing_by_name:
                        # Repoint in place so UUIDs stay stable across re-ingests
                        existing_by_name[new_key] = old_obj
                    else:
                        await session.delete(old_obj)

        status = _upsert_cached_row(session, ModelCls, style, parsed_row, existing_by_name)
        counts[status] += 1

    return counts


async def ingest_file(session, filepath: str) -> dict[str, int]:
    """Ingest a single JSON catalog file (non-JSON files are skipped)."""
    if filepath.lower().endswith(".json"):
        return await ingest_json_file(session, filepath)
    print(f"Skipping non-JSON catalog file {os.path.basename(filepath)}")
    return {"inserted": 0, "updated": 0}


async def run_ingestion_in_session(session, data_dir: str, *, on_progress=None) -> dict[str, int]:
    """Ingest all `**/*.json` catalogs under `data_dir` using an existing session.

    Optional `on_progress(completed: int, total: int, label: str, report: dict)` callback
    is invoked after each file (and right before commit) so callers like the Admin UI
    can stream live progress bars over WebSocket.
    """
    files = sorted(glob.glob(os.path.join(data_dir, "**", "*.json"), recursive=True))
    total = len(files)
    report = {"files": total, "inserted": 0, "updated": 0}
    if not files:
        print(f"No JSON catalog files found in {data_dir}")
        return report

    for idx, f in enumerate(files, start=1):
        rel_name = os.path.relpath(f, data_dir).replace("\\", "/")
        c = await ingest_json_file(session, f)
        report["inserted"] += c["inserted"]
        report["updated"] += c["updated"]
        if on_progress is not None:
            on_progress(idx, total, rel_name, dict(report))
            await asyncio.sleep(0)

    if on_progress is not None:
        on_progress(total, total, "Committing to database…", dict(report))
        await asyncio.sleep(0)

    await session.commit()
    return report


async def run_ingestion(data_dir: str) -> dict[str, int]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session_factory() as session:
        report = await run_ingestion_in_session(session, data_dir)
    print(f"Ingestion complete ({report['files']} files, +{report['inserted']} inserted, ~{report['updated']} updated).")
    return report


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m app.cli.ingest <data_dir>")
        sys.exit(1)

    get_settings()
    asyncio.run(run_ingestion(sys.argv[1]))
