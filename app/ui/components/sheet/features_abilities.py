"""Abilities & features sub-tab — used by the dispatcher in `features.py`.

Renders a per-source tab list of character abilities (class features,
feats, item powers, etc.) with optional use trackers, plus add/edit
dialogs.
"""

from nicegui import ui

from app.rule_systems import SheetStyle
from app.schemas.char_sheet_specific import (
    AbilityTracker,
    CharacterAbilityEntry,
    SubAbilityEntry,
)
from app.services.global_items_service import list_abilities
from app.services.library_browser_service import filter_options_for_character
from app.services.reorder_helpers import reorder_by_ordered_ids, sort_subset_in_place
from app.services.session import service_session
from app.ui.components.sheet.helpers import _render_ability_tracker, render_plain_markdown
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    render_sort_menu,
    wire_sortable_list,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success


DEFAULT_ABILITY_SOURCES = [
    "Class", "Background", "Heritage", "Culture", "Feat", "Item", "DM Gift", "General",
]

_CATALOG_OPTION_STYLES: frozenset[SheetStyle] = frozenset({
    SheetStyle.DND5E,
    SheetStyle.DND5E_2024,
    SheetStyle.A5E,
    SheetStyle.UM5,
    SheetStyle.VOIDRUNNER,
    SheetStyle.GENEFUNK,
    SheetStyle.CARBON,
})

_OPTION_KIND_LABELS: dict[str, str] = {
    "heritage": "Heritages & Origins",
    "culture": "Cultures",
    "background": "Backgrounds",
    "ladder": "Ladders",
    "archetype": "Archetypes & Subclasses",
    "feat": "Feats & Boons",
    "feature": "Class Features",
}

_OPTION_KIND_TO_SHEET_SOURCE: dict[str, str] = {
    "heritage": "Heritage",
    "culture": "Culture",
    "background": "Background",
    "ladder": "Ladder",
    "archetype": "Archetype",
    "feat": "Feat",
    "feature": "Class",
}

_OPTION_BADGE_COLORS: dict[str, str] = {
    "Heritage": "green-9",
    "Species": "green-9",
    "Race": "green-9",
    "Origin": "green-9",
    "Genome": "green-9",
    "Genome (Engineered)": "light-green-9",
    "Paragon Gift": "light-green-9",
    "Culture": "cyan-9",
    "Background": "blue-grey-8",
    "Apex Background": "purple-9",
    "Normal Ladder": "indigo-8",
    "Supernatural Ladder": "deep-purple-8",
    "Archetype": "teal-8",
    "Subclass": "teal-8",
    "Prestige Class": "teal-9",
    "Feat": "amber-9",
    "Origin Feat": "amber-8",
    "General Feat": "amber-9",
    "Fighting Style Feat": "orange-9",
    "Synergy Feat": "deep-orange-9",
    "Teamwork Feat": "cyan-9",
    "Epic Boon": "pink-9",
    "Genetic Enhancement": "deep-purple-8",
    "Class Feature": "light-blue-9",
    "Eldritch Invocation": "purple-8",
}


def _render_abilities_tab(state, cs, features, _save, user=None):
    source_options = list(state["vd"].get("style_flags", {}).get("ability_sources") or DEFAULT_ABILITY_SOURCES)
    if not features:
        ui.label("No abilities or features added yet.").classes('text-gray-500 italic text-sm py-2')

    # Which ability expansions are open. Bound into page `state` so they survive the
    # `_save` re-render — otherwise ticking a use tracker collapses the card on every
    # click. Keyed by stable ability `id`.
    expanded = state.setdefault("abilities_expanded", set())

    async def _reorder_abilities(new_ids: list[str]):
        cur_dicts = [a.model_dump() for a in state["cs"].abilities]
        await _save({"abilities": reorder_by_ordered_ids(cur_dicts, new_ids)})

    async def _sort_abilities_source(target_src: str):
        cur_dicts = [a.model_dump() for a in state["cs"].abilities]
        updated = sort_subset_in_place(
            cur_dicts,
            lambda d: (d.get("source") or "General") == target_src,
            lambda d: (d.get("name") or "").lower(),
        )
        await _save({"abilities": updated})

    sources = list(dict.fromkeys(f["source"] or "General" for f in features))
    if sources:
        if state.get("features_source_tab") not in sources:
            state["features_source_tab"] = sources[0]
        with ui.tabs().props('dense active-color=indigo-4 indicator-color=indigo-4 no-caps').classes('w-full border-b border-slate-800').bind_value(state, "features_source_tab") as tabs:
            tab_objs = {src: ui.tab(src) for src in sources}
        with ui.tab_panels(tabs, value=state["features_source_tab"]).classes('w-full bg-transparent').bind_value(state, "features_source_tab"):
            for src in sources:
                with ui.tab_panel(tab_objs[src]):
                    src_feats = [f for f in features if (f["source"] or "General") == src]
                    if len(src_feats) > 1:
                        with ui.row().classes('w-full items-center justify-end mb-1'):
                            render_sort_menu(
                                [("Name (A–Z)", lambda s=src: _sort_abilities_source(s))],
                                tooltip=f"Sort {src} abilities",
                            )
                    feats_col = ui.column().classes('w-full gap-0')
                    feat_el_map: dict[int, str] = {}
                    for feat in src_feats:
                        fid = feat["id"]
                        with feats_col:
                            exp = ui.expansion(
                                value=(fid in expanded),
                            ).classes('w-full bg-[#141420] border border-slate-700/70 rounded-lg mb-1.5')
                            feat_el_map[exp.id] = fid
                            exp.on_value_change(lambda e, k=fid: expanded.add(k) if e.value else expanded.discard(k))
                            with exp.add_slot("header"):
                                with ui.row().classes('w-full items-center gap-2 no-wrap'):
                                    if len(src_feats) > 1:
                                        render_drag_handle()
                                    ui.icon('auto_fix_high', size='xs').classes('text-gray-400 shrink-0')
                                    ui.label(feat["name"]).classes('text-sm text-white flex-1')
                            with exp:
                                if feat["description"]:
                                    render_plain_markdown(feat["description"])
                                for sub in feat.get("sub_abilities", []):
                                    with ui.row().classes('gap-2 mt-1 w-full'):
                                        ui.label("▸").classes('text-indigo-400')
                                        with ui.column().classes('gap-0 flex-1'):
                                            ui.label(sub["name"]).classes('font-bold text-gray-200 text-sm')
                                            if sub.get("description"):
                                                render_plain_markdown(
                                                    sub["description"],
                                                    classes='w-full text-xs text-gray-400 whitespace-normal',
                                                )

                                tracker = feat.get("tracker")
                                if tracker:
                                    _render_ability_tracker(state, fid, tracker, _save)

                                with ui.row().classes('gap-1 mt-2'):
                                    ui.button("Edit", icon='edit', on_click=lambda target_id=fid: _open_edit_ability(state, _save, target_id, source_options)).props('flat dense color=primary')

                                    async def _remove(target_id=fid):
                                        updated = [a.model_dump() for a in state["cs"].abilities if a.id != target_id]
                                        expanded.discard(target_id)
                                        await _save({"abilities": updated})
                                    ui.button("Remove", icon='delete', on_click=_remove).props('flat dense color=negative')
                    wire_sortable_list(feats_col, feat_el_map, _reorder_abilities)

    def _open_add():
        _open_add_ability(state, _save, source_options)

    with ui.row().classes('items-center gap-2 flex-wrap mt-2'):
        ui.button("Add Ability / Feature", icon='add', on_click=_open_add, color="primary").props('unelevated dense no-caps').classes('rounded-lg px-3')
        if cs.style in _CATALOG_OPTION_STYLES:
            ui.button(
                "Add from Catalog",
                icon='menu_book',
                on_click=lambda: _open_catalog_option_picker(state, cs, _save, user, source_options),
                color="secondary",
            ).props('outline dense no-caps').classes('rounded-lg px-3')


async def _open_catalog_option_picker(state, cs, _save, user=None, source_options=None):
    """Searchable modal to add seeded Character Options onto the sheet with smart character-aware default filtering."""
    owner_id = getattr(user, "id", None) if user is not None else None
    async with service_session() as session:
        rows = list(await list_abilities(session, cs.style, owner_id=owner_id))

    char_classes = [ce.name for ce in (cs.classes or []) if (ce.name or "").strip()]
    char_archetypes = [ce.archetype for ce in (cs.classes or []) if (ce.archetype or "").strip()]
    char_ancestry = (cs.race.ancestry or "").strip() if cs.race else ""
    char_culture = (cs.race.culture or "").strip() if cs.race else ""
    char_background = (cs.background or "").strip()

    valid_sources = set(source_options or DEFAULT_ABILITY_SOURCES)

    picker_state: dict = {
        "rows": rows,
        "search": "",
        "option_kind": "__all__",
        "match_character": True,
        "expanded": set(),
        "adding": False,
    }

    def _compute_type_options() -> dict[str, str]:
        cur_pairs, _ = filter_options_for_character(
            picker_state["rows"],
            classes=char_classes,
            archetypes=char_archetypes,
            ancestry=char_ancestry,
            culture=char_culture,
            background=char_background,
            match_character=picker_state["match_character"],
        )
        all_pairs, _ = filter_options_for_character(picker_state["rows"], match_character=False)
        present_kinds = {inf["option_kind"] for _, inf in all_pairs}
        opts: dict[str, str] = {"__all__": f"All ({len(cur_pairs)})"}
        for k in ("heritage", "culture", "background", "ladder", "archetype", "feat", "feature"):
            if k in present_kinds:
                cnt = sum(1 for _, inf in cur_pairs if inf["option_kind"] == k)
                opts[k] = f"{_OPTION_KIND_LABELS[k]} ({cnt})"
        return opts

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-2xl').style(DIALOG_CARD_STYLE):
        with ui.row().classes('w-full items-center justify-between gap-2 mb-1'):
            ui.label("Add from Character Options Catalog").classes('text-lg font-bold text-white')
            ui.button(icon='close', on_click=dialog.close, color=None).props('flat round dense').classes('text-slate-400')

        with ui.row().classes('w-full items-center gap-2 flex-wrap'):
            ui.input(
                placeholder="Search feats, heritages, cultures, backgrounds, archetypes, ladders…",
                on_change=lambda e: (picker_state.__setitem__("search", e.value or ""), _list_view.refresh()),
            ).props('dense outlined dark clearable debounce=250').classes('flex-1 min-w-[200px]')

            @ui.refreshable
            def _type_select():
                t_opts = _compute_type_options()
                cur_val = picker_state["option_kind"] if picker_state["option_kind"] in t_opts else "__all__"
                ui.select(
                    options=t_opts,
                    value=cur_val,
                    label="Type",
                    on_change=lambda e: (picker_state.__setitem__("option_kind", e.value or "__all__"), _list_view.refresh()),
                ).props('dense outlined dark options-dense').classes('w-52')

            _type_select()

        with ui.row().classes('w-full items-center justify-between gap-2 flex-wrap mt-1'):
            match_switch = ui.switch(
                "Match my character",
                value=True,
                on_change=lambda e: (
                    picker_state.__setitem__("match_character", bool(e.value)),
                    _type_select.refresh(),
                    _list_view.refresh(),
                ),
            ).props('dense color=indigo-4').classes('text-xs text-slate-300')

        @ui.refreshable
        def _list_view():
            matches, chips = filter_options_for_character(
                picker_state["rows"],
                classes=char_classes,
                archetypes=char_archetypes,
                ancestry=char_ancestry,
                culture=char_culture,
                background=char_background,
                search=picker_state["search"],
                option_kind=picker_state["option_kind"],
                match_character=picker_state["match_character"],
            )
            with ui.row().classes('w-full items-center justify-between gap-2 flex-wrap mt-1'):
                ui.label(f"Showing {min(len(matches), 50)} of {len(matches)} options").classes('text-xs text-slate-400')
                if chips:
                    with ui.row().classes('items-center gap-1 flex-wrap'):
                        for ch in chips:
                            ui.badge(ch, color="indigo-8").props('outline').classes('text-[11px]')
            if not matches:
                with ui.row().classes('w-full items-center gap-2 py-4'):
                    ui.label("No matching catalog options.").classes('text-sm text-slate-400 italic')
                    if picker_state["match_character"]:
                        ui.button(
                            "Show all options",
                            on_click=lambda: setattr(match_switch, "value", False),
                            color="primary",
                        ).props('flat dense no-caps')
                return

            with ui.column().classes('w-full gap-1.5 mt-1 pr-1').style('max-height: 420px; overflow-y: auto;'):
                for r, info in matches[:50]:
                    is_open = r.id in picker_state["expanded"]
                    cat = info["option_category"]
                    bcol = _OPTION_BADGE_COLORS.get(cat, "indigo-8")

                    def _toggle(rid=r.id):
                        if rid in picker_state["expanded"]:
                            picker_state["expanded"].discard(rid)
                        else:
                            picker_state["expanded"].add(rid)
                        _list_view.refresh()

                    async def _add_opt(row=r, inf=info):
                        if picker_state["adding"]:
                            return
                        picker_state["adding"] = True
                        try:
                            preferred_src = _OPTION_KIND_TO_SHEET_SOURCE.get(inf["option_kind"], "General")
                            if preferred_src in valid_sources:
                                src = preferred_src
                            elif inf["option_kind"] == "archetype" and "Class" in valid_sources:
                                src = "Class"
                            elif inf["option_kind"] == "culture" and "Background" in valid_sources:
                                src = "Background"
                            else:
                                src = "General"
                            entry = CharacterAbilityEntry(
                                name=row.name,
                                source=src,
                                description=inf["body_md"],
                            )
                            updated = [a.model_dump() for a in state["cs"].abilities] + [entry.model_dump()]
                            state["features_source_tab"] = src
                            await _save({"abilities": updated})
                            notify_success(f"Added {row.name} ({src})")
                            dialog.close()
                        finally:
                            picker_state["adding"] = False

                    with ui.column().classes('w-full p-2.5 gap-1 rounded-lg bg-[#141420] border border-slate-700/70'):
                        with ui.row().classes('w-full items-center justify-between gap-2 no-wrap'):
                            with ui.row().classes('items-center gap-1.5 flex-wrap flex-1 min-w-0 cursor-pointer').on('click', _toggle):
                                ui.icon('expand_more' if is_open else 'chevron_right', size='xs').classes('text-slate-400')
                                ui.label(r.name).classes('text-sm font-semibold text-white')
                                ui.badge(cat, color=bcol)
                                if info.get("requirement"):
                                    ui.badge(info["requirement"], color="amber-4").props('outline')
                            ui.button("Add", icon='add', on_click=_add_opt, color="primary").props('unelevated dense no-caps').classes('px-2.5 shrink-0')
                        if is_open:
                            ui.separator().classes('my-1')
                            render_plain_markdown(info["body_md"], classes='w-full text-xs text-slate-300')

        _list_view()

    dialog.open()


def _open_add_ability(state, _save, source_options=None):
    opts = list(source_options or DEFAULT_ABILITY_SOURCES)
    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
        ui.label("Add Ability / Feature").classes('text-lg font-bold mb-2 text-white')
        inp_name   = ui.input("Name").classes('w-full')
        inp_source = ui.select(opts, label="Source", value=opts[0]).classes('w-full')
        inp_desc   = ui.textarea("Description (Markdown)").classes('w-full').props('rows=3')
        ui.label("Sub-features (optional)").classes('text-sm text-gray-400 mt-2')
        sub_inputs = []
        sub_container = ui.column().classes('w-full gap-1')

        def _add_sub():
            with sub_container:
                with ui.row().classes('w-full gap-2'):
                    n = ui.input("Name").classes('flex-1').props('dense')
                    d = ui.input("Description").classes('flex-1').props('dense')
                    sub_inputs.append((n, d))

        ui.button("+ Sub-feature", on_click=_add_sub).props('flat dense').classes('text-indigo-400')

        track_box = ui.checkbox("Track uses").classes('mt-3')
        track_fields = ui.row().classes('w-full gap-2 items-center')
        with track_fields:
            inp_max   = ui.number("Max uses", value=1, min=1, step=1).classes('flex-1').props('dense')
            inp_reset = ui.select(["short", "long", "none"], label="Reset on", value="long").classes('flex-1').props('dense')
        track_fields.set_visibility(False)
        track_box.on_value_change(lambda e: track_fields.set_visibility(bool(e.value)))

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                tracker = None
                if track_box.value:
                    tmax = int(inp_max.value or 1)
                    tracker = AbilityTracker(
                        current=tmax, maximum=tmax,
                        reset_on=inp_reset.value or "long",
                    )
                entry = CharacterAbilityEntry(
                    name=name, source=inp_source.value or "General",
                    description=inp_desc.value.strip(),
                    sub_abilities=[SubAbilityEntry(name=n.value.strip(), description=d.value.strip()) for n, d in sub_inputs if n.value.strip()],
                    tracker=tracker,
                )
                updated = [a.model_dump() for a in state["cs"].abilities] + [entry.model_dump()]
                await _save({"abilities": updated})
                dialog.close()

            ui.button("Add", on_click=_confirm).props('unelevated color=primary')
    dialog.open()


def _open_edit_ability(state, _save, ability_id, source_options=None):
    cs_init = state["cs"]
    ability_obj = next((a for a in cs_init.abilities if a.id == ability_id), None)
    if not ability_obj:
        return
    target_id = ability_obj.id
    opts = list(source_options or DEFAULT_ABILITY_SOURCES)
    cur_src = ability_obj.source or "General"
    if cur_src not in opts:
        opts.append(cur_src)
    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
        ui.label("Edit Ability / Feature").classes('text-lg font-bold mb-2 text-white')
        inp_name   = ui.input("Name", value=ability_obj.name).classes('w-full')
        inp_source = ui.select(opts, label="Source", value=cur_src).classes('w-full')
        inp_desc   = ui.textarea("Description (Markdown)", value=ability_obj.description).classes('w-full').props('rows=3')
        ui.label("Sub-features (optional)").classes('text-sm text-gray-400 mt-2')
        sub_inputs = []
        sub_container = ui.column().classes('w-full gap-1')

        with sub_container:
            for sub in ability_obj.sub_abilities:
                with ui.row().classes('w-full gap-2'):
                    n = ui.input("Name", value=sub.name).classes('flex-1').props('dense')
                    d = ui.input("Description", value=sub.description).classes('flex-1').props('dense')
                    sub_inputs.append((n, d))

        def _add_sub():
            with sub_container:
                with ui.row().classes('w-full gap-2'):
                    n = ui.input("Name").classes('flex-1').props('dense')
                    d = ui.input("Description").classes('flex-1').props('dense')
                    sub_inputs.append((n, d))

        ui.button("+ Sub-feature", on_click=_add_sub).props('flat dense').classes('text-indigo-400')

        has_tracker = ability_obj.tracker is not None
        track_box = ui.checkbox("Track uses", value=has_tracker).classes('mt-3')
        track_fields = ui.row().classes('w-full gap-2 items-center')
        with track_fields:
            inp_max   = ui.number("Max uses", value=ability_obj.tracker.maximum if has_tracker else 1, min=1, step=1).classes('flex-1').props('dense')
            inp_reset = ui.select(["short", "long", "none"], label="Reset on", value=ability_obj.tracker.reset_on if has_tracker else "long").classes('flex-1').props('dense')
        track_fields.set_visibility(has_tracker)
        track_box.on_value_change(lambda e: track_fields.set_visibility(bool(e.value)))

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                tracker = None
                if track_box.value:
                    tmax = int(inp_max.value or 1)
                    old_tracker = ability_obj.tracker
                    cur = old_tracker.current if old_tracker and old_tracker.maximum == tmax else tmax
                    tracker = AbilityTracker(
                        current=cur, maximum=tmax,
                        reset_on=inp_reset.value or "long",
                    )
                entry = CharacterAbilityEntry(
                    id=target_id,
                    name=name, source=inp_source.value or "General",
                    description=inp_desc.value.strip(),
                    sub_abilities=[SubAbilityEntry(name=n.value.strip(), description=d.value.strip()) for n, d in sub_inputs if n.value.strip()],
                    tracker=tracker,
                )
                updated = [
                    entry.model_dump() if a.id == target_id else a.model_dump()
                    for a in state["cs"].abilities
                ]
                await _save({"abilities": updated})
                dialog.close()

            ui.button("Save", on_click=_confirm).props('unelevated color=primary')
    dialog.open()
