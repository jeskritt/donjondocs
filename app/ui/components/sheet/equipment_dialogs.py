"""Dialogs for the 5e-family Equipment card (cap editors, add custom, edit).

Separated from `equipment.py` and `equipment_picker.py` so each module stays
focused and readable. Every dialog reads fresh `state["cs"]` at commit time
(avoiding stale render-time closures) and relies on `_save(...)` to refresh
sheet cards once (no redundant `refresh_fn.refresh()` double-renders).
"""

from __future__ import annotations

import json

from nicegui import ui

from app.builders.carbon import CARBON_BLOOD_TOX_BY_TIER, CARBON_BODY_SLOTS, parse_carbon_dr_from_notes
from app.schemas.char_sheet_global import (
    CustomArmorInput,
    CustomItemInput,
    CustomWeaponInput,
)
from app.schemas.char_sheet_specific import InventoryItem
from app.services.global_items_service import (
    add_custom_armor,
    add_custom_item,
    add_custom_weapon,
)
from app.services.inventory_helpers import (
    extract_weapon_mastery,
    parse_armor_stats,
    parse_weapon_magazine_capacity,
)
from app.services.session import service_session
from app.ui.components.sheet.inventory_ui import build_ammo_form_fields, build_container_select
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

# Base 5e-family attunement cap; a per-character `attunement_bonus` is added on top.
BASE_ATTUNEMENT_LIMIT = 3


def _open_numeric_cap_dialog(
    *,
    title: str,
    description: str,
    field_label: str,
    field_name: str,
    initial_value: int,
    _save,
    min_value: int | None = None,
    reset_label: str | None = None,
    reset_value: int | None = None,
) -> None:
    """Shared numeric cap/modifier editor for Blood Tox, Upgrades, Masteries, and Attunement."""
    with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label(title).classes("text-lg font-bold text-white mb-1")
        ui.label(description).classes("text-xs text-gray-400 mb-2")
        num_kwargs: dict = {"label": field_label, "value": initial_value, "step": 1}
        if min_value is not None:
            num_kwargs["min"] = min_value
        val_in = ui.number(**num_kwargs).props("dense outlined").classes("w-full")

        async def _apply():
            v = int(val_in.value or 0)
            if min_value is not None:
                v = max(min_value, v)
            await _save({field_name: v})
            dlg.close()

        row_cls = "w-full justify-between items-center mt-2" if reset_label else "w-full justify-end gap-2 mt-2"
        with ui.row().classes(row_cls):
            if reset_label:
                async def _reset():
                    await _save({field_name: reset_value})
                    dlg.close()

                ui.button(reset_label, on_click=_reset, color=None).props("flat dense").classes("text-slate-400")
                with ui.row().classes("gap-2"):
                    ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                    ui.button("Save", on_click=_apply).props("unelevated color=primary")
            else:
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Save", on_click=_apply).props("unelevated color=primary")
    dlg.open()


def open_blood_tox_dialog(state, btox: dict, _save) -> None:
    """Edit the per-character Blood Toxicity limit modifier (Carbon 2185)."""
    cs = state["cs"]
    _open_numeric_cap_dialog(
        title="Blood Toxicity Limit",
        description=(
            f"Basic limit = max(2, 2 × CON mod). Upper = {btox.get('upper_limit', 4)} (Poisoned & Incapacitated). "
            "Lukolite adds +2 (CON mod +1); Lymphomight adds +4 (CON mod +2)."
        ),
        field_label="Limit misc bonus",
        field_name="blood_tox_limit_misc",
        initial_value=cs.blood_tox_limit_misc or 0,
        _save=_save,
        reset_label="Reset",
        reset_value=0,
    )


def open_upgrade_limit_dialog(state, default_limit: int, _save) -> None:
    """Edit the per-character Upgrade cap (GeneFunk 2090; default 8)."""
    cs = state["cs"]
    _open_numeric_cap_dialog(
        title="Upgrade Limit",
        description=(
            f"Default limit is {default_limit}. Adjust for genomes (e.g. Upgrade Intolerant = 6) "
            "or features (e.g. Seamless Surgeon)."
        ),
        field_label="Maximum upgrades",
        field_name="upgrade_limit",
        initial_value=cs.upgrade_limit if cs.upgrade_limit is not None else default_limit,
        _save=_save,
        min_value=0,
        reset_label="Use Default",
        reset_value=None,
    )


def open_mastery_limit_dialog(state, default_limit: int, _save) -> None:
    """Edit the per-character Weapon Mastery limit (D&D 5e 2024 & optional UM5)."""
    cs = state["cs"]
    _open_numeric_cap_dialog(
        title="Weapon Mastery Limit",
        description=(
            f"Class default is {default_limit}. Adjust for feats (e.g. Weapon Master) or multiclassing."
        ),
        field_label="Mastery limit",
        field_name="weapon_mastery_limit",
        initial_value=cs.weapon_mastery_limit if cs.weapon_mastery_limit is not None else default_limit,
        _save=_save,
        min_value=0,
        reset_label="Use Default",
        reset_value=None,
    )


def open_attunement_limit_dialog(state, _save) -> None:
    """Edit the per-character attunement-limit bonus (feats/archetypes raise the cap)."""
    cs = state["cs"]
    _open_numeric_cap_dialog(
        title="Attunement Limit",
        description=(
            f"Base limit is {BASE_ATTUNEMENT_LIMIT}. Add a bonus from feats or class archetypes."
        ),
        field_label="Limit bonus",
        field_name="attunement_bonus",
        initial_value=cs.attunement_bonus or 0,
        _save=_save,
    )


def open_add_currency_dialog(state, _save) -> None:
    """Open the dialog to add a custom currency code and starting amount."""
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


def _build_inventory_item_form(
    cs_init,
    item_type: str,
    *,
    target: InventoryItem | None = None,
    show_attunement: bool = True,
    show_weapon_mastery: bool = False,
    show_dr: bool = False,
    use_blood_tox: bool = False,
) -> dict:
    """Render shared form fields for both Add Custom and Edit Inventory dialogs.

    Returns a dict of widget handles (and `read_ammo` callable for weapons).
    """
    is_edit = target is not None
    w: dict = {}
    w["name"] = ui.input("Name*", value=target.name if is_edit else "").classes("w-full")
    w["qty"] = (
        ui.number(
            "Quantity",
            value=target.quantity if is_edit else 1,
            step=1,
            min=0 if is_edit else 1,
        ).classes("w-full").props("dense")
        if item_type != "upgrade"
        else None
    )
    w["container"] = (
        build_container_select(
            list(cs_init.inventory_containers or []),
            target.container_id if is_edit else None,
        )
        if item_type in ("weapon", "armor", "item")
        else None
    )

    if item_type == "weapon":
        if not is_edit:
            w["type"] = ui.input("Type (e.g. Simple Melee)").classes("w-full").props("dense")
        w["dmg"] = ui.input("Damage (e.g. 1d8)", value=(target.damage or "") if is_edit else "").classes("w-full").props("dense")
        w["dmgt"] = ui.input("Damage Type (e.g. slashing)", value=(target.damage_type or "") if is_edit else "").classes("w-full").props("dense")
        w["range"] = ui.input("Range (e.g. 20/60)", value=(target.weapon_range or "") if is_edit else "").classes("w-full").props("dense")
        w["weight"] = ui.input("Weight", value=(target.weight or "") if is_edit else "").classes("w-full").props("dense")
        w["value"] = ui.input("Cost", value=(target.value or "") if is_edit else "").classes("w-full").props("dense")
        w["notes"] = ui.input("Properties", value=(target.item_notes or "") if is_edit else "").classes("w-full").props("dense")
        if show_weapon_mastery:
            w["mastery"] = ui.input(
                "Mastery (e.g. Cleave, Graze, Nick, Precision, Push, Sap, Slow, Topple, Unique, Vex)",
                value=(extract_weapon_mastery(target.item_notes, target.weapon_mastery) or "") if is_edit else "",
            ).classes("w-full").props("dense")
    elif item_type == "armor":
        w["type"] = ui.input(
            "Type (e.g. Light, Medium, Heavy, Shield)" if is_edit else "Type (e.g. Light)",
            value=("Shield" if (is_edit and target.is_shield) else ""),
        ).classes("w-full").props("dense")
        w["ac"] = ui.input("AC (e.g. 11 + Dex)", value=(target.armor_class or "") if is_edit else "").classes("w-full").props("dense")
        if show_dr:
            cur_dr = (
                (target.damage_reduction if target.damage_reduction is not None else parse_carbon_dr_from_notes(target.item_notes))
                if is_edit
                else 0
            )
            w["dr"] = ui.number("Damage Reduction (DR)", value=cur_dr, min=0, step=1).classes("w-full").props("dense")
        w["str"] = ui.input(
            "Strength Requirement (e.g. Str 15)",
            value=(target.strength_requirement or "") if is_edit else "",
        ).classes("w-full").props("dense")
        w["stealth_disadv"] = ui.checkbox(
            "Stealth Disadvantage",
            value=bool(target.stealth_disadvantage) if is_edit else False,
        ).props("color=amber")
        w["weight"] = ui.input("Weight", value=(target.weight or "") if is_edit else "").classes("w-full").props("dense")
        w["value"] = ui.input("Cost", value=(target.value or "") if is_edit else "").classes("w-full").props("dense")
        w["notes"] = ui.input("Notes", value=(target.item_notes or "") if is_edit else "").classes("w-full").props("dense")
    elif item_type == "upgrade":
        if use_blood_tox:
            cur_slot = (target.upgrade_category if (is_edit and target.upgrade_category in CARBON_BODY_SLOTS) else "Neural")
            w["u_cat"] = ui.select(list(CARBON_BODY_SLOTS), label="Body Slot", value=cur_slot).classes("w-full").props("dense")
            cur_t = (target.upgrade_tier if (is_edit and target.upgrade_tier is not None) else 1)
            cur_bt = (
                target.blood_toxicity
                if (is_edit and target.blood_toxicity is not None)
                else CARBON_BLOOD_TOX_BY_TIER.get(cur_t, 0)
            )
            with ui.row().classes("w-full gap-2"):
                w["u_tier"] = ui.select([0, 1, 2, 3, 4, 5], label="Tier", value=cur_t).classes("flex-1").props("dense")
                w["u_btox"] = ui.number("Blood Toxicity", value=cur_bt, min=0, step=1).classes("flex-1").props("dense")
            if not is_edit:
                w["u_tier"].on_value_change(
                    lambda e: w["u_btox"].set_value(CARBON_BLOOD_TOX_BY_TIER.get(int(e.value or 0), 0))
                )
            w["u_brand"] = ui.input(
                "Manufacturer" if is_edit else "Manufacturer (e.g. ZA Korp, SHNZN, REKY)",
                value=(target.upgrade_brand or "") if is_edit else "",
            ).classes("w-full").props("dense")
            w["value"] = ui.input(
                "Cost" if is_edit else "Cost (e.g. 120,000₩)",
                value=(target.value or "") if is_edit else "",
            ).classes("w-full").props("dense")
            w["dr"] = ui.number(
                "Damage Reduction (DR, optional)",
                value=(target.damage_reduction or 0) if is_edit else 0,
                min=0,
                step=1,
            ).classes("w-full").props("dense")
            w["notes"] = ui.input("Effect Summary", value=(target.item_notes or "") if is_edit else "").classes("w-full").props("dense")
            with ui.row().classes("w-full gap-4"):
                w["u_installed"] = ui.checkbox("Installed", value=bool(target.equipped) if is_edit else True).props("color=orange")
                w["u_stacks_dr"] = ui.checkbox("DR stacks with armor", value=bool(target.stacks_dr) if is_edit else False)
        else:
            w["u_cat"] = ui.select(
                ["Bioware", "Cybernetic", "Daemon"],
                label="Upgrade Category",
                value=(target.upgrade_category or "Cybernetic") if is_edit else "Cybernetic",
            ).classes("w-full").props("dense")
            w["u_brand"] = ui.input(
                "Brand" if is_edit else "Brand (e.g. Vitruvian, Hexie, Apollo)",
                value=(target.upgrade_brand or "") if is_edit else "",
            ).classes("w-full").props("dense")
            w["value"] = ui.input(
                "Cost" if is_edit else "Cost (e.g. シ25,000)",
                value=(target.value or "") if is_edit else "",
            ).classes("w-full").props("dense")
            w["dr"] = ui.number(
                "Damage Reduction (DR, optional)",
                value=(target.damage_reduction or 0) if is_edit else 0,
                min=0,
                step=1,
            ).classes("w-full").props("dense")
            w["notes"] = ui.input("Effect Summary", value=(target.item_notes or "") if is_edit else "").classes("w-full").props("dense")
            with ui.row().classes("w-full gap-4"):
                w["u_installed"] = ui.checkbox("Installed", value=bool(target.equipped) if is_edit else True).props("color=light-green")
                w["u_counts"] = ui.checkbox("Counts toward upgrade cap", value=bool(target.counts_toward_upgrades) if is_edit else True)
    else:
        if not is_edit:
            w["type"] = ui.input("Type").classes("w-full").props("dense")
        w["weight"] = ui.input("Weight", value=(target.weight or "") if is_edit else "").classes("w-full").props("dense")
        w["value"] = ui.input("Cost", value=(target.value or "") if is_edit else "").classes("w-full").props("dense")
        w["notes"] = ui.input("Effects/Notes", value=(target.item_notes or "") if is_edit else "").classes("w-full").props("dense")

    w["desc"] = ui.textarea("Description (markdown)", value=(target.notes or "") if is_edit else "").classes("w-full").props("rows=3")
    w["attuned"] = (
        ui.checkbox("Attuned", value=bool(target.attuned) if is_edit else False)
        if (show_attunement and item_type != "upgrade")
        else None
    )
    w["mastery_box"] = (
        ui.checkbox("Weapon Mastery", value=bool(target.mastery_active) if is_edit else False).props("color=amber")
        if (item_type == "weapon" and show_weapon_mastery)
        else None
    )
    if item_type == "weapon":
        reserve_items = [x.model_dump() for x in cs_init.inventory if x.item_type == "item"]
        w["read_ammo"] = build_ammo_form_fields(
            target.ammo if is_edit else None,
            reserve_items,
            detected_capacity=parse_weapon_magazine_capacity(target.item_notes) if is_edit else None,
        )
    return w


def open_custom_dialog(state, user, _save, item_type: str) -> None:
    """Open the Add Custom Weapon / Armor / Item / Upgrade dialog."""
    cs_init = state["cs"]
    style_flags = state["vd"]["style_flags"]
    use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
    upgrade_noun = style_flags.get("upgrade_noun") or "Upgrade"
    custom_noun = upgrade_noun if item_type == "upgrade" else item_type.title()

    with ui.dialog() as dialog, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE + " max-height: 88vh; overflow-y: auto;"):
        ui.label(f"Add Custom {custom_noun}").classes("text-lg font-bold mb-2 text-white")
        w = _build_inventory_item_form(
            cs_init,
            item_type,
            target=None,
            show_attunement=style_flags.get("show_attunement", True),
            show_weapon_mastery=style_flags.get("show_weapon_mastery", False),
            show_dr=bool(style_flags.get("show_damage_reduction", False)),
            use_blood_tox=use_blood_tox,
        )

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")

            async def _confirm():
                cs = state["cs"]
                name = (w["name"].value or "").strip()
                if not name:
                    notify_error("Name is required")
                    return
                desc = (w["desc"].value or "").strip()
                attuned = bool(w["attuned"].value) if w.get("attuned") is not None else False
                mastery_active = bool(w["mastery_box"].value) if w.get("mastery_box") is not None else False
                mastery_val = (w["mastery"].value or "").strip() if w.get("mastery") is not None else ""
                chosen_container_id = (
                    (w["container"].value or "").strip() or None
                    if w.get("container") is not None
                    else None
                )
                qty_val = int(w["qty"].value or 1) if w.get("qty") is not None else 1

                async with service_session() as session:
                    if item_type == "weapon":
                        dto = CustomWeaponInput(
                            name=name, weapon_type=w["type"].value or "", damage=w["dmg"].value or "",
                            damage_type=w["dmgt"].value or "", weapon_range=w["range"].value or "",
                            weight=w["weight"].value or "", value=w["value"].value or "", notes=w["notes"].value or "",
                        )
                        await add_custom_weapon(session, user.id, cs.style, dto)
                        inv_item = InventoryItem(
                            item_type="weapon", name=name, quantity=qty_val,
                            damage=dto.damage, damage_type=dto.damage_type,
                            weapon_range=dto.weapon_range, weight=dto.weight,
                            value=dto.value, item_notes=dto.notes, notes=desc,
                            is_custom=True, attuned=attuned,
                            mastery_active=mastery_active,
                            weapon_mastery=mastery_val or extract_weapon_mastery(dto.notes),
                            container_id=chosen_container_id,
                            ammo=w["read_ammo"]() if w.get("read_ammo") is not None else None,
                        )
                    elif item_type == "armor":
                        base_ac, dex_cap, is_shield = parse_armor_stats(
                            w["type"].value, w["ac"].value, None,
                        )
                        str_req_val = (w["str"].value or "").strip()
                        stealth_disadv = bool(w["stealth_disadv"].value)
                        dto = CustomArmorInput(
                            name=name, armor_type=w["type"].value or "", armor_class=w["ac"].value or "",
                            strength_requirement=str_req_val,
                            disadvantage_on_stealth="Yes" if stealth_disadv else "",
                            weight=w["weight"].value or "", value=w["value"].value or "", notes=w["notes"].value or "",
                        )
                        await add_custom_armor(session, user.id, cs.style, dto)
                        dr_val = int(w["dr"].value or 0) if w.get("dr") is not None else None
                        inv_item = InventoryItem(
                            item_type="armor", name=name, quantity=qty_val,
                            armor_class=dto.armor_class,
                            base_ac=base_ac, dex_cap=dex_cap, is_shield=is_shield,
                            strength_requirement=str_req_val or None,
                            stealth_disadvantage=stealth_disadv,
                            damage_reduction=dr_val,
                            weight=dto.weight,
                            value=dto.value, item_notes=dto.notes, notes=desc,
                            is_custom=True, attuned=attuned,
                            container_id=chosen_container_id,
                        )
                    elif item_type == "upgrade":
                        u_cat = w["u_cat"].value or ("Neural" if use_blood_tox else "Cybernetic")
                        u_brand = (w["u_brand"].value or "").strip()
                        u_counts = bool(w["u_counts"].value) if w.get("u_counts") is not None else True
                        u_dr = int(w["dr"].value or 0) if w.get("dr") is not None else 0
                        u_tier = int(w["u_tier"].value) if w.get("u_tier") is not None and w["u_tier"].value is not None else None
                        u_btox = int(w["u_btox"].value or 0) if w.get("u_btox") is not None else None
                        u_stacks = bool(w["u_stacks_dr"].value) if w.get("u_stacks_dr") is not None else False
                        eff_summary = (w["notes"].value or "").strip()
                        meta_payload = {
                            "summary": eff_summary,
                            "category": u_cat,
                            "brand": u_brand,
                            "counts_toward_cap": (u_tier > 0) if (use_blood_tox and u_tier is not None) else u_counts,
                        }
                        if u_tier is not None:
                            meta_payload["tier"] = u_tier
                        if u_btox is not None:
                            meta_payload["blood_toxicity"] = u_btox
                        if u_dr > 0:
                            meta_payload["damage_reduction"] = u_dr
                            if u_stacks:
                                meta_payload["stacks_dr"] = True
                        dto = CustomItemInput(
                            name=name,
                            item_type=(f"Tier {u_tier} Augmentation" if (use_blood_tox and u_tier is not None) else f"{u_cat} Upgrade"),
                            weight="—", value=w["value"].value or "",
                            effects=json.dumps(meta_payload, ensure_ascii=False),
                        )
                        await add_custom_item(session, user.id, cs.style, dto)
                        inv_item = InventoryItem(
                            item_type="upgrade",
                            name=name,
                            quantity=1,
                            equipped=bool(w["u_installed"].value) if w.get("u_installed") is not None else True,
                            value=(w["value"].value or "").strip() or None,
                            item_notes=eff_summary or None,
                            notes=desc,
                            upgrade_category=u_cat,
                            upgrade_brand=u_brand or None,
                            counts_toward_upgrades=meta_payload["counts_toward_cap"],
                            damage_reduction=u_dr if u_dr > 0 else None,
                            upgrade_tier=u_tier,
                            blood_toxicity=u_btox,
                            stacks_dr=u_stacks,
                            is_custom=True,
                        )
                    else:
                        dto = CustomItemInput(
                            name=name, item_type=w["type"].value or "",
                            weight=w["weight"].value or "", value=w["value"].value or "", effects=w["notes"].value or "",
                        )
                        await add_custom_item(session, user.id, cs.style, dto)
                        inv_item = InventoryItem(
                            item_type="item", name=name, quantity=qty_val,
                            weight=dto.weight, value=dto.value, notes=desc,
                            is_custom=True, attuned=attuned,
                            container_id=chosen_container_id,
                        )

                updated = [it.model_dump() for it in cs.inventory] + [inv_item.model_dump()]
                await _save({"inventory": updated})
                dialog.close()
                notify_success(f"Custom {item_type} '{name}' added to library and inventory")

            ui.button("Add", on_click=_confirm).props("unelevated color=primary")

    dialog.open()


def open_edit_inventory_dialog(
    state,
    _save,
    item_id: str,
    item_type: str,
    show_attunement: bool = True,
    show_weapon_mastery: bool = False,
    show_dr: bool = False,
    use_blood_tox: bool = False,
) -> None:
    """Edit an existing inventory entry's display fields and quantity (matched by `id`)."""
    cs_init = state["cs"]
    target = next((x for x in cs_init.inventory if x.id == item_id), None)
    if target is None:
        target = next(
            (x for x in cs_init.inventory if x.name == item_id and x.item_type == item_type),
            None,
        )
    if not target:
        return
    target_id = target.id

    with ui.dialog() as dialog, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE + " max-height: 88vh; overflow-y: auto;"):
        ui.label(f"Edit {item_type.title()}").classes("text-lg font-bold mb-2 text-white")
        w = _build_inventory_item_form(
            cs_init,
            item_type,
            target=target,
            show_attunement=show_attunement,
            show_weapon_mastery=show_weapon_mastery,
            show_dr=show_dr,
            use_blood_tox=use_blood_tox,
        )

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")

            async def _confirm():
                cs = state["cs"]
                live_target = next((x for x in cs.inventory if x.id == target_id), None)
                if live_target is None:
                    dialog.close()
                    return
                new_name = (w["name"].value or "").strip()
                if not new_name:
                    notify_error("Name is required")
                    return
                new_qty = max(0, int(w["qty"].value or 0)) if w.get("qty") is not None else 1
                new_desc = (w["desc"].value or "").strip()
                new_attuned = bool(w["attuned"].value) if w.get("attuned") is not None else live_target.attuned
                new_mastery_active = bool(w["mastery_box"].value) if w.get("mastery_box") is not None else live_target.mastery_active
                new_mastery_name = (
                    ((w["mastery"].value or "").strip() or None)
                    if w.get("mastery") is not None
                    else live_target.weapon_mastery
                )
                new_container_id = (
                    ((w["container"].value or "").strip() or None)
                    if w.get("container") is not None
                    else live_target.container_id
                )

                if item_type == "weapon":
                    new_entry = InventoryItem(
                        id=live_target.id,
                        item_type="weapon",
                        name=new_name,
                        quantity=new_qty,
                        equipped=live_target.equipped,
                        attuned=new_attuned,
                        container_id=new_container_id,
                        ammo=w["read_ammo"]() if w.get("read_ammo") is not None else live_target.ammo,
                        mastery_active=new_mastery_active,
                        weapon_mastery=new_mastery_name,
                        notes=new_desc,
                        damage=(w["dmg"].value or "").strip() or None,
                        damage_type=(w["dmgt"].value or "").strip() or None,
                        weapon_range=(w["range"].value or "").strip() or None,
                        weight=(w["weight"].value or "").strip() or None,
                        value=(w["value"].value or "").strip() or None,
                        item_notes=(w["notes"].value or "").strip() or None,
                        ally_id=live_target.ally_id,
                        is_custom=True,
                    )
                elif item_type == "armor":
                    base_ac, dex_cap, is_shield = parse_armor_stats(
                        w["type"].value or "", w["ac"].value or "", None,
                    )
                    str_req_val = (w["str"].value or "").strip() or None
                    stealth_disadv = bool(w["stealth_disadv"].value)
                    new_entry = InventoryItem(
                        id=live_target.id,
                        item_type="armor",
                        name=new_name,
                        quantity=new_qty,
                        equipped=live_target.equipped,
                        attuned=new_attuned,
                        container_id=new_container_id,
                        notes=new_desc,
                        armor_class=(w["ac"].value or "").strip() or None,
                        base_ac=base_ac,
                        dex_cap=dex_cap,
                        is_shield=is_shield,
                        strength_requirement=str_req_val,
                        stealth_disadvantage=stealth_disadv,
                        damage_reduction=int(w["dr"].value or 0) if w.get("dr") is not None else live_target.damage_reduction,
                        weight=(w["weight"].value or "").strip() or None,
                        value=(w["value"].value or "").strip() or None,
                        item_notes=(w["notes"].value or "").strip() or None,
                        ally_id=live_target.ally_id,
                        is_custom=True,
                    )
                elif item_type == "upgrade":
                    u_dr = int(w["dr"].value or 0) if w.get("dr") is not None else 0
                    u_tier = int(w["u_tier"].value) if w.get("u_tier") is not None and w["u_tier"].value is not None else live_target.upgrade_tier
                    u_btox = int(w["u_btox"].value or 0) if w.get("u_btox") is not None else live_target.blood_toxicity
                    u_stacks = bool(w["u_stacks_dr"].value) if w.get("u_stacks_dr") is not None else live_target.stacks_dr
                    new_entry = InventoryItem(
                        id=live_target.id,
                        item_type="upgrade",
                        name=new_name,
                        quantity=1,
                        equipped=bool(w["u_installed"].value) if w.get("u_installed") is not None else live_target.equipped,
                        notes=new_desc,
                        value=(w["value"].value or "").strip() or None,
                        item_notes=(w["notes"].value or "").strip() or None,
                        upgrade_category=w["u_cat"].value or ("Neural" if use_blood_tox else "Cybernetic"),
                        upgrade_brand=(w["u_brand"].value or "").strip() or None,
                        counts_toward_upgrades=bool(w["u_counts"].value) if w.get("u_counts") is not None else ((u_tier > 0) if (use_blood_tox and u_tier is not None) else True),
                        damage_reduction=u_dr if u_dr > 0 else None,
                        upgrade_tier=u_tier,
                        blood_toxicity=u_btox,
                        stacks_dr=u_stacks,
                        is_custom=True,
                    )
                else:
                    new_entry = InventoryItem(
                        id=live_target.id,
                        item_type="item",
                        name=new_name,
                        quantity=new_qty,
                        equipped=live_target.equipped,
                        attuned=new_attuned,
                        container_id=new_container_id,
                        notes=new_desc,
                        weight=(w["weight"].value or "").strip() or None,
                        value=(w["value"].value or "").strip() or None,
                        item_notes=(w["notes"].value or "").strip() or None,
                        ally_id=live_target.ally_id,
                        is_custom=True,
                    )

                updated = [
                    new_entry.model_dump() if x.id == target_id else x.model_dump()
                    for x in cs.inventory
                ]
                await _save({"inventory": updated})
                dialog.close()

            ui.button("Save", on_click=_confirm).props("unelevated color=primary")

    dialog.open()
