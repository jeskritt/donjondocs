"""
AI Helper Docstring
Purpose: Automation pipeline for parsing CSV game data (Weapons, Armor, Classes, Skills, Items, Attributes) into SQLite lookup tables. Extracts armor AC stats (base_ac, dex_cap, is_shield) from CSV formats.
Interactions:
- `app.models.char_sheet.py`: Uses `GlobalClass` and others as the core ORM objects for `session.add`.
- `app.database.py`: Establishes its own async pipeline during module runtime.
"""

import asyncio
import csv
import glob
import json
import os
import re
import sys

from sqlalchemy import String, select

from app.config import get_settings
from app.database import async_session_factory, engine, Base
from app.schemas.char_sheet_global import SheetStyle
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
    GlobalDestiny
)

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


def get_style_from_filename(filename: str) -> SheetStyle:
    low = filename.lower()
    if "2024" in low or "srd52" in low or "dnd2024" in low:
        return SheetStyle.DND5E_2024
    elif "phb2014" in low:
        return SheetStyle.DND5E
    elif "levelup" in low or "a5e" in low:
        return SheetStyle.A5E
    elif "shadowdark" in low:
        return SheetStyle.SHADOWDARK
    elif "um5" in low or "ultramodern" in low:
        return SheetStyle.UM5
    elif "voidrunner" in low:
        return SheetStyle.VOIDRUNNER
    elif "genefunk" in low:
        return SheetStyle.GENEFUNK
    elif "carbon" in low:
        return SheetStyle.CARBON
    elif "sra2" in low or "anarchy" in low:
        return SheetStyle.SHADOWRUN_ANARCHY_2
    return SheetStyle.DND5E # default

from app.services.inventory_helpers import parse_armor_stats  # noqa: F401 (re-exported for callers)


def normalize_key(key: str) -> str:
    key = key.lower().strip()
    if 'name' in key and 'weapon' in key: return 'name'
    if 'name' in key and 'armor' in key: return 'name'
    if 'type' in key and 'weapon' in key: return 'type'
    if 'type' in key and 'armor' in key: return 'type'
    if 'cost' in key: return 'value'
    if 'properties' in key: return 'notes'
    if 'armor class' in key or 'ac' in key: return 'armor_class'
    if 'strength' in key: return 'strength_requirement'
    if 'stealth' in key: return 'disadvantage_on_stealth'
    if 'item' == key: return 'name'
    # Skills CSV columns
    if key == 'skill': return 'name'
    if key == 'ability': return 'attribute'
    if 'example uses' in key: return 'example_uses'
    return key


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
}


async def _load_existing_by_name(session, ModelCls, style: SheetStyle) -> dict[str, object]:
    """Preload all seeded (`owner_id IS NULL`) rows for a (Model, style) in one query.

    Avoids issuing one SELECT per CSV/JSON row (hundreds of remote DB round-trips
    when reseeding against hosted Postgres like Supabase).
    """
    stmt = select(ModelCls).where(
        ModelCls.source == style.value,
        ModelCls.owner_id.is_(None),
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {row.name: row for row in rows}


def _upsert_cached_row(
    session,
    ModelCls,
    style: SheetStyle,
    parsed_row: dict,
    existing_by_name: dict[str, object],
) -> str:
    """Upsert one seeded row using the preloaded `existing_by_name` cache."""
    name = parsed_row["name"]
    obj = existing_by_name.get(name)
    if obj is not None:
        for k, v in parsed_row.items():
            setattr(obj, k, v)
        return "updated"
    parsed_row["source"] = style.value
    obj = ModelCls(**parsed_row)
    session.add(obj)
    existing_by_name[name] = obj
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
        if not isinstance(raw, dict) or not raw.get("name"):
            continue
        parsed_row: dict = {}
        for k, v in raw.items():
            if k not in valid_cols or k in {"id", "source", "owner_id", "created_at", "updated_at"}:
                continue
            if k == "attribute" and ModelCls is GlobalSkill and isinstance(v, str):
                parsed_row[k] = normalize_attribute(v)
            elif isinstance(v, (dict, list)):
                parsed_row[k] = json.dumps(v, ensure_ascii=False)
            elif v is not None and isinstance(valid_cols[k].type, String) and not isinstance(v, str):
                # Postgres / asyncpg strictly rejects ints for VARCHAR columns (SQLite hides this).
                parsed_row[k] = str(v)
            else:
                parsed_row[k] = v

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

        status = _upsert_cached_row(session, ModelCls, style, parsed_row, existing_by_name)
        counts[status] += 1

    return counts


async def ingest_file(session, filepath: str) -> dict[str, int]:
    if filepath.lower().endswith(".json"):
        return await ingest_json_file(session, filepath)

    filename = os.path.basename(filepath)
    style = get_style_from_filename(filename)

    if "armor" in filename:
        ModelCls = GlobalArmor
    elif "weapon" in filename:
        ModelCls = GlobalWeapon
    elif "equipment" in filename:
        ModelCls = GlobalItem
    elif "classes" in filename:
        ModelCls = GlobalClass
    elif "attributes" in filename:
        ModelCls = GlobalAttribute
    elif "skills" in filename:
        ModelCls = GlobalSkill
    else:
        print(f"Skipping unknown file prefix for {filename}")
        return {"inserted": 0, "updated": 0}

    print(f"Ingesting {filename} as {style.value}...")

    valid_keys = [c.name for c in ModelCls.__table__.columns]
    existing_by_name = await _load_existing_by_name(session, ModelCls, style)
    counts = {"inserted": 0, "updated": 0}

    with open(filepath, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            parsed_row = {}
            raw_max_dex = None
            for k, v in row.items():
                if not k: continue
                norm_k = normalize_key(k)
                if k.strip().lower().replace(' ', '') in {'maxdex', 'max_dex'}:
                    raw_max_dex = v
                if norm_k in valid_keys:
                    if norm_k == 'disadvantage_on_stealth':
                        parsed_row[norm_k] = "Yes" if "Disadvantage" in str(v) else None
                    elif norm_k == 'attribute' and ModelCls is GlobalSkill:
                        parsed_row[norm_k] = normalize_attribute(v)
                    else:
                        parsed_row[norm_k] = v

            if ModelCls is GlobalArmor:
                base_ac, dex_cap, is_shield = parse_armor_stats(
                    parsed_row.get('type'),
                    parsed_row.get('armor_class'),
                    raw_max_dex,
                )
                parsed_row['base_ac'] = base_ac
                parsed_row['dex_cap'] = dex_cap
                parsed_row['is_shield'] = is_shield

            if 'name' not in parsed_row: continue
            status = _upsert_cached_row(session, ModelCls, style, parsed_row, existing_by_name)
            counts[status] += 1

    return counts


async def run_ingestion_in_session(session, data_dir: str, *, on_progress=None) -> dict[str, int]:
    """Ingest all `*.csv` and `**/*.json` catalogs under `data_dir` using an existing session.

    Optional `on_progress(completed: int, total: int, label: str, report: dict)` callback
    is invoked after each file (and right before commit) so callers like the Admin UI
    can stream live progress bars over WebSocket.
    """
    csv_files = sorted(glob.glob(os.path.join(data_dir, "*.csv")))
    json_files = sorted(glob.glob(os.path.join(data_dir, "**", "*.json"), recursive=True))
    files = csv_files + json_files
    total = len(files)
    report = {"files": total, "inserted": 0, "updated": 0}
    if not files:
        print(f"No CSV or JSON files found in {data_dir}")
        return report

    for idx, f in enumerate(files, start=1):
        rel_name = os.path.relpath(f, data_dir).replace("\\", "/")
        c = await ingest_file(session, f)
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
