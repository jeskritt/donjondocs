"""Equipment card — currency plus the weapons / armor / items / upgrades inventory tabs.

Reads `state["cs"].inventory` directly (not the builder view-model) and splits
it by `item_type`. Each item row's name toggles an extended view (fields not on
the display line + a markdown description stored in `InventoryItem.notes`,
rendered PHB-independent). Dialog builders live in `equipment_dialogs.py` and
`equipment_picker.py`, and shared ammo/container widgets live in
`inventory_ui.py`; every write goes through the page `_save` against fresh
`state["cs"]`.
"""

from nicegui import ui

from app.builders.carbon import CARBON_BLOOD_TOX_BY_TIER, parse_carbon_dr_from_notes
from app.services.inventory_helpers import (
    WEAPON_MASTERY_DESCRIPTIONS,
    adjust_weapon_ammo,
    extract_weapon_mastery,
    parse_armor_strength_req,
    reload_weapon_ammo,
    remove_container_and_unassign,
    strip_mastery_from_notes,
)
from app.ui.components.sheet.equipment_dialogs import (
    BASE_ATTUNEMENT_LIMIT,
    open_attunement_limit_dialog,
    open_blood_tox_dialog,
    open_custom_dialog,
    open_edit_inventory_dialog,
    open_mastery_limit_dialog,
    open_upgrade_limit_dialog,
)
from app.ui.components.sheet.equipment_picker import open_picker_dialog
from app.ui.components.sheet.helpers import (
    render_detail_pairs,
    render_plain_markdown,
    render_pm_adjuster,
    toggle_element_display,
)
from app.ui.components.sheet.inventory_ui import (
    open_container_dialog,
    render_ammo_inline,
    render_container_accordions,
    render_container_badge,
    render_container_move_button,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error

_UPGRADE_CATEGORY_COLORS: dict[str, str] = {
    "Bioware": "green-7",
    "Cybernetic": "cyan-7",
    "Daemon": "purple-7",
    "Neural": "purple-7",
    "Eyes": "cyan-7",
    "Torso": "orange-8",
    "Skin": "teal-7",
    "Legs": "indigo-7",
    "Arms (Either)": "amber-8",
    "Arm (Dominant)": "amber-8",
    "Arms (Both)": "amber-8",
    "Right Arm": "amber-8",
    "Left Arm": "amber-8",
    "Any": "grey-7",
}


def _render_equipment(state, char_id, user, _save):

    @ui.refreshable
    def _section():
        cs = state["cs"]
        inventory = cs.inventory

        weapons = [i for i in inventory if i.item_type == "weapon"]
        armors = [i for i in inventory if i.item_type == "armor"]
        items = [i for i in inventory if i.item_type == "item"]
        upgrades = [i for i in inventory if i.item_type == "upgrade"]

        containers = list(cs.inventory_containers or [])
        containers_by_id = {c.id: c for c in containers}
        reserve_by_id = {it.id: it.model_dump() for it in items}
        containers_open: dict[str, bool] = state.setdefault("containers_open", {})

        # Attunement is a 5e-family concept; the builder's style flag hides it for
        # systems that don't use it (Shadowdark, GeneFunk 2090).
        style_flags = state["vd"]["style_flags"]
        show_attunement = style_flags.get("show_attunement", True)
        attuned_count = sum(1 for i in inventory if i.attuned)
        attunement_max = BASE_ATTUNEMENT_LIMIT + (cs.attunement_bonus or 0)

        # Weapon Mastery tracking (D&D 5e 2024 / SRD 5.2 & optional UM5).
        show_weapon_mastery = style_flags.get("show_weapon_mastery", False)
        mastery_count = sum(1 for w in weapons if w.mastery_active)
        default_mastery_max = int(style_flags.get("weapon_mastery_default_limit", 0) or 0)
        mastery_max = cs.weapon_mastery_limit if cs.weapon_mastery_limit is not None else default_mastery_max

        # Upgrades (GeneFunk 2090) & Augmentations / Blood Toxicity (Carbon 2185).
        show_upgrades = bool(style_flags.get("show_upgrades", False))
        use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
        upgrade_noun = style_flags.get("upgrade_noun") or "Upgrade"
        upgrade_tab_label = style_flags.get("upgrade_tab_label") or "Upgrades"
        shield_noun = style_flags.get("shield_noun") or "Shield"
        show_dr = bool(style_flags.get("show_damage_reduction", False))
        default_upgrade_max = int(style_flags.get("upgrade_default_limit", 8) or 8)
        upgrade_max = cs.upgrade_limit if cs.upgrade_limit is not None else default_upgrade_max
        upgrade_count = sum(1 for u in upgrades if u.equipped and u.counts_toward_upgrades)
        btox = state["vd"].get("blood_toxicity") or {}

        async def _set_item_flag(item_id: str, field: str, value: bool):
            updated = []
            for it in state["cs"].inventory:
                d = it.model_dump()
                if it.id == item_id:
                    d[field] = bool(value)
                updated.append(d)
            await _save({"inventory": updated})

        async def _delete_item(item_id: str):
            updated = [it.model_dump() for it in state["cs"].inventory if it.id != item_id]
            await _save({"inventory": updated})

        async def _toggle_armor_equipped(v: bool, item_id: str, shield: bool):
            updated = []
            for it in state["cs"].inventory:
                d = it.model_dump()
                if it.item_type == "armor":
                    same_kind = bool(it.is_shield) == shield
                    if it.id == item_id:
                        d["equipped"] = bool(v)
                    elif v and same_kind:
                        d["equipped"] = False
                updated.append(d)
            await _save({"inventory": updated})

        async def _move_to_container(item_id: str, container_id: str | None):
            updated = []
            for it in state["cs"].inventory:
                d = it.model_dump()
                if it.id == item_id:
                    d["container_id"] = container_id
                updated.append(d)
            if container_id:
                containers_open[container_id] = True
            await _save({"inventory": updated})

        async def _save_containers(new_containers: list[dict]):
            for c in new_containers:
                containers_open.setdefault(c["id"], True)
            await _save({"inventory_containers": new_containers})

        async def _toggle_container_carried(cid: str):
            updated = []
            for c in state["cs"].inventory_containers:
                d = c.model_dump()
                if c.id == cid:
                    d["carried"] = not bool(d.get("carried", True))
                updated.append(d)
            await _save({"inventory_containers": updated})

        async def _delete_container(cid: str):
            cur = state["cs"]
            new_c, [new_inv] = remove_container_and_unassign(
                [c.model_dump() for c in cur.inventory_containers],
                [[it.model_dump() for it in cur.inventory]],
                cid,
            )
            containers_open.pop(cid, None)
            await _save({"inventory_containers": new_c, "inventory": new_inv})

        async def _ammo_delta(weapon_id: str, delta: int):
            inv_dicts = [it.model_dump() for it in state["cs"].inventory]
            updated, _, notice = adjust_weapon_ammo(inv_dicts, weapon_id, delta)
            if notice:
                notify_error(notice)
                return
            await _save({"inventory": updated})

        async def _ammo_reload(weapon_id: str):
            inv_dicts = [it.model_dump() for it in state["cs"].inventory]
            updated, _, notice, changed = reload_weapon_ammo(inv_dicts, weapon_id)
            if not changed:
                if notice:
                    notify_error(notice)
                return
            await _save({"inventory": updated})
            if notice:
                notify_error(notice)

        async def _qty_adjust(delta: int, item_id: str):
            updated = []
            for x in state["cs"].inventory:
                d = x.model_dump()
                if x.id == item_id:
                    d["quantity"] = max(0, d["quantity"] + delta)
                updated.append(d)
            await _save({"inventory": updated})

        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                ui.label("Equipment").classes("text-xl font-bold font-serif")
                with ui.row().classes("items-center gap-3"):
                    if show_weapon_mastery:
                        with ui.row().classes("items-center gap-1"):
                            ui.label(f"Masteries {mastery_count} / {mastery_max}").classes(
                                "text-sm font-semibold "
                                + (
                                    "text-red-400"
                                    if mastery_count > mastery_max
                                    else ("text-amber-300" if mastery_count > 0 else "text-gray-300")
                                )
                            )
                            ui.button(
                                icon="edit",
                                on_click=lambda: open_mastery_limit_dialog(state, default_mastery_max, _save),
                            ).props("flat round dense size=sm color=amber").tooltip("Edit Weapon Mastery limit")
                    if show_upgrades and use_blood_tox:
                        bt_cur = btox.get("current", 0)
                        bt_lim = btox.get("basic_limit", 2)
                        bt_status = btox.get("status", "Safe")
                        bt_color = (
                            "text-red-400"
                            if bt_status in ("Poisoned & Incapacitated", "Fatal")
                            else (
                                "text-amber-300"
                                if bt_status == "Poisoned"
                                else ("text-orange-400" if bt_cur > 0 else "text-gray-300")
                            )
                        )
                        with ui.row().classes("items-center gap-1"):
                            ui.label(f"Blood Tox {bt_cur} / {bt_lim}").classes(f"text-sm font-semibold {bt_color}")
                            if bt_status != "Safe":
                                ui.badge(bt_status, color="red-8" if bt_status != "Poisoned" else "amber-9").classes("text-xs")
                            ui.button(
                                icon="edit",
                                on_click=lambda: open_blood_tox_dialog(state, btox, _save),
                            ).props("flat round dense size=sm color=orange").tooltip(
                                "Edit Blood Toxicity limit bonus (e.g. Lukolite / Lymphomight)"
                            )
                    elif show_upgrades:
                        with ui.row().classes("items-center gap-1"):
                            ui.label(f"Upgrades {upgrade_count} / {upgrade_max}").classes(
                                "text-sm font-semibold "
                                + (
                                    "text-red-400"
                                    if upgrade_count > upgrade_max
                                    else ("text-lime-400" if upgrade_count > 0 else "text-gray-300")
                                )
                            )
                            ui.button(
                                icon="edit",
                                on_click=lambda: open_upgrade_limit_dialog(state, default_upgrade_max, _save),
                            ).props("flat round dense size=sm color=light-green").tooltip("Edit Upgrade limit")
                    if show_attunement:
                        with ui.row().classes("items-center gap-1"):
                            ui.label(f"Attuned {attuned_count} / {attunement_max}").classes(
                                "text-sm font-semibold "
                                + ("text-red-400" if attuned_count > attunement_max else "text-gray-300")
                            )
                            ui.button(
                                icon="edit",
                                on_click=lambda: open_attunement_limit_dialog(state, _save),
                            ).props("flat round dense size=sm color=primary").tooltip("Edit Attunement limit")

            ui.separator()

            with ui.tabs().classes("w-full").bind_value(state, "equipment_tab") as tabs:
                # Keep the internal tab name "Coins" (bound into state["equipment_tab"])
                # stable; only the display label changes to "Currency" for gp / $ / credits / シ.
                tab_c = ui.tab("Coins", label="Currency")
                tab_w = ui.tab("Weapons")
                tab_a = ui.tab("Armor")
                tab_i = ui.tab("Items")
                tab_u = ui.tab("Upgrades", label=upgrade_tab_label) if show_upgrades else None

            with ui.tab_panels(tabs, value=state["equipment_tab"]).classes("w-full").bind_value(
                state, "equipment_tab"
            ).style("max-height: 400px; overflow-y: auto;"):

                # --- Currency tab ---
                with ui.tab_panel(tab_c):
                    money = dict(cs.currency or {})

                    async def _set_money(key: str, value: int):
                        new_money = dict(state["cs"].currency or {})
                        new_money[key] = max(0, int(value or 0))
                        await _save({"currency": new_money})

                    async def _bump_money(key: str, delta: int):
                        new_money = dict(state["cs"].currency or {})
                        new_money[key] = max(0, int(new_money.get(key, 0)) + delta)
                        await _save({"currency": new_money})

                    async def _remove_currency(key: str):
                        new_money = dict(state["cs"].currency or {})
                        new_money.pop(key, None)
                        await _save({"currency": new_money})

                    if not money:
                        ui.label("No currency tracked.").classes("text-gray-500 italic text-sm py-1")
                    else:
                        with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                            for key in list(money.keys()):
                                with ui.column().classes("items-center gap-0 border border-gray-700 rounded p-2 min-w-[110px]"):
                                    ui.label(key).classes("text-xs text-gray-400 font-bold")
                                    with ui.row().classes("items-center gap-1"):
                                        ui.button(
                                            icon="remove",
                                            on_click=lambda _, k=key: _bump_money(k, -1),
                                        ).props("flat round dense size=sm color=negative")
                                        amt_input = ui.number(value=money[key], min=0, step=1).props("dense outlined").classes("w-20")
                                        amt_input.on_value_change(lambda e, k=key: _set_money(k, e.value))
                                        ui.button(
                                            icon="add",
                                            on_click=lambda _, k=key: _bump_money(k, 1),
                                        ).props("flat round dense size=sm color=positive")
                                    ui.button(
                                        icon="delete",
                                        on_click=lambda _, k=key: _remove_currency(k),
                                    ).props("flat round dense size=sm color=grey")

                    def _open_add_currency():
                        with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
                            ui.label("Add Currency").classes("text-lg font-bold text-white mb-2")
                            name_in = ui.input(label="Currency code (e.g. SP, GP)").props("dense outlined").classes("w-full")
                            amt_in = ui.number(label="Starting amount", value=0, min=0, step=1).props("dense outlined").classes("w-full")
                            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")

                                async def _add():
                                    code = (name_in.value or "").strip()
                                    if not code:
                                        return
                                    new_money = dict(state["cs"].currency or {})
                                    new_money[code] = max(0, int(amt_in.value or 0))
                                    await _save({"currency": new_money})
                                    dlg.close()

                                ui.button("Add", on_click=_add).props("unelevated color=primary")
                        dlg.open()

                    ui.button("Add Currency", icon="add", on_click=_open_add_currency).props("flat dense").classes(
                        "text-indigo-400 mt-2"
                    )

                # --- Weapons tab ---
                with ui.tab_panel(tab_w):
                    if not weapons:
                        ui.label("No weapons carried.").classes("text-gray-500 italic text-sm py-1")
                    else:
                        has_inline_ammo = any(
                            w.ammo is not None and w.ammo.mode in ("magazine", "reserve")
                            for w in weapons
                        )
                        has_qty_spinner = any(
                            w.ammo is not None and w.ammo.mode == "quantity"
                            for w in weapons
                        )
                        with ui.row().classes("w-full text-xs text-gray-500 px-1 mb-1 gap-2"):
                            weapon_headers = (
                                ["Eq"]
                                + (["At"] if show_attunement else [])
                                + (["Ma"] if show_weapon_mastery else [])
                                + ["Name", "Damage", "Type", "Range", "Properties"]
                                + (["Ammo"] if has_inline_ammo else [])
                                + ["Qty", ""]
                            )
                            for h in weapon_headers:
                                if h in ("Eq", "At", "Ma"):
                                    lbl = ui.label(h).classes("w-8 text-center")
                                    if h == "Ma":
                                        lbl.tooltip("Weapon Mastery")
                                elif h == "Ammo":
                                    ui.label(h).classes("w-36 text-center")
                                elif h == "Qty":
                                    ui.label(h).classes("w-24 text-center" if has_qty_spinner else "w-10 text-center")
                                elif h == "":
                                    ui.label(h).classes("w-20 text-center" if containers else "w-14 text-center")
                                else:
                                    ui.label(h).classes("flex-1")

                        for w in weapons:
                            with ui.column().classes("w-full gap-0"):
                                with ui.row().classes("w-full items-center border-b border-gray-800 py-1 gap-2"):
                                    wid = w.id
                                    ui.checkbox(
                                        value=bool(w.equipped),
                                        on_change=lambda e, item_id=wid: _set_item_flag(item_id, "equipped", e.value),
                                    ).classes("w-8")
                                    if show_attunement:
                                        ui.checkbox(
                                            value=bool(w.attuned),
                                            on_change=lambda e, item_id=wid: _set_item_flag(item_id, "attuned", e.value),
                                        ).classes("w-8")
                                    if show_weapon_mastery:
                                        ui.checkbox(
                                            value=bool(w.mastery_active),
                                            on_change=lambda e, item_id=wid: _set_item_flag(item_id, "mastery_active", e.value),
                                        ).props("color=amber").classes("w-8").tooltip("Weapon Mastery")
                                    with ui.row().classes("flex-1 items-center gap-1 flex-wrap"):
                                        name_lbl = ui.label(w.name).classes("text-white text-sm cursor-pointer")
                                        if w.container_id and w.container_id in containers_by_id:
                                            render_container_badge(containers_by_id[w.container_id])
                                    ui.label(w.damage or "—").classes("flex-1 text-gray-300 text-sm")
                                    ui.label(w.damage_type or "—").classes("flex-1 text-gray-400 text-sm")
                                    ui.label(w.weapon_range or "—").classes("flex-1 text-gray-400 text-sm")
                                    mastery_name = extract_weapon_mastery(w.item_notes, w.weapon_mastery) if show_weapon_mastery else None
                                    if show_weapon_mastery and mastery_name:
                                        plain_props = strip_mastery_from_notes(w.item_notes)
                                        with ui.row().classes("flex-1 items-center gap-1 flex-wrap"):
                                            if plain_props:
                                                ui.label(plain_props).classes("text-gray-400 text-xs")
                                            badge_props = "text-color=black" if w.mastery_active else "outline"
                                            badge = ui.badge(
                                                f"Mastery: {mastery_name}",
                                                color="amber" if w.mastery_active else "grey-6",
                                            ).props(badge_props).classes("text-xs")
                                            m_tip = WEAPON_MASTERY_DESCRIPTIONS.get(
                                                mastery_name,
                                                f"Weapon Mastery: {mastery_name}",
                                            )
                                            badge.tooltip(m_tip)
                                    else:
                                        ui.label(w.item_notes or "—").classes("flex-1 text-gray-400 text-xs")

                                    if has_inline_ammo:
                                        with ui.row().classes("w-36 items-center justify-center no-wrap"):
                                            if w.ammo is not None and w.ammo.mode in ("magazine", "reserve"):
                                                render_ammo_inline(
                                                    w.ammo,
                                                    reserve_by_id,
                                                    on_delta=lambda delta, item_id=wid: _ammo_delta(item_id, delta),
                                                    on_reload=lambda item_id=wid: _ammo_reload(item_id),
                                                )
                                            else:
                                                ui.label("—").classes("text-gray-600 text-xs")

                                    if w.ammo is not None and w.ammo.mode == "quantity":
                                        with ui.row().classes("w-24 items-center justify-center gap-1 no-wrap"):
                                            q_cls = "text-red-400 font-bold" if w.quantity <= 0 else "text-white"
                                            ui.label(str(w.quantity)).classes(f"{q_cls} text-sm")
                                            render_pm_adjuster(
                                                lambda delta, item_id=wid: _ammo_delta(item_id, delta),
                                                minus_tooltip="Use / throw 1",
                                                plus_tooltip="Recover / add 1",
                                            )
                                    else:
                                        ui.label(str(w.quantity)).classes(
                                            ("w-24" if has_qty_spinner else "w-10") + " text-center text-white text-sm"
                                        )

                                    with ui.row().classes(("w-20" if containers else "w-14") + " items-center justify-end gap-0 no-wrap"):
                                        if containers:
                                            render_container_move_button(
                                                w.container_id,
                                                containers,
                                                on_move=lambda cid, item_id=wid: _move_to_container(item_id, cid),
                                            )
                                        ui.button(
                                            icon="edit",
                                            on_click=lambda item_id=wid: open_edit_inventory_dialog(
                                                state, _save, item_id, "weapon", show_attunement, show_weapon_mastery
                                            ),
                                        ).props("flat round dense color=primary")
                                        ui.button(
                                            icon="delete",
                                            on_click=lambda item_id=wid: _delete_item(item_id),
                                        ).props("flat round dense color=negative")
                                desc_row = ui.column().classes("w-full pl-8 py-1 gap-1 border-b border-gray-800").set_visibility(False)
                                with desc_row:
                                    detail_pairs = [
                                        ("Weight", w.weight),
                                        ("Value", w.value),
                                    ]
                                    if w.container_id and w.container_id in containers_by_id:
                                        detail_pairs.append(("Container", containers_by_id[w.container_id].name))
                                    if show_weapon_mastery and mastery_name:
                                        m_status = f"{mastery_name} (Selected)" if w.mastery_active else mastery_name
                                        m_rule = WEAPON_MASTERY_DESCRIPTIONS.get(mastery_name)
                                        if m_rule and f"Mastery — {mastery_name}" not in (w.notes or ""):
                                            detail_pairs.append(("Mastery", f"{m_status}: {m_rule}"))
                                        else:
                                            detail_pairs.append(("Mastery", m_status))
                                    render_detail_pairs(detail_pairs)
                                    render_plain_markdown(w.notes)
                                name_lbl.on("click", lambda dr=desc_row: toggle_element_display(dr))

                    with ui.row().classes("gap-2 mt-2"):
                        ui.button(
                            "Add from Library",
                            icon="library_add",
                            on_click=lambda: open_picker_dialog(state, char_id, user, _save, "weapon"),
                        ).props("flat dense").classes("text-indigo-400")
                        ui.button(
                            "Add Custom",
                            icon="add",
                            on_click=lambda: open_custom_dialog(state, user, _save, "weapon"),
                        ).props("flat dense").classes("text-gray-400")

                # --- Armor tab ---
                with ui.tab_panel(tab_a):
                    if not armors:
                        ui.label("No armor carried.").classes("text-gray-500 italic text-sm py-1")
                    else:
                        with ui.row().classes("w-full text-xs text-gray-500 px-1 mb-1 gap-2"):
                            armor_headers = (
                                ["Eq"]
                                + (["At"] if show_attunement else [])
                                + ["Name", "AC"]
                                + (["DR"] if show_dr else [])
                                + ["Base", "Dex Cap", f"{shield_noun}?", "Weight", "Qty", ""]
                            )
                            for h in armor_headers:
                                if h in ("Eq", "At"):
                                    ui.label(h).classes("w-8 text-center")
                                elif h in ("DR", "Qty"):
                                    ui.label(h).classes("w-10 text-center")
                                elif h == "":
                                    ui.label(h).classes("w-20 text-center" if containers else "w-14 text-center")
                                else:
                                    ui.label(h).classes("flex-1")
                        for a in armors:
                            with ui.column().classes("w-full gap-0"):
                                with ui.row().classes("w-full items-center border-b border-gray-800 py-1 gap-2"):
                                    aid = a.id
                                    aname_is_shield = bool(a.is_shield)
                                    ui.checkbox(
                                        value=bool(a.equipped),
                                        on_change=lambda e, item_id=aid, s=aname_is_shield: _toggle_armor_equipped(
                                            e.value, item_id, s
                                        ),
                                    ).classes("w-8")
                                    if show_attunement:
                                        ui.checkbox(
                                            value=bool(a.attuned),
                                            on_change=lambda e, item_id=aid: _set_item_flag(item_id, "attuned", e.value),
                                        ).classes("w-8")
                                    armor_pen = state["vd"].get("armor_penalties") or {}
                                    cur_str = int(armor_pen.get("str_current", 10))
                                    ignore_str = bool(armor_pen.get("ignore_str_penalty"))
                                    ignore_stealth = bool(armor_pen.get("ignore_stealth_disadv"))
                                    req_str = parse_armor_strength_req(a.strength_requirement)
                                    speed_unit = style_flags.get("speed_unit", "")
                                    pen_unit = "3 m" if speed_unit == "m" else "10 ft"
                                    with ui.row().classes("flex-1 items-center gap-1 flex-wrap"):
                                        name_lbl = ui.label(a.name).classes("text-white text-sm cursor-pointer")
                                        if req_str is not None:
                                            unmet = (req_str > cur_str) and not ignore_str
                                            s_badge = ui.badge(
                                                f"STR {req_str}",
                                                color="red-9" if unmet else "grey-7",
                                            ).props("" if unmet else "outline").classes("text-[10px]")
                                            if req_str > cur_str and ignore_str:
                                                s_badge.tooltip(f"Requires STR {req_str} (speed penalty ignored via Defenses override)")
                                            elif unmet:
                                                s_badge.tooltip(f"Requires STR {req_str} (current STR {cur_str}) — Speed −{pen_unit} while equipped")
                                            else:
                                                s_badge.tooltip(f"Requires STR {req_str} (met — current STR {cur_str})")
                                        if a.stealth_disadvantage:
                                            st_badge = ui.badge(
                                                "Stealth Disadv",
                                                color="grey-7" if ignore_stealth else "amber-8",
                                            ).props("outline").classes("text-[10px]")
                                            st_badge.tooltip(
                                                "Stealth Disadvantage (ignored via Defenses override)"
                                                if ignore_stealth
                                                else "Imposes Disadvantage on Stealth checks while equipped"
                                            )
                                        if a.container_id and a.container_id in containers_by_id:
                                            render_container_badge(containers_by_id[a.container_id])
                                    ui.label(a.armor_class or "—").classes("flex-1 text-gray-300 text-sm")
                                    if show_dr:
                                        a_dr = a.damage_reduction if a.damage_reduction is not None else parse_carbon_dr_from_notes(a.item_notes)
                                        ui.label(str(a_dr)).classes("w-10 text-center text-lime-300 text-sm font-semibold")
                                    ui.label(str(a.base_ac) if a.base_ac is not None else "—").classes("flex-1 text-gray-400 text-sm")
                                    ui.label("∞" if a.dex_cap is None else str(a.dex_cap)).classes("flex-1 text-gray-400 text-sm")
                                    ui.label("Yes" if a.is_shield else "No").classes("flex-1 text-gray-400 text-sm")
                                    ui.label(a.weight or "—").classes("flex-1 text-gray-400 text-sm")
                                    ui.label(str(a.quantity)).classes("w-10 text-center text-white text-sm")
                                    with ui.row().classes(("w-20" if containers else "w-14") + " items-center justify-end gap-0 no-wrap"):
                                        if containers:
                                            render_container_move_button(
                                                a.container_id,
                                                containers,
                                                on_move=lambda cid, item_id=aid: _move_to_container(item_id, cid),
                                            )
                                        ui.button(
                                            icon="edit",
                                            on_click=lambda item_id=aid: open_edit_inventory_dialog(
                                                state, _save, item_id, "armor", show_attunement, False, show_dr
                                            ),
                                        ).props("flat round dense color=primary")
                                        ui.button(
                                            icon="delete",
                                            on_click=lambda item_id=aid: _delete_item(item_id),
                                        ).props("flat round dense color=negative")
                                desc_row = ui.column().classes("w-full pl-8 py-1 gap-1 border-b border-gray-800").set_visibility(False)
                                with desc_row:
                                    a_pairs = [
                                        ("STR Req", a.strength_requirement),
                                        ("Stealth", "Disadvantage" if a.stealth_disadvantage else None),
                                        ("Value", a.value),
                                        ("Properties", a.item_notes),
                                    ]
                                    if a.container_id and a.container_id in containers_by_id:
                                        a_pairs.append(("Container", containers_by_id[a.container_id].name))
                                    render_detail_pairs(a_pairs)
                                    render_plain_markdown(a.notes)
                                name_lbl.on("click", lambda dr=desc_row: toggle_element_display(dr))

                    with ui.row().classes("gap-2 mt-2"):
                        ui.button(
                            "Add from Library",
                            icon="library_add",
                            on_click=lambda: open_picker_dialog(state, char_id, user, _save, "armor"),
                        ).props("flat dense").classes("text-indigo-400")
                        ui.button(
                            "Add Custom",
                            icon="add",
                            on_click=lambda: open_custom_dialog(state, user, _save, "armor"),
                        ).props("flat dense").classes("text-gray-400")

                # --- Items tab ---
                with ui.tab_panel(tab_i):
                    def _render_item_table(group_items):
                        if not group_items:
                            ui.label("Empty.").classes("text-gray-500 italic text-xs py-1 pl-2")
                            return
                        with ui.row().classes("w-full text-xs text-gray-500 px-1 mb-1 gap-2"):
                            for h in ((["At"] if show_attunement else []) + ["Name", "Weight", "Value", "Qty", ""]):
                                if h == "At":
                                    ui.label(h).classes("w-8 text-center")
                                elif h == "Qty":
                                    ui.label(h).classes("w-24 text-center")
                                elif h == "":
                                    ui.label(h).classes("w-20 text-center" if containers else "w-14 text-center")
                                else:
                                    ui.label(h).classes("flex-1")
                        for it in group_items:
                            with ui.column().classes("w-full gap-0"):
                                with ui.row().classes("w-full items-center border-b border-gray-800 py-1 gap-2"):
                                    iid = it.id
                                    if show_attunement:
                                        ui.checkbox(
                                            value=bool(it.attuned),
                                            on_change=lambda e, item_id=iid: _set_item_flag(item_id, "attuned", e.value),
                                        ).classes("w-8")
                                    name_lbl = ui.label(it.name).classes("flex-1 text-white text-sm cursor-pointer")
                                    if it.ally_id and callable(state.get("open_ally")):
                                        ui.button(
                                            "Stat Block",
                                            icon="open_in_new",
                                            on_click=lambda aid=it.ally_id: state["open_ally"](aid),
                                        ).props("flat dense size=sm").classes("text-cyan-300 text-xs")
                                    ui.label(it.weight or "—").classes("flex-1 text-gray-400 text-sm")
                                    ui.label(it.value or "—").classes("flex-1 text-gray-400 text-sm")
                                    with ui.row().classes("w-24 items-center justify-center gap-1 no-wrap"):
                                        ui.label(str(it.quantity)).classes("text-white text-sm")
                                        render_pm_adjuster(lambda delta, item_id=iid: _qty_adjust(delta, item_id))
                                    with ui.row().classes(("w-20" if containers else "w-14") + " items-center justify-end gap-0 no-wrap"):
                                        if containers:
                                            render_container_move_button(
                                                it.container_id,
                                                containers,
                                                on_move=lambda cid, item_id=iid: _move_to_container(item_id, cid),
                                            )
                                        ui.button(
                                            icon="edit",
                                            on_click=lambda item_id=iid: open_edit_inventory_dialog(
                                                state, _save, item_id, "item", show_attunement
                                            ),
                                        ).props("flat round dense color=primary")
                                        ui.button(
                                            icon="delete",
                                            on_click=lambda item_id=iid: _delete_item(item_id),
                                        ).props("flat round dense color=negative")
                                desc_row = ui.column().classes("w-full pl-8 py-1 gap-1 border-b border-gray-800").set_visibility(False)
                                with desc_row:
                                    render_detail_pairs([
                                        ("Properties", it.item_notes),
                                        ("Equipped", "Yes" if it.equipped else "No"),
                                    ])
                                    render_plain_markdown(it.notes)
                                name_lbl.on("click", lambda dr=desc_row: toggle_element_display(dr))

                    # Toolbar for inventory groups / containers
                    with ui.row().classes("w-full items-center justify-between mb-1 gap-2 flex-wrap"):
                        if containers:
                            ui.label(f"{len(containers)} group{'s' if len(containers) != 1 else ''}").classes("text-xs text-gray-400")
                        else:
                            ui.element("div")
                        ui.button(
                            "New Group",
                            icon="create_new_folder",
                            on_click=lambda: open_container_dialog(
                                lambda: state["cs"].inventory_containers, _save_containers
                            ),
                        ).props("flat dense size=sm").classes("text-cyan-300 text-xs")

                    if not containers:
                        if not items:
                            ui.label("No equipment carried.").classes("text-gray-500 italic text-sm py-1")
                        else:
                            _render_item_table(items)
                    else:
                        render_container_accordions(
                            containers=containers,
                            items=items,
                            weapons=weapons,
                            armors=armors,
                            containers_open=containers_open,
                            render_items_fn=_render_item_table,
                            on_toggle_carried=_toggle_container_carried,
                            on_edit_container=lambda cont: open_container_dialog(
                                lambda: state["cs"].inventory_containers, _save_containers, editing=cont
                            ),
                            on_delete_container=_delete_container,
                        )

                    with ui.row().classes("gap-2 mt-2"):
                        ui.button(
                            "Add from Library",
                            icon="library_add",
                            on_click=lambda: open_picker_dialog(state, char_id, user, _save, "item"),
                        ).props("flat dense").classes("text-indigo-400")
                        ui.button(
                            "Add Custom",
                            icon="add",
                            on_click=lambda: open_custom_dialog(state, user, _save, "item"),
                        ).props("flat dense").classes("text-gray-400")

                # --- Upgrades / Augmentations tab (GeneFunk 2090 & Carbon 2185) ---
                if tab_u is not None:
                    with ui.tab_panel(tab_u):
                        if not upgrades:
                            empty_msg = (
                                "No cybernetic augmentations installed."
                                if use_blood_tox
                                else "No bioware, cybernetic, or daemon upgrades installed."
                            )
                            ui.label(empty_msg).classes("text-gray-500 italic text-sm py-1")
                        else:
                            with ui.row().classes("w-full text-xs text-gray-500 px-1 mb-1 gap-2"):
                                headers = (
                                    ["Inst", "Name", "Slot", "Tier / Tox", "Cost", ""]
                                    if use_blood_tox
                                    else ["Inst", "Name", "Type", "Brand", "Cost", ""]
                                )
                                for h in headers:
                                    if h == "Inst":
                                        lbl = ui.label(h).classes("w-8 text-center")
                                        lbl.tooltip("Installed / Active")
                                    elif h == "":
                                        ui.label(h).classes("w-16 text-center")
                                    else:
                                        ui.label(h).classes("flex-1")
                            for u in upgrades:
                                with ui.column().classes("w-full gap-0"):
                                    with ui.row().classes("w-full items-center border-b border-gray-800 py-1 gap-2"):
                                        uid = u.id
                                        ui.checkbox(
                                            value=bool(u.equipped),
                                            on_change=lambda e, item_id=uid: _set_item_flag(item_id, "equipped", e.value),
                                        ).props("color=orange" if use_blood_tox else "color=light-green").classes("w-8").tooltip("Installed")
                                        with ui.row().classes("flex-1 items-center gap-1 flex-wrap"):
                                            name_lbl = ui.label(u.name).classes("text-white text-sm cursor-pointer")
                                            if not use_blood_tox and not u.counts_toward_upgrades:
                                                ui.badge("Exempt", color="grey-7").props("outline").classes("text-xs").tooltip(
                                                    "Does not count toward upgrade cap"
                                                )
                                        cat = u.upgrade_category or ("Neural" if use_blood_tox else "Cybernetic")
                                        with ui.row().classes("flex-1 items-center"):
                                            ui.badge(cat, color=_UPGRADE_CATEGORY_COLORS.get(cat, "indigo-7")).classes("text-xs")
                                        if use_blood_tox:
                                            t_val = u.upgrade_tier if u.upgrade_tier is not None else 0
                                            tox_val = (
                                                u.blood_toxicity
                                                if u.blood_toxicity is not None
                                                else CARBON_BLOOD_TOX_BY_TIER.get(t_val, 0)
                                            )
                                            ui.label(f"T{t_val} • Tox {tox_val}").classes("flex-1 text-gray-300 text-sm")
                                        else:
                                            ui.label(u.upgrade_brand or "—").classes("flex-1 text-gray-300 text-sm")
                                        ui.label(u.value or "—").classes("flex-1 text-gray-400 text-sm")
                                        with ui.row().classes("w-16 justify-end gap-0 no-wrap"):
                                            ui.button(
                                                icon="edit",
                                                on_click=lambda item_id=uid: open_edit_inventory_dialog(
                                                    state, _save, item_id, "upgrade", show_attunement, False, show_dr, use_blood_tox
                                                ),
                                            ).props("flat round dense color=primary")
                                            ui.button(
                                                icon="delete",
                                                on_click=lambda item_id=uid: _delete_item(item_id),
                                            ).props("flat round dense color=negative")
                                    desc_row = ui.column().classes("w-full pl-8 py-1 gap-1 border-b border-gray-800").set_visibility(False)
                                    with desc_row:
                                        if use_blood_tox:
                                            t_val = u.upgrade_tier if u.upgrade_tier is not None else 0
                                            tox_val = (
                                                u.blood_toxicity
                                                if u.blood_toxicity is not None
                                                else CARBON_BLOOD_TOX_BY_TIER.get(t_val, 0)
                                            )
                                            u_pairs = [
                                                ("Body Slot", u.upgrade_category),
                                                ("Tier", f"Tier {t_val}"),
                                                ("Blood Toxicity", str(tox_val)),
                                                ("Manufacturer", u.upgrade_brand),
                                                ("Cost", u.value),
                                                (
                                                    "DR",
                                                    f"+{u.damage_reduction} (stacks)"
                                                    if (u.damage_reduction and u.stacks_dr)
                                                    else (str(u.damage_reduction) if u.damage_reduction else None),
                                                ),
                                            ]
                                        else:
                                            u_pairs = [
                                                ("Category", u.upgrade_category),
                                                ("Brand", u.upgrade_brand),
                                                ("Cost", u.value),
                                                ("Summary", u.item_notes),
                                                ("DR", str(u.damage_reduction) if u.damage_reduction else None),
                                                ("Counts Toward Cap", "Yes" if u.counts_toward_upgrades else "No (Exempt)"),
                                            ]
                                        render_detail_pairs(u_pairs)
                                        render_plain_markdown(u.notes)
                                    name_lbl.on("click", lambda dr=desc_row: toggle_element_display(dr))

                        with ui.row().classes("gap-2 mt-2"):
                            ui.button(
                                f"Add {upgrade_noun} from Library",
                                icon="library_add",
                                on_click=lambda: open_picker_dialog(state, char_id, user, _save, "upgrade"),
                            ).props("flat dense").classes("text-orange-400" if use_blood_tox else "text-lime-400")
                            ui.button(
                                f"Add Custom {upgrade_noun}",
                                icon="add",
                                on_click=lambda: open_custom_dialog(state, user, _save, "upgrade"),
                            ).props("flat dense").classes("text-gray-400")

    _section()
    return _section
