"""Upgrades / Cybernetic Augmentations tab for the 5e-family Equipment card.

Used by GeneFunk 2090 (Bioware / Cybernetic / Daemon Upgrades) and Carbon 2185
(Tiered Cybernetic Augmentations with Blood Toxicity). Extracted from
`equipment.py` so the main Equipment shell stays concise and readable.
"""

from __future__ import annotations

from nicegui import ui

from app.builders.carbon import CARBON_BLOOD_TOX_BY_TIER
from app.ui.components.sheet.equipment_dialogs import open_edit_inventory_dialog
from app.ui.components.sheet.helpers import (
    render_detail_pairs,
    render_plain_markdown,
    toggle_element_display,
)
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    wire_sortable_list,
)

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


def render_upgrades_tab(
    *,
    state,
    upgrades,
    use_blood_tox: bool,
    upgrade_noun: str,
    show_attunement: bool,
    show_dr: bool,
    _save,
    _set_item_flag,
    _delete_item,
    _reorder_inventory_subset,
    _sort_inventory_tab,
    _render_tab_footer,
) -> None:
    """Render the Upgrades / Augmentations tab content inside its tab panel."""
    if not upgrades:
        empty_msg = (
            "No cybernetic augmentations installed."
            if use_blood_tox
            else "No bioware, cybernetic, or daemon upgrades installed."
        )
        ui.label(empty_msg).classes("text-gray-500 italic text-sm py-1")
    else:
        with ui.row().classes("w-full text-xs text-gray-500 px-1 mb-1 gap-2"):
            if len(upgrades) > 1:
                ui.element("div").classes("w-4 shrink-0")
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
        upgrades_col = ui.column().classes("w-full gap-0")
        upgrade_el_map: dict[int, str] = {}
        for u in upgrades:
            with upgrades_col, ui.column().classes("w-full gap-0") as u_wrap:
                uid = u.id
                upgrade_el_map[u_wrap.id] = uid
                with ui.row().classes("w-full items-center border-b border-gray-800 py-1 gap-2"):
                    if len(upgrades) > 1:
                        render_drag_handle()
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
        wire_sortable_list(upgrades_col, upgrade_el_map, _reorder_inventory_subset)

    _render_tab_footer(
        "upgrade",
        sort_options=(
            [
                ("Name (A–Z)", lambda: _sort_inventory_tab("upgrade", lambda d: (d.get("name") or "").lower())),
                ("Installed first", lambda: _sort_inventory_tab("upgrade", lambda d: (0 if d.get("equipped") else 1, (d.get("name") or "").lower()))),
                (
                    "Tier / Slot" if use_blood_tox else "Type / Name",
                    lambda: _sort_inventory_tab(
                        "upgrade",
                        lambda d: (
                            int(d.get("upgrade_tier") or 0) if use_blood_tox else (d.get("upgrade_category") or "").lower(),
                            (d.get("name") or "").lower(),
                        ),
                    ),
                ),
            ]
            if len(upgrades) > 1
            else None
        ),
        sort_tooltip=f"Sort {upgrade_noun.lower()}s",
        lib_label=f"Add {upgrade_noun} from Library",
        custom_label=f"Add Custom {upgrade_noun}",
        lib_cls="text-orange-400" if use_blood_tox else "text-lime-400",
    )
