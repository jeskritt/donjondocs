"""Equipment card — currency plus the weapons / armor / items inventory tabs.

Reads `state["cs"].inventory` directly (not the builder view-model) and splits
it by `item_type`. Each item row's name toggles an extended view (fields not on
the display line + a markdown description stored in `InventoryItem.notes`,
rendered PHB-independent). Add/edit/custom dialogs expose the description as a
markdown textarea; every write goes through the page `_save`.
"""

from nicegui import ui
import json
import re

from app.builders.carbon import CARBON_BLOOD_TOX_BY_TIER, CARBON_BODY_SLOTS, parse_carbon_dr_from_notes
from app.builders.genefunk import parse_dr_from_notes
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.rule_systems import SheetStyle
from app.schemas.ally import AllyCreate
from app.schemas.char_sheet_global import InventoryContainer, WeaponAmmo
from app.schemas.char_sheet_specific import CharacterAbilityEntry, InventoryItem
from app.schemas.char_sheet_global import CustomWeaponInput, CustomArmorInput, CustomItemInput
from app.services.ally_service import create_ally
from app.services.inventory_helpers import (
    adjust_weapon_ammo,
    is_thrown_weapon,
    looks_like_container_item,
    parse_ammo_bundle,
    parse_weapon_magazine_capacity,
    reload_weapon_ammo,
    remove_container_and_unassign,
    summarize_container_stats,
)
from app.services.session import service_session
from app.services.stat_block_library import extract_item_stat_block
from app.services.global_items_service import (
    list_weapons, list_armor, list_items,
    add_custom_weapon, add_custom_armor, add_custom_item,
)
from app.ui.components.sheet.helpers import (
    render_detail_pairs,
    render_plain_markdown,
    render_pm_adjuster,
    toggle_element_display,
)
from app.ui.components.sheet.inventory_ui import (
    build_ammo_form_fields,
    open_container_dialog,
    render_ammo_inline,
    render_container_badge,
    render_container_move_button,
)

# Base 5e-family attunement cap; a per-character `attunement_bonus` (feats/archetypes)
# is added on top. Hidden entirely for styles without attunement (e.g. Shadowdark).
BASE_ATTUNEMENT_LIMIT = 3

# SRD 5.2 (D&D 5e 2024) & UM5 2024 optional Weapon Mastery quick-reference
# descriptions for hover tooltips and weapon expanded views.
WEAPON_MASTERY_DESCRIPTIONS: dict[str, str] = {
    "Cleave": "On a melee hit, make one extra melee attack (no ability mod to damage unless negative) against a second creature within 5 ft. of the first and within your reach (once per turn).",
    "Graze": "On a miss, deal damage equal to the ability modifier used for the attack roll (same damage type).",
    "Nick": "Make the extra Light-property attack as part of the Attack action instead of a Bonus Action (once per turn).",
    "Precision": "UM5 2024: If this weapon forces a saving throw, increase the save DC by 2.",
    "Push": "On a hit, push a Large or smaller creature up to 10 feet straight away from you.",
    "Sap": "On a hit, the target has Disadvantage on its next attack roll before the start of your next turn.",
    "Slow": "On a hit that deals damage, reduce the target's Speed by 10 feet until the start of your next turn.",
    "Topple": "On a hit, force a Constitution save (DC 8 + attack ability mod + PB) or knock the target Prone.",
    "Unique": "UM5 2024: Unlocks this weapon's unique tech properties (e.g. laser, plasma, magnetic, organic) and any level-based bonuses.",
    "Vex": "On a hit that deals damage, gain Advantage on your next attack roll against that creature before the end of your next turn.",
}

_MASTERY_RE = re.compile(r"(?:\|\s*)?Mastery:\s*([A-Za-z]+)", re.IGNORECASE)


def _extract_weapon_mastery(item_notes: str | None, explicit: str | None = None) -> str | None:
    """Return the weapon's Mastery property name from explicit field or item_notes."""
    if explicit and explicit.strip():
        return explicit.strip()
    if not item_notes:
        return None
    m = _MASTERY_RE.search(item_notes)
    return m.group(1).strip().title() if m else None


def _strip_mastery_from_notes(item_notes: str | None) -> str:
    """Remove trailing '| Mastery: X' from properties text when rendered as a badge."""
    if not item_notes:
        return ""
    cleaned = _MASTERY_RE.sub("", item_notes).strip(" |,")
    return cleaned


_UPGRADE_ITEM_TYPES = frozenset({
    "Bioware Upgrade",
    "Cybernetic Upgrade",
    "Daemon Upgrade",
    "Tier 0 Augmentation",
    "Tier 1 Augmentation",
    "Tier 2 Augmentation",
    "Tier 3 Augmentation",
    "Tier 4 Augmentation",
    "Tier 5 Augmentation",
})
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


def _is_upgrade_row(row) -> bool:
    rtype = (getattr(row, "type", None) or "").strip()
    return rtype in _UPGRADE_ITEM_TYPES or rtype.endswith("Augmentation") or rtype.endswith("Upgrade")


def _parse_upgrade_meta(row) -> dict:
    """Parse structured metadata from a GeneFunk upgrade or Carbon 2185 augmentation `GlobalItem` row."""
    meta: dict = {}
    raw = getattr(row, "effects", None)
    if isinstance(raw, str) and raw.strip().startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                meta = parsed
        except json.JSONDecodeError:
            pass
    rtype = (getattr(row, "type", None) or "").strip()
    inferred_cat = rtype.replace(" Upgrade", "").strip() if rtype.endswith("Upgrade") else "Cybernetic"
    tier = int(meta["tier"]) if meta.get("tier") is not None else None
    btox = (
        int(meta["blood_toxicity"])
        if meta.get("blood_toxicity") is not None
        else (CARBON_BLOOD_TOX_BY_TIER.get(tier) if tier is not None else None)
    )
    return {
        "summary": str(meta.get("summary") or (raw if isinstance(raw, str) and not raw.strip().startswith("{") else "") or ""),
        "category": str(meta.get("category") or inferred_cat or "Cybernetic"),
        "brand": str(meta.get("brand") or ""),
        "counts_toward_cap": bool(meta.get("counts_toward_cap", True)),
        "damage_reduction": int(meta["damage_reduction"]) if meta.get("damage_reduction") is not None else None,
        "tier": tier,
        "blood_toxicity": btox,
        "stacks_dr": bool(meta.get("stacks_dr", False)),
    }


def _render_equipment(state, char_id, user, _save):

    @ui.refreshable
    def _section():
        cs = state["cs"]
        inventory = cs.inventory

        weapons  = [i for i in inventory if i.item_type == "weapon"]
        armors   = [i for i in inventory if i.item_type == "armor"]
        items    = [i for i in inventory if i.item_type == "item"]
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

        async def _toggle_attuned(v, item_id):
            updated = []
            for it in cs.inventory:
                d = it.model_dump()
                if it.id == item_id:
                    d["attuned"] = bool(v)
                updated.append(d)
            await _save({"inventory": updated})

        async def _toggle_mastery(v, item_id):
            updated = []
            for it in cs.inventory:
                d = it.model_dump()
                if it.id == item_id:
                    d["mastery_active"] = bool(v)
                updated.append(d)
            await _save({"inventory": updated})

        async def _toggle_upgrade_installed(v, item_id):
            updated = []
            for it in cs.inventory:
                d = it.model_dump()
                if it.id == item_id:
                    d["equipped"] = bool(v)
                updated.append(d)
            await _save({"inventory": updated})

        async def _move_to_container(item_id: str, container_id: str | None):
            updated = []
            for it in cs.inventory:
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
            for c in cs.inventory_containers:
                d = c.model_dump()
                if c.id == cid:
                    d["carried"] = not bool(d.get("carried", True))
                updated.append(d)
            await _save({"inventory_containers": updated})

        async def _delete_container(cid: str):
            new_c, [new_inv] = remove_container_and_unassign(
                [c.model_dump() for c in cs.inventory_containers],
                [[it.model_dump() for it in cs.inventory]],
                cid,
            )
            containers_open.pop(cid, None)
            await _save({"inventory_containers": new_c, "inventory": new_inv})

        async def _ammo_delta(weapon_id: str, delta: int):
            inv_dicts = [it.model_dump() for it in cs.inventory]
            updated, _, notice = adjust_weapon_ammo(inv_dicts, weapon_id, delta)
            if notice:
                notify_error(notice)
                return
            await _save({"inventory": updated})

        async def _ammo_reload(weapon_id: str):
            inv_dicts = [it.model_dump() for it in cs.inventory]
            updated, _, notice, changed = reload_weapon_ammo(inv_dicts, weapon_id)
            if not changed:
                if notice:
                    notify_error(notice)
                return
            await _save({"inventory": updated})
            if notice:
                notify_error(notice)

        with ui.card().classes('w-full'):
            with ui.row().classes('w-full items-center justify-between flex-wrap gap-2'):
                ui.label("Equipment").classes('text-xl font-bold font-serif')
                with ui.row().classes('items-center gap-3'):
                    if show_weapon_mastery:
                        with ui.row().classes('items-center gap-1'):
                            ui.label(f"Masteries {mastery_count} / {mastery_max}").classes(
                                'text-sm font-semibold ' +
                                ('text-red-400' if mastery_count > mastery_max
                                 else ('text-amber-300' if mastery_count > 0 else 'text-gray-300'))
                            )
                            ui.button(
                                icon='edit',
                                on_click=lambda: _open_mastery_limit_dialog(cs, default_mastery_max, _save),
                            ).props('flat round dense size=sm color=amber').tooltip("Edit Weapon Mastery limit")
                    if show_upgrades and use_blood_tox:
                        bt_cur = btox.get("current", 0)
                        bt_lim = btox.get("basic_limit", 2)
                        bt_status = btox.get("status", "Safe")
                        bt_color = (
                            'text-red-400' if bt_status in ("Poisoned & Incapacitated", "Fatal")
                            else ('text-amber-300' if bt_status == "Poisoned"
                                  else ('text-orange-400' if bt_cur > 0 else 'text-gray-300'))
                        )
                        with ui.row().classes('items-center gap-1'):
                            ui.label(f"Blood Tox {bt_cur} / {bt_lim}").classes(
                                f'text-sm font-semibold {bt_color}'
                            )
                            if bt_status != "Safe":
                                ui.badge(bt_status, color="red-8" if bt_status != "Poisoned" else "amber-9").classes('text-xs')
                            ui.button(
                                icon='edit',
                                on_click=lambda: _open_blood_tox_dialog(cs, btox, _save),
                            ).props('flat round dense size=sm color=orange').tooltip("Edit Blood Toxicity limit bonus (e.g. Lukolite / Lymphomight)")
                    elif show_upgrades:
                        with ui.row().classes('items-center gap-1'):
                            ui.label(f"Upgrades {upgrade_count} / {upgrade_max}").classes(
                                'text-sm font-semibold ' +
                                ('text-red-400' if upgrade_count > upgrade_max
                                 else ('text-lime-400' if upgrade_count > 0 else 'text-gray-300'))
                            )
                            ui.button(
                                icon='edit',
                                on_click=lambda: _open_upgrade_limit_dialog(cs, default_upgrade_max, _save),
                            ).props('flat round dense size=sm color=light-green').tooltip("Edit Upgrade limit")
                    if show_attunement:
                        with ui.row().classes('items-center gap-1'):
                            ui.label(f"Attuned {attuned_count} / {attunement_max}").classes(
                                'text-sm font-semibold ' +
                                ('text-red-400' if attuned_count > attunement_max else 'text-gray-300'))
                            ui.button(icon='edit',
                                      on_click=lambda: _open_attunement_limit_dialog(cs, _save)
                                      ).props('flat round dense size=sm color=primary').tooltip("Edit Attunement limit")

            ui.separator()

            with ui.tabs().classes('w-full').bind_value(state, "equipment_tab") as tabs:
                # Keep the internal tab name "Coins" (the value bound into
                # state["equipment_tab"]) stable; only the display label changes
                # to "Currency" so it reads correctly for gp / $ / credits / シ.
                tab_c = ui.tab("Coins", label="Currency")
                tab_w = ui.tab("Weapons")
                tab_a = ui.tab("Armor")
                tab_i = ui.tab("Items")
                tab_u = ui.tab("Upgrades", label=upgrade_tab_label) if show_upgrades else None

            with ui.tab_panels(tabs, value=state["equipment_tab"]).classes('w-full').bind_value(state, "equipment_tab").style('max-height: 400px; overflow-y: auto;'):

                # --- Currency tab ---
                with ui.tab_panel(tab_c):
                    money = dict(cs.currency or {})

                    async def _set_money(key: str, value: int):
                        new_money = dict(cs.currency or {})
                        new_money[key] = max(0, int(value or 0))
                        await _save({"currency": new_money})

                    async def _bump_money(key: str, delta: int):
                        new_money = dict(cs.currency or {})
                        new_money[key] = max(0, int(new_money.get(key, 0)) + delta)
                        await _save({"currency": new_money})

                    async def _remove_currency(key: str):
                        new_money = dict(cs.currency or {})
                        new_money.pop(key, None)
                        await _save({"currency": new_money})

                    if not money:
                        ui.label("No currency tracked.").classes('text-gray-500 italic text-sm py-1')
                    else:
                        with ui.row().classes('w-full items-center gap-3 flex-wrap'):
                            for key in list(money.keys()):
                                with ui.column().classes('items-center gap-0 border border-gray-700 rounded p-2 min-w-[110px]'):
                                    ui.label(key).classes('text-xs text-gray-400 font-bold')
                                    with ui.row().classes('items-center gap-1'):
                                        ui.button(icon='remove',
                                                  on_click=lambda _, k=key: _bump_money(k, -1)
                                                  ).props('flat round dense size=sm color=negative')
                                        amt_input = ui.number(value=money[key], min=0, step=1).props('dense outlined').classes('w-20')
                                        amt_input.on_value_change(lambda e, k=key: _set_money(k, e.value))
                                        ui.button(icon='add',
                                                  on_click=lambda _, k=key: _bump_money(k, 1)
                                                  ).props('flat round dense size=sm color=positive')
                                    ui.button(icon='delete',
                                              on_click=lambda _, k=key: _remove_currency(k)
                                              ).props('flat round dense size=sm color=grey')

                    def _open_add_currency():
                        with ui.dialog() as dlg, ui.card().classes('w-80').style(DIALOG_CARD_STYLE):
                            ui.label("Add Currency").classes('text-lg font-bold text-white mb-2')
                            name_in = ui.input(label="Currency code (e.g. SP, GP)").props('dense outlined').classes('w-full')
                            amt_in = ui.number(label="Starting amount", value=0, min=0, step=1).props('dense outlined').classes('w-full')
                            with ui.row().classes('w-full justify-end gap-2 mt-2'):
                                ui.button("Cancel", on_click=dlg.close).props('flat').style('color:#94A3B8;')

                                async def _add():
                                    code = (name_in.value or "").strip()
                                    if not code:
                                        return
                                    new_money = dict(cs.currency or {})
                                    new_money[code] = int(amt_in.value or 0)
                                    await _save({"currency": new_money})
                                    dlg.close()

                                ui.button("Add", on_click=_add).props('unelevated color=primary')
                        dlg.open()

                    ui.button("Add Currency", icon='add', on_click=_open_add_currency
                              ).props('flat dense').classes('text-indigo-400 mt-2')

                # --- Weapons tab ---
                with ui.tab_panel(tab_w):
                    if not weapons:
                        ui.label("No weapons carried.").classes('text-gray-500 italic text-sm py-1')
                    else:
                        has_inline_ammo = any(
                            w.ammo is not None and w.ammo.mode in ("magazine", "reserve")
                            for w in weapons
                        )
                        has_qty_spinner = any(
                            w.ammo is not None and w.ammo.mode == "quantity"
                            for w in weapons
                        )
                        with ui.row().classes('w-full text-xs text-gray-500 px-1 mb-1 gap-2'):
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
                                    lbl = ui.label(h).classes('w-8 text-center')
                                    if h == "Ma":
                                        lbl.tooltip("Weapon Mastery")
                                elif h == "Ammo":
                                    ui.label(h).classes('w-36 text-center')
                                elif h == "Qty":
                                    ui.label(h).classes('w-24 text-center' if has_qty_spinner else 'w-10 text-center')
                                elif h == "":
                                    ui.label(h).classes('w-20 text-center' if containers else 'w-14 text-center')
                                else:
                                    ui.label(h).classes('flex-1')

                        for w in weapons:
                            with ui.column().classes('w-full gap-0'):
                                with ui.row().classes('w-full items-center border-b border-gray-800 py-1 gap-2'):
                                    wid = w.id
                                    async def _toggle_w(v, item_id=wid):
                                        updated = []
                                        for it in cs.inventory:
                                            d = it.model_dump()
                                            if it.id == item_id:
                                                d["equipped"] = bool(v)
                                            updated.append(d)
                                        await _save({"inventory": updated})
                                    ui.checkbox(value=bool(w.equipped),
                                                on_change=lambda e, item_id=wid: _toggle_w(e.value, item_id)
                                                ).classes('w-8')
                                    if show_attunement:
                                        ui.checkbox(value=bool(w.attuned),
                                                    on_change=lambda e, item_id=wid: _toggle_attuned(e.value, item_id)
                                                    ).classes('w-8')
                                    if show_weapon_mastery:
                                        ui.checkbox(value=bool(w.mastery_active),
                                                    on_change=lambda e, item_id=wid: _toggle_mastery(e.value, item_id)
                                                    ).props('color=amber').classes('w-8').tooltip("Weapon Mastery")
                                    # Name toggles the extended view (the equip
                                    # checkbox and edit/delete stay independent).
                                    with ui.row().classes('flex-1 items-center gap-1 flex-wrap'):
                                        name_lbl = ui.label(w.name).classes('text-white text-sm cursor-pointer')
                                        if w.container_id and w.container_id in containers_by_id:
                                            render_container_badge(containers_by_id[w.container_id])
                                    ui.label(w.damage or "—").classes('flex-1 text-gray-300 text-sm')
                                    ui.label(w.damage_type or "—").classes('flex-1 text-gray-400 text-sm')
                                    ui.label(w.weapon_range or "—").classes('flex-1 text-gray-400 text-sm')
                                    mastery_name = _extract_weapon_mastery(w.item_notes, w.weapon_mastery) if show_weapon_mastery else None
                                    if show_weapon_mastery and mastery_name:
                                        plain_props = _strip_mastery_from_notes(w.item_notes)
                                        with ui.row().classes('flex-1 items-center gap-1 flex-wrap'):
                                            if plain_props:
                                                ui.label(plain_props).classes('text-gray-400 text-xs')
                                            badge_props = 'text-color=black' if w.mastery_active else 'outline'
                                            badge = ui.badge(
                                                f"Mastery: {mastery_name}",
                                                color='amber' if w.mastery_active else 'grey-6',
                                            ).props(badge_props).classes('text-xs')
                                            m_tip = WEAPON_MASTERY_DESCRIPTIONS.get(
                                                mastery_name,
                                                f"Weapon Mastery: {mastery_name}",
                                            )
                                            badge.tooltip(m_tip)
                                    else:
                                        ui.label(w.item_notes or "—").classes('flex-1 text-gray-400 text-xs')

                                    if has_inline_ammo:
                                        with ui.row().classes('w-36 items-center justify-center no-wrap'):
                                            if w.ammo is not None and w.ammo.mode in ("magazine", "reserve"):
                                                render_ammo_inline(
                                                    w.ammo,
                                                    reserve_by_id,
                                                    on_delta=lambda delta, item_id=wid: _ammo_delta(item_id, delta),
                                                    on_reload=lambda item_id=wid: _ammo_reload(item_id),
                                                )
                                            else:
                                                ui.label("—").classes('text-gray-600 text-xs')

                                    if w.ammo is not None and w.ammo.mode == "quantity":
                                        with ui.row().classes('w-24 items-center justify-center gap-1 no-wrap'):
                                            q_cls = 'text-red-400 font-bold' if w.quantity <= 0 else 'text-white'
                                            ui.label(str(w.quantity)).classes(f'{q_cls} text-sm')
                                            render_pm_adjuster(
                                                lambda delta, item_id=wid: _ammo_delta(item_id, delta),
                                                minus_tooltip="Use / throw 1",
                                                plus_tooltip="Recover / add 1",
                                            )
                                    else:
                                        ui.label(str(w.quantity)).classes(
                                            ('w-24' if has_qty_spinner else 'w-10') + ' text-center text-white text-sm'
                                        )

                                    with ui.row().classes(('w-20' if containers else 'w-14') + ' items-center justify-end gap-0 no-wrap'):
                                        if containers:
                                            render_container_move_button(
                                                w.container_id,
                                                containers,
                                                on_move=lambda cid, item_id=wid: _move_to_container(item_id, cid),
                                            )
                                        ui.button(icon='edit',
                                                  on_click=lambda item_id=wid: _open_edit_inventory_dialog(cs, _save, _section, item_id, "weapon", show_attunement, show_weapon_mastery)
                                                  ).props('flat round dense color=primary')
                                        async def _rm_w(item_id=wid):
                                            updated = [it for it in cs.inventory if it.id != item_id]
                                            await _save({"inventory": [it.model_dump() for it in updated]})
                                        ui.button(icon='delete', on_click=_rm_w).props('flat round dense color=negative')
                                desc_row = ui.column().classes('w-full pl-8 py-1 gap-1 border-b border-gray-800').style('display: none')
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
                                name_lbl.on('click', lambda dr=desc_row: toggle_element_display(dr))

                    with ui.row().classes('gap-2 mt-2'):
                        async def _add_w_from_db():
                            await _open_picker_dialog(cs, state, char_id, user, _save, _section, "weapon")
                        def _add_w_custom():
                            _open_custom_dialog(cs, state, user, _save, _section, "weapon")
                        ui.button("Add from Library", icon='library_add', on_click=_add_w_from_db).props('flat dense').classes('text-indigo-400')
                        ui.button("Add Custom", icon='add', on_click=_add_w_custom).props('flat dense').classes('text-gray-400')

                # --- Armor tab ---
                with ui.tab_panel(tab_a):
                    if not armors:
                        ui.label("No armor carried.").classes('text-gray-500 italic text-sm py-1')
                    else:
                        with ui.row().classes('w-full text-xs text-gray-500 px-1 mb-1 gap-2'):
                            armor_headers = (
                                ["Eq"]
                                + (["At"] if show_attunement else [])
                                + ["Name", "AC"]
                                + (["DR"] if show_dr else [])
                                + ["Base", "Dex Cap", f"{shield_noun}?", "Weight", "Qty", ""]
                            )
                            for h in armor_headers:
                                if h in ("Eq", "At"):
                                    ui.label(h).classes('w-8 text-center')
                                elif h in ("DR", "Qty"):
                                    ui.label(h).classes('w-10 text-center')
                                elif h == "":
                                    ui.label(h).classes('w-20 text-center' if containers else 'w-14 text-center')
                                else:
                                    ui.label(h).classes('flex-1')
                        for a in armors:
                            with ui.column().classes('w-full gap-0'):
                                with ui.row().classes('w-full items-center border-b border-gray-800 py-1 gap-2'):
                                    aid = a.id
                                    aname_is_shield = bool(a.is_shield)

                                    async def _toggle_a(v, item_id=aid, shield=aname_is_shield):
                                        updated = []
                                        for it in cs.inventory:
                                            d = it.model_dump()
                                            if it.item_type == "armor":
                                                same_kind = bool(it.is_shield) == shield
                                                if it.id == item_id:
                                                    d["equipped"] = bool(v)
                                                elif v and same_kind:
                                                    d["equipped"] = False
                                            updated.append(d)
                                        await _save({"inventory": updated})

                                    ui.checkbox(value=bool(a.equipped),
                                                on_change=lambda e, item_id=aid, s=aname_is_shield: _toggle_a(e.value, item_id, s)
                                                ).classes('w-8')
                                    if show_attunement:
                                        ui.checkbox(value=bool(a.attuned),
                                                    on_change=lambda e, item_id=aid: _toggle_attuned(e.value, item_id)
                                                    ).classes('w-8')
                                    with ui.row().classes('flex-1 items-center gap-1 flex-wrap'):
                                        name_lbl = ui.label(a.name).classes('text-white text-sm cursor-pointer')
                                        if a.container_id and a.container_id in containers_by_id:
                                            render_container_badge(containers_by_id[a.container_id])
                                    ui.label(a.armor_class or "—").classes('flex-1 text-gray-300 text-sm')
                                    if show_dr:
                                        a_dr = a.damage_reduction if a.damage_reduction is not None else parse_carbon_dr_from_notes(a.item_notes)
                                        ui.label(str(a_dr)).classes('w-10 text-center text-lime-300 text-sm font-semibold')
                                    ui.label(str(a.base_ac) if a.base_ac is not None else "—").classes('flex-1 text-gray-400 text-sm')
                                    ui.label("∞" if a.dex_cap is None else str(a.dex_cap)).classes('flex-1 text-gray-400 text-sm')
                                    ui.label("Yes" if a.is_shield else "No").classes('flex-1 text-gray-400 text-sm')
                                    ui.label(a.weight or "—").classes('flex-1 text-gray-400 text-sm')
                                    ui.label(str(a.quantity)).classes('w-10 text-center text-white text-sm')
                                    with ui.row().classes(('w-20' if containers else 'w-14') + ' items-center justify-end gap-0 no-wrap'):
                                        if containers:
                                            render_container_move_button(
                                                a.container_id,
                                                containers,
                                                on_move=lambda cid, item_id=aid: _move_to_container(item_id, cid),
                                            )
                                        ui.button(icon='edit',
                                                  on_click=lambda item_id=aid: _open_edit_inventory_dialog(cs, _save, _section, item_id, "armor", show_attunement, False, show_dr)
                                                  ).props('flat round dense color=primary')
                                        async def _rm_a(item_id=aid):
                                            updated = [it for it in cs.inventory if it.id != item_id]
                                            await _save({"inventory": [it.model_dump() for it in updated]})
                                        ui.button(icon='delete', on_click=_rm_a).props('flat round dense color=negative')
                                desc_row = ui.column().classes('w-full pl-8 py-1 gap-1 border-b border-gray-800').style('display: none')
                                with desc_row:
                                    a_pairs = [
                                        ("Value", a.value),
                                        ("Properties", a.item_notes),
                                    ]
                                    if a.container_id and a.container_id in containers_by_id:
                                        a_pairs.append(("Container", containers_by_id[a.container_id].name))
                                    render_detail_pairs(a_pairs)
                                    render_plain_markdown(a.notes)
                                name_lbl.on('click', lambda dr=desc_row: toggle_element_display(dr))

                    with ui.row().classes('gap-2 mt-2'):
                        ui.button("Add from Library", icon='library_add',
                                  on_click=lambda: _open_picker_dialog(cs, state, char_id, user, _save, _section, "armor")
                                  ).props('flat dense').classes('text-indigo-400')
                        ui.button("Add Custom", icon='add',
                                  on_click=lambda: _open_custom_dialog(cs, state, user, _save, _section, "armor")
                                  ).props('flat dense').classes('text-gray-400')

                # --- Items tab ---
                with ui.tab_panel(tab_i):
                    def _render_item_table(group_items):
                        if not group_items:
                            ui.label("Empty.").classes('text-gray-500 italic text-xs py-1 pl-2')
                            return
                        with ui.row().classes('w-full text-xs text-gray-500 px-1 mb-1 gap-2'):
                            for h in ((["At"] if show_attunement else []) + ["Name", "Weight", "Value", "Qty", ""]):
                                if h == "At":
                                    ui.label(h).classes('w-8 text-center')
                                elif h == "Qty":
                                    ui.label(h).classes('w-24 text-center')
                                elif h == "":
                                    ui.label(h).classes('w-20 text-center' if containers else 'w-14 text-center')
                                else:
                                    ui.label(h).classes('flex-1')
                        for it in group_items:
                            with ui.column().classes('w-full gap-0'):
                                with ui.row().classes('w-full items-center border-b border-gray-800 py-1 gap-2'):
                                    iid = it.id
                                    if show_attunement:
                                        ui.checkbox(value=bool(it.attuned),
                                                    on_change=lambda e, item_id=iid: _toggle_attuned(e.value, item_id)
                                                    ).classes('w-8')
                                    name_lbl = ui.label(it.name).classes('flex-1 text-white text-sm cursor-pointer')
                                    if it.ally_id and callable(state.get("open_ally")):
                                        ui.button(
                                            "Stat Block",
                                            icon="open_in_new",
                                            on_click=lambda aid=it.ally_id: state["open_ally"](aid),
                                        ).props('flat dense size=sm').classes('text-cyan-300 text-xs')
                                    ui.label(it.weight or "—").classes('flex-1 text-gray-400 text-sm')
                                    ui.label(it.value or "—").classes('flex-1 text-gray-400 text-sm')

                                    async def _qty_adjust(delta: int, item_id=iid):
                                        updated = []
                                        for x in cs.inventory:
                                            d = x.model_dump()
                                            if x.id == item_id:
                                                d["quantity"] = max(0, d["quantity"] + delta)
                                            updated.append(d)
                                        await _save({"inventory": updated})

                                    with ui.row().classes('w-24 items-center justify-center gap-1 no-wrap'):
                                        ui.label(str(it.quantity)).classes('text-white text-sm')
                                        render_pm_adjuster(_qty_adjust)
                                    with ui.row().classes(('w-20' if containers else 'w-14') + ' items-center justify-end gap-0 no-wrap'):
                                        if containers:
                                            render_container_move_button(
                                                it.container_id,
                                                containers,
                                                on_move=lambda cid, item_id=iid: _move_to_container(item_id, cid),
                                            )
                                        ui.button(icon='edit',
                                                  on_click=lambda item_id=iid: _open_edit_inventory_dialog(cs, _save, _section, item_id, "item", show_attunement)
                                                  ).props('flat round dense color=primary')
                                        async def _rm_i(item_id=iid):
                                            updated = [x for x in cs.inventory if x.id != item_id]
                                            await _save({"inventory": [x.model_dump() for x in updated]})
                                        ui.button(icon='delete', on_click=_rm_i).props('flat round dense color=negative')
                                desc_row = ui.column().classes('w-full pl-8 py-1 gap-1 border-b border-gray-800').style('display: none')
                                with desc_row:
                                    render_detail_pairs([
                                        ("Properties", it.item_notes),
                                        ("Equipped", "Yes" if it.equipped else "No"),
                                    ])
                                    render_plain_markdown(it.notes)
                                name_lbl.on('click', lambda dr=desc_row: toggle_element_display(dr))

                    # Toolbar for inventory groups / containers
                    with ui.row().classes('w-full items-center justify-between mb-1 gap-2 flex-wrap'):
                        if containers:
                            ui.label(f"{len(containers)} group{'s' if len(containers) != 1 else ''}").classes('text-xs text-gray-400')
                        else:
                            ui.element('div')
                        ui.button(
                            "New Group",
                            icon='create_new_folder',
                            on_click=lambda: open_container_dialog(containers, _save_containers),
                        ).props('flat dense size=sm').classes('text-cyan-300 text-xs')

                    if not containers:
                        if not items:
                            ui.label("No equipment carried.").classes('text-gray-500 italic text-sm py-1')
                        else:
                            _render_item_table(items)
                    else:
                        valid_cids = set(containers_by_id.keys())
                        for c in containers:
                            c_items = [it for it in items if it.container_id == c.id]
                            c_weapons = [w for w in weapons if w.container_id == c.id]
                            c_armors = [a for a in armors if a.container_id == c.id]
                            stats_txt = summarize_container_stats(c_items + c_weapons + c_armors)
                            is_open = containers_open.get(c.id, True)
                            is_phys = c.kind == "container"
                            is_stored = is_phys and not c.carried

                            def _on_exp_change(e, cid=c.id):
                                containers_open[cid] = bool(e.value)

                            with ui.expansion(
                                value=is_open,
                                on_value_change=_on_exp_change,
                            ).props('dense header-class="bg-slate-900/70 rounded px-2 py-1"').classes(
                                'w-full mb-1 border border-gray-800 rounded'
                                + (' opacity-75' if is_stored else '')
                            ) as exp:
                                with exp.add_slot('header'):
                                    with ui.row().classes('w-full items-center justify-between gap-2 no-wrap'):
                                        with ui.row().classes('items-center gap-2 flex-wrap'):
                                            if is_phys:
                                                ui.icon(
                                                    'backpack' if c.carried else 'inventory_2',
                                                    size='xs',
                                                ).classes('text-cyan-400' if c.carried else 'text-amber-400')
                                            else:
                                                ui.icon('folder', size='xs').classes('text-indigo-400')
                                            ui.label(c.name).classes('text-sm font-semibold text-white')
                                            ui.label(f"({stats_txt})").classes('text-xs text-gray-400')
                                            if is_stored:
                                                ui.badge("Stored", color="amber-9").classes('text-[10px]')
                                        with ui.row().classes('items-center gap-0 no-wrap').on('click.stop', lambda: None):
                                            if is_phys:
                                                ui.button(
                                                    icon='luggage' if c.carried else 'warehouse',
                                                    on_click=lambda cid=c.id: _toggle_container_carried(cid),
                                                ).props('flat round dense size=xs color=grey').tooltip(
                                                    "Carried (click to mark Stored)" if c.carried else "Stored (click to mark Carried)"
                                                )
                                            ui.button(
                                                icon='edit',
                                                on_click=lambda cont=c: open_container_dialog(containers, _save_containers, editing=cont),
                                            ).props('flat round dense size=xs color=primary').tooltip("Edit group")
                                            ui.button(
                                                icon='delete',
                                                on_click=lambda cid=c.id: _delete_container(cid),
                                            ).props('flat round dense size=xs color=negative').tooltip("Delete group (items move to Ungrouped)")
                                with ui.column().classes('w-full px-2 py-1 gap-1'):
                                    if c.notes:
                                        ui.label(c.notes).classes('text-xs text-gray-400 italic')
                                    _render_item_table(c_items)
                                    if c_weapons or c_armors:
                                        with ui.row().classes('w-full items-center gap-1 flex-wrap pt-1 text-xs text-gray-400'):
                                            ui.label("Also in this group:").classes('text-gray-500')
                                            for sw in c_weapons:
                                                ui.badge(f"{sw.name} (Weapon)", color="indigo-10").props('outline').classes('text-[10px]')
                                            for sa in c_armors:
                                                ui.badge(f"{sa.name} (Armor)", color="teal-10").props('outline').classes('text-[10px]')

                        loose_items = [it for it in items if not it.container_id or it.container_id not in valid_cids]
                        if loose_items or not items:
                            loose_open = containers_open.get("__loose__", True)
                            loose_stats = summarize_container_stats(loose_items)
                            with ui.expansion(
                                value=loose_open,
                                on_value_change=lambda e: containers_open.__setitem__("__loose__", bool(e.value)),
                            ).props('dense header-class="bg-slate-900/40 rounded px-2 py-1"').classes('w-full mb-1 border border-gray-800/70 rounded') as lexp:
                                with lexp.add_slot('header'):
                                    with ui.row().classes('items-center gap-2'):
                                        ui.icon('person', size='xs').classes('text-gray-400')
                                        ui.label("Ungrouped / Loose").classes('text-sm font-medium text-gray-300')
                                        ui.label(f"({loose_stats})").classes('text-xs text-gray-500')
                                with ui.column().classes('w-full px-2 py-1'):
                                    if not loose_items:
                                        ui.label("No ungrouped items.").classes('text-gray-500 italic text-xs py-1')
                                    else:
                                        _render_item_table(loose_items)

                    with ui.row().classes('gap-2 mt-2'):
                        ui.button("Add from Library", icon='library_add',
                                  on_click=lambda: _open_picker_dialog(cs, state, char_id, user, _save, _section, "item")
                                  ).props('flat dense').classes('text-indigo-400')
                        ui.button("Add Custom", icon='add',
                                  on_click=lambda: _open_custom_dialog(cs, state, user, _save, _section, "item")
                                  ).props('flat dense').classes('text-gray-400')

                # --- Upgrades / Augmentations tab (GeneFunk 2090 & Carbon 2185) ---
                if tab_u is not None:
                    with ui.tab_panel(tab_u):
                        if not upgrades:
                            empty_msg = (
                                "No cybernetic augmentations installed."
                                if use_blood_tox
                                else "No bioware, cybernetic, or daemon upgrades installed."
                            )
                            ui.label(empty_msg).classes('text-gray-500 italic text-sm py-1')
                        else:
                            with ui.row().classes('w-full text-xs text-gray-500 px-1 mb-1 gap-2'):
                                headers = (
                                    ["Inst", "Name", "Slot", "Tier / Tox", "Cost", ""]
                                    if use_blood_tox
                                    else ["Inst", "Name", "Type", "Brand", "Cost", ""]
                                )
                                for h in headers:
                                    if h == "Inst":
                                        lbl = ui.label(h).classes('w-8 text-center')
                                        lbl.tooltip("Installed / Active")
                                    elif h == "":
                                        ui.label(h).classes('w-16 text-center')
                                    else:
                                        ui.label(h).classes('flex-1')
                            for u in upgrades:
                                with ui.column().classes('w-full gap-0'):
                                    with ui.row().classes('w-full items-center border-b border-gray-800 py-1 gap-2'):
                                        uid = u.id
                                        ui.checkbox(
                                            value=bool(u.equipped),
                                            on_change=lambda e, item_id=uid: _toggle_upgrade_installed(e.value, item_id),
                                        ).props('color=orange' if use_blood_tox else 'color=light-green').classes('w-8').tooltip("Installed")
                                        with ui.row().classes('flex-1 items-center gap-1 flex-wrap'):
                                            name_lbl = ui.label(u.name).classes('text-white text-sm cursor-pointer')
                                            if not use_blood_tox and not u.counts_toward_upgrades:
                                                ui.badge("Exempt", color="grey-7").props('outline').classes('text-xs').tooltip("Does not count toward upgrade cap")
                                        cat = u.upgrade_category or ("Neural" if use_blood_tox else "Cybernetic")
                                        with ui.row().classes('flex-1 items-center'):
                                            ui.badge(cat, color=_UPGRADE_CATEGORY_COLORS.get(cat, "indigo-7")).classes('text-xs')
                                        if use_blood_tox:
                                            t_val = u.upgrade_tier if u.upgrade_tier is not None else 0
                                            tox_val = (
                                                u.blood_toxicity
                                                if u.blood_toxicity is not None
                                                else CARBON_BLOOD_TOX_BY_TIER.get(t_val, 0)
                                            )
                                            ui.label(f"T{t_val} • Tox {tox_val}").classes('flex-1 text-gray-300 text-sm')
                                        else:
                                            ui.label(u.upgrade_brand or "—").classes('flex-1 text-gray-300 text-sm')
                                        ui.label(u.value or "—").classes('flex-1 text-gray-400 text-sm')
                                        with ui.row().classes('w-16 justify-end gap-0 no-wrap'):
                                            ui.button(
                                                icon='edit',
                                                on_click=lambda item_id=uid: _open_edit_inventory_dialog(cs, _save, _section, item_id, "upgrade", show_attunement, False, show_dr, use_blood_tox),
                                            ).props('flat round dense color=primary')

                                            async def _rm_u(item_id=uid):
                                                updated = [x for x in cs.inventory if x.id != item_id]
                                                await _save({"inventory": [x.model_dump() for x in updated]})
                                            ui.button(icon='delete', on_click=_rm_u).props('flat round dense color=negative')
                                    desc_row = ui.column().classes('w-full pl-8 py-1 gap-1 border-b border-gray-800').style('display: none')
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
                                                ("DR", f"+{u.damage_reduction} (stacks)" if (u.damage_reduction and u.stacks_dr) else (str(u.damage_reduction) if u.damage_reduction else None)),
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
                                    name_lbl.on('click', lambda dr=desc_row: toggle_element_display(dr))

                        with ui.row().classes('gap-2 mt-2'):
                            ui.button(f"Add {upgrade_noun} from Library", icon='library_add',
                                      on_click=lambda: _open_picker_dialog(cs, state, char_id, user, _save, _section, "upgrade")
                                      ).props('flat dense').classes('text-orange-400' if use_blood_tox else 'text-lime-400')
                            ui.button(f"Add Custom {upgrade_noun}", icon='add',
                                      on_click=lambda: _open_custom_dialog(cs, state, user, _save, _section, "upgrade")
                                      ).props('flat dense').classes('text-gray-400')

    _section()
    return _section


def _open_blood_tox_dialog(cs, btox: dict, _save):
    """Edit the per-character Blood Toxicity limit modifier (Carbon 2185; e.g. Lukolite / Lymphomight)."""
    with ui.dialog() as dlg, ui.card().classes('w-80').style(DIALOG_CARD_STYLE):
        ui.label("Blood Toxicity Limit").classes('text-lg font-bold text-white mb-1')
        ui.label(
            f"Basic limit = max(2, 2 × CON mod). Upper = {btox.get('upper_limit', 4)} (Poisoned & Incapacitated). "
            "Lukolite adds +2 (CON mod +1); Lymphomight adds +4 (CON mod +2)."
        ).classes('text-xs text-gray-400 mb-2')
        misc_in = ui.number(
            label="Limit misc bonus",
            value=cs.blood_tox_limit_misc or 0,
            step=1,
        ).props('dense outlined').classes('w-full')
        with ui.row().classes('w-full justify-between items-center mt-2'):
            async def _reset():
                await _save({"blood_tox_limit_misc": 0})
                dlg.close()

            ui.button("Reset", on_click=_reset).props('flat dense').style('color:#94A3B8;')
            with ui.row().classes('gap-2'):
                ui.button("Cancel", on_click=dlg.close).props('flat').style('color:#94A3B8;')

                async def _apply():
                    await _save({"blood_tox_limit_misc": int(misc_in.value or 0)})
                    dlg.close()

                ui.button("Save", on_click=_apply).props('unelevated color=primary')
    dlg.open()


def _open_upgrade_limit_dialog(cs, default_limit: int, _save):
    """Edit the per-character Upgrade cap (GeneFunk 2090; default 8)."""
    cur_val = cs.upgrade_limit if cs.upgrade_limit is not None else default_limit
    with ui.dialog() as dlg, ui.card().classes('w-80').style(DIALOG_CARD_STYLE):
        ui.label("Upgrade Limit").classes('text-lg font-bold text-white mb-1')
        ui.label(
            f"Default limit is {default_limit}. Adjust for genomes (e.g. Upgrade Intolerant = 6) or features (e.g. Seamless Surgeon)."
        ).classes('text-xs text-gray-400 mb-2')
        limit_in = ui.number(
            label="Maximum upgrades",
            value=cur_val,
            min=0,
            step=1,
        ).props('dense outlined').classes('w-full')
        with ui.row().classes('w-full justify-between items-center mt-2'):
            async def _reset():
                await _save({"upgrade_limit": None})
                dlg.close()

            ui.button("Use Default", on_click=_reset).props('flat dense').style('color:#94A3B8;')
            with ui.row().classes('gap-2'):
                ui.button("Cancel", on_click=dlg.close).props('flat').style('color:#94A3B8;')

                async def _apply():
                    await _save({"upgrade_limit": max(0, int(limit_in.value or 0))})
                    dlg.close()

                ui.button("Save", on_click=_apply).props('unelevated color=primary')
    dlg.open()


def _open_mastery_limit_dialog(cs, default_limit: int, _save):
    """Edit the per-character Weapon Mastery limit (D&D 5e 2024)."""
    cur_val = cs.weapon_mastery_limit if cs.weapon_mastery_limit is not None else default_limit
    with ui.dialog() as dlg, ui.card().classes('w-80').style(DIALOG_CARD_STYLE):
        ui.label("Weapon Mastery Limit").classes('text-lg font-bold text-white mb-1')
        ui.label(
            f"Class default is {default_limit}. Adjust for feats (e.g. Weapon Master) or multiclassing."
        ).classes('text-xs text-gray-400 mb-2')
        limit_in = ui.number(
            label="Mastery limit",
            value=cur_val,
            min=0,
            step=1,
        ).props('dense outlined').classes('w-full')
        with ui.row().classes('w-full justify-between items-center mt-2'):
            async def _reset():
                await _save({"weapon_mastery_limit": None})
                dlg.close()

            ui.button("Use Default", on_click=_reset).props('flat dense').style('color:#94A3B8;')
            with ui.row().classes('gap-2'):
                ui.button("Cancel", on_click=dlg.close).props('flat').style('color:#94A3B8;')

                async def _apply():
                    await _save({"weapon_mastery_limit": max(0, int(limit_in.value or 0))})
                    dlg.close()

                ui.button("Save", on_click=_apply).props('unelevated color=primary')
    dlg.open()


def _open_attunement_limit_dialog(cs, _save):
    """Edit the per-character attunement-limit bonus (feats/archetypes raise the cap)."""
    with ui.dialog() as dlg, ui.card().classes('w-80').style(DIALOG_CARD_STYLE):
        ui.label("Attunement Limit").classes('text-lg font-bold text-white mb-1')
        ui.label(f"Base limit is {BASE_ATTUNEMENT_LIMIT}. Add a bonus from feats or class "
                 "archetypes.").classes('text-xs text-gray-400 mb-2')
        bonus_in = ui.number(label="Limit bonus", value=cs.attunement_bonus or 0, step=1
                             ).props('dense outlined').classes('w-full')
        with ui.row().classes('w-full justify-end gap-2 mt-2'):
            ui.button("Cancel", on_click=dlg.close).props('flat').style('color:#94A3B8;')

            async def _apply():
                await _save({"attunement_bonus": int(bonus_in.value or 0)})
                dlg.close()

            ui.button("Save", on_click=_apply).props('unelevated color=primary')
    dlg.open()


async def _open_picker_dialog(cs, state, char_id, user, _save, refresh_fn, item_type: str):
    # Invoked from a button-click handler: the client is already connected and a
    # slot context is active, so load the library rows and build the dialog
    # inline. (Do NOT defer this onto a background task — defer_load runs without
    # a slot context, so dialog construction raises and is silently swallowed.)
    async with service_session() as session:
        style = cs.style
        owner_id = user.id
        if item_type == "weapon":
            rows = await list_weapons(session, style, owner_id)
        elif item_type == "armor":
            rows = await list_armor(session, style, owner_id)
        elif item_type == "upgrade":
            all_items = await list_items(session, style, owner_id)
            rows = [r for r in all_items if _is_upgrade_row(r)]
        else:
            all_items = await list_items(session, style, owner_id)
            if state["vd"]["style_flags"].get("show_upgrades"):
                rows = [r for r in all_items if not _is_upgrade_row(r)]
            else:
                rows = all_items

    style_flags = state["vd"]["style_flags"]
    use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
    upgrade_noun = style_flags.get("upgrade_noun") or "Upgrade"
    picker_noun = upgrade_noun if item_type == "upgrade" else item_type.title()

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-lg').style(DIALOG_CARD_STYLE):
        ui.label(f"Add {picker_noun} from Library").classes('text-lg font-bold mb-2 text-white')

        if not rows:
            ui.label(f"No {picker_noun.lower()}s found. Run `python -m app.cli.ingest data/` to populate.").classes('text-yellow-400 text-sm')
            ui.button("Close", on_click=dialog.close).props('flat')
            dialog.open()
            return

        options = {r.name: r for r in rows}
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
            ).props('dense outlined dark').classes('w-full mb-2')

        selected = ui.select(
            options=list(options.keys()),
            label=f"Choose {picker_noun.lower()}",
            value=list(options.keys())[0],
            with_input=True,
        ).classes('w-full')

        if cat_filter is not None:
            def _on_cat_change(_=None):
                want = cat_filter.value
                filtered = [
                    r.name for r in rows
                    if want == "All" or (r.type or "").startswith(want)
                ]
                selected.options = filtered
                if filtered:
                    selected.value = filtered[0]
                selected.update()
            cat_filter.on_value_change(_on_cat_change)

        qty_inp = ui.number("Quantity", value=1, step=1, min=1).classes('w-full').props('dense') if item_type != "upgrade" else None
        containers = list(cs.inventory_containers or [])
        container_sel = None
        if containers and item_type in ("weapon", "armor", "item"):
            c_opts = {"": "Ungrouped / Loose"}
            for c in containers:
                c_opts[c.id] = c.name + (" (Stored)" if (c.kind == "container" and not c.carried) else "")
            container_sel = ui.select(
                options=c_opts,
                value="",
                label="Group / Container",
            ).classes('w-full').props('dense')
        style_flags = state["vd"]["style_flags"]
        show_attunement = style_flags.get("show_attunement", True)
        show_weapon_mastery = style_flags.get("show_weapon_mastery", False)
        show_dr = bool(style_flags.get("show_damage_reduction", False))
        attuned_box = ui.checkbox("Attuned", value=False) if (show_attunement and item_type != "upgrade") else None
        installed_box = ui.checkbox("Installed", value=True).props('color=light-green') if item_type == "upgrade" else None
        mastery_box = (
            ui.checkbox("Weapon Mastery", value=False).props('color=amber')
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
            ).classes('mt-1 text-xs text-emerald-300')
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

        # Stat-block seeding checkbox for Vehicle/Drone/Mount/Pet items, plus
        # opt-in Abilities seeding for:
        #   - Upgrade/Augmentation rows (GeneFunk 2090 -> Upgrade, Carbon 2185 -> Augmentation)
        #   - Cybernetic / SEED / Firewall items (UM5 -> Cybernetic)
        #   - Cyberware items (Voidrunner -> Cyberware)
        # plus opt-in container group creation for bag/pack/case items.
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
            ).classes('mt-1 text-xs text-indigo-300')
        elif item_type == "item":
            if "Cybernetic" in ability_sources:
                item_cyber_source = "Cybernetic"
            elif "Cyberware" in ability_sources:
                item_cyber_source = "Cyberware"

            unpack_bundle_box = ui.checkbox(
                "Unpack to individual rounds",
                value=False,
            ).classes('mt-1 text-xs text-amber-300')
            unpack_bundle_box.set_visibility(False)

            merge_stack_box = ui.checkbox(
                "Add to existing stack",
                value=True,
            ).classes('mt-1 text-xs text-cyan-300')
            merge_stack_box.set_visibility(False)

            seed_ally_box = ui.checkbox(
                "Also create stat block in Allies & Stat Blocks",
                value=False,
            ).classes('mt-1 text-xs text-cyan-300')
            seed_ally_box.set_visibility(False)

            if item_cyber_source is not None:
                seed_cyber_ability_box = ui.checkbox(
                    f"Also add to Abilities ({item_cyber_source})",
                    value=False,
                ).classes('mt-1 text-xs text-indigo-300')
                seed_cyber_ability_box.set_visibility(False)

            seed_container_box = ui.checkbox(
                "Also create container group",
                value=False,
            ).classes('mt-1 text-xs text-emerald-300')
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
                        x for x in cs.inventory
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
                    if unpack_bundle_box.value:
                        qty_inp.set_value(ps)
                    else:
                        qty_inp.set_value(1)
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
                    unpack_bundle_box.set_text(
                        f"Unpack to individual rounds ({pack_size}/pack{suffix})"
                    )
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
                    cs.style == SheetStyle.SHADOWDARK and ally_type == "Vehicle"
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

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close).props('flat').style('color:#94A3B8;')

            async def _confirm():
                r = options[selected.value]
                attuned = bool(attuned_box.value) if attuned_box is not None else False
                mastery_active = bool(mastery_box.value) if mastery_box is not None else False
                chosen_container_id = (
                    (container_sel.value or "").strip() or None
                    if container_sel is not None
                    else None
                )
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
                        quantity=int(qty_inp.value or 1),
                        damage=r.damage, damage_type=r.damage_type,
                        weapon_range=r.range, weight=r.weight, value=r.value,
                        item_notes=r.notes, notes=r.description or "",
                        attuned=attuned,
                        mastery_active=mastery_active,
                        weapon_mastery=_extract_weapon_mastery(r.notes) if show_weapon_mastery else None,
                        container_id=chosen_container_id,
                        ammo=initial_ammo,
                    )
                elif item_type == "armor":
                    inv_item = InventoryItem(
                        item_type="armor", name=r.name,
                        quantity=int(qty_inp.value or 1),
                        armor_class=r.armor_class,
                        base_ac=r.base_ac, dex_cap=r.dex_cap,
                        is_shield=bool(r.is_shield),
                        damage_reduction=parse_carbon_dr_from_notes(r.notes) if show_dr else None,
                        weight=r.weight, value=r.value,
                        item_notes=r.notes, notes=r.description or "",
                        attuned=attuned,
                        container_id=chosen_container_id,
                    )
                elif item_type == "upgrade":
                    umeta = _parse_upgrade_meta(r)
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
                    add_qty = max(1, int(qty_inp.value or 1))
                    merge_target = None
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
                updates = {"inventory": updated}
                if (
                    not merged_into_existing
                    and item_type in ("item", "upgrade")
                    and item_cyber_source is not None
                    and seed_cyber_ability_box is not None
                    and seed_cyber_ability_box.visible
                    and seed_cyber_ability_box.value
                ):
                    if item_type == "upgrade":
                        ability_desc = (r.description or umeta["summary"] or "").strip()
                    else:
                        ability_desc = (info["description"] or info["summary"] or "").strip()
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
                refresh_fn.refresh()

            ui.button("Add", on_click=_confirm).props('unelevated color=primary')

    dialog.open()


def _open_custom_dialog(cs, state, user, _save, refresh_fn, item_type: str):
    style_flags = state["vd"]["style_flags"]
    use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
    upgrade_noun = style_flags.get("upgrade_noun") or "Upgrade"
    custom_noun = upgrade_noun if item_type == "upgrade" else item_type.title()

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE + ' max-height: 88vh; overflow-y: auto;'):
        ui.label(f"Add Custom {custom_noun}").classes('text-lg font-bold mb-2 text-white')
        inp_name = ui.input("Name*").classes('w-full')
        qty_inp  = ui.number("Quantity", value=1, step=1, min=1).classes('w-full').props('dense') if item_type != "upgrade" else None
        containers = list(cs.inventory_containers or [])
        container_sel = None
        if containers and item_type in ("weapon", "armor", "item"):
            c_opts = {"": "Ungrouped / Loose"}
            for c in containers:
                c_opts[c.id] = c.name + (" (Stored)" if (c.kind == "container" and not c.carried) else "")
            container_sel = ui.select(options=c_opts, value="", label="Group / Container").classes('w-full').props('dense')
        show_attunement = style_flags.get("show_attunement", True)
        show_weapon_mastery = style_flags.get("show_weapon_mastery", False)
        show_dr = bool(style_flags.get("show_damage_reduction", False))
        inp_mastery = None
        inp_dr = None
        inp_u_cat = None
        inp_u_brand = None
        inp_u_counts = None
        inp_u_installed = None
        inp_u_tier = None
        inp_u_btox = None
        inp_u_stacks_dr = None
        read_ammo = None

        if item_type == "weapon":
            inp_type   = ui.input("Type (e.g. Simple Melee)").classes('w-full').props('dense')
            inp_dmg    = ui.input("Damage (e.g. 1d8)").classes('w-full').props('dense')
            inp_dmgt   = ui.input("Damage Type (e.g. slashing)").classes('w-full').props('dense')
            inp_range  = ui.input("Range (e.g. 20/60)").classes('w-full').props('dense')
            inp_weight = ui.input("Weight").classes('w-full').props('dense')
            inp_value  = ui.input("Cost").classes('w-full').props('dense')
            inp_notes  = ui.input("Properties").classes('w-full').props('dense')
            if show_weapon_mastery:
                inp_mastery = ui.input("Mastery (e.g. Cleave, Graze, Nick, Precision, Push, Sap, Slow, Topple, Unique, Vex)").classes('w-full').props('dense')
        elif item_type == "armor":
            inp_type   = ui.input("Type (e.g. Light)").classes('w-full').props('dense')
            inp_ac     = ui.input("AC (e.g. 11 + Dex)").classes('w-full').props('dense')
            if show_dr:
                inp_dr = ui.number("Damage Reduction (DR)", value=0, min=0, step=1).classes('w-full').props('dense')
            inp_str    = ui.input("Strength Requirement").classes('w-full').props('dense')
            inp_weight = ui.input("Weight").classes('w-full').props('dense')
            inp_value  = ui.input("Cost").classes('w-full').props('dense')
            inp_notes  = ui.input("Notes").classes('w-full').props('dense')
        elif item_type == "upgrade":
            if use_blood_tox:
                inp_u_cat = ui.select(list(CARBON_BODY_SLOTS), label="Body Slot", value="Neural").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-2'):
                    inp_u_tier = ui.select([0, 1, 2, 3, 4, 5], label="Tier", value=1).classes('flex-1').props('dense')
                    inp_u_btox = ui.number("Blood Toxicity", value=1, min=0, step=1).classes('flex-1').props('dense')
                inp_u_tier.on_value_change(lambda e: inp_u_btox.set_value(CARBON_BLOOD_TOX_BY_TIER.get(int(e.value or 0), 0)))
                inp_u_brand = ui.input("Manufacturer (e.g. ZA Korp, SHNZN, REKY)").classes('w-full').props('dense')
                inp_value  = ui.input("Cost (e.g. 120,000₩)").classes('w-full').props('dense')
                inp_dr = ui.number("Damage Reduction (DR, optional)", value=0, min=0, step=1).classes('w-full').props('dense')
                inp_effects = ui.input("Effect Summary").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-4'):
                    inp_u_installed = ui.checkbox("Installed", value=True).props('color=orange')
                    inp_u_stacks_dr = ui.checkbox("DR stacks with armor", value=False)
            else:
                inp_u_cat = ui.select(["Bioware", "Cybernetic", "Daemon"], label="Upgrade Category", value="Cybernetic").classes('w-full').props('dense')
                inp_u_brand = ui.input("Brand (e.g. Vitruvian, Hexie, Apollo)").classes('w-full').props('dense')
                inp_value  = ui.input("Cost (e.g. シ25,000)").classes('w-full').props('dense')
                inp_dr = ui.number("Damage Reduction (DR, optional)", value=0, min=0, step=1).classes('w-full').props('dense')
                inp_effects = ui.input("Effect Summary").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-4'):
                    inp_u_installed = ui.checkbox("Installed", value=True).props('color=light-green')
                    inp_u_counts = ui.checkbox("Counts toward upgrade cap", value=True)
        else:
            inp_type   = ui.input("Type").classes('w-full').props('dense')
            inp_weight = ui.input("Weight").classes('w-full').props('dense')
            inp_value  = ui.input("Cost").classes('w-full').props('dense')
            inp_effects = ui.input("Effects/Notes").classes('w-full').props('dense')

        # Free-form markdown description, shown in the row's extended view.
        inp_desc = ui.textarea("Description (markdown)").classes('w-full').props('rows=3')
        attuned_box = ui.checkbox("Attuned") if (show_attunement and item_type != "upgrade") else None
        mastery_box = (
            ui.checkbox("Weapon Mastery").props('color=amber')
            if (item_type == "weapon" and show_weapon_mastery)
            else None
        )
        if item_type == "weapon":
            reserve_items = [x.model_dump() for x in cs.inventory if x.item_type == "item"]
            read_ammo = build_ammo_form_fields(None, reserve_items)

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close).props('flat').style('color:#94A3B8;')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name is required"); return
                desc = (inp_desc.value or "").strip()
                attuned = bool(attuned_box.value) if attuned_box is not None else False
                mastery_active = bool(mastery_box.value) if mastery_box is not None else False
                mastery_val = (inp_mastery.value or "").strip() if inp_mastery is not None else ""
                chosen_container_id = (
                    (container_sel.value or "").strip() or None
                    if container_sel is not None
                    else None
                )

                async with service_session() as session:
                    if item_type == "weapon":
                        dto = CustomWeaponInput(
                            name=name, weapon_type=inp_type.value, damage=inp_dmg.value,
                            damage_type=inp_dmgt.value, weapon_range=inp_range.value,
                            weight=inp_weight.value, value=inp_value.value, notes=inp_notes.value,
                        )
                        await add_custom_weapon(session, user.id, cs.style, dto)
                        inv_item = InventoryItem(
                            item_type="weapon", name=name, quantity=int(qty_inp.value or 1),
                            damage=dto.damage, damage_type=dto.damage_type,
                            weapon_range=dto.weapon_range, weight=dto.weight,
                            value=dto.value, item_notes=dto.notes, notes=desc,
                            is_custom=True, attuned=attuned,
                            mastery_active=mastery_active,
                            weapon_mastery=mastery_val or _extract_weapon_mastery(dto.notes),
                            container_id=chosen_container_id,
                            ammo=read_ammo() if read_ammo is not None else None,
                        )
                    elif item_type == "armor":
                        from app.cli.ingest import parse_armor_stats
                        base_ac, dex_cap, is_shield = parse_armor_stats(
                            inp_type.value, inp_ac.value, None,
                        )
                        dto = CustomArmorInput(
                            name=name, armor_type=inp_type.value, armor_class=inp_ac.value,
                            strength_requirement=inp_str.value,
                            weight=inp_weight.value, value=inp_value.value, notes=inp_notes.value,
                        )
                        await add_custom_armor(session, user.id, cs.style, dto)
                        dr_val = int(inp_dr.value or 0) if inp_dr is not None else None
                        inv_item = InventoryItem(
                            item_type="armor", name=name, quantity=int(qty_inp.value or 1),
                            armor_class=dto.armor_class,
                            base_ac=base_ac, dex_cap=dex_cap, is_shield=is_shield,
                            damage_reduction=dr_val,
                            weight=dto.weight,
                            value=dto.value, item_notes=dto.notes, notes=desc,
                            is_custom=True, attuned=attuned,
                            container_id=chosen_container_id,
                        )
                    elif item_type == "upgrade":
                        u_cat = inp_u_cat.value or ("Neural" if use_blood_tox else "Cybernetic")
                        u_brand = (inp_u_brand.value or "").strip()
                        u_counts = bool(inp_u_counts.value) if inp_u_counts is not None else True
                        u_dr = int(inp_dr.value or 0) if inp_dr is not None else 0
                        u_tier = int(inp_u_tier.value) if inp_u_tier is not None and inp_u_tier.value is not None else None
                        u_btox = int(inp_u_btox.value or 0) if inp_u_btox is not None else None
                        u_stacks = bool(inp_u_stacks_dr.value) if inp_u_stacks_dr is not None else False
                        meta_payload = {
                            "summary": (inp_effects.value or "").strip(),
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
                            weight="—", value=inp_value.value,
                            effects=json.dumps(meta_payload, ensure_ascii=False),
                        )
                        await add_custom_item(session, user.id, cs.style, dto)
                        inv_item = InventoryItem(
                            item_type="upgrade",
                            name=name,
                            quantity=1,
                            equipped=bool(inp_u_installed.value) if inp_u_installed is not None else True,
                            value=(inp_value.value or "").strip() or None,
                            item_notes=(inp_effects.value or "").strip() or None,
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
                            name=name, item_type=inp_type.value,
                            weight=inp_weight.value, value=inp_value.value, effects=inp_effects.value,
                        )
                        await add_custom_item(session, user.id, cs.style, dto)
                        inv_item = InventoryItem(
                            item_type="item", name=name, quantity=int(qty_inp.value or 1),
                            weight=dto.weight, value=dto.value, notes=desc,
                            is_custom=True, attuned=attuned,
                            container_id=chosen_container_id,
                        )

                updated = [it.model_dump() for it in cs.inventory] + [inv_item.model_dump()]
                await _save({"inventory": updated})
                dialog.close()
                refresh_fn.refresh()
                notify_success(f"Custom {item_type} '{name}' added to library and inventory")

            ui.button("Add", on_click=_confirm).props('unelevated color=primary')

    dialog.open()


def _open_edit_inventory_dialog(
    cs,
    _save,
    refresh_fn,
    item_id: str,
    item_type: str,
    show_attunement: bool = True,
    show_weapon_mastery: bool = False,
    show_dr: bool = False,
    use_blood_tox: bool = False,
):
    """Edit an existing inventory entry's display fields and quantity.

    Edits the inventory snapshot only — never the underlying GlobalWeapon /
    Armor / Item row. Every successful save sets is_custom=True so a
    previously-pristine library snapshot is marked as diverged.
    """
    target = next((x for x in cs.inventory if x.id == item_id), None)
    if target is None:
        target = next(
            (x for x in cs.inventory if x.name == item_id and x.item_type == item_type),
            None,
        )
    if not target:
        return
    target_idx = cs.inventory.index(target)

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE + ' max-height: 88vh; overflow-y: auto;'):
        ui.label(f"Edit {item_type.title()}").classes('text-lg font-bold mb-2 text-white')
        inp_name = ui.input("Name*", value=target.name).classes('w-full')
        qty_inp  = ui.number("Quantity", value=target.quantity, step=1, min=0).classes('w-full').props('dense') if item_type != "upgrade" else None
        containers = list(cs.inventory_containers or [])
        container_sel = None
        if containers and item_type in ("weapon", "armor", "item"):
            c_opts = {"": "Ungrouped / Loose"}
            for c in containers:
                c_opts[c.id] = c.name + (" (Stored)" if (c.kind == "container" and not c.carried) else "")
            init_cid = target.container_id if target.container_id in c_opts else ""
            container_sel = ui.select(options=c_opts, value=init_cid, label="Group / Container").classes('w-full').props('dense')
        inp_mastery = None
        inp_dr = None
        inp_u_cat = None
        inp_u_brand = None
        inp_u_counts = None
        inp_u_installed = None
        inp_u_tier = None
        inp_u_btox = None
        inp_u_stacks_dr = None
        read_ammo = None

        if item_type == "weapon":
            inp_dmg    = ui.input("Damage (e.g. 1d8)", value=target.damage or "").classes('w-full').props('dense')
            inp_dmgt   = ui.input("Damage Type (e.g. slashing)", value=target.damage_type or "").classes('w-full').props('dense')
            inp_range  = ui.input("Range (e.g. 20/60)", value=target.weapon_range or "").classes('w-full').props('dense')
            inp_weight = ui.input("Weight", value=target.weight or "").classes('w-full').props('dense')
            inp_value  = ui.input("Cost", value=target.value or "").classes('w-full').props('dense')
            inp_notes  = ui.input("Properties", value=target.item_notes or "").classes('w-full').props('dense')
            if show_weapon_mastery:
                inp_mastery = ui.input(
                    "Mastery (e.g. Cleave, Graze, Nick, Precision, Push, Sap, Slow, Topple, Unique, Vex)",
                    value=_extract_weapon_mastery(target.item_notes, target.weapon_mastery) or "",
                ).classes('w-full').props('dense')
        elif item_type == "armor":
            inp_atype  = ui.input("Type (e.g. Light, Medium, Heavy, Shield)",
                                  value=("Shield" if target.is_shield else "")
                                  ).classes('w-full').props('dense')
            inp_ac     = ui.input("AC (e.g. 11 + Dex)", value=target.armor_class or "").classes('w-full').props('dense')
            if show_dr:
                cur_dr = target.damage_reduction if target.damage_reduction is not None else parse_carbon_dr_from_notes(target.item_notes)
                inp_dr = ui.number("Damage Reduction (DR)", value=cur_dr, min=0, step=1).classes('w-full').props('dense')
            inp_weight = ui.input("Weight", value=target.weight or "").classes('w-full').props('dense')
            inp_value  = ui.input("Cost", value=target.value or "").classes('w-full').props('dense')
            inp_notes  = ui.input("Notes", value=target.item_notes or "").classes('w-full').props('dense')
        elif item_type == "upgrade":
            if use_blood_tox:
                cur_slot = target.upgrade_category if target.upgrade_category in CARBON_BODY_SLOTS else "Neural"
                inp_u_cat = ui.select(list(CARBON_BODY_SLOTS), label="Body Slot", value=cur_slot).classes('w-full').props('dense')
                cur_t = target.upgrade_tier if target.upgrade_tier is not None else 1
                cur_bt = target.blood_toxicity if target.blood_toxicity is not None else CARBON_BLOOD_TOX_BY_TIER.get(cur_t, 0)
                with ui.row().classes('w-full gap-2'):
                    inp_u_tier = ui.select([0, 1, 2, 3, 4, 5], label="Tier", value=cur_t).classes('flex-1').props('dense')
                    inp_u_btox = ui.number("Blood Toxicity", value=cur_bt, min=0, step=1).classes('flex-1').props('dense')
                inp_u_brand = ui.input("Manufacturer", value=target.upgrade_brand or "").classes('w-full').props('dense')
                inp_value  = ui.input("Cost", value=target.value or "").classes('w-full').props('dense')
                inp_dr = ui.number("Damage Reduction (DR, optional)", value=target.damage_reduction or 0, min=0, step=1).classes('w-full').props('dense')
                inp_notes  = ui.input("Effect Summary", value=target.item_notes or "").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-4'):
                    inp_u_installed = ui.checkbox("Installed", value=bool(target.equipped)).props('color=orange')
                    inp_u_stacks_dr = ui.checkbox("DR stacks with armor", value=bool(target.stacks_dr))
            else:
                inp_u_cat = ui.select(["Bioware", "Cybernetic", "Daemon"], label="Upgrade Category", value=target.upgrade_category or "Cybernetic").classes('w-full').props('dense')
                inp_u_brand = ui.input("Brand", value=target.upgrade_brand or "").classes('w-full').props('dense')
                inp_value  = ui.input("Cost", value=target.value or "").classes('w-full').props('dense')
                inp_dr = ui.number("Damage Reduction (DR, optional)", value=target.damage_reduction or 0, min=0, step=1).classes('w-full').props('dense')
                inp_notes  = ui.input("Effect Summary", value=target.item_notes or "").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-4'):
                    inp_u_installed = ui.checkbox("Installed", value=bool(target.equipped)).props('color=light-green')
                    inp_u_counts = ui.checkbox("Counts toward upgrade cap", value=bool(target.counts_toward_upgrades))
        else:
            inp_weight = ui.input("Weight", value=target.weight or "").classes('w-full').props('dense')
            inp_value  = ui.input("Cost", value=target.value or "").classes('w-full').props('dense')
            inp_notes  = ui.input("Effects/Notes", value=target.item_notes or "").classes('w-full').props('dense')

        # Free-form markdown description, shown in the row's extended view.
        inp_desc = ui.textarea("Description (markdown)", value=target.notes or "").classes('w-full').props('rows=3')
        attuned_box = ui.checkbox("Attuned", value=bool(target.attuned)) if (show_attunement and item_type != "upgrade") else None
        mastery_box = (
            ui.checkbox("Weapon Mastery", value=bool(target.mastery_active)).props('color=amber')
            if (item_type == "weapon" and show_weapon_mastery)
            else None
        )
        if item_type == "weapon":
            reserve_items = [x.model_dump() for x in cs.inventory if x.item_type == "item"]
            read_ammo = build_ammo_form_fields(
                target.ammo,
                reserve_items,
                detected_capacity=parse_weapon_magazine_capacity(target.item_notes),
            )

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close).props('flat').style('color:#94A3B8;')

            async def _confirm(idx=target_idx):
                new_name = (inp_name.value or "").strip()
                if not new_name:
                    notify_error("Name is required"); return
                new_qty = max(0, int(qty_inp.value or 0)) if qty_inp is not None else 1
                new_desc = (inp_desc.value or "").strip()
                new_attuned = bool(attuned_box.value) if attuned_box is not None else target.attuned
                new_mastery_active = bool(mastery_box.value) if mastery_box is not None else target.mastery_active
                new_mastery_name = (
                    ((inp_mastery.value or "").strip() or None)
                    if inp_mastery is not None
                    else target.weapon_mastery
                )
                new_container_id = (
                    ((container_sel.value or "").strip() or None)
                    if container_sel is not None
                    else target.container_id
                )

                if item_type == "weapon":
                    new_entry = InventoryItem(
                        id=target.id,
                        item_type="weapon",
                        name=new_name,
                        quantity=new_qty,
                        equipped=target.equipped,
                        attuned=new_attuned,
                        container_id=new_container_id,
                        ammo=read_ammo() if read_ammo is not None else target.ammo,
                        mastery_active=new_mastery_active,
                        weapon_mastery=new_mastery_name,
                        notes=new_desc,
                        damage=(inp_dmg.value or "").strip() or None,
                        damage_type=(inp_dmgt.value or "").strip() or None,
                        weapon_range=(inp_range.value or "").strip() or None,
                        weight=(inp_weight.value or "").strip() or None,
                        value=(inp_value.value or "").strip() or None,
                        item_notes=(inp_notes.value or "").strip() or None,
                        ally_id=target.ally_id,
                        is_custom=True,
                    )
                elif item_type == "armor":
                    # Re-derive the numeric AC breakdown from the freeform inputs so
                    # AC math stays consistent — same path the Add-Custom dialog uses.
                    from app.cli.ingest import parse_armor_stats
                    base_ac, dex_cap, is_shield = parse_armor_stats(
                        inp_atype.value or "", inp_ac.value or "", None,
                    )
                    new_entry = InventoryItem(
                        id=target.id,
                        item_type="armor",
                        name=new_name,
                        quantity=new_qty,
                        equipped=target.equipped,
                        attuned=new_attuned,
                        container_id=new_container_id,
                        notes=new_desc,
                        armor_class=(inp_ac.value or "").strip() or None,
                        base_ac=base_ac,
                        dex_cap=dex_cap,
                        is_shield=is_shield,
                        damage_reduction=int(inp_dr.value or 0) if inp_dr is not None else target.damage_reduction,
                        weight=(inp_weight.value or "").strip() or None,
                        value=(inp_value.value or "").strip() or None,
                        item_notes=(inp_notes.value or "").strip() or None,
                        ally_id=target.ally_id,
                        is_custom=True,
                    )
                elif item_type == "upgrade":
                    u_dr = int(inp_dr.value or 0) if inp_dr is not None else 0
                    u_tier = int(inp_u_tier.value) if inp_u_tier is not None and inp_u_tier.value is not None else target.upgrade_tier
                    u_btox = int(inp_u_btox.value or 0) if inp_u_btox is not None else target.blood_toxicity
                    u_stacks = bool(inp_u_stacks_dr.value) if inp_u_stacks_dr is not None else target.stacks_dr
                    new_entry = InventoryItem(
                        id=target.id,
                        item_type="upgrade",
                        name=new_name,
                        quantity=1,
                        equipped=bool(inp_u_installed.value) if inp_u_installed is not None else target.equipped,
                        notes=new_desc,
                        value=(inp_value.value or "").strip() or None,
                        item_notes=(inp_notes.value or "").strip() or None,
                        upgrade_category=inp_u_cat.value or ("Neural" if use_blood_tox else "Cybernetic"),
                        upgrade_brand=(inp_u_brand.value or "").strip() or None,
                        counts_toward_upgrades=bool(inp_u_counts.value) if inp_u_counts is not None else ((u_tier > 0) if (use_blood_tox and u_tier is not None) else True),
                        damage_reduction=u_dr if u_dr > 0 else None,
                        upgrade_tier=u_tier,
                        blood_toxicity=u_btox,
                        stacks_dr=u_stacks,
                        is_custom=True,
                    )
                else:
                    new_entry = InventoryItem(
                        id=target.id,
                        item_type="item",
                        name=new_name,
                        quantity=new_qty,
                        equipped=target.equipped,
                        attuned=new_attuned,
                        container_id=new_container_id,
                        notes=new_desc,
                        weight=(inp_weight.value or "").strip() or None,
                        value=(inp_value.value or "").strip() or None,
                        item_notes=(inp_notes.value or "").strip() or None,
                        ally_id=target.ally_id,
                        is_custom=True,
                    )

                updated = [x.model_dump() for x in cs.inventory]
                updated[idx] = new_entry.model_dump()
                await _save({"inventory": updated})
                dialog.close()
                refresh_fn.refresh()

            ui.button("Save", on_click=_confirm).props('unelevated color=primary')

    dialog.open()
