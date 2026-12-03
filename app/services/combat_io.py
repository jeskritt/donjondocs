"""
AI Helper Docstring
Purpose: Versioned JSON export/import helpers for individual Combat Encounters and multi-encounter Adventure Packs (exported from an Encounter Group). Sanitizes filenames, enforces size/version caps, regenerates fresh internal UUIDs on import, and strips private character source_ids so shared files remain self-contained and safe across users.
Interactions:
- `app.services.combat_service`: calls `build_encounter_export`, `build_adventure_pack_export`, and `parse_combat_import`.
- `app.ui.pages.combat` & `app.api.combat_routes`: download filenames and upload size validation (`MAX_IMPORT_BYTES`).
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Callable, Literal

from pydantic import ValidationError

from app.models.combat import CombatEncounter
from app.schemas.combat import CombatEncounterState
from app.services._errors import CombatServiceError
from app.services.combat_conditions import resolve_style

EXPORT_VERSION = 1
MAX_IMPORT_BYTES = 2 * 1024 * 1024  # 2 MiB (Adventure Packs may hold many encounters + inline stat blocks)
MAX_PACK_ENCOUNTERS = 100

_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_stem(name: str, fallback: str) -> str:
    cleaned = _CTRL_CHARS_RE.sub("", name or "")
    cleaned = cleaned.replace('"', "").replace(";", "").replace("/", "_").replace("\\", "_")
    return cleaned.strip()[:80] or fallback


def export_encounter_filename(name: str) -> str:
    """Filename stem for a single encounter export (`<name>.encounter`)."""
    return f"{_sanitize_stem(name, 'encounter')}.encounter"


def export_pack_filename(group_name: str) -> str:
    """Filename stem for an Adventure Pack export (`<group>.adventure`)."""
    return f"{_sanitize_stem(group_name, 'adventure')}.adventure"


_MIGRATIONS: dict[int, Callable[[dict], dict]] = {}


def _migrate_state_data(data: dict, from_version: int) -> dict:
    if from_version > EXPORT_VERSION:
        raise CombatServiceError(
            f"Import version {from_version} is newer than supported (expected <= {EXPORT_VERSION}). "
            "Upgrade DonjonDocs to import this file.",
            status_code=400,
        )
    if from_version < 1:
        raise CombatServiceError("Import version must be >= 1.", status_code=400)
    current = data
    version = from_version
    while version < EXPORT_VERSION:
        migrator = _MIGRATIONS.get(version)
        if migrator is None:
            raise CombatServiceError(
                f"No migration available from encounter version {version} to {version + 1}.",
                status_code=400,
            )
        current = migrator(current)
        version += 1
    return current


def _sanitize_state_for_portability(state: CombatEncounterState, *, regenerate_ids: bool) -> CombatEncounterState:
    """Clone state with optional fresh UUIDs and stripped private character links."""
    gid_map: dict[str, str] = {}
    new_groups = []
    for g in state.init_groups:
        ng_id = str(uuid.uuid4()) if regenerate_ids else g.id
        gid_map[g.id] = ng_id
        new_groups.append(g.model_copy(update={"id": ng_id}))

    cid_map: dict[str, str] = {}
    new_combatants = []
    for c in state.combatants:
        nc_id = str(uuid.uuid4()) if regenerate_ids else c.id
        cid_map[c.id] = nc_id
        updates: dict[str, Any] = {
            "id": nc_id,
            "group_id": gid_map.get(c.group_id) if c.group_id else None,
        }
        # Strip private character sheet IDs when exporting/importing across accounts.
        if c.source_kind == "character":
            updates["source_kind"] = "custom"
            updates["source_id"] = None
        new_combatants.append(c.model_copy(deep=True, update=updates))

    new_active: str | None = None
    if state.active_slot_id:
        new_active = gid_map.get(state.active_slot_id) or cid_map.get(state.active_slot_id)

    return state.model_copy(
        update={
            "active_slot_id": new_active,
            "init_groups": new_groups,
            "combatants": new_combatants,
        }
    )


def build_encounter_export(row: CombatEncounter) -> dict:
    """Build a versioned single-encounter JSON export envelope."""
    state = CombatEncounterState.model_validate(row.state_data or {})
    clean_state = _sanitize_state_for_portability(state, regenerate_ids=False)
    return {
        "kind": "encounter",
        "version": EXPORT_VERSION,
        "name": row.name,
        "system_style": row.system_style,
        "state_data": clean_state.model_dump(mode="json"),
    }


def build_adventure_pack_export(group_name: str, encounters: list[CombatEncounter]) -> dict:
    """Build a versioned Adventure Pack JSON export envelope for an Encounter Group."""
    items = []
    for row in encounters:
        state = CombatEncounterState.model_validate(row.state_data or {})
        clean_state = _sanitize_state_for_portability(state, regenerate_ids=False)
        items.append(
            {
                "name": row.name,
                "system_style": row.system_style,
                "state_data": clean_state.model_dump(mode="json"),
            }
        )
    return {
        "kind": "adventure_pack",
        "version": EXPORT_VERSION,
        "group_name": group_name,
        "encounters": items,
    }


def _validate_one_entry(raw: Any, version: int, idx: int | None = None) -> tuple[str, str, CombatEncounterState]:
    prefix = f"encounters[{idx}]" if idx is not None else "encounter"
    if not isinstance(raw, dict):
        raise CombatServiceError(f"Invalid {prefix}: expected an object.", status_code=400)
    raw_name = str(raw.get("name") or "").strip()
    name = raw_name[:120] if raw_name else "Imported Encounter"
    style = resolve_style(str(raw.get("system_style") or "")).value
    raw_state = raw.get("state_data")
    if not isinstance(raw_state, dict):
        raise CombatServiceError(f"Missing or invalid 'state_data' in {prefix}.", status_code=400)
    migrated = _migrate_state_data(dict(raw_state), version)
    try:
        validated = CombatEncounterState.model_validate(migrated)
    except ValidationError as exc:
        raise CombatServiceError(f"Validation failed for {prefix} ({name!r}): {exc.errors()[0]['msg']}", status_code=400) from exc
    fresh = _sanitize_state_for_portability(validated, regenerate_ids=True)
    return name, style, fresh


def parse_combat_import(
    envelope: Any,
) -> tuple[Literal["encounter", "adventure_pack"], str | None, list[tuple[str, str, CombatEncounterState]]]:
    """Validate an uploaded single-encounter or Adventure Pack JSON envelope.

    Returns `(kind, group_name_or_none, [(name, system_style, state), ...])`.
    """
    if not isinstance(envelope, dict):
        raise CombatServiceError("Import file must contain a JSON object.", status_code=400)

    version = envelope.get("version", EXPORT_VERSION)
    if isinstance(version, bool) or not isinstance(version, int):
        raise CombatServiceError("Envelope 'version' must be an integer.", status_code=400)
    if version > EXPORT_VERSION or version < 1:
        raise CombatServiceError(
            f"Unsupported import version {version} (expected 1..{EXPORT_VERSION}).",
            status_code=400,
        )

    kind = envelope.get("kind")
    if kind == "adventure_pack" or (kind is None and isinstance(envelope.get("encounters"), list)):
        raw_list = envelope.get("encounters")
        if not isinstance(raw_list, list) or not raw_list:
            raise CombatServiceError("Adventure Pack must contain a non-empty 'encounters' list.", status_code=400)
        if len(raw_list) > MAX_PACK_ENCOUNTERS:
            raise CombatServiceError(
                f"Adventure Pack exceeds maximum of {MAX_PACK_ENCOUNTERS} encounters.",
                status_code=400,
            )
        group_name = str(envelope.get("group_name") or "").strip()[:120] or "Imported Adventure"
        parsed = [_validate_one_entry(item, version, idx=i) for i, item in enumerate(raw_list)]
        return "adventure_pack", group_name, parsed

    if kind == "encounter" or (kind is None and isinstance(envelope.get("state_data"), dict)):
        entry = _validate_one_entry(envelope, version)
        return "encounter", None, [entry]

    raise CombatServiceError(
        "Unrecognized combat import file. Expected a DonjonDocs encounter or adventure pack export.",
        status_code=400,
    )
