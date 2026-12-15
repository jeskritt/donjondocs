"""Library Picker dialog for the 5e-family Equipment card.

Split out from `equipment_dialogs.py` so the searchable catalog picker (with
tier/category filtering, magazine auto-detection, ammo-pack unpacking, stack
merging, and opt-in Ally / Abilities / Container seeding) lives in its own
cohesive module. Reads fresh `state["cs"]` at commit time and relies on `_save`
for sheet refreshes.
"""

from __future__ import annotations

from nicegui import ui

from app.builders.carbon import parse_carbon_dr_from_notes
from app.rule_systems import SheetStyle, compatible_catalog_styles, short_label_for_style
from app.schemas.ally import AllyCreate
from app.schemas.char_sheet_global import InventoryContainer, WeaponAmmo
from app.schemas.char_sheet_specific import CharacterAbilityEntry, InventoryItem
from app.services.ally_service import create_ally
from app.services.global_items_service import list_armor, list_items, list_weapons
from app.services.inventory_helpers import (
    extract_weapon_mastery,
    is_thrown_weapon,
    is_upgrade_row,
    looks_like_container_item,
    parse_ammo_bundle,
    parse_armor_stealth_disadv,
    parse_upgrade_meta,
    parse_weapon_magazine_capacity,
)
from app.services.session import service_session
from app.services.stat_block_library import extract_item_stat_block
from app.ui.components.sheet.inventory_ui import build_container_select
from app.ui.theme import DIALOG_CARD_STYLE


async def open_picker_dialog(state, char_id, user, _save, item_type: str) -> None:
    """Open the searchable library picker for Weapons, Armor, Items, or Upgrades."""
    cs_init = state["cs"]
    style = cs_init.style
    owner_id = user.id
    compat_styles = compatible_catalog_styles(style, item_type)

    async def _fetch_rows(chosen_styles: list[SheetStyle]) -> list:
        async with service_session() as session:
            if item_type == "weapon":
                return list(await list_weapons(session, chosen_styles, owner_id))
            if item_type == "armor":
                return list(await list_armor(session, chosen_styles, owner_id))
            if item_type == "upgrade":
                all_items = await list_items(session, chosen_styles, owner_id)
                return [r for r in all_items if is_upgrade_row(r)]
            all_items = await list_items(session, chosen_styles, owner_id)
            if state["vd"]["style_flags"].get("show_upgrades"):
                return [r for r in all_items if not is_upgrade_row(r)]
            return list(all_items)

    rows = await _fetch_rows([style])

    style_flags = state["vd"]["style_flags"]
    use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
    upgrade_noun = style_flags.get("upgrade_noun") or "Upgrade"
    picker_noun = upgrade_noun if item_type == "upgrade" else item_type.title()

    with ui.dialog() as dialog, ui.card().classes("w-full max-w-lg").style(DIALOG_CARD_STYLE):
        ui.label(f"Add {picker_noun} from Library").classes("text-lg font-bold mb-2 text-white")

        if not rows and len(compat_styles) <= 1:
            ui.label(f"No {picker_noun.lower()}s found. Run `python -m app.cli.ingest data/` to populate.").classes("text-yellow-400 text-sm")
            ui.button("Close", on_click=dialog.close).props("flat")
            dialog.open()
            return

        loaded_rows: list = list(rows)
        options: dict[str, object] = {}

        def _item_books(src_rows: list) -> dict[str, str]:
            books = sorted({(getattr(r, "reference", None) or "").strip() for r in src_rows if (getattr(r, "reference", None) or "").strip()})
            opts = {"__all__": f"All Source Books ({len(books)})" if books else "All Source Books"}
            for b in books:
                opts[b] = b
            return opts

        def _rebuild_options(want_book: str, want_cat: str, multi_sys: bool) -> list[str]:
            options.clear()
            filtered = [
                r for r in loaded_rows
                if (want_book == "__all__" or (getattr(r, "reference", None) or "").strip() == want_book)
                and (want_cat == "All" or (getattr(r, "type", None) or "").startswith(want_cat))
            ]
            name_counts: dict[str, int] = {}
            for r in filtered:
                name_counts[r.name] = name_counts.get(r.name, 0) + 1
            distinct_books = {(getattr(r, "reference", None) or "").strip() for r in filtered if (getattr(r, "reference", None) or "").strip()}
            show_ref = multi_sys or len(distinct_books) > 1
            for r in filtered:
                ref_tag = (getattr(r, "reference", None) or "").strip()
                if getattr(r, "owner_id", None):
                    key = f"{r.name} (Custom)" if (show_ref or name_counts.get(r.name, 0) > 1) else r.name
                elif (show_ref or name_counts.get(r.name, 0) > 1) and ref_tag:
                    key = f"{r.name} [{ref_tag}]"
                elif multi_sys and getattr(r, "source", None):
                    key = f"{r.name} [{short_label_for_style(r.source)}]"
                else:
                    key = r.name
                if key in options:
                    suffix = 2
                    base_k = key
                    while f"{base_k} ({suffix})" in options:
                        suffix += 1
                    key = f"{base_k} ({suffix})"
                options[key] = r
            return list(options.keys())

        systems_sel = None
        book_sel = None
        with ui.row().classes("w-full gap-2 items-center mb-2 flex-wrap"):
            if len(compat_styles) > 1:
                systems_sel = ui.select(
                    options={s.value: short_label_for_style(s) for s in compat_styles},
                    value=[style.value],
                    multiple=True,
                    label="Rule Systems",
                ).props("dense outlined dark options-dense use-chips").classes("flex-1 min-w-[180px]")
            book_sel = ui.select(
                options=_item_books(loaded_rows),
                value="__all__",
                label="Source Book",
            ).props("dense outlined dark options-dense").classes("flex-1 min-w-[160px]")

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

        init_keys = _rebuild_options("__all__", "All", False)
        selected = ui.select(
            options=init_keys,
            label=f"Choose {picker_noun.lower()}",
            value=init_keys[0] if init_keys else None,
            with_input=True,
        ).classes("w-full")

        def _apply_filters(_=None):
            want_book = book_sel.value if book_sel is not None else "__all__"
            want_cat = cat_filter.value if cat_filter is not None else "All"
            multi_sys = systems_sel is not None and len(systems_sel.value or []) > 1
            filtered_keys = _rebuild_options(want_book, want_cat, multi_sys)
            selected.options = filtered_keys
            selected.value = filtered_keys[0] if filtered_keys else None
            selected.update()

        if book_sel is not None:
            book_sel.on_value_change(_apply_filters)
        if cat_filter is not None:
            cat_filter.on_value_change(_apply_filters)
        if systems_sel is not None:
            async def _on_sys_change(_=None):
                vals = list(systems_sel.value or [])
                chosen = [SheetStyle(v) for v in vals if v in {s.value for s in compat_styles}] or [style]
                loaded_rows[:] = await _fetch_rows(chosen)
                if book_sel is not None:
                    bopts = _item_books(loaded_rows)
                    book_sel.options = bopts
                    if book_sel.value not in bopts:
                        book_sel.value = "__all__"
                    book_sel.update()
                _apply_filters()

            systems_sel.on_value_change(_on_sys_change)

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
            ui.button("Cancel", on_click=dialog.close, color=None).props("flat").classes("text-slate-400")

            async def _confirm():
                cs = state["cs"]
                r = options.get(selected.value)
                if r is None:
                    return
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
