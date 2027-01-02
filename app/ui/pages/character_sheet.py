from nicegui import app, context as nicegui_context, ui

from app.ui.auth import current_user_context
from app.ui.debounced_saver import (
    DebouncedSaver,
    SaveStatus,
    build_save_status_pill,
    flush_pending_saver,
)
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success
from app.ui.components.header import build_header
from app.ui.components.dice_roller import set_active_dice_system
from app.ui.components.sidebar import build_sidebar
from app.builders import get_builder
from app.rule_systems import SystemFamily, short_label_for_style, system_family_for, system_spec_for
from app.schemas.card_systems import card_system_for
from app.schemas.registry import parse_character
from app.services.session import service_session
from app.services.character_service import (
    CharacterServiceError,
    get_character,
    merge_character_updates_local,
    rest_character,
    save_character_data_fast,
    set_character_phb_style,
    update_character,
    update_character_identity,
)
from app.services.character_seeding import vigor_class_names_from
from app.services.global_items_service import list_classes
from app.services.library_browser_service import load_character_editor_options
from app.ui.components.character_editor import open_character_editor

from app.ui.components.sheet.abilities import _render_abilities
from app.ui.components.sheet.actions import _render_actions
from app.ui.components.sheet.allies import _render_allies
from app.ui.components.sheet.notes import _render_notes
from app.ui.components.sheet.skills import _render_skills
from app.ui.components.sheet.hp import _render_hp
from app.ui.components.sheet.defenses import _render_defenses
from app.ui.components.sheet.proficiencies import _render_proficiencies
from app.ui.components.sheet.description import _render_description
from app.ui.components.sheet.features import _render_features
from app.ui.components.sheet.equipment import _render_equipment

from app.ui.components.sheet_anarchy.top_bar import _render_anarchy_top_bar
from app.ui.components.sheet_anarchy.attributes import _render_anarchy_attributes
from app.ui.components.sheet_anarchy.wounds import _render_anarchy_wounds
from app.ui.components.sheet_anarchy.skills import _render_anarchy_skills
from app.ui.components.sheet_anarchy.shadow_amps import _render_anarchy_shadow_amps
from app.ui.components.sheet_anarchy.weapons_spells import _render_anarchy_weapons_spells
from app.ui.components.sheet_anarchy.identity_gear import _render_anarchy_identity_gear

from app.ui.components.cards.deck_panel import _render_cards_tab
from app.ui.components.cards.pinned_strip import _render_pinned_cards_strip
from app.ui.components.sheet_draw_steel.top_bar import _render_draw_steel_top_bar
from app.ui.components.sheet_draw_steel.characteristics_vitals import (
    _render_draw_steel_characteristics_and_vitals,
)
from app.ui.components.sheet_draw_steel.kit_modifiers import _render_draw_steel_kits
from app.ui.components.sheet_draw_steel.skills_background import (
    _render_draw_steel_skills_and_background,
)
from app.ui.components.sheet_draw_steel.projects_gear import (
    _render_draw_steel_projects_and_gear,
)
from app.ui.components.sheet_daggerheart.top_bar import _render_daggerheart_top_bar
from app.ui.components.sheet_daggerheart.traits_vitals import (
    _render_daggerheart_traits_and_vitals,
)
from app.ui.components.sheet_daggerheart.weapons_armor_gold import (
    _render_daggerheart_weapons_armor_gold,
)
from app.ui.components.sheet_daggerheart.experiences_features import (
    _render_daggerheart_background_card,
    _render_daggerheart_experiences_and_features,
)


# Tab labels are constants so the panel-name lookup never silently desyncs
# from the tab declarations. Order here is the order the tabs render.
PAGE_CHARACTER = "Character"
PAGE_ALLIES = "Allies & Stat Blocks"
PAGE_NOTES = "Notes"


@ui.page("/character/{char_id}")
async def character_sheet_page(char_id: str):
    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Character Sheet")

    build_header()
    build_sidebar()

    user = current_user_context()

    # Ensure any queued debounced edit from a prior tab / reload finishes before reading DB.
    await flush_pending_saver(f"char:{char_id}")

    try:
        async with service_session() as session:
            char_record = await get_character(session, char_id, user)
            char_schema = parse_character(char_record.style, char_record.character_data)
            builder = get_builder(char_schema)
            view_data = builder.build()
    except CharacterServiceError as e:
        ui.label(e.message).classes("text-red-500 font-bold p-8 text-xl")
        return
    except Exception as e:
        ui.label("Error loading character.").classes("text-red-500 font-bold p-8 text-xl")
        print(f"Error parsing character {char_id}: {e}")
        return

    family = system_family_for(char_record.style)
    set_active_dice_system(char_record.style)
    is_anarchy = family == SystemFamily.SHADOWRUN_ANARCHY_2
    is_draw_steel = family == SystemFamily.DRAW_STEEL
    is_daggerheart = family == SystemFamily.DAGGERHEART
    card_config = card_system_for(char_record.style)
    page_cards_label = card_config.tab_label if card_config is not None else None

    state = {
        "vd": view_data,
        "cs": char_schema,
        "features_tab": "Abilities",
        "features_source_tab": None,
        "equipment_tab": "Weapons",
        # Per-character PHB parchment styling persisted on CharacterRecord.phb_style.
        "phb_style": bool(getattr(char_record, "phb_style", False)),
        # Active page tab. Survives `_save` re-renders the same way the
        # features/equipment subtabs do.
        "active_page": PAGE_CHARACTER,
    }

    def _open_ally(ally_id: str) -> None:
        """Switch to the Allies & Stat Blocks tab and expand `ally_id`."""
        state.setdefault("allies_expanded", set()).add(ally_id)
        state["active_page"] = PAGE_ALLIES
        refresh_fn = state.get("refresh_allies_view")
        if callable(refresh_fn):
            refresh_fn()

    state["open_ally"] = _open_ally

    # Two refresh lists, split by *what changed*, not lumped together:
    #   data_refresh_fns  — re-render on a character_data change (_save /
    #                       _apply_rest). The top bar + every Character-tab card.
    #   style_refresh_fns — re-render on the PHB viewing-preference toggle
    #                       (_toggle_phb). Superset: the data cards PLUS the
    #                       Allies/Notes panels, which read `phb_style` for
    #                       markdown styling but no character_data — so they
    #                       must follow the style toggle but must NOT be rebuilt
    #                       by an unrelated HP/equipment/rest save.
    data_refresh_fns: list = []
    style_refresh_fns: list = []

    status_updater_ref: dict = {"fn": None}
    pending_name_ref: dict = {"name": None}

    def _on_save_status(status: SaveStatus, error: str | None) -> None:
        fn = status_updater_ref.get("fn")
        if callable(fn):
            fn(status, error)
        if status == "error" and error:
            notify_error(error)

    async def _persist_char(payload: tuple[dict, str | None]) -> None:
        char_data, new_name = payload
        async with service_session() as session:
            await save_character_data_fast(
                session,
                char_id,
                user,
                style=char_record.style,
                character_data=char_data,
                name=new_name,
            )
        if pending_name_ref["name"] == new_name:
            pending_name_ref["name"] = None

    saver = DebouncedSaver(
        key=f"char:{char_id}",
        persist_fn=_persist_char,
        debounce_seconds=0.4,
        max_wait_seconds=2.0,
        on_status=_on_save_status,
    )
    saver.attach_client(nicegui_context.client)

    def _refresh_data_cards() -> None:
        for fn in data_refresh_fns:
            try:
                fn.refresh()
            except Exception:
                pass
        # Keep Draw Steel card face live hints, auto-ranges, and modifier notes in sync when stats/kits change.
        if is_draw_steel and state.get("cards_loaded"):
            refresh_deck = state.get("refresh_cards_deck")
            if callable(refresh_deck):
                try:
                    refresh_deck()
                except Exception:
                    pass

    async def _save(updates: dict):
        # Class changes on 5e-family sheets re-seed hit dice / saves / profs from GlobalClass in DB.
        if "classes" in updates and family == SystemFamily.DND5E:
            await saver.flush_now()
            async with service_session() as session:
                rec = await update_character(session, char_id, updates, user)
            new_schema = parse_character(rec.style, rec.character_data)
            state["cs"] = new_schema
            state["vd"] = get_builder(new_schema).build()
            _refresh_data_cards()
            _on_save_status("saved", None)
            return

        # Fast optimistic path: validate & paint locally (~0 ms DB wait), coalesce DB write in background.
        try:
            new_schema, maybe_name = merge_character_updates_local(
                state["cs"].model_dump(mode="json"),
                char_record.style,
                str(char_record.owner_id),
                updates,
            )
        except CharacterServiceError as exc:
            notify_error(exc.message)
            return

        if maybe_name is not None:
            pending_name_ref["name"] = maybe_name
        state["cs"] = new_schema
        state["vd"] = get_builder(new_schema).build()
        _refresh_data_cards()
        saver.schedule((new_schema.model_dump(mode="json"), pending_name_ref["name"]))

    async def _apply_rest(kind: str, options: dict):
        await saver.flush_now()
        async with service_session() as session:
            rec = await rest_character(session, char_id, kind, options, user)
        new_schema = parse_character(rec.style, rec.character_data)
        state["cs"] = new_schema
        state["vd"] = get_builder(new_schema).build()
        _refresh_data_cards()
        label = {
            "new_run": "Edge reset for new run",
            "heal_all": "All wounds cleared",
            "respite": "Respite complete — Stamina, Recoveries & XP updated",
            "start_combat": "Combat started — Heroic Resource set to Victories",
            "end_combat": "Combat ended — Heroic Resource & Surges reset",
            "catch_breath": "Caught breath — Recovery spent to restore Stamina",
        }.get(kind, f"{kind.title()} rest complete")
        notify_success(label)

    def _open_rest_dialog(kind: str):
        cs = state["cs"]
        with ui.dialog() as dialog, ui.card().classes('w-full max-w-md p-5 gap-3').style(DIALOG_CARD_STYLE):
            ui.label(f"{kind.title()} Rest").classes('text-lg font-bold text-white')

            hd_inputs: dict = {}
            regain_slots = [False]

            if kind == "short":
                ui.label("Spend hit dice to recover HP").classes('text-sm text-slate-400')
                for ce in cs.classes:
                    if not ce.hit_dice:
                        continue
                    avail = ce.hit_dice_current if ce.hit_dice_current is not None else 0
                    with ui.row().classes('w-full items-center gap-2'):
                        ui.label(f"{ce.name} ({ce.hit_dice})").classes('w-28 text-slate-200 text-sm')
                        ui.label(f"{avail} left").classes('text-xs text-slate-400')
                        hd_inputs[ce.name] = ui.number(label="Spend", value=0, min=0, max=avail, step=1).props('dense outlined dark').classes('w-24')

                if any(r.magic_type.value == "Slots" for r in cs.magic_resources if r.magic_type):
                    chk = ui.checkbox("Regain Warlock-style spell slots").props('dense').classes('mt-2 text-slate-200')
                    chk.on_value_change(lambda e: regain_slots.__setitem__(0, bool(e.value)))
            else:
                ui.label("HP restored to max; half hit dice recovered; spell slots refilled.").classes('text-sm text-slate-400')

            with ui.row().classes('w-full justify-end gap-2 mt-2'):
                ui.button("Cancel", on_click=dialog.close, color=None).props('flat no-caps').classes('text-slate-400')

                async def _confirm():
                    if kind == "short":
                        options = {
                            "hit_dice_spent": {name: int(inp.value or 0) for name, inp in hd_inputs.items()},
                            "regain_slots": regain_slots[0],
                        }
                    else:
                        options = {}
                    await _apply_rest(kind, options)
                    dialog.close()

                ui.button("Confirm", on_click=_confirm, color="primary").props('unelevated no-caps').classes('rounded-lg px-4')
        dialog.open()

    # -----------------------------------------------------------------------
    # Sticky Top Bar
    # -----------------------------------------------------------------------
    async def _edit_identity():
        cs = state["cs"]
        async with service_session() as session:
            class_rows = await list_classes(session, cs.style, owner_id=user.id)
            editor_options = await load_character_editor_options(session, cs.style, owner_id=user.id)
        class_names = [c.name for c in class_rows]
        vigor_class_names = vigor_class_names_from(class_rows)
        initial = {
            "name": cs.name,
            "ancestry": cs.race.ancestry,
            "culture": cs.race.culture,
            "background": cs.background,
            "vigor_enabled": cs.vigor_enabled,
            "weapon_mastery_enabled": cs.weapon_mastery_enabled,
            "classes": [
                {"name": ce.name, "archetype": ce.archetype, "level": ce.level}
                for ce in cs.classes
            ],
        }
        form = await open_character_editor(
            style=cs.style,
            available_classes=class_names,
            initial=initial,
            title="Edit Character",
            confirm_label="Save",
            vigor_class_names=vigor_class_names,
            editor_options=editor_options,
        )
        if form is None:
            return
        await saver.flush_now()
        async with service_session() as session:
            rec = await update_character_identity(session, char_id, form, user)
        new_schema = parse_character(rec.style, rec.character_data)
        state["cs"] = new_schema
        state["vd"] = get_builder(new_schema).build()
        for fn in data_refresh_fns:
            try:
                fn.refresh()
            except Exception:
                pass
        notify_success("Saved")

    @ui.refreshable
    def _top_bar_section():
        top = state["vd"].get('top_bar', {})
        cs = state["cs"]
        spec = system_spec_for(char_record.style)
        sys_color = spec.card_color
        sys_short = short_label_for_style(char_record.style)
        hp_cur = int(top.get('hp_current', 0) or 0)
        hp_max = max(1, int(top.get('hp_max', 1) or 1))
        hp_ratio = hp_cur / hp_max
        hp_cls = (
            'text-rose-400'
            if hp_cur <= 0 or hp_ratio <= 0.25
            else ('text-amber-300' if hp_ratio <= 0.5 else 'text-emerald-300')
        )
        ac_bd = state["vd"].get("ac_breakdown") or {}
        ac_tip = (
            f"AC Breakdown: {ac_bd.get('base', 0)} base + {ac_bd.get('dex', 0)} DEX"
            + (f" + {ac_bd.get('shield', 0)} shield" if ac_bd.get('shield') else "")
            + (f" + {ac_bd.get('misc', 0)} misc" if ac_bd.get('misc') else "")
        ) if ac_bd else ""

        with ui.row().classes(
            'w-full sticky top-[60px] z-40 p-2 shadow-md bg-opacity-95 border-b border-slate-700/80'
        ).style(
            f'background-color: #1a1829; border-bottom-color: {sys_color}45; '
            'margin-top: -16px; margin-left: -16px; margin-right: -16px; '
            'padding: 0.9rem 1.25rem; width: calc(100% + 32px);'
        ):
            with ui.row().classes('w-full flex-wrap items-center justify-between gap-4 px-2'):
                with ui.column().classes('gap-0.5'):
                    with ui.row().classes('items-center gap-2 flex-wrap'):
                        ui.label(top.get('name', '')).classes('text-2xl sm:text-3xl font-bold text-white leading-tight')
                        ui.label(sys_short).classes(
                            'text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded text-white'
                        ).style(f'background-color: {sys_color}30; border: 1px solid {sys_color}80;')
                        ui.button(icon='edit', on_click=_edit_identity, color=None).props(
                            'flat round dense size=sm'
                        ).classes('text-slate-400 hover:text-white').tooltip('Edit Character Identity')
                    class_level = f"Lvl {top.get('level', 1)} {top.get('character_class', '')}"
                    ui.label(f"{top.get('race', '')} • {class_level}").classes('text-xs text-slate-300')

                style_flags = state["vd"].get('style_flags', {})
                chips = [('HP', None), ('AC', 'ac')]
                if style_flags.get('show_damage_reduction', False):
                    chips.append(('DR', 'dr'))
                chips.extend([('INIT', 'initiative'), ('SPEED', 'speed')])
                if style_flags.get('show_prof_bonus', True):
                    chips.append(('PROF', 'prof_bonus'))
                with ui.row().classes('items-center gap-5 flex-wrap'):
                    for label, key in chips:
                        with ui.column().classes('items-center gap-0'):
                            ui.label(label).classes('text-[10px] font-semibold tracking-wider text-slate-400')
                            if label == 'HP':
                                with ui.row().classes('items-baseline gap-1'):
                                    ui.label(f"{top.get('hp_current', 0)}/{top.get('hp_max', 0)}").classes(f'text-2xl font-bold {hp_cls}')
                                    if getattr(cs, 'hp_temp', 0):
                                        ui.label(f"+{cs.hp_temp}").classes('text-xs font-bold text-cyan-300').tooltip('Temporary HP')
                            elif label == 'AC':
                                ac_lbl = ui.label(str(top.get(key, ''))).classes(
                                    'text-2xl font-bold text-sky-300' + (' cursor-help' if ac_tip else '')
                                )
                                if ac_tip:
                                    ac_lbl.tooltip(ac_tip)
                            elif label == 'DR':
                                ui.label(str(top.get(key, ''))).classes('text-2xl font-bold text-lime-300')
                            elif label == 'INIT':
                                ui.label(str(top.get(key, ''))).classes('text-2xl font-bold text-amber-300')
                            elif label == 'PROF':
                                ui.label(str(top.get(key, ''))).classes('text-2xl font-bold text-indigo-300')
                            elif label == 'SPEED':
                                bar_tip = top.get('speed_bar_tooltip') or top.get('speed_tooltip') or ''
                                if top.get('speed_penalty'):
                                    spd_cls = 'text-2xl font-bold text-amber-300 cursor-help'
                                elif bar_tip:
                                    spd_cls = 'text-2xl font-bold text-white cursor-help'
                                else:
                                    spd_cls = 'text-2xl font-bold text-white'
                                spd_lbl = ui.label(str(top.get(key, ''))).classes(spd_cls)
                                if bar_tip:
                                    spd_lbl.tooltip(bar_tip)
                            else:
                                ui.label(str(top.get(key, ''))).classes('text-2xl font-bold text-white')

                with ui.row().classes('gap-2 items-center flex-wrap'):
                    for rest in top.get('rest_options', []):
                        kind = "short" if "Short" in rest else "long"
                        if kind == "short":
                            ui.button(
                                rest,
                                icon='coffee',
                                on_click=lambda _, k=kind: _open_rest_dialog(k),
                                color=None,
                            ).props('outline dense no-caps size=sm').classes('text-slate-200 border-slate-600 px-2.5 rounded-lg')
                        else:
                            ui.button(
                                rest,
                                icon='hotel',
                                on_click=lambda _, k=kind: _open_rest_dialog(k),
                                color="primary",
                            ).props('unelevated dense no-caps size=sm').classes('px-2.5 rounded-lg')

                    async def _toggle_phb(e):
                        # PHB style is persisted per character on CharacterRecord.phb_style
                        # so it survives deploys and stays scoped to each sheet.
                        new_val = bool(e.value)
                        state["phb_style"] = new_val
                        for fn in style_refresh_fns:
                            fn.refresh()
                        try:
                            async with service_session() as session:
                                await set_character_phb_style(session, char_id, new_val, user)
                        except CharacterServiceError as exc:
                            notify_error(exc.message)

                    ui.switch(
                        "PHB style",
                        value=bool(state.get("phb_style", False)),
                        on_change=_toggle_phb,
                    ).props('dense color=amber-6').classes('text-xs text-slate-300').tooltip(
                        "Toggle classic PHB parchment formatting for this character's Allies & Notes"
                    )

    if is_anarchy:
        _top_bar_handle = _render_anarchy_top_bar(state, char_id, user, _save, _apply_rest)
        data_refresh_fns.append(_top_bar_handle)
        style_refresh_fns.append(_top_bar_handle)
    elif is_draw_steel:
        _top_bar_handle = _render_draw_steel_top_bar(state, char_id, user, _save, _apply_rest)
        data_refresh_fns.append(_top_bar_handle)
        style_refresh_fns.append(_top_bar_handle)
    elif is_daggerheart:
        _top_bar_handle = _render_daggerheart_top_bar(state, char_id, user, _save, _apply_rest)
        data_refresh_fns.append(_top_bar_handle)
        style_refresh_fns.append(_top_bar_handle)
    else:
        _top_bar_section()
        data_refresh_fns.append(_top_bar_section)
        style_refresh_fns.append(_top_bar_section)

    def _track(section, *, data: bool = True):
        """Register a refreshable. ``data=False`` keeps it off the
        character_data save path (Allies/Notes) while still following the
        PHB style toggle."""
        if section is None:
            return
        if data:
            data_refresh_fns.append(section)
        style_refresh_fns.append(section)

    # -----------------------------------------------------------------------
    # Page Tabs (Character / Allies / Notes)
    # -----------------------------------------------------------------------
    # Mounting Quasar's q-tabs sticky just below the existing top_bar
    # (which sits at top-[60px]). Tab content swaps via tab_panels — one URL,
    # no router. State["active_page"] mirrors the tab so a top-level _save
    # rerender doesn't snap users back to the Character tab.
    with ui.element("div").classes(
        "relative w-full sticky top-[140px] z-30 bg-[#1a1829] border-b border-slate-700/80"
    ):
        with ui.tabs(value=state["active_page"]).props("active-color=indigo-4 indicator-color=indigo-4 no-caps").classes("w-full bg-transparent text-slate-300") as page_tabs:
            ui.tab(PAGE_CHARACTER)
            if page_cards_label is not None:
                ui.tab(page_cards_label)
            ui.tab(PAGE_ALLIES)
            ui.tab(PAGE_NOTES)
        page_tabs.bind_value(state, "active_page")
        with ui.element("div").classes("absolute right-4 top-1/2 -translate-y-1/2 z-10"):
            status_updater_ref["fn"] = build_save_status_pill(saver.flush_now)

    with ui.tab_panels(page_tabs, value=state["active_page"]).bind_value(state, "active_page").classes("w-full bg-transparent"):
        # -------------------------------------------------------------------
        # Character page (dispatched by SystemFamily)
        # -------------------------------------------------------------------
        with ui.tab_panel(PAGE_CHARACTER):
            with ui.column().classes("w-full max-w-7xl mx-auto p-4 gap-4"):
                if is_anarchy:
                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_anarchy_attributes(state, char_id, user, _save))
                        _track(_render_anarchy_wounds(state, char_id, user, _save))

                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_anarchy_skills(state, char_id, user, _save))
                        _track(_render_anarchy_weapons_spells(state, char_id, user, _save))

                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_anarchy_shadow_amps(state, char_id, user, _save))

                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_anarchy_identity_gear(state, char_id, user, _save))
                elif is_draw_steel:
                    _track(_render_draw_steel_characteristics_and_vitals(state, char_id, user, _save, _apply_rest))
                    if card_config is not None and page_cards_label is not None:
                        _track(_render_pinned_cards_strip(state, card_config, cards_tab_name=page_cards_label))
                    _track(_render_draw_steel_kits(state, char_id, user, _save))
                    _track(_render_draw_steel_skills_and_background(state, char_id, user, _save))
                    _track(_render_draw_steel_projects_and_gear(state, char_id, user, _save))
                elif is_daggerheart:
                    _track(_render_daggerheart_traits_and_vitals(state, char_id, user, _save))
                    if card_config is not None and page_cards_label is not None:
                        _track(_render_pinned_cards_strip(state, card_config, cards_tab_name=page_cards_label))
                    _track(_render_daggerheart_weapons_armor_gold(state, char_id, user, _save))
                    _track(_render_daggerheart_experiences_and_features(state, char_id, user, _save))
                else:
                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_abilities(state, char_id, user, _save))
                        _track(_render_actions(state, char_id, user, _save))
                        _track(_render_skills(state, char_id, user, _save))

                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_hp(state, char_id, user, _save))
                        _track(_render_defenses(state, char_id, user, _save))
                        _track(_render_proficiencies(state, char_id, user, _save))

                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_description(state, char_id, user, _save))
                        _track(_render_features(state, char_id, user, _save))

                    with ui.row().classes("w-full gap-4 items-start flex-wrap"):
                        _track(_render_equipment(state, char_id, user, _save))

        # -------------------------------------------------------------------
        # Cards Tab (mounted for card-driven systems: Draw Steel, future Daggerheart/Crows)
        # -------------------------------------------------------------------
        if card_config is not None and page_cards_label is not None:
            with ui.tab_panel(page_cards_label):
                with ui.column().classes("w-full max-w-7xl mx-auto p-4 gap-4"):
                    _track(_render_cards_tab(state, char_id, user, card_config, on_save_char=_save), data=False)

        # -------------------------------------------------------------------
        # Allies & Stat Blocks
        # -------------------------------------------------------------------
        with ui.tab_panel(PAGE_ALLIES):
            with ui.column().classes("w-full max-w-7xl mx-auto p-4 gap-4"):
                _track(_render_allies(state, char_id, user), data=False)

        # -------------------------------------------------------------------
        # Notes
        # -------------------------------------------------------------------
        with ui.tab_panel(PAGE_NOTES):
            with ui.column().classes("w-full max-w-7xl mx-auto p-4 gap-4"):
                if is_daggerheart:
                    _track(_render_daggerheart_background_card(state, char_id, user, _save))
                _track(_render_notes(state, char_id, user), data=False)
