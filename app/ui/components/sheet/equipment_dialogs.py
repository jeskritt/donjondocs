"""Dialogs for the 5e-family Equipment card (cap editors, library picker, add custom, edit).

Separated from `equipment.py` so the card shell and tab renderers stay focused
and readable. Every dialog reads fresh `state["cs"]` at commit time (avoiding
stale render-time closures) and relies on `_save(...)` to refresh sheet cards
once (no redundant `refresh_fn.refresh()` double-renders).
"""

from __future__ import annotations

import json

from nicegui import ui

from app.builders.carbon import CARBON_BLOOD_TOX_BY_TIER, CARBON_BODY_SLOTS, parse_carbon_dr_from_notes
from app.rule_systems import SheetStyle
from app.schemas.ally import AllyCreate
from app.schemas.char_sheet_global import (
    CustomArmorInput,
    CustomItemInput,
    CustomWeaponInput,
    InventoryContainer,
    WeaponAmmo,
)
from app.schemas.char_sheet_specific import CharacterAbilityEntry, InventoryItem
from app.services.ally_service import create_ally
from app.services.global_items_service import (
    add_custom_armor,
    add_custom_item,
    add_custom_weapon,
    list_armor,
    list_items,
    list_weapons,
)
from app.services.inventory_helpers import (
    extract_weapon_mastery,
    is_thrown_weapon,
    is_upgrade_row,
    looks_like_container_item,
    parse_ammo_bundle,
    parse_armor_stats,
    parse_armor_stealth_disadv,
    parse_upgrade_meta,
    parse_weapon_magazine_capacity,
)
from app.services.session import service_session
from app.services.stat_block_library import extract_item_stat_block
from app.ui.components.sheet.inventory_ui import build_ammo_form_fields, build_container_select
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

# Base 5e-family attunement cap; a per-character `attunement_bonus` is added on top.
BASE_ATTUNEMENT_LIMIT = 3


def open_blood_tox_dialog(state, btox: dict, _save) -> None:
    """Edit the per-character Blood Toxicity limit modifier (Carbon 2185)."""
    cs = state["cs"]
    with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label("Blood Toxicity Limit").classes("text-lg font-bold text-white mb-1")
        ui.label(
            f"Basic limit = max(2, 2 × CON mod). Upper = {btox.get('upper_limit', 4)} (Poisoned & Incapacitated). "
            "Lukolite adds +2 (CON mod +1); Lymphomight adds +4 (CON mod +2)."
        ).classes("text-xs text-gray-400 mb-2")
        misc_in = ui.number(
            label="Limit misc bonus",
            value=cs.blood_tox_limit_misc or 0,
            step=1,
        ).props("dense outlined").classes("w-full")
        with ui.row().classes("w-full justify-between items-center mt-2"):
            async def _reset():
                await _save({"blood_tox_limit_misc": 0})
                dlg.close()

            ui.button("Reset", on_click=_reset).props("flat dense").style("color:#94A3B8;")
            with ui.row().classes("gap-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat").style("color:#94A3B8;")

                async def _apply():
                    await _save({"blood_tox_limit_misc": int(misc_in.value or 0)})
                    dlg.close()

                ui.button("Save", on_click=_apply).props("unelevated color=primary")
    dlg.open()


def open_upgrade_limit_dialog(state, default_limit: int, _save) -> None:
    """Edit the per-character Upgrade cap (GeneFunk 2090; default 8)."""
    cs = state["cs"]
    cur_val = cs.upgrade_limit if cs.upgrade_limit is not None else default_limit
    with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label("Upgrade Limit").classes("text-lg font-bold text-white mb-1")
        ui.label(
            f"Default limit is {default_limit}. Adjust for genomes (e.g. Upgrade Intolerant = 6) or features (e.g. Seamless Surgeon)."
        ).classes("text-xs text-gray-400 mb-2")
        limit_in = ui.number(
            label="Maximum upgrades",
            value=cur_val,
            min=0,
            step=1,
        ).props("dense outlined").classes("w-full")
        with ui.row().classes("w-full justify-between items-center mt-2"):
            async def _reset():
                await _save({"upgrade_limit": None})
                dlg.close()

            ui.button("Use Default", on_click=_reset).props("flat dense").style("color:#94A3B8;")
            with ui.row().classes("gap-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat").style("color:#94A3B8;")

                async def _apply():
                    await _save({"upgrade_limit": max(0, int(limit_in.value or 0))})
                    dlg.close()

                ui.button("Save", on_click=_apply).props("unelevated color=primary")
    dlg.open()


def open_mastery_limit_dialog(state, default_limit: int, _save) -> None:
    """Edit the per-character Weapon Mastery limit (D&D 5e 2024 & optional UM5)."""
    cs = state["cs"]
    cur_val = cs.weapon_mastery_limit if cs.weapon_mastery_limit is not None else default_limit
    with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label("Weapon Mastery Limit").classes("text-lg font-bold text-white mb-1")
        ui.label(
            f"Class default is {default_limit}. Adjust for feats (e.g. Weapon Master) or multiclassing."
        ).classes("text-xs text-gray-400 mb-2")
        limit_in = ui.number(
            label="Mastery limit",
            value=cur_val,
            min=0,
            step=1,
        ).props("dense outlined").classes("w-full")
        with ui.row().classes("w-full justify-between items-center mt-2"):
            async def _reset():
                await _save({"weapon_mastery_limit": None})
                dlg.close()

            ui.button("Use Default", on_click=_reset).props("flat dense").style("color:#94A3B8;")
            with ui.row().classes("gap-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat").style("color:#94A3B8;")

                async def _apply():
                    await _save({"weapon_mastery_limit": max(0, int(limit_in.value or 0))})
                    dlg.close()

                ui.button("Save", on_click=_apply).props("unelevated color=primary")
    dlg.open()


def open_attunement_limit_dialog(state, _save) -> None:
    """Edit the per-character attunement-limit bonus (feats/archetypes raise the cap)."""
    cs = state["cs"]
    with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
        ui.label("Attunement Limit").classes("text-lg font-bold text-white mb-1")
        ui.label(
            f"Base limit is {BASE_ATTUNEMENT_LIMIT}. Add a bonus from feats or class archetypes."
        ).classes("text-xs text-gray-400 mb-2")
        bonus_in = ui.number(
            label="Limit bonus", value=cs.attunement_bonus or 0, step=1
        ).props("dense outlined").classes("w-full")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close).props("flat").style("color:#94A3B8;")

            async def _apply():
                await _save({"attunement_bonus": int(bonus_in.value or 0)})
                dlg.close()

            ui.button("Save", on_click=_apply).props("unelevated color=primary")
    dlg.open()


async def open_picker_dialog(state, char_id, user, _save, item_type: str) -> None:
    """Open the searchable library picker for Weapons, Armor, Items, or Upgrades."""
    cs_init = state["cs"]
    async with service_session() as session:
        style = cs_init.style
        owner_id = user.id
        if item_type == "weapon":
            rows = await list_weapons(session, style, owner_id)
        elif item_type == "armor":
            rows = await list_armor(session, style, owner_id)
        elif item_type == "upgrade":
            all_items = await list_items(session, style, owner_id)
            rows = [r for r in all_items if is_upgrade_row(r)]
        else:
            all_items = await list_items(session, style, owner_id)
            if state["vd"]["style_flags"].get("show_upgrades"):
                rows = [r for r in all_items if not is_upgrade_row(r)]
            else:
                rows = all_items

    style_flags = state["vd"]["style_flags"]
    use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
    upgrade_noun = style_flags.get("upgrade_noun") or "Upgrade"
    picker_noun = upgrade_noun if item_type == "upgrade" else item_type.title()

    with ui.dialog() as dialog, ui.card().classes("w-full max-w-lg").style(DIALOG_CARD_STYLE):
        ui.label(f"Add {picker_noun} from Library").classes("text-lg font-bold mb-2 text-white")

        if not rows:
            ui.label(f"No {picker_noun.lower()}s found. Run `python -m app.cli.ingest data/` to populate.").classes("text-yellow-400 text-sm")
            ui.button("Close", on_click=dialog.close).props("flat")
            dialog.open()
            return

        # Disambiguate any custom row that shares a name with a global library row.
        options: dict[str, object] = {}
        for r in rows:
            key = r.name
            if key in options:
                key = f"{r.name} (Custom)" if getattr(r, "owner_id", None) else f"{r.name} (Library)"
                suffix = 2
                while key in options:
                    key = f"{r.name} ({suffix})"
                    suffix += 1
            options[key] = r

        cat_filter = None
        if item_type == "upgrade":
            filter_opts = (
                ["All", "Tier 0", "Tier 1", "Tier 2", "Tier 3", "Tier 4", "Tier 5"]
                if use_blood_tox
                else ["All", "Bioware", "Cybernetic", "Daemon"]
            )
            cat_filter = ui.select(
                options=filter_opts,
                value="All",
                label="Filter by Tier" if use_blood_tox else "Filter by Upgrade Type",
            ).props("dense outlined dark").classes("w-full mb-2")

        selected = ui.select(
            options=list(options.keys()),
            label=f"Choose {picker_noun.lower()}",
            value=list(options.keys())[0],
            with_input=True,
        ).classes("w-full")

        if cat_filter is not None:
            def _on_cat_change(_=None):
                want = cat_filter.value
                filtered = [
                    k for k, r in options.items()
                    if want == "All" or (getattr(r, "type", None) or "").startswith(want)
                ]
                selected.options = filtered
                if filtered:
                    selected.value = filtered[0]
                selected.update()
            cat_filter.on_value_change(_on_cat_change)

        qty_inp = ui.number("Quantity", value=1, step=1, min=1).classes("w-full").props("dense") if item_type != "upgrade" else None
        container_sel = (
            build_container_select(list(cs_init.inventory_containers or []))
            if item_type in ("weapon", "armor", "item")
            else None
        )
        show_attunement = style_flags.get("show_attunement", True)
        show_weapon_mastery = style_flags.get("show_weapon_mastery", False)
        show_dr = bool(style_flags.get("show_damage_reduction", False))
        attuned_box = ui.checkbox("Attuned", value=False) if (show_attunement and item_type != "upgrade") else None
        installed_box = ui.checkbox("Installed", value=True).props("color=light-green") if item_type == "upgrade" else None
        mastery_box = (
            ui.checkbox("Weapon Mastery", value=False).props("color=amber")
            if (item_type == "weapon" and show_weapon_mastery)
            else None
        )

        # Auto-detected magazine/count tracker opt-in for weapons picked from the library.
        auto_ammo_box = None
        auto_ammo_state: dict = {"cap": None, "thrown": False}
        if item_type == "weapon":
            auto_ammo_box = ui.checkbox(
                "Enable magazine ammo tracker",
                value=False,
            ).classes("mt-1 text-xs text-emerald-300")
            auto_ammo_box.set_visibility(False)

            def _sync_weapon_ammo(_=None):
                row = options.get(selected.value)
                cap = parse_weapon_magazine_capacity(getattr(row, "notes", None)) if row else None
                thrown = is_thrown_weapon(getattr(row, "notes", None)) if row else False
                auto_ammo_state["cap"] = cap
                auto_ammo_state["thrown"] = thrown
                if cap is not None:
                    auto_ammo_box.set_text(f"Enable magazine tracker ({cap} shots)")
                    auto_ammo_box.set_value(True)
                    auto_ammo_box.set_visibility(True)
                elif thrown:
                    auto_ammo_box.set_text("Track weapon quantity (+/-)")
                    auto_ammo_box.set_value(False)
                    auto_ammo_box.set_visibility(True)
                else:
                    auto_ammo_box.set_value(False)
                    auto_ammo_box.set_visibility(False)

            selected.on_value_change(_sync_weapon_ammo)
            _sync_weapon_ammo()

        # Stat-block, Abilities, Container, Bundle Unpack, and Stack Merge options.
        seed_ally_box = None
        seed_cyber_ability_box = None
        seed_container_box = None
        unpack_bundle_box = None
        merge_stack_box = None
        bundle_state: dict = {"pack_size": None, "unpacked_name": "", "raw_name": ""}
        ability_sources = style_flags.get("ability_sources") or []
        item_cyber_source: str | None = None
        if item_type == "upgrade" and upgrade_noun in ability_sources:
            item_cyber_source = upgrade_noun
            seed_cyber_ability_box = ui.checkbox(
                f"Also add to Abilities ({upgrade_noun})",
                value=False,
            ).classes("mt-1 text-xs text-indigo-300")
        elif item_type == "item":
            if "Cybernetic" in ability_sources:
                item_cyber_source = "Cybernetic"
            elif "Cyberware" in ability_sources:
                item_cyber_source = "Cyberware"

            unpack_bundle_box = ui.checkbox("Unpack to individual rounds", value=False).classes("mt-1 text-xs text-amber-300")
            unpack_bundle_box.set_visibility(False)

            merge_stack_box = ui.checkbox("Add to existing stack", value=True).classes("mt-1 text-xs text-cyan-300")
            merge_stack_box.set_visibility(False)

            seed_ally_box = ui.checkbox("Also create stat block in Allies & Stat Blocks", value=False).classes("mt-1 text-xs text-cyan-300")
            seed_ally_box.set_visibility(False)

            if item_cyber_source is not None:
                seed_cyber_ability_box = ui.checkbox(
                    f"Also add to Abilities ({item_cyber_source})",
                    value=False,
                ).classes("mt-1 text-xs text-indigo-300")
                seed_cyber_ability_box.set_visibility(False)

            seed_container_box = ui.checkbox("Also create container group", value=False).classes("mt-1 text-xs text-emerald-300")
            seed_container_box.set_visibility(False)

            def _resolved_item_name() -> str:
                if (
                    unpack_bundle_box is not None
                    and unpack_bundle_box.visible
                    and unpack_bundle_box.value
                    and bundle_state["unpacked_name"]
                ):
                    return bundle_state["unpacked_name"]
                return bundle_state["raw_name"]

            def _find_existing_stack(target_name: str):
                low = (target_name or "").strip().lower()
                if not low:
                    return None
                return next(
                    (
                        x for x in state["cs"].inventory
                        if x.item_type == "item" and (x.name or "").strip().lower() == low
                    ),
                    None,
                )

            def _refresh_merge_box(_=None):
                if merge_stack_box is None:
                    return
                match = _find_existing_stack(_resolved_item_name())
                if match is None:
                    merge_stack_box.set_visibility(False)
                    return
                add_q = max(1, int(qty_inp.value or 1)) if qty_inp is not None else 1
                merge_stack_box.set_text(
                    f"Add to existing '{match.name}' stack ({match.quantity} → {match.quantity + add_q})"
                )
                merge_stack_box.set_visibility(True)

            def _on_unpack_toggle(_=None):
                ps = bundle_state["pack_size"]
                if qty_inp is not None and ps is not None:
                    qty_inp.set_value(ps if unpack_bundle_box.value else 1)
                if merge_stack_box is not None:
                    merge_stack_box.set_value(True)
                _refresh_merge_box()

            unpack_bundle_box.on_value_change(_on_unpack_toggle)
            if qty_inp is not None:
                qty_inp.on_value_change(_refresh_merge_box)

            def _sync_item_stat_block(_=None):
                row = options.get(selected.value)
                if row is None:
                    bundle_state["pack_size"] = None
                    bundle_state["unpacked_name"] = ""
                    bundle_state["raw_name"] = ""
                    unpack_bundle_box.set_value(False)
                    unpack_bundle_box.set_visibility(False)
                    merge_stack_box.set_visibility(False)
                    seed_ally_box.set_value(False)
                    seed_ally_box.set_visibility(False)
                    if seed_cyber_ability_box is not None:
                        seed_cyber_ability_box.set_value(False)
                        seed_cyber_ability_box.set_visibility(False)
                    if seed_container_box is not None:
                        seed_container_box.set_value(False)
                        seed_container_box.set_visibility(False)
                    return

                pack_size, unpacked_name, default_unpack = parse_ammo_bundle(
                    getattr(row, "name", None),
                    getattr(row, "type", None),
                    getattr(row, "effects", None),
                )
                bundle_state["pack_size"] = pack_size
                bundle_state["unpacked_name"] = unpacked_name
                bundle_state["raw_name"] = row.name

                if pack_size is not None:
                    suffix = f" → '{unpacked_name}'" if unpacked_name != row.name else ""
                    unpack_bundle_box.set_text(f"Unpack to individual rounds ({pack_size}/pack{suffix})")
                    unpack_bundle_box.set_value(default_unpack)
                    unpack_bundle_box.set_visibility(True)
                    if qty_inp is not None:
                        qty_inp.set_value(pack_size if default_unpack else 1)
                else:
                    unpack_bundle_box.set_value(False)
                    unpack_bundle_box.set_visibility(False)
                    if qty_inp is not None:
                        qty_inp.set_value(1)

                merge_stack_box.set_value(True)
                _refresh_merge_box()

                info = extract_item_stat_block(row)
                ally_type = info["ally_type"]
                if ally_type and info["stat_block_md"] and not (
                    state["cs"].style == SheetStyle.SHADOWDARK and ally_type == "Vehicle"
                ):
                    seed_ally_box.set_text(f"Also create {ally_type} stat block in Allies & Stat Blocks")
                    seed_ally_box.set_value(True)
                    seed_ally_box.set_visibility(True)
                else:
                    seed_ally_box.set_value(False)
                    seed_ally_box.set_visibility(False)

                if seed_cyber_ability_box is not None and item_cyber_source is not None:
                    rtype_low = (getattr(row, "type", None) or "").strip().lower()
                    is_cyber = rtype_low.startswith(item_cyber_source.lower())
                    seed_cyber_ability_box.set_value(False)
                    seed_cyber_ability_box.set_visibility(is_cyber)

                if seed_container_box is not None:
                    is_cont = looks_like_container_item(
                        getattr(row, "name", None),
                        bool(getattr(row, "is_container", False)),
                    )
                    seed_container_box.set_value(False)
                    seed_container_box.set_visibility(is_cont)

            selected.on_value_change(_sync_item_stat_block)
            _sync_item_stat_block()

        with ui.row().classes("w-full justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=dialog.close).props("flat").style("color:#94A3B8;")

            async def _confirm():
                cs = state["cs"]
                r = options[selected.value]
                attuned = bool(attuned_box.value) if attuned_box is not None else False
                mastery_active = bool(mastery_box.value) if mastery_box is not None else False
                chosen_container_id = (
                    (container_sel.value or "").strip() or None
                    if container_sel is not None
                    else None
                )
                merge_target = None
                add_qty = max(1, int(qty_inp.value or 1)) if qty_inp is not None else 1
                info = None
                umeta = None

                if item_type == "weapon":
                    initial_ammo = None
                    if auto_ammo_box is not None and auto_ammo_box.visible and auto_ammo_box.value:
                        if auto_ammo_state["cap"] is not None:
                            cap = int(auto_ammo_state["cap"])
                            initial_ammo = WeaponAmmo(mode="magazine", loaded=cap, capacity=cap)
                        elif auto_ammo_state["thrown"]:
                            initial_ammo = WeaponAmmo(mode="quantity")
                    inv_item = InventoryItem(
                        item_type="weapon", name=r.name,
                        quantity=add_qty,
                        damage=r.damage, damage_type=r.damage_type,
                        weapon_range=r.range, weight=r.weight, value=r.value,
                        item_notes=r.notes, notes=r.description or "",
                        attuned=attuned,
                        mastery_active=mastery_active,
                        weapon_mastery=extract_weapon_mastery(r.notes) if show_weapon_mastery else None,
                        container_id=chosen_container_id,
                        ammo=initial_ammo,
                    )
                elif item_type == "armor":
                    raw_str_req = (getattr(r, "strength_requirement", None) or "").strip()
                    str_req = None if raw_str_req in {"", "-", "—"} else raw_str_req
                    inv_item = InventoryItem(
                        item_type="armor", name=r.name,
                        quantity=add_qty,
                        armor_class=r.armor_class,
                        base_ac=r.base_ac, dex_cap=r.dex_cap,
                        is_shield=bool(r.is_shield),
                        strength_requirement=str_req,
                        stealth_disadvantage=parse_armor_stealth_disadv(getattr(r, "disadvantage_on_stealth", None)),
                        damage_reduction=parse_carbon_dr_from_notes(r.notes) if show_dr else None,
                        weight=r.weight, value=r.value,
                        item_notes=r.notes, notes=r.description or "",
                        attuned=attuned,
                        container_id=chosen_container_id,
                    )
                elif item_type == "upgrade":
                    umeta = parse_upgrade_meta(r)
                    inv_item = InventoryItem(
                        item_type="upgrade",
                        name=r.name,
                        quantity=1,
                        equipped=bool(installed_box.value) if installed_box is not None else True,
                        value=r.value,
                        item_notes=umeta["summary"] or None,
                        notes=r.description or "",
                        upgrade_category=umeta["category"],
                        upgrade_brand=umeta["brand"] or None,
                        counts_toward_upgrades=umeta["counts_toward_cap"],
                        damage_reduction=umeta["damage_reduction"],
                        upgrade_tier=umeta["tier"],
                        blood_toxicity=umeta["blood_toxicity"],
                        stacks_dr=umeta["stacks_dr"],
                    )
                else:
                    info = extract_item_stat_block(r)
                    resolved_name = (
                        bundle_state["unpacked_name"]
                        if (
                            unpack_bundle_box is not None
                            and unpack_bundle_box.visible
                            and unpack_bundle_box.value
                            and bundle_state["unpacked_name"]
                        )
                        else r.name
                    )
                    if (
                        merge_stack_box is not None
                        and merge_stack_box.visible
                        and merge_stack_box.value
                    ):
                        low_resolved = resolved_name.strip().lower()
                        merge_target = next(
                            (
                                x for x in cs.inventory
                                if x.item_type == "item" and (x.name or "").strip().lower() == low_resolved
                            ),
                            None,
                        )
                    if merge_target is not None:
                        inv_item = None
                    else:
                        linked_ally_id = None
                        if (
                            seed_ally_box is not None
                            and seed_ally_box.visible
                            and seed_ally_box.value
                            and info["ally_type"]
                            and info["stat_block_md"]
                        ):
                            async with service_session() as session:
                                created = await create_ally(
                                    session,
                                    char_id,
                                    AllyCreate(
                                        name=resolved_name,
                                        ally_type=info["ally_type"],
                                        body_md=info["stat_block_md"],
                                    ),
                                    user,
                                )
                            linked_ally_id = created.id
                            reload_allies = state.get("reload_allies")
                            if callable(reload_allies):
                                await reload_allies()
                        inv_item = InventoryItem(
                            item_type="item", name=resolved_name,
                            quantity=add_qty,
                            weight=r.weight, value=r.value,
                            item_notes=info["summary"] or None,
                            notes=info["description"] or "",
                            ally_id=linked_ally_id,
                            attuned=attuned,
                            container_id=chosen_container_id,
                        )

                merged_into_existing = (item_type == "item" and inv_item is None and merge_target is not None)
                if merged_into_existing:
                    updated = []
                    for it in cs.inventory:
                        d = it.model_dump()
                        if it.id == merge_target.id:
                            d["quantity"] = max(0, int(d.get("quantity") or 0) + add_qty)
                        updated.append(d)
                else:
                    updated = [it.model_dump() for it in cs.inventory] + [inv_item.model_dump()]

                updates: dict = {"inventory": updated}
                if (
                    not merged_into_existing
                    and item_type in ("item", "upgrade")
                    and item_cyber_source is not None
                    and seed_cyber_ability_box is not None
                    and seed_cyber_ability_box.visible
                    and seed_cyber_ability_box.value
                ):
                    if item_type == "upgrade" and umeta is not None:
                        ability_desc = (r.description or umeta["summary"] or "").strip()
                    elif info is not None:
                        ability_desc = (info["description"] or info["summary"] or "").strip()
                    else:
                        ability_desc = ""
                    ability_entry = CharacterAbilityEntry(
                        name=r.name,
                        source=item_cyber_source,
                        description=ability_desc,
                    )
                    updates["abilities"] = [a.model_dump() for a in cs.abilities] + [ability_entry.model_dump()]
                if (
                    not merged_into_existing
                    and item_type == "item"
                    and seed_container_box is not None
                    and seed_container_box.visible
                    and seed_container_box.value
                ):
                    new_c = InventoryContainer(name=r.name)
                    state.setdefault("containers_open", {})[new_c.id] = True
                    updates["inventory_containers"] = [
                        c.model_dump() for c in (cs.inventory_containers or [])
                    ] + [new_c.model_dump()]
                await _save(updates)
                dialog.close()

            ui.button("Add", on_click=_confirm).props("unelevated color=primary")

    dialog.open()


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
            ui.button("Cancel", on_click=dialog.close).props("flat").style("color:#94A3B8;")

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
            ui.button("Cancel", on_click=dialog.close).props("flat").style("color:#94A3B8;")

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
