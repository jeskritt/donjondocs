"""
AI Helper Docstring
Purpose: NiceGUI page at `/creatures` — the Creature Catalog. Lists every creature visible to the current user (own + public), with click-to-expand PHB-style stat-block rendering, per-creature search/filter, import/export, copy, and a "parse stat block" action that runs `creature_parser.parse_stat_block` against the body and applies the extracted metadata.
Interactions:
- `app.services.creature_service`: CRUD + visibility.
- `app.services.creature_parser.parse_stat_block`: best-effort metadata extraction.
- `app.services.creature_io.export_filename_for`: download filename.
- `app.schemas.char_sheet_global.{CREATURE_TYPES, CREATURE_SIZES}`: canonical lists for the select inputs.
- `app/ui/components/sheet/stat_block_template.md`: seed body for new creatures.

Visibility rules at the UI layer:
- Owner sees Edit + Delete icons (alongside Copy + Export available to everyone visible).
- Non-owners viewing a public creature see only Copy + Export.
- Public/private chip shows status on creatures the current user *owns*; foreign public rows are unchipped to keep the grid quiet.
"""

"""Creature catalog page."""

import json
import logging
from pathlib import Path

from nicegui import app, ui

from app.user_roles import UserRole
from app.schemas.char_sheet_global import CREATURE_SIZES, CREATURE_TYPES
from app.schemas.creature import CreatureCreate, CreatureUpdate
from app.services._errors import CreatureServiceError
from app.services.combat_difficulty import MONSTER_ROLE_OPTIONS, monster_role_badge_label
from app.services.creature_io import (
    EXPORT_VERSION,
    MAX_IMPORT_BYTES,
    export_filename_for,
    migrate_creature_data,
)
from app.services.creature_parser import detect_ambiguous_minion_hint, parse_stat_block
from app.services.creature_service import (
    copy_creature,
    create_creature,
    delete_creature,
    get_creature,
    get_owner_username_map,
    list_creatures_visible_to,
    update_creature,
)
from app.rule_systems import SheetStyle, short_label_for_style
from app.services.library_browser_service import get_system_creature_by_id, is_five_e_key
from app.services.monster_forge_engine import is_five_e_forgeable_markdown
from app.services.session import service_session
from app.ui.auth import current_user_context
from app.ui.async_helpers import defer_load
from app.ui.components.creature_library_seed import (
    build_seeded_creature_payload,
    open_creature_library_seed_dialog,
)
from app.ui.components.header import build_header
from app.ui.components.sheet.helpers import render_markdown
from app.ui.components.sidebar import build_sidebar
from app.ui.components.system_bestiary_tab import build_system_bestiary_tab
from app.ui.components.templates_malice_tab import build_templates_malice_tab
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success

logger = logging.getLogger(__name__)


# Same templates used to seed the Ally body — the catalog and the in-character
# stat blocks share authoring conventions, so they share the seed files.
# "monster" is the default; "vehicle" seeds a mech/starship/airship stat block.
_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "components" / "sheet"
_TEMPLATES = {
    "monster": "stat_block_template.md",
    "a5e monster": "a5e_stat_block_template.md",
    "cyberpunk 5e npc": "cyberpunk_stat_block_template.md",
    "shadowdark monster": "shadowdark_stat_block_template.md",
    "draw steel creature": "draw_steel_stat_block_template.md",
    "daggerheart adversary": "daggerheart_adversary_template.md",
    "daggerheart environment": "daggerheart_environment_template.md",
    "vehicle": "vehicle_stat_block_template.md",
    "shadowrun threat": "sra2_stat_block_template.md",
}


def _read_template(kind: str = "monster") -> str:
    fname = _TEMPLATES.get(kind, _TEMPLATES["monster"])
    return (_TEMPLATE_DIR / fname).read_text(encoding="utf-8")


TAB_USER_CATALOG = "User Catalog"
TAB_SYSTEM_BESTIARY = "System Bestiary"
TAB_TEMPLATES_MALICE = "Templates & Malice"


@ui.page("/creatures")
async def creatures_page(tab: str = ""):
    """Render the multi-page Creature Catalog (User Catalog, System Bestiary, Templates & Malice)."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Creature Catalog — DonjonDocs")

    build_header()
    build_sidebar()

    tab_low = (tab or "").strip().lower()
    initial_tab = (
        TAB_SYSTEM_BESTIARY
        if tab_low in {"bestiary", "system", "library"}
        else (TAB_TEMPLATES_MALICE if tab_low in {"templates", "malice"} else TAB_USER_CATALOG)
    )

    # In-memory state mirrored from the DB on each `_reload`. Lookup by id
    # keeps the per-card handlers cheap and avoids capturing stale rows.
    state: dict = {
        "active_tab": initial_tab,
        "rows": [],            # list of dicts produced by _row_to_dict
        "owner_usernames": {}, # owner_id -> username for "Owned by" display
        "filter_q": "",
        "filter_type": None,
        "filter_size": None,
        "expanded": set(),     # ids of currently-expanded cards
    }

    def _row_to_dict(row) -> dict:
        return {
            "id": row.id,
            "owner_id": row.owner_id,
            "name": row.name,
            "body_md": row.body_md,
            "creature_type": row.creature_type,
            "size": row.size,
            "challenge_rating": row.challenge_rating,
            "monster_role": row.monster_role or "standard",
            "habitat": row.habitat,
            "is_public": row.is_public,
            "columns": row.columns,
            "forge_data": row.forge_data,
        }

    async def _reload():
        async with service_session() as session:
            rows = await list_creatures_visible_to(session, user)
            state["rows"] = [_row_to_dict(r) for r in rows]
            state["owner_usernames"] = await get_owner_username_map(session, rows)
        _card_list.refresh()

    def _visible_rows() -> list[dict]:
        rows = state["rows"]
        q = (state["filter_q"] or "").strip().lower()
        t = state["filter_type"]
        s = state["filter_size"]
        out = []
        for r in rows:
            if q and q not in r["name"].lower():
                continue
            if t:
                chips = {c.strip().lower() for c in r["creature_type"].split(",")}
                if t.lower() not in chips:
                    continue
            if s and r["size"].lower() != s.lower():
                continue
            out.append(r)
        return out

    def _open_editor(existing: dict | None, seeded: dict | None = None):
        """Open the create/edit dialog. `existing` None → create, else patch.

        When `seeded` is supplied for a new creature (via "Clone from Library"),
        pre-populates name, metadata, and Markdown body from the seeded library entry.
        """
        is_new = existing is None
        src = existing if not is_new else (seeded or {})
        seed_body = (src.get("body_md") if src else None) if not is_new or seeded else _read_template()
        if seed_body is None:
            seed_body = _read_template()
        # Decompose the comma-joined type into a list for the multi-select.
        raw_types = src.get("creature_type") or ""
        initial_types = [t.strip() for t in raw_types.split(",") if t.strip()]

        with ui.context.client.content:
            dialog = ui.dialog()
            dialog.on("hide", lambda: dialog.delete() if not dialog.is_deleted else None)
        with dialog, ui.card().classes("w-full max-w-3xl").style(DIALOG_CARD_STYLE):
            ui.label("New Creature" if is_new else "Edit Creature").classes(
                "text-lg font-bold mb-2 text-white"
            )

            name_in = ui.input("Name*", value=(src.get("name") or "")).props("dense").classes("w-full")

            with ui.row().classes("w-full gap-2 flex-wrap"):
                size_in = ui.select(
                    options=list(CREATURE_SIZES),
                    value=(src.get("size") if src.get("size") in CREATURE_SIZES else None),
                    label="Size",
                    with_input=True,
                ).props("dense").classes("flex-1 min-w-[140px]")
                cr_in = ui.input(
                    "Challenge Rating",
                    value=(src.get("challenge_rating") or ""),
                    placeholder="0, 1/8, 1/4, 1/2, 1, 2, …",
                ).props("dense").classes("flex-1 min-w-[140px]")
                init_role = src.get("monster_role") if src.get("monster_role") in MONSTER_ROLE_OPTIONS else "standard"
                role_in = ui.select(
                    options=dict(MONSTER_ROLE_OPTIONS),
                    value=init_role,
                    label="Monster Role",
                ).props("dense options-dense").classes("flex-1 min-w-[180px]").tooltip(
                    "Explicit combat difficulty role (automatically carried into the Combat Tracker)"
                )

            type_in = ui.select(
                options=list(CREATURE_TYPES),
                value=initial_types,
                label="Type",
                multiple=True,
                with_input=True,
            ).props("dense use-chips").classes("w-full")

            habitat_in = ui.input(
                "Habitat",
                value=(src.get("habitat") or "Any"),
                placeholder="Any (or comma-separated list)",
            ).props("dense").classes("w-full")

            with ui.row().classes("w-full items-center gap-4"):
                public_in = ui.checkbox(
                    "Public — visible to all logged-in users",
                    value=(bool(existing["is_public"]) if existing else False),
                )
                ui.label("Columns:").classes("text-sm text-gray-400 ml-4")
                columns_in = ui.toggle(
                    options=[1, 2],
                    value=(existing["columns"] if existing else 1),
                ).props("dense unelevated").classes("ml-2")

            body_in = ui.textarea("Body (Markdown)", value=seed_body).props(
                "dense outlined autogrow input-style='font-family: monospace; font-size: 12px;'"
            ).classes("w-full")
            ui.label("Body field supports Markdown — homebrewery stat block recommended.").classes(
                "text-xs text-gray-500 -mt-2"
            )

            # New creatures can seed from a Monster or Vehicle/mech template. Only
            # swap the body while it's still an untouched seed (or empty) so we
            # never clobber what the user has typed.
            if is_new:
                _seed_bodies = {_read_template(kind).strip() for kind in _TEMPLATES}

                def _swap_template(e):
                    body = (body_in.value or "").strip()
                    if body and body not in _seed_bodies:
                        return
                    body_in.set_value(_read_template((e.value or "Monster").lower()))

                def _apply_library_seed(payload: dict[str, str]):
                    name_in.set_value(payload.get("name") or "")
                    body_in.set_value(payload.get("body_md") or "")
                    sz = payload.get("size") or ""
                    size_in.set_value(sz if sz in CREATURE_SIZES else None)
                    raw_t = payload.get("creature_type") or ""
                    type_in.set_value([t.strip() for t in raw_t.split(",") if t.strip()])
                    cr_in.set_value(payload.get("challenge_rating") or "")
                    seeded_role = payload.get("monster_role") or "standard"
                    role_in.set_value(seeded_role if seeded_role in MONSTER_ROLE_OPTIONS else "standard")
                    notify_success(f"Seeded {payload.get('name')!r} from System Library")

                with ui.row().classes("w-full items-center justify-between gap-2 -mt-1 flex-wrap"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label("Seed template:").classes("text-xs text-gray-500")
                        ui.select(
                            options=[
                                "Monster",
                                "A5e Monster",
                                "Cyberpunk 5e NPC",
                                "Shadowdark Monster",
                                "Draw Steel Creature",
                                "Daggerheart Adversary",
                                "Daggerheart Environment",
                                "Vehicle",
                                "Shadowrun Threat",
                            ],
                            value="Monster",
                            on_change=_swap_template,
                        ).props("dense options-dense").classes("w-48")
                    ui.button(
                        "Seed from System Library…",
                        icon="menu_book",
                        on_click=lambda: open_creature_library_seed_dialog(user, _apply_library_seed),
                        color=None,
                    ).props("flat dense").classes("text-amber-300")

            def _prompt_minion_role_picker():
                """Prompt the user to choose which minion/horde rule applies when generic minion text is detected."""
                with ui.context.client.content:
                    pick_dlg = ui.dialog()
                    pick_dlg.on("hide", lambda: pick_dlg.delete() if not pick_dlg.is_deleted else None)
                with pick_dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
                    ui.label("Minion Detected in Stat Block").classes("text-base font-bold text-amber-300")
                    ui.label(
                        "This stat block mentions minion rules, but could match more than one minion system. "
                        "Choose the Monster Role to use in Combat Difficulty calculators:"
                    ).classes("text-xs text-slate-300 mt-1 mb-2")

                    def _pick(role_key: str):
                        role_in.set_value(role_key)
                        lbl = MONSTER_ROLE_OPTIONS.get(role_key, role_key)  # type: ignore[arg-type]
                        notify_success(f"Monster Role set to {lbl}")
                        pick_dlg.close()

                    with ui.column().classes("w-full gap-1.5"):
                        for rk, desc in (
                            ("minion_mcdm", "MCDM Minion (Flee, Mortals! — 5/8/10:1)"),
                            ("minion_1hp", "1-HP Minion (Classic 4e/5e — 4:1)"),
                            ("minion_um5", "UM5 Minion (Ultramodern5 — 3:1)"),
                            ("minion_um5_drone", "UM5 Drone Minion (More Than Expected — 4:1)"),
                            ("horde", "A5e Horde Monster (MoMe II — 40%/20%)"),
                            ("standard", "Keep as Standard Monster"),
                        ):
                            ui.button(
                                desc,
                                on_click=lambda key=rk: _pick(key),
                                color="indigo-9" if rk != "standard" else None,
                            ).props(
                                ("unelevated dense no-caps" if rk != "standard" else "flat dense no-caps")
                            ).classes("w-full justify-start text-xs" + (" text-slate-400" if rk == "standard" else ""))
                pick_dlg.open()

            async def _apply_parser():
                """Run the parser against the current textarea content and
                populate matched metadata fields. Does NOT save — user must
                still click Save to persist."""
                raw_body = body_in.value or ""
                parsed = parse_stat_block(raw_body)
                ambiguous_minion = detect_ambiguous_minion_hint(raw_body)
                if not parsed and not ambiguous_minion:
                    notify_error("Couldn't extract any stat-block fields.")
                    return
                applied = []
                if "name" in parsed:
                    name_in.set_value(parsed["name"]); applied.append("name")
                if "size" in parsed:
                    size_in.set_value(parsed["size"]); applied.append("size")
                if "creature_type" in parsed:
                    types_list = [t.strip() for t in parsed["creature_type"].split(",") if t.strip()]
                    type_in.set_value(types_list); applied.append("type")
                if "challenge_rating" in parsed:
                    cr_in.set_value(parsed["challenge_rating"]); applied.append("CR")
                if "monster_role" in parsed and parsed["monster_role"] in MONSTER_ROLE_OPTIONS:
                    role_in.set_value(parsed["monster_role"])
                    applied.append(f"role ({monster_role_badge_label(parsed['monster_role']) or parsed['monster_role']})")
                if applied:
                    notify_success(f"Updated from stat block: {', '.join(applied)}")
                if ambiguous_minion:
                    _prompt_minion_role_picker()

            save_guard = {"in_flight": False}

            async def _save_click():
                if save_guard["in_flight"]:
                    return
                name = (name_in.value or "").strip()
                if not name:
                    notify_error("Name is required.")
                    return
                save_guard["in_flight"] = True
                try:
                    # Multi-select returns a list — join into the canonical CSV.
                    types_value = ", ".join(type_in.value or []) if type_in.value else ""
                    selected_role = role_in.value if role_in.value in MONSTER_ROLE_OPTIONS else "standard"
                    async with service_session() as session:
                        try:
                            if is_new:
                                payload = CreatureCreate(
                                    name=name,
                                    body_md=body_in.value or "",
                                    creature_type=types_value,
                                    size=size_in.value or "",
                                    challenge_rating=(cr_in.value or "").strip(),
                                    monster_role=selected_role,  # type: ignore[arg-type]
                                    habitat=(habitat_in.value or "Any").strip() or "Any",
                                    is_public=bool(public_in.value),
                                    columns=int(columns_in.value or 1),
                                )
                                await create_creature(session, user, payload)
                            else:
                                patch = CreatureUpdate(
                                    name=name,
                                    body_md=body_in.value or "",
                                    creature_type=types_value,
                                    size=size_in.value or "",
                                    challenge_rating=(cr_in.value or "").strip(),
                                    monster_role=selected_role,  # type: ignore[arg-type]
                                    habitat=(habitat_in.value or "Any").strip() or "Any",
                                    is_public=bool(public_in.value),
                                    columns=int(columns_in.value or 1),
                                )
                                await update_creature(session, existing["id"], patch, user)
                        except CreatureServiceError as exc:
                            notify_error(exc.message)
                            return
                        except Exception as exc:
                            logger.exception("creature save failed")
                            notify_error(f"Save failed: {exc}")
                            return
                    notify_success("Saved")
                    dialog.close()
                    await _reload()
                finally:
                    save_guard["in_flight"] = False

            with ui.row().classes("w-full justify-between mt-3 gap-2"):
                ui.button(
                    "Update from stat block",
                    icon="auto_fix_high",
                    on_click=_apply_parser,
                    color=None,
                ).props("flat").classes("text-indigo-400")
                with ui.row().classes("gap-2"):
                    ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")
                    ui.button("Save", on_click=_save_click).props("unelevated color=primary")
        dialog.open()

    def _confirm_delete(creature: dict):
        with ui.dialog() as dialog, ui.card().classes("w-full max-w-sm").style(
            "background: #1E1E2E; border: 1px solid rgba(239, 68, 68, 0.3); border-radius: 12px;"
        ):
            ui.label("Delete Creature").classes("text-lg font-semibold mb-2 text-red-500")
            ui.label(f"Permanently delete {creature['name']!r}?").classes("text-slate-200")
            with ui.row().classes("w-full justify-end mt-4 gap-2"):
                ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")

                async def _do_delete():
                    async with service_session() as session:
                        try:
                            await delete_creature(session, creature["id"], user)
                        except CreatureServiceError as exc:
                            notify_error(exc.message)
                            return
                    notify_success(f"Deleted {creature['name']}")
                    dialog.close()
                    await _reload()

                ui.button("Delete", on_click=_do_delete, icon="delete_forever").props("unelevated").style(
                    "background: #EF4444 !important; border-radius: 8px;"
                )
        dialog.open()

    async def _do_copy(creature: dict):
        async with service_session() as session:
            try:
                new_row = await copy_creature(session, creature["id"], user)
            except CreatureServiceError as exc:
                notify_error(exc.message)
                return
        notify_success(f"Copied as {new_row.name!r}")
        await _reload()
        # Open the editor on the new row so the user can rename / tweak.
        new_dict = next((r for r in state["rows"] if r["id"] == new_row.id), None)
        if new_dict:
            _open_editor(new_dict)

    async def _do_export(creature: dict):
        async with service_session() as session:
            try:
                row = await get_creature(session, creature["id"], user)
            except CreatureServiceError as exc:
                notify_error(exc.message)
                return
        envelope = {
            "version": EXPORT_VERSION,
            "exported_at": row.updated_at.isoformat() if row.updated_at else None,
            "creature_data": {
                "name": row.name,
                "body_md": row.body_md,
                "creature_type": row.creature_type,
                "size": row.size,
                "challenge_rating": row.challenge_rating,
                "monster_role": row.monster_role or "standard",
                "habitat": row.habitat,
                "is_public": False,
                "columns": row.columns,
                "forge_data": row.forge_data,
            },
        }
        content = json.dumps(envelope, indent=2, default=str).encode()
        ui.download(content, filename=f"{export_filename_for(row.name)}.json")

    def _open_import_dialog():
        with ui.dialog() as dialog, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
            ui.label("Import Creature").classes("text-lg font-bold mb-2 text-white")
            ui.label("Upload a .json file exported from the Creature Catalog.").classes(
                "text-sm text-gray-400 mb-4"
            )

            async def _handle_upload(e):
                if e.file.size() > MAX_IMPORT_BYTES:
                    notify_error(f"Import file exceeds {MAX_IMPORT_BYTES} bytes.")
                    return
                try:
                    envelope = await e.file.json()
                except (json.JSONDecodeError, UnicodeDecodeError):
                    notify_error("Invalid JSON file.")
                    return
                if not isinstance(envelope, dict) or "creature_data" not in envelope:
                    notify_error("Missing 'creature_data' in import file.")
                    return
                version = envelope.get("version", EXPORT_VERSION)
                if not isinstance(version, int):
                    notify_error("Envelope 'version' must be an integer.")
                    return
                try:
                    data = migrate_creature_data(dict(envelope["creature_data"]), version)
                except CreatureServiceError as exc:
                    notify_error(exc.message)
                    return
                except Exception:
                    notify_error("Creature data failed migration.")
                    return
                data["is_public"] = False
                try:
                    payload = CreatureCreate.model_validate(data)
                except Exception:
                    notify_error("Creature data failed validation.")
                    return
                async with service_session() as session:
                    try:
                        rec = await create_creature(session, user, payload)
                    except CreatureServiceError as exc:
                        notify_error(exc.message)
                        return
                notify_success(f"Imported {rec.name!r}")
                dialog.close()
                await _reload()

            ui.upload(
                on_upload=_handle_upload,
                on_rejected=lambda _: notify_error(
                    f"Upload rejected (only .json files up to {MAX_IMPORT_BYTES // (1024 * 1024)} MiB are accepted)."
                ),
                auto_upload=True,
                max_files=1,
                max_file_size=MAX_IMPORT_BYTES,
            ).props('accept=".json"').classes("w-full")
            with ui.row().classes("w-full justify-end mt-4"):
                ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")
        dialog.open()

    def _build_header_and_filters():
        """Render the User Catalog action bar + filter row.

        Kept outside `_card_list`'s refreshable so the search input is not
        torn down on every keystroke.
        """
        with ui.row().classes("w-full items-center justify-between mb-3 gap-3 flex-wrap"):
            ui.label("Your own & table-shared creatures, NPCs, and vehicles.").classes("text-sm text-slate-400")
            with ui.row().classes("gap-2 items-center flex-wrap"):
                ui.button(
                    "Monster Forge",
                    icon="hardware",
                    on_click=lambda: ui.navigate.to("/creatures/forge"),
                ).props("unelevated").style("background: #047857 !important; border-radius: 8px;").tooltip(
                    "Open the 5e Monster Forge studio (Forge of Foes CR scaling, equipment weapons & powers)"
                )
                ui.button(
                    "Clone from Library",
                    icon="menu_book",
                    on_click=lambda: open_creature_library_seed_dialog(
                        user,
                        lambda payload: _open_editor(None, seeded=payload),
                    ),
                ).props("unelevated").style("background: #B45309 !important; border-radius: 8px;")
                ui.button("Import", icon="upload", on_click=_open_import_dialog).props(
                    "unelevated"
                ).style("background: #374151 !important; border-radius: 8px;")
                ui.button(
                    "New Creature",
                    icon="add",
                    on_click=lambda: _open_editor(None),
                ).props("unelevated").style(
                    "background: #4F46E5 !important; border-radius: 8px;"
                )

        with ui.row().classes("w-full items-center gap-2 mb-4 flex-wrap"):
            search_in = ui.input(
                placeholder="Search name…",
                value=state["filter_q"],
            ).props("dense outlined clearable debounce=300").classes("flex-1 min-w-[200px]")
            search_in.on_value_change(
                lambda e: (state.__setitem__("filter_q", e.value or ""), _card_list.refresh())
            )
            type_filter = ui.select(
                options=list(CREATURE_TYPES),
                value=state["filter_type"],
                label="Type",
                clearable=True,
                with_input=True,
            ).props("dense").classes("min-w-[180px]")
            type_filter.on_value_change(
                lambda e: (state.__setitem__("filter_type", e.value), _card_list.refresh())
            )
            size_filter = ui.select(
                options=list(CREATURE_SIZES),
                value=state["filter_size"],
                label="Size",
                clearable=True,
            ).props("dense").classes("min-w-[140px]")
            size_filter.on_value_change(
                lambda e: (state.__setitem__("filter_size", e.value), _card_list.refresh())
            )

    @ui.refreshable
    def _card_list():
        """Refreshable scope is now just the empty-state + card grid.

        The filter inputs above are stable across `_card_list.refresh()`
        calls so focus / typed-in-progress text survives a refilter.
        """
        rows = _visible_rows()
        if not rows:
            ui.label(
                "No creatures yet. Click 'New Creature' to author one, 'Clone from Library' "
                "to seed from built-in bestiaries, or 'Import' to load an exported .json."
            ).classes("text-gray-400 italic mt-4")
            return

        with ui.column().classes("w-full gap-3"):
            for row in rows:
                _render_card(row)

    def _render_card(creature: dict):
        is_owner = creature["owner_id"] == user.id
        can_edit = is_owner or user.role == UserRole.ADMIN
        is_open = creature["id"] in state["expanded"]
        owner_username = state["owner_usernames"].get(creature["owner_id"], "")
        owner_label = "me" if is_owner else (owner_username or "another player")

        def _toggle():
            if creature["id"] in state["expanded"]:
                state["expanded"].discard(creature["id"])
            else:
                state["expanded"].add(creature["id"])
            _card_list.refresh()

        with ui.card().classes("w-full"):
            # Header row: name + badges on the left, action icons on the right.
            with ui.row().classes("w-full items-center justify-between cursor-pointer").on(
                "click", _toggle
            ):
                with ui.row().classes("items-center gap-3 flex-wrap"):
                    ui.icon("expand_more" if is_open else "chevron_right").classes("text-gray-400")
                    ui.label(creature["name"]).classes("text-base font-bold text-white")
                    if creature["size"]:
                        ui.badge(creature["size"], color="grey")
                    if creature["creature_type"]:
                        ui.badge(creature["creature_type"], color="indigo")
                    if creature["challenge_rating"]:
                        ui.badge(f"CR {creature['challenge_rating']}", color="amber").props("text-color=black")
                    role_lbl = monster_role_badge_label(creature.get("monster_role"))
                    if role_lbl:
                        ui.badge(role_lbl, color="amber-3").props("outline")
                    if creature.get("forge_data"):
                        ui.badge("Forge", color="green-4").props("outline").tooltip(
                            "Built with 5e Monster Forge — reopen losslessly to rescale CR or tweak gear"
                        )
                    # Owned-by chip — quietly indicates non-self ownership.
                    ui.label(f"Owned by: {owner_label}").classes("text-xs text-gray-500 ml-2")
                    # Public/private indicator (only on owned rows to keep the
                    # grid visually quiet for foreign public creatures).
                    if is_owner:
                        if creature["is_public"]:
                            ui.badge("Public", color="indigo").props("outline")
                        else:
                            ui.badge("Private", color="grey").props("outline")

                with ui.row().classes("gap-1").on("click.stop", lambda: None):
                    with ui.link(target=f"/creatures/{creature['id']}", new_tab=True).classes("no-underline"):
                        ui.button(icon="open_in_new").props("flat round dense").classes("text-cyan-300").tooltip(
                            "Open in new tab"
                        )
                    if can_edit:
                        has_forge = bool(creature.get("forge_data"))
                        if has_forge or is_five_e_forgeable_markdown(creature.get("body_md") or ""):
                            forge_lbl = "Edit in Monster Forge" if has_forge else "Open in Monster Forge"
                            ui.button(
                                icon="hardware",
                                on_click=lambda c=creature: ui.navigate.to(f"/creatures/forge/{c['id']}"),
                                color=None,
                            ).props(f"flat round dense aria-label='{forge_lbl}'").classes("text-emerald-300").tooltip(
                                "Edit in Monster Forge (lossless)" if has_forge else "Open in Monster Forge (import 5e Markdown)"
                            )
                        ui.button(
                            icon="edit",
                            on_click=lambda c=creature: _open_editor(c),
                        ).props("flat round dense").classes("text-gray-300").tooltip("Edit Markdown")
                    ui.button(
                        icon="content_copy",
                        on_click=lambda c=creature: _do_copy(c),
                    ).props("flat round dense").classes("text-gray-300").tooltip("Copy")
                    ui.button(
                        icon="download",
                        on_click=lambda c=creature: _do_export(c),
                    ).props("flat round dense").classes("text-gray-300").tooltip("Export")
                    if can_edit:
                        ui.button(
                            icon="delete",
                            on_click=lambda c=creature: _confirm_delete(c),
                        ).props("flat round dense").classes("text-red-400").tooltip("Delete")

            if is_open:
                ui.separator()
                if (creature["body_md"] or "").strip():
                    classes = "phb phb-cols-2" if creature["columns"] == 2 else "phb"
                    render_markdown(creature["body_md"], classes=f"w-full px-2 py-1 {classes}")
                else:
                    ui.label("(empty)").classes("text-gray-500 italic px-2 py-1")

    ensure_bestiary_ref: dict = {"fn": None}
    ensure_templates_ref: dict = {"fn": None}

    async def _on_tab_change(e) -> None:
        val = str(e.value or TAB_USER_CATALOG)
        state["active_tab"] = val
        if val == TAB_SYSTEM_BESTIARY and callable(ensure_bestiary_ref["fn"]):
            await ensure_bestiary_ref["fn"]()
        elif val == TAB_TEMPLATES_MALICE and callable(ensure_templates_ref["fn"]):
            await ensure_templates_ref["fn"]()

    def _clone_from_bestiary(payload: dict[str, str]) -> None:
        _open_editor(None, seeded=payload)

    with ui.column().classes("page-content"):
        with ui.row().classes("w-full items-center justify-between mb-2 gap-3 flex-wrap"):
            ui.label("Creature Catalog").classes("text-2xl font-bold text-white")

        with ui.tabs(value=state["active_tab"], on_change=_on_tab_change).classes(
            "w-full border-b border-slate-800 mb-3"
        ).props("align=left dense no-caps inline-label") as page_tabs:
            ui.tab(TAB_USER_CATALOG, icon="folder_shared")
            ui.tab(TAB_SYSTEM_BESTIARY, icon="menu_book")
            ui.tab(TAB_TEMPLATES_MALICE, icon="auto_awesome")
        page_tabs.bind_value(state, "active_tab")

        with ui.tab_panels(page_tabs, value=state["active_tab"]).bind_value(state, "active_tab").classes(
            "w-full bg-transparent p-0"
        ):
            with ui.tab_panel(TAB_USER_CATALOG).classes("p-0"):
                _build_header_and_filters()
                _card_list()

            with ui.tab_panel(TAB_SYSTEM_BESTIARY).classes("p-0"):
                ensure_bestiary_ref["fn"] = build_system_bestiary_tab(user, _clone_from_bestiary)

            with ui.tab_panel(TAB_TEMPLATES_MALICE).classes("p-0"):
                ensure_templates_ref["fn"] = build_templates_malice_tab(user)

    # Initial load happens after the UI is mounted so the page paints fast.
    async def _initial_load():
        await _reload()
        if state["active_tab"] == TAB_SYSTEM_BESTIARY and callable(ensure_bestiary_ref["fn"]):
            await ensure_bestiary_ref["fn"]()
        elif state["active_tab"] == TAB_TEMPLATES_MALICE and callable(ensure_templates_ref["fn"]):
            await ensure_templates_ref["fn"]()

    defer_load(_initial_load)


@ui.page("/creatures/library/{row_kind}/{row_id}")
async def system_creature_detail_page(row_kind: str, row_id: str):
    """Dedicated single-creature stat-block viewer for seeded System Bestiary entries."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("System Bestiary Stat Block — DonjonDocs")

    build_header()
    build_sidebar()

    view_state: dict = {
        "entry": None,
        "error": None,
        "phb_style": True,
        "columns": 1,
        "cloning": False,
    }

    async def _clone_to_user_catalog() -> None:
        if view_state["cloning"]:
            return
        entry = view_state["entry"]
        if entry is None or entry.preset is None:
            return
        view_state["cloning"] = True
        try:
            try:
                st = SheetStyle(entry.source_system)
            except ValueError:
                st = SheetStyle.DND5E
            payload_dict = build_seeded_creature_payload(entry.preset, st)
            async with service_session() as session:
                try:
                    rec = await create_creature(
                        session,
                        user,
                        CreatureCreate(
                            name=payload_dict["name"],
                            body_md=payload_dict["body_md"],
                            creature_type=payload_dict.get("creature_type", ""),
                            size=payload_dict.get("size", ""),
                            challenge_rating=payload_dict.get("challenge_rating", ""),
                            monster_role=payload_dict.get("monster_role", "standard"),  # type: ignore[arg-type]
                            habitat="Any",
                            is_public=False,
                            columns=view_state["columns"],
                        ),
                    )
                except CreatureServiceError as exc:
                    notify_error(exc.message)
                    return
            notify_success(f"Cloned {rec.name!r} to User Creature Catalog")
            ui.navigate.to(f"/creatures/{rec.id}")
        finally:
            view_state["cloning"] = False

    @ui.refreshable
    def _viewer():
        if view_state["error"]:
            with ui.card().classes("w-full max-w-2xl mx-auto mt-6 p-6"):
                ui.label(view_state["error"]).classes("text-red-400 text-base font-semibold")
                ui.button(
                    "Back to System Bestiary",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/creatures?tab=bestiary"),
                ).props("flat").classes("text-indigo-400 mt-3")
            return

        e = view_state["entry"]
        if e is None:
            with ui.row().classes("w-full justify-center py-12"):
                ui.spinner("dots", size="lg", color="indigo")
            return

        ui.page_title(f"{e.name} — System Bestiary")

        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-3"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button(
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/creatures?tab=bestiary"),
                    color=None,
                ).props("flat round dense").classes("text-slate-400").tooltip("Back to System Bestiary")
                ui.label(e.name).classes("text-2xl font-bold text-slate-200")
                if e.cr:
                    ui.badge(f"CR {e.cr}", color="amber").props("text-color=black")
                elif e.ds_level is not None:
                    ui.badge(f"Lvl {e.ds_level}", color="rose-8")
                elif e.dh_tier is not None:
                    ui.badge(f"Tier {e.dh_tier}", color="purple-8")
                if e.size:
                    ui.badge(e.size, color="grey")
                if e.creature_type:
                    ui.badge(e.creature_type, color="indigo")
                if e.source_system:
                    ui.badge(short_label_for_style(e.source_system), color="blue-grey-8")
                if e.source_book:
                    ui.badge(e.source_book, color="teal-9").props("outline")

            with ui.row().classes("items-center gap-2"):
                if is_five_e_key(e.source_system):
                    ui.button(
                        "Open in Monster Forge",
                        icon="hardware",
                        on_click=lambda: ui.navigate.to(f"/creatures/forge?from_bestiary={e.row_kind}:{e.row_id}"),
                        color=None,
                    ).props("unelevated dense no-caps").classes("bg-emerald-700 hover:bg-emerald-600 text-white px-3")
                ui.button(
                    "Clone to User Catalog",
                    icon="library_add",
                    on_click=_clone_to_user_catalog,
                    color=None,
                ).props("unelevated dense no-caps").classes("bg-amber-700 hover:bg-amber-600 text-white px-3")
                ui.switch(
                    "PHB style",
                    value=view_state["phb_style"],
                    on_change=lambda ev: (view_state.__setitem__("phb_style", bool(ev.value)), _viewer.refresh()),
                ).props("dense")
                if view_state["phb_style"]:
                    ui.toggle(
                        options={1: "1 Col", 2: "2 Col"},
                        value=view_state["columns"],
                        on_change=lambda ev: (view_state.__setitem__("columns", int(ev.value or 1)), _viewer.refresh()),
                    ).props("dense unelevated size=sm")

        with ui.card().classes("w-full"):
            body = (e.body_md or "").strip()
            if not body:
                ui.label("(empty stat block)").classes("text-gray-500 italic p-4")
            elif view_state["phb_style"]:
                cls = "phb phb-cols-2" if view_state["columns"] == 2 else "phb"
                render_markdown(body, classes=f"w-full px-2 py-1 {cls}")
            else:
                render_markdown(body, classes="w-full px-4 py-3 text-gray-200")

    with ui.column().classes("page-content"):
        _viewer()

    async def _load_one():
        async with service_session() as session:
            entry = await get_system_creature_by_id(session, row_kind, row_id, user)
        if entry is None:
            view_state["error"] = "System stat block not found."
            _viewer.refresh()
            return
        view_state["entry"] = entry
        view_state["phb_style"] = entry.source_system != SheetStyle.SHADOWRUN_ANARCHY_2.value
        _viewer.refresh()

    defer_load(_load_one)


@ui.page("/creatures/{creature_id}")
async def creature_detail_page(creature_id: str):
    """Dedicated single-creature stat-block viewer (opened in a new tab from Catalog or Combat Tracker)."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Creature Stat Block — DonjonDocs")

    build_header()
    build_sidebar()

    view_state: dict = {
        "creature": None,
        "owner_label": "",
        "error": None,
        "phb_style": True,
        "columns": 1,
    }

    @ui.refreshable
    def _viewer():
        if view_state["error"]:
            with ui.card().classes("w-full max-w-2xl mx-auto mt-6 p-6"):
                ui.label(view_state["error"]).classes("text-red-400 text-base font-semibold")
                ui.button(
                    "Back to Creature Catalog",
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/creatures"),
                ).props("flat").classes("text-indigo-400 mt-3")
            return

        c = view_state["creature"]
        if c is None:
            with ui.row().classes("w-full justify-center py-12"):
                ui.spinner("dots", size="lg", color="indigo")
            return

        ui.page_title(f"{c['name']} — Creature Catalog")

        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-3"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button(
                    icon="arrow_back",
                    on_click=lambda: ui.navigate.to("/creatures"),
                    color=None,
                ).props("flat round dense").classes("text-slate-400").tooltip("Back to Creature Catalog")
                ui.label(c["name"]).classes("text-2xl font-bold text-slate-200")
                if c["size"]:
                    ui.badge(c["size"], color="grey")
                if c["creature_type"]:
                    ui.badge(c["creature_type"], color="indigo")
                if c["challenge_rating"]:
                    ui.badge(f"CR {c['challenge_rating']}", color="amber").props("text-color=black")
                c_role_lbl = monster_role_badge_label(c.get("monster_role"))
                if c_role_lbl:
                    ui.badge(c_role_lbl, color="amber-9").props("outline")
                if c["habitat"]:
                    ui.badge(c["habitat"], color="teal-9").props("outline")
                ui.label(f"Owned by: {view_state['owner_label']}").classes("text-xs text-gray-500 ml-1")

            with ui.row().classes("items-center gap-2"):
                can_forge_detail = (c["owner_id"] == user.id or user.role == UserRole.ADMIN) and (
                    bool(c.get("forge_data")) or is_five_e_forgeable_markdown(c.get("body_md") or "")
                )
                if can_forge_detail:
                    ui.button(
                        "Edit in Monster Forge" if c.get("forge_data") else "Open in Monster Forge",
                        icon="hardware",
                        on_click=lambda: ui.navigate.to(f"/creatures/forge/{c['id']}"),
                        color=None,
                    ).props("unelevated dense no-caps").classes("bg-emerald-700 hover:bg-emerald-600 text-white px-3")
                ui.switch(
                    "PHB style",
                    value=view_state["phb_style"],
                    on_change=lambda e: (view_state.__setitem__("phb_style", bool(e.value)), _viewer.refresh()),
                ).props("dense")
                if view_state["phb_style"]:
                    ui.toggle(
                        options={1: "1 Col", 2: "2 Col"},
                        value=view_state["columns"],
                        on_change=lambda e: (view_state.__setitem__("columns", int(e.value or 1)), _viewer.refresh()),
                    ).props("dense unelevated size=sm")

        with ui.card().classes("w-full"):
            body = (c["body_md"] or "").strip()
            if not body:
                ui.label("(empty stat block)").classes("text-gray-500 italic p-4")
            elif view_state["phb_style"]:
                cls = "phb phb-cols-2" if view_state["columns"] == 2 else "phb"
                render_markdown(body, classes=f"w-full px-2 py-1 {cls}")
            else:
                render_markdown(body, classes="w-full px-4 py-3 text-gray-200")

    with ui.column().classes("page-content"):
        _viewer()

    async def _load_one():
        async with service_session() as session:
            try:
                row = await get_creature(session, creature_id, user)
                owners = await get_owner_username_map(session, [row])
            except CreatureServiceError as exc:
                view_state["error"] = exc.message
                _viewer.refresh()
                return
        is_sra2_body = "wound threshold" in (row.body_md or "").lower()
        view_state["creature"] = {
            "id": row.id,
            "owner_id": row.owner_id,
            "name": row.name,
            "body_md": row.body_md,
            "creature_type": row.creature_type,
            "size": row.size,
            "challenge_rating": row.challenge_rating,
            "monster_role": row.monster_role or "standard",
            "habitat": row.habitat,
            "is_public": row.is_public,
            "columns": row.columns,
            "forge_data": row.forge_data,
        }
        view_state["owner_label"] = "me" if row.owner_id == user.id else (owners.get(row.owner_id) or "another player")
        view_state["columns"] = row.columns or 1
        # Shadowrun stat blocks look sharper in dark mode by default; 5e/A5e default to PHB parchment.
        view_state["phb_style"] = not is_sra2_body
        _viewer.refresh()

    defer_load(_load_one)
