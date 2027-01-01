"""
AI Helper Docstring
Purpose: NiceGUI panel for the "Allies & Stat Blocks" tab on the character sheet. Lists `CharacterAlly` rows for the current character with sort, expand-to-render-markdown, add/edit dialogs, and a delete-confirmation dialog. All writes go through `app.services.ally_service` so RBAC and persistence stay consistent with the rest of the app.
Interactions:
- `app.services.ally_service`: list/create/update/delete entry points.
- `app.schemas.ally.{Ally, AllyCreate, AllyUpdate}`: state representation and dialog payloads.
- `app.ui.pages.character_sheet`: registers this section's refresh handle in the page-level `refresh_fns` list and supplies the shared `state` dict.
- `state["allies"]`: in-memory list of `Ally` snapshots, populated by `_reload`.
- `state["allies_sort"]`, `state["allies_expanded"]`: survive `_save` re-renders the same way the existing Features/Equipment tabs do.
"""

"""Allies & Stat Blocks panel for the character sheet."""

from pathlib import Path

from nicegui import app, ui

from app.rule_systems import compatible_catalog_styles, short_label_for_style
from app.schemas.ally import Ally, AllyCreate, AllyUpdate
from app.schemas.char_sheet_global import SheetStyle
from app.services.ally_service import (
    create_ally,
    delete_ally,
    list_allies,
    update_ally,
)
from app.services.session import service_session
from app.services.stat_block_library import list_ally_presets
from app.ui.async_helpers import defer_load, single_flight
from app.ui.components.sheet.helpers import render_markdown
from app.ui.theme import DANGER_DIALOG_CARD_STYLE, DIALOG_CARD_STYLE, SHEET_CARD_CLASSES, notify_error, notify_success


# Quick-pick suggestions surfaced in the type select. The field is free
# text on the model — users may type anything; these are just hints.
# "Vehicle" is dropped for Shadowdark characters in `_open_editor` (the
# minimalist OSR system has no vehicle/mech concept); every other system
# — DND5E, A5E, UM5, Voidrunner, airship-style fantasy — keeps it.
ALLY_TYPE_SUGGESTIONS = ["Contact", "Companion", "Pet", "Wildshape", "Vehicle", "User Defined"]
SRA2_ALLY_TYPE_SUGGESTIONS = ["Contact", "Spirit", "Drone", "Vehicle", "NPC / Threat", "User Defined"]
DRAW_STEEL_ALLY_TYPE_SUGGESTIONS = ["Retainer", "Minion", "Companion", "Mount", "Contact", "User Defined"]
DAGGERHEART_ALLY_TYPE_SUGGESTIONS = ["Companion", "Familiar", "Retainer", "Mount", "Patron", "Contact", "User Defined"]

# Ally types whose body field auto-seeds with a stat-block template, mapped to
# the template file to seed. Pet/Companion/Wildshape share the 5e monster
# template; Vehicle (mechs/starships/airships) gets its own. Shadowrun: Anarchy
# 2.0 characters use dedicated Anarchy Markdown templates.
_TEMPLATE_DIR = Path(__file__).resolve().parent
_SRA2_TEMPLATE_DIR = _TEMPLATE_DIR.parent / "sheet_anarchy" / "templates"
TYPE_TEMPLATES: dict[str, str] = {
    "Pet": "stat_block_template.md",
    "Companion": "stat_block_template.md",
    "Wildshape": "stat_block_template.md",
    "Vehicle": "vehicle_stat_block_template.md",
}
SRA2_TYPE_TEMPLATES: dict[str, str] = {
    "Contact": "contact_template.md",
    "Spirit": "spirit_template.md",
    "Drone": "vehicle_drone_template.md",
    "Vehicle": "vehicle_drone_template.md",
    "NPC / Threat": "npc_threat_template.md",
}
DAGGERHEART_TYPE_TEMPLATES: dict[str, str] = {
    "Companion": "daggerheart_companion_template.md",
    "Familiar": "daggerheart_companion_template.md",
    "Retainer": "daggerheart_companion_template.md",
    "Mount": "daggerheart_companion_template.md",
    "Patron": "daggerheart_patron_template.md",
    "Contact": "daggerheart_contact_template.md",
    "Adversary": "daggerheart_adversary_template.md",
    "Environment": "daggerheart_environment_template.md",
}


def _read_stat_block_template(ally_type: str, style: SheetStyle | None = None) -> str | None:
    """Return the seed template for `ally_type`, or None if it doesn't seed.

    Read fresh on each call so an edit to the .md file shows up without
    restarting the dev server."""
    if style == SheetStyle.SHADOWRUN_ANARCHY_2:
        fname = SRA2_TYPE_TEMPLATES.get(ally_type)
        if not fname:
            return None
        return (_SRA2_TEMPLATE_DIR / fname).read_text(encoding="utf-8")
    if style == SheetStyle.DRAW_STEEL:
        if ally_type in {"Retainer", "Minion", "Companion", "Mount"}:
            return (_TEMPLATE_DIR / "draw_steel_stat_block_template.md").read_text(encoding="utf-8")
        return None
    if style == SheetStyle.DAGGERHEART:
        fname = DAGGERHEART_TYPE_TEMPLATES.get(ally_type)
        if not fname:
            return None
        return (_TEMPLATE_DIR / fname).read_text(encoding="utf-8")
    fname = TYPE_TEMPLATES.get(ally_type)
    if not fname:
        return None
    if fname == "stat_block_template.md":
        if style == SheetStyle.SHADOWDARK:
            fname = "shadowdark_stat_block_template.md"
        elif style in (SheetStyle.A5E, SheetStyle.VOIDRUNNER):
            fname = "a5e_stat_block_template.md"
        elif style in (SheetStyle.GENEFUNK, SheetStyle.CARBON):
            fname = "cyberpunk_stat_block_template.md"
    return (_TEMPLATE_DIR / fname).read_text(encoding="utf-8")


def ally_type_options(style: SheetStyle | None) -> list[str]:
    """Suggestion list for the ally-type select."""
    if style == SheetStyle.SHADOWRUN_ANARCHY_2:
        return list(SRA2_ALLY_TYPE_SUGGESTIONS)
    if style == SheetStyle.DRAW_STEEL:
        return list(DRAW_STEEL_ALLY_TYPE_SUGGESTIONS)
    if style == SheetStyle.DAGGERHEART:
        return list(DAGGERHEART_ALLY_TYPE_SUGGESTIONS)
    hide_vehicle = style == SheetStyle.SHADOWDARK
    return [t for t in ALLY_TYPE_SUGGESTIONS if t != "Vehicle" or not hide_vehicle]


def _render_allies(state, char_id, user):
    """Render the Allies & Stat Blocks panel.

    Returns the refreshable handle. The panel re-renders on its own writes
    (via `ally_service`) and on the PHB style toggle (it reads `phb_style`
    for markdown styling). It is intentionally NOT refreshed by a top-level
    `character_data` `_save` — Allies own their own table and read no
    character_data, so the parent page registers this with `data=False`.
    """
    state.setdefault("allies", [])
    state.setdefault("allies_sort", "name")
    state.setdefault("allies_expanded", set())

    async def _reload():
        async with service_session() as session:
            rows = await list_allies(session, char_id, user)
        state["allies"] = [Ally.model_validate(r) for r in rows]
        _section.refresh()

    state["reload_allies"] = _reload

    def _sorted_allies() -> list[Ally]:
        key = state["allies_sort"]
        return sorted(
            state["allies"],
            key=lambda a: (a.ally_type.lower() if key == "type" else a.name.lower()),
        )

    async def _open_editor(existing: Ally | None = None):
        cs = state.get("cs")
        style = cs.style if cs is not None else None
        compat_styles = compatible_catalog_styles(style, "allies") if style is not None else ()
        presets = []
        if existing is None and style is not None:
            async with service_session() as session:
                presets = await list_ally_presets(session, style, user, include_styles=[style])

        with ui.dialog() as dialog, ui.card().classes("w-full max-w-lg").style(DIALOG_CARD_STYLE):
            ui.label("Edit Ally" if existing else "Add Ally").classes("text-lg font-bold mb-2 text-white")

            preset_select = None
            preset_map: dict[str, object] = {}

            def _rebuild_ally_map(loaded: list, want_book: str = "__all__") -> list[str]:
                preset_map.clear()
                for p in loaded:
                    if want_book != "__all__" and p.source_group == "Library" and p.source_book != want_book:
                        continue
                    lbl = p.label
                    if lbl in preset_map:
                        n = 2
                        while f"{lbl} ({n})" in preset_map:
                            n += 1
                        lbl = f"{lbl} ({n})"
                    preset_map[lbl] = p
                return ["Blank / Custom…"] + list(preset_map.keys())

            if existing is None and (presets or len(compat_styles) > 1):
                loaded_presets = list(presets)

                def _ally_books(items: list) -> dict[str, str]:
                    books = sorted({p.source_book for p in items if p.source_group == "Library" and p.source_book})
                    opts = {"__all__": f"All Source Books ({len(books)})" if books else "All Source Books"}
                    for b in books:
                        opts[b] = b
                    return opts

                systems_sel = None
                book_sel = None
                with ui.row().classes("w-full gap-2 items-center mb-1 flex-wrap"):
                    if len(compat_styles) > 1 and style is not None:
                        systems_sel = ui.select(
                            options={s.value: short_label_for_style(s) for s in compat_styles},
                            value=[style.value],
                            multiple=True,
                            label="Rule Systems",
                        ).props("dense outlined dark options-dense use-chips").classes("flex-1 min-w-[180px]")
                    book_sel = ui.select(
                        options=_ally_books(loaded_presets),
                        value="__all__",
                        label="Source Book",
                    ).props("dense outlined dark options-dense").classes("flex-1 min-w-[160px]")

                init_opts = _rebuild_ally_map(loaded_presets, "__all__")
                preset_select = ui.select(
                    options=init_opts,
                    value="Blank / Custom…",
                    with_input=True,
                    label="Seed from Library or Creature Catalog (optional)",
                ).props("dense outlined dark").classes("w-full mb-2")

                def _refresh_ally_opts(_=None):
                    want_book = book_sel.value if book_sel is not None else "__all__"
                    opts = _rebuild_ally_map(loaded_presets, want_book)
                    preset_select.options = opts
                    if preset_select.value not in opts:
                        preset_select.value = "Blank / Custom…"
                    preset_select.update()

                if book_sel is not None:
                    book_sel.on_value_change(_refresh_ally_opts)
                if systems_sel is not None and style is not None:
                    async def _on_ally_sys_change(_=None):
                        vals = list(systems_sel.value or [])
                        chosen = [SheetStyle(v) for v in vals if v in {s.value for s in compat_styles}] or [style]
                        async with service_session() as session:
                            loaded_presets[:] = await list_ally_presets(
                                session, style, user, include_styles=chosen
                            )
                        if book_sel is not None:
                            bopts = _ally_books(loaded_presets)
                            book_sel.options = bopts
                            if book_sel.value not in bopts:
                                book_sel.value = "__all__"
                            book_sel.update()
                        _refresh_ally_opts()

                    systems_sel.on_value_change(_on_ally_sys_change)

            name_in = ui.input("Name", value=(existing.name if existing else "")).props("dense outlined dark").classes("w-full")
            type_options = ally_type_options(style)
            initial_type = existing.ally_type if existing else type_options[0]
            initial_seed = (
                (_read_stat_block_template(initial_type, style=style) or "")
                if existing is None
                else ""
            )
            last_seeded = {"text": initial_seed}
            type_in = ui.select(
                options=type_options,
                value=initial_type,
                with_input=True,
                new_value_mode="add-unique",
                label="Type",
            ).props("dense outlined dark").classes("w-full")
            body_in = ui.textarea(
                "Body",
                value=(existing.body_md if existing else initial_seed),
            ).props("dense outlined dark autogrow").classes("w-full")
            ui.label("Body field supports Markdown.").classes("text-xs text-gray-500 -mt-2")

            if preset_select is not None:
                def _apply_preset(_=None):
                    chosen = preset_map.get(preset_select.value)
                    if chosen is None:
                        return
                    name_in.set_value(chosen.name)
                    last_seeded["text"] = ""
                    body_in.set_value(chosen.body_md)
                    if chosen.ally_type not in type_in.options:
                        type_in.options = list(type_in.options) + [chosen.ally_type]
                        type_in.update()
                    type_in.set_value(chosen.ally_type)

                preset_select.on_value_change(_apply_preset)

            def _maybe_seed_template(e):
                # Only seed on Add (existing is None) and only while the body
                # is still empty or an untouched auto-seed — never clobber
                # what the player has typed or picked from the library.
                if existing is not None:
                    return
                cur_body = (body_in.value or "").strip()
                prev_seed = last_seeded["text"].strip()
                if cur_body and cur_body != prev_seed:
                    return
                template = (
                    _read_stat_block_template(
                        (e.value or "").strip(),
                        style=style,
                    )
                    or ""
                )
                last_seeded["text"] = template
                body_in.set_value(template)

            type_in.on_value_change(_maybe_seed_template)

            @single_flight
            async def _save_click():
                name = (name_in.value or "").strip()
                type_value = (type_in.value or "").strip()
                if not name or not type_value:
                    notify_error("Name and type are required.")
                    return
                async with service_session() as session:
                    try:
                        if existing is None:
                            await create_ally(
                                session, char_id,
                                AllyCreate(
                                    name=name,
                                    ally_type=type_value,
                                    body_md=body_in.value or "",
                                ),
                                user,
                            )
                        else:
                            await update_ally(
                                session, existing.id,
                                AllyUpdate(
                                    name=name,
                                    ally_type=type_value,
                                    body_md=body_in.value or "",
                                ),
                                user,
                            )
                    except Exception as e:
                        notify_error(f"Save failed: {e}")
                        return
                notify_success("Saved")
                dialog.close()
                await _reload()

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Save", on_click=_save_click).props("unelevated color=primary")
        dialog.open()

    def _confirm_delete(ally: Ally):
        with ui.dialog() as dialog, ui.card().classes("w-full max-w-sm p-5").style(
            DANGER_DIALOG_CARD_STYLE
        ):
            ui.label("Delete Ally").classes("text-lg font-bold mb-1 text-red-400")
            ui.label(f"Permanently delete {ally.name!r}?").classes("text-sm text-slate-200")
            with ui.row().classes("w-full justify-end mt-4 gap-2"):
                ui.button("Cancel", on_click=dialog.close, color=None).props("flat no-caps").classes("text-slate-400")

                async def _do_delete():
                    async with service_session() as session:
                        try:
                            await delete_ally(session, ally.id, user)
                        except Exception as e:
                            notify_error(f"Delete failed: {e}")
                            return
                    notify_success(f"Deleted {ally.name}")
                    dialog.close()
                    await _reload()

                ui.button("Delete", on_click=_do_delete, icon="delete_forever", color="negative").props("unelevated no-caps").classes("rounded-lg")
        dialog.open()

    @ui.refreshable
    def _section():
        with ui.column().classes("w-full gap-3"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Allies & Stat Blocks").classes("text-xl font-bold text-white")
                with ui.row().classes("items-center gap-2"):
                    ui.label("Sort:").classes("text-xs text-gray-400")
                    sort_select = ui.select(
                        options={"name": "Name", "type": "Type"},
                        value=state["allies_sort"],
                    ).props("dense outlined").classes("w-32")
                    sort_select.on_value_change(
                        lambda e: (state.__setitem__("allies_sort", e.value), _section.refresh())
                    )
                    ui.button("Add Ally", icon="add", on_click=lambda: _open_editor(None), color="primary").props("unelevated no-caps").classes("rounded-lg")

            allies = _sorted_allies()
            if not allies:
                ui.label("No allies yet. Click 'Add Ally' to create one.").classes("text-gray-400 italic")
                return

            for ally in allies:
                _render_ally_row(ally)

    def _render_ally_row(ally: Ally):
        is_open = ally.id in state["allies_expanded"]

        def _toggle():
            if ally.id in state["allies_expanded"]:
                state["allies_expanded"].discard(ally.id)
            else:
                state["allies_expanded"].add(ally.id)
            _section.refresh()

        with ui.card().classes(f"w-full {SHEET_CARD_CLASSES}"):
            with ui.row().classes("w-full items-center justify-between cursor-pointer").on("click", _toggle):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("expand_more" if is_open else "chevron_right").classes("text-gray-400")
                    ui.label(ally.name).classes("text-base font-bold text-white")
                with ui.row().classes("items-center gap-3"):
                    ui.badge(ally.ally_type, color="indigo")
                    # Stop click propagation so the action buttons don't toggle the row.
                    with ui.row().classes("gap-1").on("click.stop", lambda: None):
                        ui.button(
                            icon="edit",
                            on_click=lambda a=ally: _open_editor(a),
                        ).props("flat round dense").classes("text-gray-300")
                        ui.button(
                            icon="delete",
                            on_click=lambda a=ally: _confirm_delete(a),
                        ).props("flat round dense").classes("text-red-400")
            if is_open:
                ui.separator()
                if ally.body_md.strip():
                    # Shadowrun: Anarchy 2.0 sheets never use 5e PHB parchment styling.
                    use_phb = bool(state.get("phb_style", False)) and state.get("vd", {}).get("style_flags", {}).get("show_phb_toggle", True)
                    color_class = "phb" if use_phb else "text-gray-200"
                    render_markdown(ally.body_md, classes=f"w-full px-2 py-1 {color_class}")
                else:
                    ui.label("(empty)").classes("text-gray-500 italic px-2 py-1")

    _section()
    state["refresh_allies_view"] = _section.refresh

    # Background-load the initial list so the panel populates without
    # blocking the rest of the page.
    async def _initial_load():
        await _reload()

    defer_load(_initial_load)
    return _section
