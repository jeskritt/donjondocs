"""
AI Helper Docstring
Purpose: NiceGUI full-page 5e Monster Forge studio at `/creatures/forge` and `/creatures/forge/{creature_id}`. Provides a LegendKeeper-inspired split workspace (left 5-tab Forge & Ingredient Drawers, right sticky Forge of Foes CR Budget Meter & live PHB/Dark/Raw Stat Block preview) that saves directly into the Creature Catalog (`creatures` table) with lossless `forge_data` JSON alongside rendered PHB `body_md`.
Interactions:
- `app.schemas.monster_forge.MonsterBlueprint`: structured Forge state.
- `app.services.monster_forge_engine`: CR stepping/scaling, starters, Markdown rendering, and Markdown import.
- `app.services.creature_service`: `get_creature`, `create_creature`, `update_creature`.
- `app.services.library_browser_service`: `get_system_creature_by_id` for `?from_bestiary={row_kind}:{row_id}` reskinning.
- `app.ui.components.monster_forge.*`: `core_tab`, `stats_tab`, `attacks_tab`, `powers_tab`, `spells_tab`, `preview_panel`.
"""

from __future__ import annotations

import logging
from typing import Any

from nicegui import ui

from app.schemas.creature import CreatureCreate, CreatureUpdate
from app.schemas.monster_forge import MonsterBlueprint
from app.services._errors import CreatureServiceError
from app.services.creature_service import create_creature, get_creature, update_creature
from app.services.library_browser_service import (
    ALL_5E_KEY,
    get_system_creature_by_id,
    list_system_creatures,
)
from app.services.monster_forge_data import CR_ORDER, GENERAL_USE_STARTERS
from app.services.monster_forge_engine import (
    build_default_blueprint,
    format_encounter_context,
    get_cr_benchmark,
    recalculate_blueprint,
    render_blueprint_to_markdown,
    seed_blueprint_from_markdown,
    step_cr,
)
from app.services.session import service_session
from app.ui.async_helpers import defer_load
from app.ui.auth import current_user_context
from app.ui.components.header import build_header
from app.ui.components.monster_forge.attacks_tab import build_attacks_tab
from app.ui.components.monster_forge.core_tab import build_core_tab
from app.ui.components.monster_forge.powers_tab import build_powers_tab
from app.ui.components.monster_forge.preview_panel import build_preview_panel
from app.ui.components.monster_forge.spells_tab import build_spells_tab
from app.ui.components.monster_forge.stats_tab import build_stats_tab
from app.ui.components.sidebar import build_sidebar
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success
from app.user_roles import UserRole

logger = logging.getLogger(__name__)


def _mount_monster_forge(
    *,
    creature_id: str | None = None,
    starter: str = "",
    from_bestiary: str = "",
) -> None:
    """Shared page builder for `/creatures/forge` and `/creatures/forge/{creature_id}`."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Monster Forge — DonjonDocs")

    build_header()
    build_sidebar()

    forge_state: dict[str, Any] = {
        "bp": build_default_blueprint(starter.strip().lower() or "brute"),
        "creature_id": creature_id,
        "can_overwrite": creature_id is not None,
        "imported_notice": "",
        "active_tab": "core",
        "last_rendered_md": "",
        "bestiary_reskin_rows": None,
        "saving": False,
        "refresh_all": lambda: None,
    }

    refresh_hooks: dict[str, Any] = {
        "header": None,
        "core": None,
        "stats": None,
        "attacks": None,
        "powers": None,
        "spells": None,
        "preview": None,
        "load_weapons": None,
        "load_powers": None,
        "load_spells": None,
    }

    def _refresh_preview_and_header() -> None:
        if callable(refresh_hooks["preview"]):
            refresh_hooks["preview"]()

    def _refresh_all() -> None:
        for key in ("header", "core", "stats", "attacks", "powers", "spells", "preview"):
            if callable(refresh_hooks[key]):
                refresh_hooks[key]()

    forge_state["refresh_all"] = _refresh_all

    def _set_cr(new_cr: str) -> None:
        bp: MonsterBlueprint = forge_state["bp"]
        bp.cr = new_cr
        recalculate_blueprint(bp, rescale_abilities=True)
        _refresh_all()

    def _open_starter_dialog(initial_tab: str = "starters") -> None:
        r_state: dict[str, Any] = {
            "search": "",
            "cr": "__all__",
            "source": "__all__",
            "loading": False,
        }
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-full max-w-3xl max-h-[85vh] overflow-hidden flex flex-col").style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label("Starters & Reskin from System Bestiary").classes("text-base font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense aria-label=Close").classes("text-slate-400")

            async def _ensure_bestiary_cache() -> None:
                if forge_state["bestiary_reskin_rows"] is not None or r_state["loading"]:
                    return
                r_state["loading"] = True
                _bestiary_reskin_list.refresh()
                async with service_session() as session:
                    forge_state["bestiary_reskin_rows"] = await list_system_creatures(session, ALL_5E_KEY, user)
                r_state["loading"] = False
                _bestiary_reskin_list.refresh()

            async def _on_dlg_tab(e) -> None:
                if str(e.value or "") == "bestiary":
                    await _ensure_bestiary_cache()

            with ui.tabs(value=initial_tab, on_change=_on_dlg_tab).classes("w-full border-b border-slate-800 mb-2").props(
                "dense no-caps align=left inline-label"
            ) as dlg_tabs:
                ui.tab("starters", label="Forge of Foes Starters", icon="auto_awesome")
                ui.tab("bestiary", label="Reskin from System Bestiary", icon="swap_horiz")

            with ui.tab_panels(dlg_tabs, value=initial_tab).classes("w-full flex-1 overflow-hidden bg-transparent p-0"):
                with ui.tab_panel("starters").classes("p-0"):
                    ui.label("Pick a general-use combat stat block to jump-start your build (replaces current unsaved stats):").classes(
                        "text-xs text-slate-400 mb-2"
                    )
                    with ui.column().classes("w-full gap-1.5"):
                        for skey, spec in GENERAL_USE_STARTERS.items():
                            def _pick(k: str = skey):
                                forge_state["bp"] = build_default_blueprint(k)
                                forge_state["imported_notice"] = ""
                                notify_success(f"Loaded {GENERAL_USE_STARTERS[k]['label']} starter")
                                _refresh_all()
                                dlg.close()

                            with ui.row().classes("w-full items-center justify-between p-2 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                                with ui.column().classes("gap-0 flex-1"):
                                    ui.label(spec["label"]).classes("text-xs font-bold text-white")
                                    ui.label(spec["summary"]).classes("text-[11px] text-slate-400")
                                ui.button("Load", on_click=_pick, color=None).props("unelevated dense no-caps size=xs").classes(
                                    "bg-indigo-600 text-white px-3"
                                )

                with ui.tab_panel("bestiary").classes("p-0 flex flex-col gap-2"):
                    ui.label(
                        "Pull any seeded 5e stat block (SRD, Kobold Press, A5e, UM5, etc.) into Monster Forge to reskin, adjust CR, or swap powers:"
                    ).classes("text-xs text-slate-400")
                    with ui.row().classes("w-full gap-2 flex-wrap items-center"):
                        ui.input(
                            placeholder="Search Goblin, Young Red Dragon, Vampire…",
                            on_change=lambda e: (r_state.__setitem__("search", str(e.value or "")), _bestiary_reskin_list.refresh()),
                        ).props("dense outlined dark clearable debounce=200").classes("flex-1 min-w-[200px]")

                        ui.select(
                            options={"__all__": "All CRs", **{c: f"CR {c}" for c in CR_ORDER}},
                            value="__all__",
                            label="CR",
                            on_change=lambda e: (r_state.__setitem__("cr", str(e.value or "__all__")), _bestiary_reskin_list.refresh()),
                        ).props("dense outlined dark options-dense").classes("w-28")

                    @ui.refreshable
                    def _bestiary_reskin_list() -> None:
                        if r_state["loading"] or forge_state["bestiary_reskin_rows"] is None:
                            with ui.row().classes("w-full justify-center py-6 items-center gap-2"):
                                ui.spinner("dots", size="md", color="amber")
                                ui.label("Loading 5e System Bestiary…").classes("text-xs text-slate-400")
                            return

                        rows = forge_state["bestiary_reskin_rows"]
                        q = (r_state["search"] or "").strip().lower()
                        cr_f = r_state["cr"]
                        matched = []
                        for entry in rows:
                            if cr_f != "__all__" and str(entry.cr or "").strip() != cr_f:
                                continue
                            if q:
                                hay = f"{entry.name} {entry.creature_type} {entry.source_book} {entry.source_system}".lower()
                                if q not in hay:
                                    continue
                            matched.append(entry)

                        ui.label(f"Showing {min(len(matched), 40)} of {len(matched):,} seeded 5e creatures").classes(
                            "text-[11px] text-slate-400"
                        )
                        with ui.column().classes("w-full gap-1.5 max-h-[50vh] overflow-y-auto pr-1"):
                            for entry in matched[:40]:
                                def _seed_entry(ent=entry) -> None:
                                    bp_seeded = seed_blueprint_from_markdown(
                                        ent.body_md,
                                        fallback_name=ent.name,
                                        fallback_cr=ent.cr or "3",
                                        fallback_size=ent.size or "Medium",
                                        fallback_type=ent.creature_type or "Humanoid",
                                        fallback_role=ent.monster_role or "standard",
                                        source_reference=ent.source_book or ent.source_system,
                                    )
                                    forge_state["bp"] = bp_seeded
                                    forge_state["creature_id"] = None
                                    forge_state["can_overwrite"] = False
                                    forge_state["imported_notice"] = (
                                        f"Seeded from System Bestiary ({ent.name} · {ent.source_book or ent.source_system}). "
                                        "Enable Auto AC/HP/Attacks in Core & Dials to rescale to a new CR, then Save to Catalog."
                                    )
                                    notify_success(f"Loaded {ent.name} for reskinning")
                                    _refresh_all()
                                    dlg.close()

                                with ui.row().classes("w-full items-center justify-between p-2 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                                    with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                        with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                            ui.label(entry.name).classes("text-xs font-bold text-white")
                                            if entry.cr:
                                                ui.badge(f"CR {entry.cr}", color="amber").props("text-color=black").classes("text-[10px]")
                                            if entry.creature_type:
                                                ui.badge(entry.creature_type, color="indigo-3").props("outline").classes("text-[10px]")
                                        meta_bits = [b for b in (entry.size, entry.source_book or entry.source_system) if b]
                                        if meta_bits:
                                            ui.label(" · ".join(meta_bits)).classes("text-[11px] text-slate-400 truncate")
                                    ui.button(
                                        "Reskin",
                                        icon="swap_horiz",
                                        on_click=_seed_entry,
                                        color=None,
                                    ).props("unelevated dense no-caps size=xs").classes("bg-emerald-700 text-white px-2.5 shrink-0")

                    _bestiary_reskin_list()
                    if initial_tab == "bestiary":
                        ui.timer(0.05, _ensure_bestiary_cache, once=True)
        dlg.open()

    save_btn_refs: list[ui.button] = []

    async def _save_creature(*, as_copy: bool = False) -> None:
        if forge_state["saving"]:
            return
        bp: MonsterBlueprint = forge_state["bp"]
        name = (bp.name or "").strip()
        if not name:
            notify_error("Monster Name is required.")
            return

        forge_state["saving"] = True
        for btn in save_btn_refs:
            if not btn.is_deleted:
                btn.disable()
        try:
            recalculate_blueprint(bp)
            md = render_blueprint_to_markdown(bp)
            bp_json = bp.model_dump(mode="json")

            updating_existing = bool(forge_state["creature_id"]) and bool(forge_state["can_overwrite"]) and not as_copy
            async with service_session() as session:
                try:
                    if updating_existing:
                        patch = CreatureUpdate(
                            name=name,
                            body_md=md,
                            creature_type=bp.creature_type,
                            size=bp.size,
                            challenge_rating=bp.cr,
                            monster_role=bp.monster_role,
                            habitat=(bp.habitat or "Any").strip() or "Any",
                            is_public=bool(bp.is_public),
                            columns=int(bp.columns or 1),
                            forge_data=bp_json,
                        )
                        rec = await update_creature(session, str(forge_state["creature_id"]), patch, user)
                        notify_success(f"Updated {rec.name!r} in Creature Catalog")
                    else:
                        save_name = f"{name} (Copy)" if (as_copy and forge_state["creature_id"]) else name
                        if as_copy and forge_state["creature_id"]:
                            bp.name = save_name
                            md = render_blueprint_to_markdown(bp)
                            bp_json = bp.model_dump(mode="json")
                        payload = CreatureCreate(
                            name=save_name,
                            body_md=md,
                            creature_type=bp.creature_type,
                            size=bp.size,
                            challenge_rating=bp.cr,
                            monster_role=bp.monster_role,
                            habitat=(bp.habitat or "Any").strip() or "Any",
                            is_public=bool(bp.is_public),
                            columns=int(bp.columns or 1),
                            forge_data=bp_json,
                        )
                        rec = await create_creature(session, user, payload)
                        forge_state["creature_id"] = rec.id
                        forge_state["can_overwrite"] = True
                        forge_state["imported_notice"] = ""
                        ui.run_javascript(f"window.history.replaceState(null, '', '/creatures/forge/{rec.id}')")
                        notify_success(f"Saved {rec.name!r} to Creature Catalog")
                except CreatureServiceError as exc:
                    notify_error(exc.message)
                    return
                except Exception as exc:
                    logger.exception("monster forge save failed")
                    notify_error(f"Save failed: {exc}")
                    return
        finally:
            forge_state["saving"] = False
            for btn in save_btn_refs:
                if not btn.is_deleted:
                    btn.enable()
        _refresh_all()

    # -----------------------------------------------------------------------
    # Page Container (Wide Studio Layout)
    # -----------------------------------------------------------------------
    with ui.column().classes("w-full max-w-[1540px] mx-auto px-4 py-4 gap-3"):
        # Sticky Top Forge Bar
        @ui.refreshable
        def _forge_header() -> None:
            bp: MonsterBlueprint = forge_state["bp"]
            bm = get_cr_benchmark(bp.cr)

            with ui.card().classes("w-full p-3 bg-[#181826] border border-indigo-500/30"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.button(
                            icon="arrow_back",
                            on_click=lambda: ui.navigate.to("/creatures"),
                            color=None,
                        ).props("flat round dense").classes("text-slate-400").tooltip("Back to Creature Catalog")
                        ui.icon("hardware", size="sm").classes("text-amber-300")
                        ui.label("5e Monster Forge").classes("text-lg font-bold text-white")
                        if forge_state["creature_id"]:
                            ui.badge("Editing Catalog Entry", color="green-4").props("outline")
                        else:
                            ui.badge("New Monster", color="indigo-3").props("outline")

                    # Center CR Stepper
                    with ui.row().classes("items-center gap-1.5 bg-[#12121e] px-2.5 py-1 rounded-lg border border-amber-400/40"):
                        ui.label("CR").classes("text-xs font-bold text-amber-300")
                        ui.button(
                            icon="remove",
                            on_click=lambda: _set_cr(step_cr(bp.cr, -1)),
                            color=None,
                        ).props("flat round dense size=xs aria-label='Decrease CR'").classes("text-amber-200").tooltip("Step CR down & auto-scale stats")
                        ui.select(
                            options=list(CR_ORDER),
                            value=bp.cr if bp.cr in CR_ORDER else "3",
                            on_change=lambda e: _set_cr(str(e.value or "3")),
                        ).props("dense borderless dark options-dense").classes("w-16 text-center font-bold")
                        ui.button(
                            icon="add",
                            on_click=lambda: _set_cr(step_cr(bp.cr, 1)),
                            color=None,
                        ).props("flat round dense size=xs aria-label='Increase CR'").classes("text-amber-200").tooltip("Step CR up & auto-scale stats")
                        ui.label(f"≈ Lvl {bm.equiv_char_level} PC · {bm.xp:,} XP").classes("text-[11px] text-slate-400 ml-1 cursor-help").tooltip(
                            f"{format_encounter_context(bp.cr)} · Examples: {bm.example_monsters}"
                        )

                    # Right Action Buttons
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.button(
                            "Starters",
                            icon="auto_awesome",
                            on_click=lambda: _open_starter_dialog("starters"),
                            color=None,
                        ).props("outline dense no-caps size=sm").classes("text-amber-300 border-amber-400/50 px-2.5").tooltip(
                            "Load a Forge of Foes General-Use Combat Stat Block starter (Minion → Champion)"
                        )
                        ui.button(
                            "Reskin",
                            icon="swap_horiz",
                            on_click=lambda: _open_starter_dialog("bestiary"),
                            color=None,
                        ).props("outline dense no-caps size=sm").classes("text-emerald-300 border-emerald-400/50 px-2.5").tooltip(
                            "Pull any seeded 5e System Bestiary monster (SRD, Kobold Press, A5e, UM5) to reskin or rescale"
                        )
                        save_btn_refs.clear()
                        if forge_state["creature_id"]:
                            copy_btn = ui.button(
                                "Save as Copy",
                                icon="content_copy",
                                on_click=lambda: _save_creature(as_copy=True),
                                color=None,
                            ).props("outline dense no-caps size=sm").classes("text-cyan-300 border-cyan-400/50 px-2.5")
                            save_btn_refs.append(copy_btn)
                            ui.button(
                                "View in Catalog",
                                icon="open_in_new",
                                on_click=lambda: ui.navigate.to(f"/creatures/{forge_state['creature_id']}"),
                                color=None,
                            ).props("flat dense no-caps size=sm").classes("text-slate-300")
                        primary_save_btn = ui.button(
                            "Update Catalog" if (forge_state["creature_id"] and forge_state["can_overwrite"]) else "Save to Catalog",
                            icon="save",
                            on_click=lambda: _save_creature(as_copy=False),
                        ).props("unelevated dense no-caps color=primary").classes("px-3 font-semibold")
                        save_btn_refs.append(primary_save_btn)

                if forge_state["imported_notice"]:
                    with ui.row().classes("w-full items-center gap-2 mt-2 px-2.5 py-1.5 rounded bg-amber-950/40 border border-amber-400/40"):
                        ui.icon("info", size="xs").classes("text-amber-300")
                        ui.label(forge_state["imported_notice"]).classes("text-xs text-amber-200")

        _forge_header()
        refresh_hooks["header"] = _forge_header.refresh

        # Split Two-Pane Studio Layout (Desktop 7/5 split, stacked on mobile)
        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-12 gap-4 items-start"):
            # LEFT PANE (7 cols): Tabbed Forge Builder
            with ui.column().classes("lg:col-span-7 w-full gap-2"):
                async def _on_tab_change(e) -> None:
                    val = str(e.value or "core")
                    forge_state["active_tab"] = val
                    if callable(refresh_hooks.get(val)):
                        refresh_hooks[val]()
                    if val == "attacks" and callable(refresh_hooks["load_weapons"]):
                        await refresh_hooks["load_weapons"]()
                    elif val == "powers" and callable(refresh_hooks["load_powers"]):
                        await refresh_hooks["load_powers"]()
                    elif val == "spells" and callable(refresh_hooks["load_spells"]):
                        await refresh_hooks["load_spells"]()

                with ui.tabs(value="core", on_change=_on_tab_change).classes(
                    "w-full bg-[#181826] rounded-lg border border-slate-800 px-1"
                ).props("dense no-caps align=left inline-label") as forge_tabs:
                    ui.tab("core", label="Core & Dials", icon="tune")
                    ui.tab("stats", label="Stats & Defenses", icon="shield")
                    ui.tab("attacks", label="Attacks & Gear", icon="swords")
                    ui.tab("powers", label="Powers & Templates", icon="bolt")
                    ui.tab("spells", label="Spellcasting", icon="auto_fix_high")

                with ui.tab_panels(forge_tabs, value="core").classes("w-full bg-transparent p-0"):
                    with ui.tab_panel("core").classes("p-0 flex flex-col gap-2"):
                        refresh_hooks["core"] = build_core_tab(forge_state, user, _refresh_preview_and_header)

                    with ui.tab_panel("stats").classes("p-0 flex flex-col gap-2"):
                        refresh_hooks["stats"] = build_stats_tab(forge_state, _refresh_preview_and_header)

                    with ui.tab_panel("attacks").classes("p-0 flex flex-col gap-2"):
                        atk_ref, load_weapons_fn = build_attacks_tab(forge_state, user, _refresh_preview_and_header)
                        refresh_hooks["attacks"] = atk_ref
                        refresh_hooks["load_weapons"] = load_weapons_fn

                    with ui.tab_panel("powers").classes("p-0 flex flex-col gap-2"):
                        pow_ref, load_powers_fn = build_powers_tab(forge_state, user, _refresh_preview_and_header)
                        refresh_hooks["powers"] = pow_ref
                        refresh_hooks["load_powers"] = load_powers_fn

                    with ui.tab_panel("spells").classes("p-0 flex flex-col gap-2"):
                        sp_ref, load_spells_fn = build_spells_tab(forge_state, user, _refresh_preview_and_header)
                        refresh_hooks["spells"] = sp_ref
                        refresh_hooks["load_spells"] = load_spells_fn

            # RIGHT PANE (5 cols, sticky): Live CR Budget Meter + Stat Block Preview
            with ui.column().classes("lg:col-span-5 w-full lg:sticky lg:top-16 gap-2"):
                refresh_hooks["preview"] = build_preview_panel(forge_state, _set_cr)

    # Async initial loader for editing an existing creature or reskinning from System Bestiary
    async def _initial_load() -> None:
        if creature_id:
            async with service_session() as session:
                try:
                    row = await get_creature(session, creature_id, user)
                except CreatureServiceError as exc:
                    notify_error(exc.message)
                    return
            can_edit = row.owner_id == user.id or user.role == UserRole.ADMIN
            forge_state["can_overwrite"] = can_edit
            if isinstance(row.forge_data, dict) and row.forge_data:
                try:
                    bp = MonsterBlueprint.model_validate(row.forge_data)
                    bp.name = row.name
                    bp.is_public = bool(row.is_public)
                    bp.columns = int(row.columns or 1)
                    forge_state["bp"] = recalculate_blueprint(bp)
                    if not can_edit:
                        forge_state["imported_notice"] = "Viewing a shared public creature — click Save to Catalog to save your own copy."
                except Exception:
                    logger.exception("invalid forge_data on creature %s; falling back to markdown import", creature_id)
                    forge_state["bp"] = seed_blueprint_from_markdown(
                        row.body_md,
                        fallback_name=row.name,
                        fallback_cr=row.challenge_rating or "3",
                        fallback_size=row.size or "Medium",
                        fallback_type=row.creature_type or "Humanoid",
                        fallback_role=row.monster_role or "standard",
                    )
                    forge_state["imported_notice"] = "Imported from Markdown stat block — review parsed sections before saving, or use Save as Copy."
            else:
                bp = seed_blueprint_from_markdown(
                    row.body_md,
                    fallback_name=row.name,
                    fallback_cr=row.challenge_rating or "3",
                    fallback_size=row.size or "Medium",
                    fallback_type=row.creature_type or "Humanoid",
                    fallback_role=row.monster_role or "standard",
                )
                bp.habitat = row.habitat or "Any"
                bp.is_public = bool(row.is_public)
                bp.columns = int(row.columns or 1)
                forge_state["bp"] = bp
                forge_state["imported_notice"] = (
                    "Imported from manual Markdown stat block — review parsed sections before saving, "
                    "or use Save as Copy to keep your original untouched. Turn on Auto AC/HP/Attacks in Core & Dials to rescale by CR."
                )
            _refresh_all()
            return

        if from_bestiary and ":" in from_bestiary:
            row_kind, row_id = from_bestiary.split(":", 1)
            async with service_session() as session:
                entry = await get_system_creature_by_id(session, row_kind.strip(), row_id.strip(), user)
            if entry is not None:
                bp = seed_blueprint_from_markdown(
                    entry.body_md,
                    fallback_name=entry.name,
                    fallback_cr=entry.cr or "3",
                    fallback_size=entry.size or "Medium",
                    fallback_type=entry.creature_type or "Humanoid",
                    fallback_role=entry.monster_role or "standard",
                    source_reference=entry.source_book or entry.source_system,
                )
                forge_state["bp"] = bp
                forge_state["imported_notice"] = (
                    f"Seeded from System Bestiary ({entry.name} · {entry.source_book or entry.source_system}). "
                    "Enable Auto AC/HP/Attacks in Core & Dials to rescale to a new CR, then Save to Catalog."
                )
                _refresh_all()

    defer_load(_initial_load)


@ui.page("/creatures/forge")
async def monster_forge_new_page(starter: str = "", from_bestiary: str = ""):
    """Create a new 5e monster (or reskin from a System Bestiary entry) in the Monster Forge."""
    _mount_monster_forge(creature_id=None, starter=starter, from_bestiary=from_bestiary)


@ui.page("/creatures/forge/{creature_id}")
async def monster_forge_edit_page(creature_id: str):
    """Open an existing Creature Catalog entry in the Monster Forge."""
    _mount_monster_forge(creature_id=creature_id)
