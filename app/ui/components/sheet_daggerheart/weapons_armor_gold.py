"""
AI Helper Docstring
Purpose: Daggerheart Weapons (Active Primary/Secondary + 2 Inventory Weapons with Stress/Free swap & Proficiency-scaled damage), Active Armor (auto-recalculating Damage Thresholds & Armor Score), and the tactile Abstract Gold widget (Coins [optional], Handfuls, Bags, Chests with 10-to-1 rollover & borrowing). Both Weapons and Armor support auto-fill from the Core + Hope & Fear catalogs (`GlobalWeapon` / `GlobalArmor`) or custom authoring.
Interactions:
- `app.services.global_items_service.{list_weapons, list_armor}`: catalog auto-fill queries.
- `app.services.character_mechanics.adjust_daggerheart_gold`: 10-to-1 Gold rollover/borrowing math.
- Uses `character_sheet.py`'s `_save()`.
"""

from __future__ import annotations

import json
import uuid

from nicegui import context as nicegui_context, ui

from app.rule_systems import SheetStyle
from app.schemas.daggerheart import DAGGERHEART_RANGES, DAGGERHEART_TRAITS
from app.services.character_mechanics import adjust_daggerheart_gold
from app.services.global_items_service import list_armor, list_weapons
from app.services.session import service_session
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success


def _parse_json_dict(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _render_daggerheart_weapons_armor_gold(state, char_id, user, _save):
    """Render Active Weapons / Proficiency, Active Armor, and Abstract Gold panels."""
    gold_ui_state = {"auto_convert": True}

    async def _set_proficiency(val: int) -> None:
        await _save({"proficiency": max(1, min(6, val))})

    async def _adjust_gold(unit: str, delta: int) -> None:
        cs = state["cs"]
        new_gold = adjust_daggerheart_gold(
            cs.gold.model_dump(),
            unit,
            delta,
            auto_convert=gold_ui_state["auto_convert"],
        )
        await _save({"gold": new_gold})

    async def _set_gold_pip(unit: str, clicked_idx: int, current_val: int) -> None:
        cs = state["cs"]
        target = clicked_idx if clicked_idx == current_val - 1 else clicked_idx + 1
        g = cs.gold.model_dump()
        g[unit] = max(0, target)
        await _save({"gold": g})

    async def _toggle_coins(val: bool) -> None:
        cs = state["cs"]
        g = cs.gold.model_dump()
        g["use_coins"] = bool(val)
        if not val:
            g["coins"] = 0
        await _save({"gold": g})

    # ------------------------------------------------------------------
    # Weapon Catalog Picker & Custom Editor
    # ------------------------------------------------------------------
    async def _open_weapon_picker(target_slot: str) -> None:
        """target_slot: 'primary' | 'secondary' | 'inventory'"""
        async with service_session() as session:
            all_rows = list(await list_weapons(session, SheetStyle.DAGGERHEART, owner_id=user.id))

        tier_default = int(state["vd"]["top_bar"]["tier"])
        cat_default = "Secondary" if target_slot == "secondary" else ("Primary" if target_slot == "primary" else "All")
        pstate = {"cat": cat_default, "tier": "All", "search": ""}

        parsed_rows = []
        for r in all_rows:
            eff = _parse_json_dict(r.effects)
            parsed_rows.append(
                {
                    "name": r.name,
                    "category": str(eff.get("category") or ("Secondary" if "Secondary" in (r.type or "") else "Primary")),
                    "tier": int(eff.get("tier") or 1),
                    "trait": str(eff.get("trait") or "Agility"),
                    "range": str(eff.get("range") or r.range or "Melee"),
                    "damage": str(r.damage or "d8 phy"),
                    "burden": str(eff.get("burden") or "One-Handed"),
                    "feature": str(eff.get("feature") or r.description or ""),
                    "reference": str(r.reference or ""),
                }
            )

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-3xl max-h-[85vh] flex flex-col flex-nowrap p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between shrink-0"):
                ui.label(f"Choose Daggerheart Weapon ({target_slot.title()})").classes("text-lg font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            with ui.row().classes("w-full gap-2 flex-wrap shrink-0"):
                cat_sel = ui.select(options=["All", "Primary", "Secondary"], value=pstate["cat"], label="Category").props(
                    "dense outlined dark"
                ).classes("w-32")
                tier_sel = ui.select(
                    options={"All": "All Tiers", "1": "Tier 1", "2": "Tier 2", "3": "Tier 3", "4": "Tier 4"},
                    value=str(tier_default) if tier_default in (1, 2, 3, 4) else "All",
                    label="Tier",
                ).props("dense outlined dark").classes("w-32")
                pstate["tier"] = str(tier_sel.value)
                search_in = ui.input(placeholder="Search weapon, trait, or feature…").props(
                    "dense outlined dark clearable"
                ).classes("flex-1 min-w-[180px]")

            async def _equip_weapon_dict(w_dict: dict) -> None:
                cs = state["cs"]
                entry = {
                    "id": str(uuid.uuid4()),
                    "name": w_dict["name"],
                    "category": w_dict["category"] if w_dict["category"] in ("Primary", "Secondary") else "Primary",
                    "tier": int(w_dict["tier"]),
                    "trait": w_dict["trait"],
                    "range": w_dict["range"],
                    "damage": w_dict["damage"],
                    "burden": w_dict["burden"],
                    "feature": w_dict["feature"],
                    "is_custom": False,
                }
                if target_slot == "primary":
                    await _save({"primary_weapon": entry})
                elif target_slot == "secondary":
                    await _save({"secondary_weapon": entry})
                else:
                    inv = [w.model_dump() for w in (cs.inventory_weapons or [])]
                    if len(inv) >= 2:
                        notify_error("Inventory holds at most 2 backup weapons. Remove one first.")
                        return
                    inv.append(entry)
                    await _save({"inventory_weapons": inv})
                notify_success(f"Equipped {entry['name']}")
                dlg.close()

            @ui.refreshable
            def _list_view():
                q = pstate["search"].lower()
                matches = []
                for row in parsed_rows:
                    if pstate["cat"] != "All" and row["category"] != pstate["cat"]:
                        continue
                    if pstate["tier"] != "All" and str(row["tier"]) != pstate["tier"]:
                        continue
                    if q and q not in f"{row['name']} {row['trait']} {row['range']} {row['damage']} {row['feature']}".lower():
                        continue
                    matches.append(row)
                if not matches:
                    ui.label("No matching weapons found.").classes("text-xs text-slate-400 p-4")
                    return
                for row in matches[:120]:
                    with ui.row().classes(
                        "w-full items-center justify-between gap-2 p-2 rounded bg-slate-900/70 "
                        "border border-slate-800 hover:border-purple-600/60"
                    ):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                ui.label(row["name"]).classes("text-xs font-bold text-white")
                                ui.badge(f"T{row['tier']} {row['category']}", color="deep-purple-8").classes("text-[9px]")
                                ui.label(f"{row['trait']} • {row['range']} • {row['damage']} • {row['burden']}").classes(
                                    "text-[11px] text-purple-200"
                                )
                            if row["feature"]:
                                ui.label(row["feature"]).classes("text-[11px] text-slate-400 leading-snug")
                        ui.button(
                            "Equip",
                            on_click=lambda r=row: _equip_weapon_dict(r),
                            color=None,
                        ).props("unelevated dense no-caps size=sm").classes("bg-purple-600 text-white px-3 shrink-0")

            def _refilter() -> None:
                pstate["cat"] = str(cat_sel.value or "All")
                pstate["tier"] = str(tier_sel.value or "All")
                pstate["search"] = str(search_in.value or "").strip()
                _list_view.refresh()

            cat_sel.on_value_change(lambda _: _refilter())
            tier_sel.on_value_change(lambda _: _refilter())
            search_in.on_value_change(lambda _: _refilter())

            with ui.scroll_area().classes("w-full h-[52vh] pr-2"):
                with ui.column().classes("w-full gap-1.5"):
                    _list_view()

            with ui.row().classes("w-full justify-between items-center pt-1 border-t border-slate-800 shrink-0"):
                ui.button(
                    "Create Custom Weapon",
                    icon="add",
                    on_click=lambda: (dlg.close(), _open_custom_weapon_dialog(target_slot)),
                    color=None,
                ).props("outline dense no-caps size=sm").classes("text-purple-200 border-purple-700")
                ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
        dlg.open()

    def _open_custom_weapon_dialog(target_slot: str, existing: dict | None = None) -> None:
        init = dict(existing or {})
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Weapon" if existing else f"Custom {target_slot.title()} Weapon").classes(
                "text-lg font-bold text-white"
            )
            nm_in = ui.input("Weapon Name *", value=str(init.get("name") or "")).props("dense outlined dark").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                cat_in = ui.select(
                    options=["Primary", "Secondary"],
                    value=str(init.get("category") or ("Secondary" if target_slot == "secondary" else "Primary")),
                    label="Category",
                ).props("dense outlined dark").classes("flex-1")
                tier_in = ui.number("Tier", value=int(init.get("tier") or 1), min=1, max=4, step=1).props(
                    "dense outlined dark"
                ).classes("w-24")
            with ui.row().classes("w-full gap-2"):
                trait_in = ui.select(
                    options=[lbl for _, lbl, _ in DAGGERHEART_TRAITS],
                    value=str(init.get("trait") or "Agility"),
                    label="Trait",
                ).props("dense outlined dark").classes("flex-1")
                rng_in = ui.select(
                    options=list(DAGGERHEART_RANGES),
                    value=str(init.get("range") or "Melee"),
                    label="Range",
                    new_value_mode="add-unique",
                    with_input=True,
                ).props("dense outlined dark").classes("flex-1")
            with ui.row().classes("w-full gap-2"):
                dmg_in = ui.input(
                    "Damage Die (1x Prof)",
                    value=str(init.get("damage") or "d8 phy"),
                    placeholder="e.g. d8+1 phy, d6+2 mag, d8+d6 phy",
                ).props("dense outlined dark").classes("flex-1")
                bur_in = ui.select(
                    options=["One-Handed", "Two-Handed"],
                    value=str(init.get("burden") or "One-Handed"),
                    label="Burden",
                ).props("dense outlined dark").classes("w-36")
            feat_in = ui.textarea("Feature", value=str(init.get("feature") or "")).props(
                "dense outlined dark autogrow"
            ).classes("w-full")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Weapon name is required.")
                    return
                entry = {
                    "id": str(init.get("id") or uuid.uuid4()),
                    "name": nm,
                    "category": str(cat_in.value or "Primary"),
                    "tier": max(1, min(4, int(tier_in.value or 1))),
                    "trait": str(trait_in.value or "Agility"),
                    "range": str(rng_in.value or "Melee"),
                    "damage": (dmg_in.value or "d8 phy").strip(),
                    "burden": str(bur_in.value or "One-Handed"),
                    "feature": (feat_in.value or "").strip(),
                    "is_custom": True,
                }
                cs = state["cs"]
                if target_slot == "primary":
                    await _save({"primary_weapon": entry})
                elif target_slot == "secondary":
                    await _save({"secondary_weapon": entry})
                else:
                    inv = [w.model_dump() for w in (cs.inventory_weapons or [])]
                    replaced = False
                    for idx, w in enumerate(inv):
                        if w["id"] == entry["id"]:
                            inv[idx] = entry
                            replaced = True
                            break
                    if not replaced:
                        if len(inv) >= 2:
                            notify_error("Inventory holds at most 2 backup weapons.")
                            return
                        inv.append(entry)
                    await _save({"inventory_weapons": inv})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    async def _swap_inventory_weapon(inv_idx: int, mark_stress: bool) -> None:
        cs = state["cs"]
        inv = [w.model_dump() for w in (cs.inventory_weapons or [])]
        if inv_idx < 0 or inv_idx >= len(inv):
            return
        incoming = inv.pop(inv_idx)
        slot_field = "secondary_weapon" if incoming.get("category") == "Secondary" else "primary_weapon"
        outgoing = getattr(cs, slot_field)
        if outgoing is not None:
            inv.insert(inv_idx, outgoing.model_dump())
        updates: dict = {slot_field: incoming, "inventory_weapons": inv}
        if mark_stress:
            updates["stress_marked"] = min(int(cs.stress_max), int(cs.stress_marked) + 1)
        await _save(updates)
        notify_success(f"Swapped {incoming['name']} into active {incoming.get('category', 'Primary')} slot")

    # ------------------------------------------------------------------
    # Armor Catalog Picker & Custom Editor
    # ------------------------------------------------------------------
    async def _open_armor_picker() -> None:
        async with service_session() as session:
            all_rows = list(await list_armor(session, SheetStyle.DAGGERHEART, owner_id=user.id))
        tier_default = int(state["vd"]["top_bar"]["tier"])
        pstate = {"tier": str(tier_default), "search": ""}

        parsed_rows = []
        for r in all_rows:
            eff = _parse_json_dict(r.effects)
            parsed_rows.append(
                {
                    "name": r.name,
                    "tier": int(eff.get("tier") or 1),
                    "base_major": int(eff.get("base_major") or 5),
                    "base_severe": int(eff.get("base_severe") or 11),
                    "base_armor_score": int(eff.get("base_armor_score") or r.base_ac or 3),
                    "feature": str(eff.get("feature") or r.description or ""),
                    "reference": str(r.reference or ""),
                }
            )

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[85vh] flex flex-col flex-nowrap p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between shrink-0"):
                ui.label("Equip Daggerheart Armor").classes("text-lg font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            with ui.row().classes("w-full gap-2 flex-wrap shrink-0"):
                tier_sel = ui.select(
                    options={"All": "All Tiers", "1": "Tier 1", "2": "Tier 2", "3": "Tier 3", "4": "Tier 4"},
                    value=pstate["tier"] if pstate["tier"] in {"1", "2", "3", "4"} else "All",
                    label="Tier",
                ).props("dense outlined dark").classes("w-32")
                search_in = ui.input(placeholder="Search armor or feature…").props(
                    "dense outlined dark clearable"
                ).classes("flex-1 min-w-[180px]")

            async def _equip_armor_row(row: dict) -> None:
                await _save(
                    {
                        "active_armor": {
                            "name": row["name"],
                            "tier": row["tier"],
                            "base_major": row["base_major"],
                            "base_severe": row["base_severe"],
                            "base_armor_score": row["base_armor_score"],
                            "feature": row["feature"],
                            "is_custom": False,
                        },
                        "armor_slots_marked": 0,
                    }
                )
                notify_success(f"Equipped {row['name']}")
                dlg.close()

            @ui.refreshable
            def _armor_list():
                q = pstate["search"].lower()
                matches = [
                    r
                    for r in parsed_rows
                    if (pstate["tier"] == "All" or str(r["tier"]) == pstate["tier"])
                    and (not q or q in f"{r['name']} {r['feature']}".lower())
                ]
                if not matches:
                    ui.label("No matching armor found.").classes("text-xs text-slate-400 p-4")
                    return
                for row in matches:
                    with ui.row().classes(
                        "w-full items-center justify-between gap-2 p-2 rounded bg-slate-900/70 "
                        "border border-slate-800 hover:border-sky-600/60"
                    ):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                ui.label(row["name"]).classes("text-xs font-bold text-white")
                                ui.badge(f"Tier {row['tier']}", color="cyan-9").classes("text-[9px]")
                                ui.label(
                                    f"Thresholds {row['base_major']}/{row['base_severe']} • Score {row['base_armor_score']}"
                                ).classes("text-[11px] text-sky-200")
                            if row["feature"]:
                                ui.label(row["feature"]).classes("text-[11px] text-slate-400")
                        ui.button(
                            "Equip",
                            on_click=lambda r=row: _equip_armor_row(r),
                            color=None,
                        ).props("unelevated dense no-caps size=sm").classes("bg-sky-700 text-white px-3 shrink-0")

            def _refilter() -> None:
                pstate["tier"] = str(tier_sel.value or "All")
                pstate["search"] = str(search_in.value or "").strip()
                _armor_list.refresh()

            tier_sel.on_value_change(lambda _: _refilter())
            search_in.on_value_change(lambda _: _refilter())

            with ui.scroll_area().classes("w-full h-[48vh] pr-2"):
                with ui.column().classes("w-full gap-1.5"):
                    _armor_list()

            with ui.row().classes("w-full justify-between items-center pt-1 border-t border-slate-800 shrink-0"):
                ui.button(
                    "Custom Armor",
                    icon="add",
                    on_click=lambda: (dlg.close(), _open_custom_armor_dialog()),
                    color=None,
                ).props("outline dense no-caps size=sm").classes("text-sky-200 border-sky-700")
                ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
        dlg.open()

    def _open_custom_armor_dialog(existing: dict | None = None) -> None:
        init = dict(existing or {})
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Active Armor" if existing else "Custom Armor").classes("text-lg font-bold text-white")
            nm_in = ui.input("Armor Name *", value=str(init.get("name") or "")).props("dense outlined dark").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                maj_in = ui.number("Base Major", value=int(init.get("base_major") or 5), min=0, max=99, step=1).props("dense outlined dark").classes("flex-1")
                sev_in = ui.number("Base Severe", value=int(init.get("base_severe") or 11), min=0, max=99, step=1).props("dense outlined dark").classes("flex-1")
                sc_in = ui.number("Base Score", value=int(init.get("base_armor_score") or 3), min=0, max=12, step=1).props("dense outlined dark").classes("flex-1")
            feat_in = ui.textarea("Feature", value=str(init.get("feature") or "")).props("dense outlined dark autogrow").classes("w-full")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Armor name is required.")
                    return
                await _save(
                    {
                        "active_armor": {
                            "name": nm,
                            "tier": int(init.get("tier") or state["vd"]["top_bar"]["tier"]),
                            "base_major": max(0, int(maj_in.value or 0)),
                            "base_severe": max(0, int(sev_in.value or 0)),
                            "base_armor_score": max(0, min(12, int(sc_in.value or 0))),
                            "feature": (feat_in.value or "").strip(),
                            "is_custom": True,
                        }
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-sky-700 text-white px-4")
        dlg.open()

    @ui.refreshable
    def _section():
        cs = state["cs"]
        vd = state["vd"]
        comb = vd["combat"]
        gold = vd["gold"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-12 gap-4 items-start"):
            # Left (7 cols): Proficiency + Active Weapons + Inventory Weapons
            with ui.card().classes("lg:col-span-7 w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                    ui.label("Active Weapons & Proficiency").classes("text-base font-bold text-white")
                    with ui.row().classes("items-center gap-1.5"):
                        ui.label("Proficiency").classes("text-xs font-semibold text-purple-300")
                        for p in range(1, 7):
                            filled = p <= comb["proficiency"]
                            ui.button(
                                str(p) if p == comb["proficiency"] else "",
                                on_click=lambda val=p: _set_proficiency(val),
                                color=None,
                            ).props("unelevated round dense size=xs").classes(
                                "w-6 h-6 min-w-0 p-0 text-[10px] font-bold border "
                                + (
                                    "bg-purple-600 border-purple-300 text-white"
                                    if filled
                                    else "bg-slate-900 border-slate-600 text-slate-500"
                                )
                            )

                if comb["burden_warning"]:
                    ui.label(
                        f"Burden Warning: Equipped weapons require {comb['total_hands']} hands (max 2 hands)."
                    ).classes("text-xs text-amber-300 bg-amber-950/50 border border-amber-700/60 rounded px-2.5 py-1")

                def _render_weapon_slot(slot_key: str, slot_label: str, w: dict | None) -> None:
                    with ui.card().classes("w-full p-3 gap-1.5 bg-[#141420] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            ui.label(slot_label).classes("text-[11px] font-bold uppercase tracking-wider text-slate-400")
                            with ui.row().classes("items-center gap-1"):
                                ui.button(
                                    "Catalog",
                                    icon="search",
                                    on_click=lambda s=slot_key: _open_weapon_picker(s),
                                    color=None,
                                ).props("flat dense no-caps size=xs").classes("text-purple-300")
                                if w is not None:
                                    ui.button(
                                        icon="edit",
                                        on_click=lambda s=slot_key, raw=getattr(cs, f"{slot_key}_weapon").model_dump(): _open_custom_weapon_dialog(s, raw),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white")
                                    ui.button(
                                        icon="close",
                                        on_click=lambda s=slot_key: _save({f"{s}_weapon": None}),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400").tooltip("Unequip")
                        if w is None:
                            ui.label("Empty slot — pick from Core / Hope & Fear catalog or add custom.").classes(
                                "text-xs italic text-slate-500"
                            )
                        else:
                            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                                ui.label(w["name"]).classes("text-sm font-bold text-white")
                                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                    if w.get("attack_bonus"):
                                        atk_pill = ui.label(f"Atk {w['attack_mod_display']}").classes(
                                            "text-[11px] font-bold px-1.5 py-0.5 rounded bg-emerald-950/70 text-emerald-200 border border-emerald-700/60 cursor-help"
                                        )
                                        if w.get("attack_tooltip"):
                                            atk_pill.tooltip(w["attack_tooltip"])
                                    dmg_tip = w.get("damage_tooltip") or ""
                                    dmg_pill = ui.label(w["damage_scaled"]).classes(
                                        "text-xs font-extrabold px-2 py-0.5 rounded bg-rose-950/70 text-rose-200 border border-rose-800/60"
                                        + (" cursor-help underline decoration-dotted decoration-rose-300/80 underline-offset-2" if dmg_tip else "")
                                    )
                                    if dmg_tip:
                                        dmg_pill.tooltip(dmg_tip)
                                    for cond in w.get("conditional_damage_bonuses") or []:
                                        ui.label(cond["label"]).classes(
                                            "text-[11px] font-semibold px-1.5 py-0.5 rounded bg-amber-950/70 text-amber-200 border border-amber-700/60 cursor-help"
                                        ).tooltip(cond["tooltip"])
                            stat_lbl = ui.label(
                                f"{w['trait']} ({w['trait_mod']}) • {w['range']} • {w['burden']} • Tier {w['tier']}"
                            ).classes("text-xs text-slate-300" + (" cursor-help" if w.get("attack_tooltip") else ""))
                            if w.get("attack_tooltip"):
                                stat_lbl.tooltip(w["attack_tooltip"])
                            if w["feature"]:
                                ui.label(w["feature"]).classes("text-xs text-slate-400 leading-snug")

                _render_weapon_slot("primary", "Primary Weapon", comb["primary_weapon"])
                _render_weapon_slot("secondary", "Secondary Weapon", comb["secondary_weapon"])

                # Inventory Weapons (up to 2)
                inv_w = comb["inventory_weapons"]
                with ui.row().classes("w-full items-center justify-between pt-1 border-t border-slate-800"):
                    ui.label(f"Inventory Weapons ({len(inv_w)} / 2)").classes("text-xs font-bold text-slate-300")
                    if len(inv_w) < 2:
                        ui.button(
                            "+ Add Backup Weapon",
                            on_click=lambda: _open_weapon_picker("inventory"),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-purple-300")
                for idx, iw in enumerate(inv_w):
                    with ui.row().classes(
                        "w-full items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-slate-900/60 border border-slate-800 flex-wrap"
                    ):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            ui.label(f"{iw['name']} ({iw['category']} • {iw['damage_scaled']})").classes("text-xs font-semibold text-slate-200")
                            ui.label(f"{iw['trait']} • {iw['range']} • {iw['burden']}").classes("text-[10px] text-slate-400")
                        with ui.row().classes("items-center gap-1"):
                            ui.button(
                                "Swap (Free)",
                                on_click=lambda i=idx: _swap_inventory_weapon(i, False),
                                color=None,
                            ).props("outline dense no-caps size=xs").classes("text-slate-300 border-slate-600 px-1.5")
                            ui.button(
                                "Swap (1 Stress)",
                                on_click=lambda i=idx: _swap_inventory_weapon(i, True),
                                color=None,
                            ).props("outline dense no-caps size=xs").classes("text-amber-200 border-amber-700 px-1.5")
                            ui.button(
                                icon="delete_outline",
                                on_click=lambda i=idx: _save(
                                    {"inventory_weapons": [w.model_dump() for j, w in enumerate(cs.inventory_weapons) if j != i]}
                                ),
                                color=None,
                            ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400")

            # Right (5 cols): Active Armor + Abstract Gold
            with ui.column().classes("lg:col-span-5 w-full gap-4"):
                # Active Armor Card
                with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label("Active Armor").classes("text-base font-bold text-white")
                        with ui.row().classes("items-center gap-1"):
                            ui.button("Equip Armor", icon="shield", on_click=_open_armor_picker, color=None).props(
                                "flat dense no-caps size=sm"
                            ).classes("text-sky-300")
                            if comb["active_armor"]:
                                ui.button(
                                    icon="edit",
                                    on_click=lambda: _open_custom_armor_dialog(comb["active_armor"]),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white")
                                ui.button(
                                    icon="close",
                                    on_click=lambda: _save({"active_armor": None, "armor_slots_marked": 0}),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400").tooltip("Unequip Armor")

                    arm = comb["active_armor"]
                    if not arm:
                        ui.label(
                            "Unarmored (Base Armor Score 0 • Thresholds = Level / 2×Level). Pick armor to update thresholds automatically."
                        ).classes("text-xs italic text-slate-400")
                    else:
                        with ui.row().classes("w-full items-center justify-between flex-wrap gap-1"):
                            ui.label(arm["name"]).classes("text-sm font-bold text-white")
                            ui.badge(f"Tier {arm['tier']}", color="cyan-9").classes("text-[10px]")
                        ui.label(
                            f"Base Thresholds: {arm['base_major']} / {arm['base_severe']} (+Lvl {cs.level}) • Base Score: {arm['base_armor_score']}"
                        ).classes("text-xs text-sky-200")
                        if arm.get("feature"):
                            ui.label(arm["feature"]).classes("text-xs text-slate-400 leading-snug")
                        v_arm = vd["vitals"]
                        if v_arm.get("loadout_notes"):
                            ui.label(
                                f"Loadout Limit: {v_arm['loadout_max']} cards ({'; '.join(v_arm['loadout_notes'])})"
                            ).classes("text-[11px] text-amber-300 bg-amber-950/40 border border-amber-800/50 rounded px-2 py-0.5")

                # Abstract Gold Card (Handfuls / Bags / Chests + Optional Coins)
                with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-amber-800/50"):
                    with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                        with ui.row().classes("items-center gap-1.5"):
                            ui.icon("monetization_on", size="18px").classes("text-amber-400")
                            ui.label("Gold").classes("text-base font-bold text-white")
                        ui.label(gold["summary"]).classes("text-xs font-bold text-amber-300")

                    ui.label("10 Handfuls = 1 Bag • 10 Bags = 1 Chest (max 1 Chest carried on person)").classes(
                        "text-[11px] text-slate-400 -mt-1"
                    )

                    def _gold_row(unit: str, label: str, val: int, pip_max: int) -> None:
                        with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                            with ui.row().classes("items-center gap-1 min-w-[115px]"):
                                ui.label(label).classes("text-xs font-bold text-amber-200 w-16")
                                ui.button(icon="remove", on_click=lambda u=unit: _adjust_gold(u, -1), color=None).props(
                                    "flat round dense size=xs"
                                ).classes("text-slate-300")
                                ui.label(str(val)).classes("text-sm font-extrabold text-white w-6 text-center")
                                ui.button(icon="add", on_click=lambda u=unit: _adjust_gold(u, 1), color=None).props(
                                    "flat round dense size=xs"
                                ).classes("text-amber-300")
                            with ui.row().classes("items-center gap-1"):
                                for i in range(pip_max):
                                    is_on = i < val
                                    ui.button(
                                        on_click=lambda idx=i, u=unit, cur=val: _set_gold_pip(u, idx, cur),
                                        color=None,
                                    ).props("unelevated dense").classes(
                                        "w-4 h-4 min-w-0 p-0 rounded-sm border "
                                        + (
                                            "bg-amber-400 border-amber-200"
                                            if is_on
                                            else "bg-slate-900 border-amber-800/60 hover:border-amber-400"
                                        )
                                    )

                    if gold["use_coins"]:
                        _gold_row("coins", "Coins", gold["coins"], 9)
                    _gold_row("handfuls", "Handfuls", gold["handfuls"], 9)
                    _gold_row("bags", "Bags", gold["bags"], 9)
                    _gold_row("chests", "Chests", gold["chests"], 1)

                    if gold["over_chest_limit"]:
                        ui.label(
                            "Note: Characters can carry at most 1 Chest on their person — store extra Chests in a vault or settlement."
                        ).classes("text-[11px] text-amber-300 bg-amber-950/40 border border-amber-800/50 rounded px-2 py-1")

                    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap pt-1 border-t border-slate-800"):
                        auto_chk = ui.checkbox(
                            "Auto-convert (10 → 1)",
                            value=gold_ui_state["auto_convert"],
                            on_change=lambda e: gold_ui_state.__setitem__("auto_convert", bool(e.value)),
                        ).props("dense").classes("text-[11px] text-slate-300")
                        _ = auto_chk
                        ui.checkbox(
                            "Optional: Track Coins",
                            value=gold["use_coins"],
                            on_change=lambda e: _toggle_coins(bool(e.value)),
                        ).props("dense").classes("text-[11px] text-slate-300")

    _section()
    return _section
