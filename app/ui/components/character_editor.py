"""
AI Helper Docstring
Purpose: Shared NiceGUI modal for creating or editing a character's core identity
(name, optional ruleset/edition selector, classes + archetype + level list, ancestry/species, culture, background).
Interactions:
- `app.ui.pages.sheet_creator.py`: opens the modal in "create" mode (with edition selector for D&D 5e).
- `app.ui.pages.character_sheet.py`: opens the modal in "edit" mode from the top-bar edit button.
- `app.services.global_items_service.list_classes`: provides the class dropdown options.
"""

from nicegui import ui

from app.rule_systems import SheetStyle, system_spec_for
from app.ui.theme import DIALOG_CARD_STYLE


def _ancestry_labels_for(style: SheetStyle) -> tuple[str, str]:
    """Return (primary, secondary) origin field labels for the given SheetStyle."""
    spec = system_spec_for(style)
    return (spec.origin_label, spec.suborigin_label)


async def open_character_editor(
    *,
    style: SheetStyle,
    available_classes: list[str],
    initial: dict | None = None,
    title: str = "New Character",
    confirm_label: str = "Create",
    vigor_class_names: set[str] | None = None,
    edition_options: list[tuple[str, SheetStyle]] | None = None,
    classes_by_style: dict[SheetStyle, list[str]] | None = None,
    editor_options: dict | None = None,
    editor_options_by_style: dict[SheetStyle, dict] | None = None,
) -> dict | None:
    """Show a modal for editing character identity and return the form values on confirm.

    `vigor_class_names` are class names that grant a Vigor save (e.g. the UM5
    Magus). Selecting one auto-checks and locks the "Include Vigor" box, since
    the save flow force-enables Vigor for such classes.

    When `edition_options` is supplied (e.g. D&D 5e 2024 vs 2014 in create mode),
    renders a "Ruleset / Edition" selector at the top of the dialog that switches
    the active `SheetStyle`, updates origin labels, and swaps the class dropdown
    options using `classes_by_style`.

    Return value on confirm:
        {
            "style": SheetStyle,
            "name": str,
            "ancestry": str,
            "culture": str | None,
            "background": str,
            "classes": [
                {"name": str, "archetype": str | None, "level": int},
                ...
            ],
            "vigor_enabled": bool,   # UM5 only; always False for other styles
        }

    Returns None if the user cancels or closes the dialog.
    """
    initial = initial or {}
    vigor_casters = vigor_class_names or set()
    active_style = [style]

    def _options_for(st: SheetStyle) -> list[str]:
        base = (classes_by_style or {}).get(st, available_classes)
        return list(base) + ["Custom…"]

    def _catalog_for(st: SheetStyle) -> dict:
        if editor_options_by_style and st in editor_options_by_style:
            return editor_options_by_style[st] or {}
        return editor_options or {}

    def _archetype_choices(st: SheetStyle, class_name: str | None) -> list[str]:
        cat = _catalog_for(st)
        by_cls = cat.get("archetypes_by_class") or {}
        out: list[str] = []
        cls_key = (class_name or "").strip().lower()
        if cls_key and cls_key != "custom…" and cls_key in by_cls:
            out.extend(by_cls[cls_key])
        for nm in by_cls.get("__any__", []):
            if nm not in out:
                out.append(nm)
        return out

    def _attach_catalog_picker(inp: ui.input, get_choices):
        """Attach inline autocomplete + a clickable dropdown menu to a free-text `ui.input`.

        Users can always type any custom value directly; clicking the dropdown arrow
        lets them pick from seeded catalog options without locking out free-text entry.
        Returns a `refresh()` callback to invoke when the active style or class changes.
        """
        filter_text = [""]
        btn_holder: list[ui.button] = []

        with inp.add_slot("append"):
            pick_btn = ui.button(icon="arrow_drop_down", color=None).props(
                "flat round dense size=sm"
            ).classes("text-slate-400 hover:text-indigo-300").tooltip("Pick from rulebook catalog (or type custom)")
            btn_holder.append(pick_btn)
            with pick_btn:
                menu = ui.menu().classes("bg-[#1a1a28] border border-slate-700/80 min-w-[220px] max-w-[320px]")
                with menu:
                    @ui.refreshable
                    def _menu_body():
                        choices = list(get_choices() or [])
                        if not choices:
                            ui.label("No catalog entries — type custom").classes("text-xs text-slate-400 italic px-3 py-2")
                            return
                        ui.label("Rulebook options (or type custom)").classes("text-[11px] text-slate-400 px-3 pt-2 pb-1")
                        if len(choices) > 10:
                            ui.input(
                                placeholder="Filter…",
                                value=filter_text[0],
                                on_change=lambda e: (filter_text.__setitem__(0, e.value or ""), _items_col.refresh()),
                            ).props("dense outlined dark clearable").classes("px-2 pb-1")

                        @ui.refreshable
                        def _items_col():
                            q = filter_text[0].strip().lower()
                            shown = [c for c in choices if not q or q in c.lower()]
                            with ui.column().classes("w-full gap-0").style("max-height: 240px; overflow-y: auto;"):
                                if not shown:
                                    ui.label("No matches").classes("text-xs text-slate-500 italic px-3 py-2")
                                for opt in shown[:80]:
                                    ui.menu_item(
                                        opt,
                                        on_click=lambda val=opt: (setattr(inp, "value", val), menu.close()),
                                    ).classes("text-sm text-slate-200 hover:bg-indigo-600/30")

                        _items_col()

                    _menu_body()

        def _refresh():
            choices = list(get_choices() or [])
            inp.set_autocomplete(choices)
            filter_text[0] = ""
            if btn_holder:
                btn_holder[0].set_visibility(bool(choices))
            _menu_body.refresh()

        _refresh()
        return _refresh

    options = _options_for(active_style[0])
    initial_classes = initial.get("classes") or [{"name": (options[0] if len(options) > 1 else "Fighter"), "archetype": None, "level": 1}]

    ancestry_label, culture_label = _ancestry_labels_for(active_style[0])

    dialog = ui.dialog().props("persistent")
    with dialog, ui.card().classes("w-[640px] max-w-full p-5").style(DIALOG_CARD_STYLE):
        ui.label(title).classes("text-xl font-bold text-white mb-2")

        # Optional ruleset/edition selector (used by the unified D&D 5e card to
        # pick between 2024 SRD 5.2 and 2014 SRD 5.1 without cluttering /sheet/new).
        edition_select = None
        if edition_options:
            edition_map = {st.value: lbl for lbl, st in edition_options}
            edition_select = ui.select(
                options=edition_map,
                value=active_style[0].value,
                label="Ruleset / Edition",
            ).classes("w-full mb-2").props("outlined dark")

        name_input = ui.input(label="Name", value=initial.get("name", "")).classes("w-full").props("outlined dark")

        active_spec = system_spec_for(active_style[0])
        default_ancestry, default_bg = active_spec.default_ancestry, active_spec.default_background
        with ui.row().classes("w-full gap-2 mt-2"):
            ancestry_input = ui.input(label=ancestry_label, value=initial.get("ancestry", default_ancestry)).classes("flex-1").props("outlined dark")
            culture_input = ui.input(label=culture_label, value=initial.get("culture") or "").classes("flex-1").props("outlined dark")
        background_input = ui.input(label="Background", value=initial.get("background", default_bg)).classes("w-full mt-2").props("outlined dark")

        refresh_ancestry_picker = _attach_catalog_picker(
            ancestry_input, lambda: _catalog_for(active_style[0]).get("heritages") or []
        )
        refresh_culture_picker = _attach_catalog_picker(
            culture_input, lambda: _catalog_for(active_style[0]).get("cultures") or []
        )
        refresh_background_picker = _attach_catalog_picker(
            background_input, lambda: _catalog_for(active_style[0]).get("backgrounds") or []
        )

        # Ultramodern5 only: opt the character into optional UM5 subsystems:
        # - Vigor (7th ability score powering the DARK magic system)
        # - 2024 Weapon Mastery (optional Ultramodern5-REDUX-DD2024-V1 rules)
        vigor_checkbox = None
        mastery_checkbox = None
        if style == SheetStyle.UM5:
            vigor_checkbox = ui.checkbox(
                "Include Vigor (Ultramodern5 magic attribute)",
                value=bool(initial.get("vigor_enabled", False)),
            ).classes("mt-2")
            mastery_checkbox = ui.checkbox(
                "Use 2024 Weapon Mastery (optional)",
                value=bool(initial.get("weapon_mastery_enabled", False)),
            )

        ui.separator().classes("my-4")
        ui.label("Classes").classes("text-lg font-semibold")

        # Dynamic class list. Each row tracks its own widgets; the outer list holds them.
        class_rows: list[dict] = []
        rows_container = ui.column().classes("w-full gap-2")

        def _sync_vigor_lock():
            """Lock 'Include Vigor' on when a Vigor-caster class is chosen — the
            save flow force-enables Vigor for those, so reflect it in the UI."""
            if vigor_checkbox is None:
                return

            def _row_name(r):
                v = r["class_select"].value
                return (r["custom_name"].value or "").strip() if v == "Custom…" else v

            if any(_row_name(r) in vigor_casters for r in class_rows):
                vigor_checkbox.value = True
                vigor_checkbox.disable()
            else:
                vigor_checkbox.enable()

        def _add_row(entry: dict | None = None):
            cur_options = _options_for(active_style[0])
            entry = entry or {"name": cur_options[0] if cur_options else "Custom…", "archetype": None, "level": 1}
            with rows_container:
                with ui.row().classes("w-full items-end gap-2") as row:
                    class_select = ui.select(
                        cur_options,
                        value=entry["name"] if entry["name"] in cur_options else "Custom…",
                        label="Class",
                    ).classes("flex-[2]").props("outlined dark")
                    # Free-text fallback when Custom is picked (or when name not in list).
                    custom_name = ui.input(
                        label="Custom class name",
                        value=entry["name"] if entry["name"] not in cur_options else "",
                    ).classes("flex-[2]").props("outlined dark")
                    archetype_input = ui.input(
                        label="Archetype",
                        value=entry.get("archetype") or "",
                    ).classes("flex-[2]").props("outlined dark")
                    level_input = ui.number(
                        label="Level",
                        value=int(entry.get("level") or 1),
                        min=1,
                        max=20,
                    ).classes("w-24").props("outlined dark")

                    def _row_cls_name(cs=class_select, cn=custom_name) -> str:
                        return (cn.value or "").strip() if cs.value == "Custom…" else (cs.value or "")

                    refresh_arch_picker = _attach_catalog_picker(
                        archetype_input,
                        lambda cs=class_select, cn=custom_name: _archetype_choices(active_style[0], _row_cls_name(cs, cn)),
                    )

                    def _toggle_custom(e=None, cs=class_select, cn=custom_name, ra=refresh_arch_picker):
                        cn.visible = (cs.value == "Custom…")
                        ra()
                    class_select.on("update:model-value", _toggle_custom)
                    class_select.on("update:model-value", lambda: _sync_vigor_lock())
                    custom_name.on("blur", lambda ra=refresh_arch_picker: (_sync_vigor_lock(), ra()))
                    _toggle_custom()

                    remove_btn = ui.button(icon="delete").props("flat round dense")

                    row_ref = {
                        "class_select": class_select,
                        "custom_name": custom_name,
                        "archetype_input": archetype_input,
                        "refresh_arch_picker": refresh_arch_picker,
                        "level_input": level_input,
                        "row": row,
                    }
                    class_rows.append(row_ref)

                    def _remove(_=None, target=row_ref):
                        if len(class_rows) <= 1:
                            return  # Always keep at least one row.
                        class_rows.remove(target)
                        target["row"].delete()
                        _sync_vigor_lock()
                    remove_btn.on("click", _remove)

        if edition_select is not None:
            def _on_edition_change(e):
                if not e.value:
                    return
                try:
                    new_style = SheetStyle(e.value)
                except ValueError:
                    return
                active_style[0] = new_style
                a_lbl, c_lbl = _ancestry_labels_for(new_style)
                ancestry_input.props(f'label="{a_lbl}"')
                culture_input.props(f'label="{c_lbl}"')
                ancestry_input.update()
                culture_input.update()
                refresh_ancestry_picker()
                refresh_culture_picker()
                refresh_background_picker()
                new_opts = _options_for(new_style)
                for r in class_rows:
                    cur = r["class_select"].value
                    keep = cur if cur in new_opts else (new_opts[0] if new_opts else "Custom…")
                    r["class_select"].set_options(new_opts, value=keep)
                    r["custom_name"].visible = (keep == "Custom…")
                    r["refresh_arch_picker"]()

            edition_select.on_value_change(_on_edition_change)

        for c in initial_classes:
            _add_row(c)
        _sync_vigor_lock()

        with ui.row().classes("w-full mt-2"):
            ui.button("+ Add Class", on_click=lambda: _add_row(), color=None).props("flat dense no-caps").classes("text-indigo-300")

        ui.separator().classes("my-4 bg-slate-700/70")
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Cancel", on_click=lambda: dialog.submit(None), color=None).props("flat no-caps").classes("text-slate-400")
            ui.button(confirm_label, on_click=lambda: dialog.submit("ok"), color="primary").props("unelevated no-caps").classes("rounded-lg px-4")

    resolved = await dialog
    if resolved != "ok":
        return None

    # Collect values
    classes_out: list[dict] = []
    for r in class_rows:
        cls_val = r["class_select"].value
        if cls_val == "Custom…":
            name = (r["custom_name"].value or "").strip() or "Custom"
        else:
            name = cls_val or "Fighter"
        archetype = (r["archetype_input"].value or "").strip() or None
        try:
            level = int(r["level_input"].value or 1)
        except (TypeError, ValueError):
            level = 1
        if level < 1:
            level = 1
        classes_out.append({"name": name, "archetype": archetype, "level": level})

    return {
        "style": active_style[0],
        "name": (name_input.value or "").strip() or "Unnamed Adventurer",
        "ancestry": (ancestry_input.value or "").strip() or "Human",
        "culture": ((culture_input.value or "").strip() or None),
        "background": (background_input.value or "").strip() or "Peasant",
        "classes": classes_out,
        "vigor_enabled": bool(vigor_checkbox.value) if vigor_checkbox is not None else False,
        "weapon_mastery_enabled": bool(mastery_checkbox.value) if mastery_checkbox is not None else False,
    }
