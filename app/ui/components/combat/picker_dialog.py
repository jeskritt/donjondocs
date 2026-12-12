"""
AI Helper Docstring
Purpose: Picker dialogs for populating a combat encounter from (1) the Creature Catalog + System Stat Blocks (`stat_block_library.list_ally_presets`), and (2) the GM's own Character Sheets (`character_service.list_user_characters`). Auto-parses combat stats via `combat_parser` with editable preview, quantity, optional numbering, wave/hidden toggle, and initiative group assignment.
Interactions:
- `app.services.stat_block_library.list_ally_presets`: unified Creature Catalog + system stat block list.
- `app.services.combat_parser.{parse_combat_stats, extract_character_combat_stats}`: auto-populates stats.
- `app.services.character_service.list_user_characters`: populates "Add from My Characters".
"""

from __future__ import annotations

import logging
import uuid
from typing import Awaitable, Callable

from nicegui import ui

logger = logging.getLogger(__name__)

from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    InitiativeGroup,
    Sra2CombatWounds,
)
from app.services.character_service import list_user_characters
from app.services.combat_conditions import is_sra2_style, resolve_style
from app.services.combat_difficulty import (
    CR_OPTIONS,
    is_a5e_style,
    is_shadowdark_style,
    normalize_cr,
    resolve_calculator_id,
)
from app.services.combat_engine import generate_combatant_names
from app.services.combat_parser import extract_character_combat_stats, parse_combat_stats
from app.services.session import service_session
from app.services.stat_block_library import StatBlockPreset, list_ally_presets
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]


async def open_catalog_picker_dialog(
    get_state: Callable[[], CombatEncounterState],
    system_style: str,
    user,
    save_state: SaveStateFn,
) -> None:
    """Open searchable Creature Catalog & System Stat Blocks picker with auto-parsed preview."""
    style = resolve_style(system_style)
    sra2_mode = is_sra2_style(style)
    shadowdark_mode = is_shadowdark_style(style)
    cur_state = get_state()
    active_calc = resolve_calculator_id(style, cur_state.difficulty.calculator)
    show_a5e_roles = is_a5e_style(style) or active_calc == "a5e"

    async with service_session() as session:
        presets = await list_ally_presets(session, style, user)

    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    with dlg, ui.card().classes("w-full max-w-xl max-h-[88vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
        ui.label("Add from Creature Catalog & System Stat Blocks").classes("text-lg font-bold text-white mb-1")

        if not presets:
            ui.label(
                "No stat blocks found for this system or your Creature Catalog yet. "
                "Add creatures in the Creature Catalog or use 'Add Custom / PC'."
            ).classes("text-sm text-amber-300 my-2")
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            dlg.open()
            return

        preset_by_label: dict[str, StatBlockPreset] = {}
        for p in presets:
            lbl = p.label
            if lbl in preset_by_label:
                n = 2
                while f"{lbl} ({n})" in preset_by_label:
                    n += 1
                lbl = f"{lbl} ({n})"
            preset_by_label[lbl] = p

        source_filter = ui.toggle(
            options={"All": "All", "Creature Catalog": "Creature Catalog", "Library": "System Stat Blocks"},
            value="All",
        ).props("dense unelevated size=sm").classes("mb-2")

        all_labels = list(preset_by_label.keys())
        sel = ui.select(
            options=all_labels,
            value=all_labels[0],
            label="Choose creature / stat block",
            with_input=True,
        ).props("dense outlined").classes("w-full")

        # Quantity, disposition, wave, group options.
        with ui.row().classes("w-full gap-2 items-center mt-2"):
            qty_in = ui.number("Qty", value=1, min=1, max=20, step=1).props("dense outlined").classes("w-20")
            disp_in = ui.select(
                options={"enemy": "Enemy", "neutral": "Neutral", "friendly": "Friendly"},
                value="enemy",
                label="Disposition",
            ).props("dense outlined").classes("flex-1")

            group_opts: dict[str, str] = {"__individual__": "Individual (No Group)", "__new__": "New Group…"}
            for g in cur_state.init_groups:
                group_opts[g.id] = f"Group: {g.name}"
            grp_in = ui.select(
                options=group_opts,
                value="__individual__",
                label="Initiative Grouping",
            ).props("dense outlined").classes("flex-1")

        new_grp_name_in = ui.input(
            "New Group Name",
            placeholder="e.g. Pack Alpha, Archers…",
        ).props("dense outlined").classes("w-full mt-1")
        new_grp_name_in.bind_visibility_from(grp_in, "value", backward=lambda v: v == "__new__")

        with ui.row().classes("w-full gap-4 items-center mt-1 flex-wrap"):
            num_copies_in = ui.checkbox("Number copies (1, 2…)", value=False).props("dense")
            keep_in = ui.checkbox("Keep (party NPC)", value=False).props("dense")
            hidden_in = ui.checkbox("Start Hidden (Wave / Reserve)", value=False).props("dense")

        ui.separator().classes("my-2")
        ui.label("Auto-Parsed Combat Stats (editable before adding)").classes(
            "text-xs font-semibold uppercase tracking-wider text-gray-400"
        )

        name_in = ui.input("Display Name", value="").props("dense outlined").classes("w-full mt-1")

        # Preview fields (5e vs SRA2).
        hp_in = ac_in = dr_in = mod_in = None
        cr_in = lv_in = role_in = heroic_lv_in = None
        armor_in = phys_in = ment_in = None
        if sra2_mode:
            with ui.row().classes("w-full gap-2 mt-1"):
                armor_in = ui.number("Armor", value=0, min=0, step=1).props("dense outlined").classes("w-20")
                mod_in = ui.number("AGI / Init", value=2, step=1).props("dense outlined").classes("w-24")
                phys_in = ui.input("Phys (L/S/I)", value="3 / 6 / 9").props("dense outlined").classes("flex-1")
                ment_in = ui.input("Mental (L/S/I)", value="3 / 6 / 9").props("dense outlined").classes("flex-1")
        else:
            with ui.row().classes("w-full gap-2 mt-1"):
                hp_in = ui.number("HP", value=10, min=0, step=1).props("dense outlined").classes("flex-1")
                ac_in = ui.number("AC", value=10, min=0, step=1).props("dense outlined").classes("flex-1")
                dr_in = ui.number("DR", value=0, min=0, step=1).props("dense outlined").classes("flex-1")
                mod_in = ui.number("Init Mod", value=0, step=1).props("dense outlined").classes("flex-1")
            with ui.row().classes("w-full gap-2 mt-1 items-center"):
                if shadowdark_mode:
                    lv_in = ui.number("Monster LV", value=None, min=0, max=20, step=1).props(
                        "dense outlined"
                    ).classes("flex-1")
                else:
                    cr_opts = {"": "Unset", **{c: f"CR {c}" for c in CR_OPTIONS}}
                    cr_in = ui.select(
                        options=cr_opts,
                        value="",
                        label="Challenge Rating (CR)",
                    ).props("dense outlined options-dense").classes("flex-1")
                if show_a5e_roles:
                    role_in = ui.select(
                        options={
                            "standard": "Standard",
                            "elite": "Elite (×2 CR)",
                            "horde": "Horde (40%/20%)",
                            "heroic": "Heroic (+Lv)",
                        },
                        value="standard",
                        label="A5e Monster Type",
                    ).props("dense outlined options-dense").classes("flex-1")
                    heroic_lv_in = ui.number("Heroic Lv", value=0, min=0, max=20, step=1).props(
                        "dense outlined"
                    ).classes("w-24")
                    heroic_lv_in.bind_visibility_from(role_in, "value", backward=lambda v: v == "heroic")

        vuln_in = ui.input("Vulnerabilities", value="").props("dense outlined").classes("w-full mt-1")
        res_in = ui.input("Resistances", value="").props("dense outlined").classes("w-full mt-1")
        imm_in = ui.input("Immunities", value="").props("dense outlined").classes("w-full mt-1")
        cimm_in = ui.input("Condition Immunities", value="").props("dense outlined").classes("w-full mt-1")

        parsed_meta: dict = {"light_count": 2, "serious_count": 1}

        def _sync_preview(_=None):
            preset = preset_by_label.get(sel.value)
            if preset is None:
                return
            parsed = parse_combat_stats(preset.body_md, style)
            name_in.set_value(preset.name)
            if not new_grp_name_in.value:
                new_grp_name_in.set_value(preset.name)
            mod_in.set_value(parsed.get("init_mod", 2 if sra2_mode else 0))
            vuln_in.set_value(parsed.get("vulnerabilities", ""))
            res_in.set_value(parsed.get("resistances", ""))
            imm_in.set_value(parsed.get("immunities", ""))
            cimm_in.set_value(parsed.get("condition_immunities", ""))
            if sra2_mode:
                armor_in.set_value(parsed.get("armor", 0))
                phys = parsed.get("phys_thresholds") or [3, 6, 9]
                ment = parsed.get("mental_thresholds") or [3, 6, 9]
                phys_in.set_value(" / ".join(str(x) for x in phys))
                ment_in.set_value(" / ".join(str(x) for x in ment))
                parsed_meta["light_count"] = int(parsed.get("light_count", 2))
                parsed_meta["serious_count"] = int(parsed.get("serious_count", 1))
            else:
                hp_in.set_value(parsed.get("hp_max", 10))
                ac_in.set_value(parsed.get("ac", 10))
                dr_in.set_value(parsed.get("dr", 0))
                if shadowdark_mode and lv_in is not None:
                    sd_lv = parsed.get("level")
                    if sd_lv is None and preset.challenge_rating:
                        raw_lv = preset.challenge_rating.upper().replace("LV", "").strip(" :.")
                        if raw_lv.isdigit():
                            sd_lv = max(0, min(20, int(raw_lv)))
                    lv_in.set_value(sd_lv)
                elif cr_in is not None:
                    detected_cr = normalize_cr(preset.challenge_rating) or normalize_cr(parsed.get("cr"))
                    cr_in.set_value(detected_cr or "")
                if role_in is not None:
                    detected_role = parsed.get("monster_role", "standard")
                    role_in.set_value(detected_role if detected_role in ("standard", "elite", "horde", "heroic") else "standard")
                if heroic_lv_in is not None:
                    heroic_lv_in.set_value(0)

        def _apply_source_filter(_=None):
            want = source_filter.value
            filtered = [
                lbl for lbl, p in preset_by_label.items()
                if want == "All" or p.source_group == want
            ]
            sel.options = filtered
            if filtered:
                sel.value = filtered[0]
            sel.update()
            _sync_preview()

        source_filter.on_value_change(_apply_source_filter)
        sel.on_value_change(_sync_preview)
        _sync_preview()

        def _parse_tri(raw: str) -> list[int]:
            parts = [p.strip() for p in (raw or "").replace(",", "/").split("/") if p.strip()]
            try:
                nums = [int(p) for p in parts[:3]]
                return nums if len(nums) == 3 else [3, 6, 9]
            except ValueError:
                return [3, 6, 9]

        async def _confirm():
            preset = preset_by_label.get(sel.value)
            if preset is None:
                notify_error("Please choose a stat block.")
                return
            base_name = (name_in.value or preset.name).strip() or preset.name
            qty = max(1, min(20, int(qty_in.value or 1)))
            names = generate_combatant_names(base_name, qty, number_copies=bool(num_copies_in.value))

            live_state = get_state().model_copy(deep=True)
            chosen_gid: str | None = None
            init_mod_val = int(mod_in.value or 0)
            if grp_in.value == "__new__":
                gname = (new_grp_name_in.value or base_name).strip()[:80] or base_name[:80]
                new_grp = InitiativeGroup(id=str(uuid.uuid4()), name=gname, init_mod=init_mod_val)
                live_state.init_groups.append(new_grp)
                chosen_gid = new_grp.id
            elif grp_in.value and grp_in.value != "__individual__":
                chosen_gid = grp_in.value

            src_kind = "creature" if preset.source_group == "Creature Catalog" and preset.creature_id else "library"
            src_id = preset.creature_id if src_kind == "creature" else preset.key

            for nm in names:
                if sra2_mode:
                    l_cnt = max(1, min(6, parsed_meta["light_count"]))
                    s_cnt = max(1, min(4, parsed_meta["serious_count"]))
                    c_obj = Combatant(
                        id=str(uuid.uuid4()),
                        name=nm[:100],
                        disposition=disp_in.value or "enemy",
                        keep=bool(keep_in.value),
                        visible=not bool(hidden_in.value),
                        source_kind=src_kind,  # type: ignore[arg-type]
                        source_id=src_id,
                        stat_block_md=preset.body_md,
                        group_id=chosen_gid,
                        init_mod=init_mod_val,
                        vulnerabilities=(vuln_in.value or "").strip()[:500],
                        resistances=(res_in.value or "").strip()[:500],
                        immunities=(imm_in.value or "").strip()[:500],
                        condition_immunities=(cimm_in.value or "").strip()[:500],
                        sra2=Sra2CombatWounds(
                            armor=max(0, int(armor_in.value or 0)),
                            phys_thresholds=_parse_tri(phys_in.value or ""),
                            mental_thresholds=_parse_tri(ment_in.value or ""),
                            light=[False] * l_cnt,
                            serious=[False] * s_cnt,
                        ),
                    )
                else:
                    hp_val = max(0, int(hp_in.value or 10))
                    cr_val = normalize_cr(cr_in.value) if cr_in is not None else None
                    lv_val = (
                        max(0, min(20, int(lv_in.value)))
                        if (lv_in is not None and lv_in.value not in (None, ""))
                        else None
                    )
                    role_val = (role_in.value or "standard") if role_in is not None else "standard"
                    heroic_val = (
                        max(0, min(20, int(heroic_lv_in.value or 0)))
                        if (heroic_lv_in is not None and role_val == "heroic")
                        else 0
                    )
                    c_obj = Combatant(
                        id=str(uuid.uuid4()),
                        name=nm[:100],
                        disposition=disp_in.value or "enemy",
                        keep=bool(keep_in.value),
                        visible=not bool(hidden_in.value),
                        source_kind=src_kind,  # type: ignore[arg-type]
                        source_id=src_id,
                        stat_block_md=preset.body_md,
                        group_id=chosen_gid,
                        init_mod=init_mod_val,
                        hp_max=hp_val,
                        hp_current=hp_val,
                        ac=max(0, int(ac_in.value or 10)),
                        dr=max(0, int(dr_in.value or 0)),
                        cr=cr_val,
                        level=lv_val,
                        monster_role=role_val,  # type: ignore[arg-type]
                        heroic_level=heroic_val,
                        vulnerabilities=(vuln_in.value or "").strip()[:500],
                        resistances=(res_in.value or "").strip()[:500],
                        immunities=(imm_in.value or "").strip()[:500],
                        condition_immunities=(cimm_in.value or "").strip()[:500],
                    )
                live_state.combatants.append(c_obj)

            await save_state(live_state)
            notify_success(f"Added {qty}× {base_name}")
            dlg.close()

        with ui.row().classes("w-full justify-end gap-2 mt-3"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Add to Encounter", icon="add", on_click=_confirm).props("unelevated color=primary")
    dlg.open()


async def open_my_characters_picker_dialog(
    get_state: Callable[[], CombatEncounterState],
    system_style: str,
    user,
    save_state: SaveStateFn,
) -> None:
    """Import one or more of the GM's own character sheets into the encounter as Keep Friendlies."""
    async with service_session() as session:
        chars = await list_user_characters(session, user.id)

    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    with dlg, ui.card().classes("w-full max-w-md max-h-[80vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
        ui.label("Add from My Characters").classes("text-lg font-bold text-white mb-1")
        if not chars:
            ui.label("You don't have any saved characters yet.").classes("text-sm text-gray-400 italic py-2")
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            dlg.open()
            return

        ui.label("Selected characters are added as Friendly + Keep with a new-tab link to their sheet.").classes(
            "text-xs text-gray-400 mb-2"
        )
        checks: dict[str, ui.checkbox] = {}
        with ui.column().classes("w-full gap-1"):
            for ch in chars:
                cb = ui.checkbox(f"{ch.name} ({ch.style.value})", value=False).props("dense")
                checks[ch.id] = cb

        async def _confirm():
            chosen = [ch for ch in chars if checks[ch.id].value]
            if not chosen:
                notify_error("Select at least one character.")
                return
            try:
                live_state = get_state().model_copy(deep=True)
                for ch in chosen:
                    stats = extract_character_combat_stats(ch)
                    if is_sra2_style(ch.style):
                        c_obj = Combatant(
                            id=str(uuid.uuid4()),
                            name=stats["name"][:100],
                            disposition="friendly",
                            keep=True,
                            visible=True,
                            source_kind="character",
                            source_id=ch.id,
                            init_mod=int(stats.get("init_mod", 0)),
                            sra2=Sra2CombatWounds(
                                armor=int(stats.get("armor", 0)),
                                phys_thresholds=stats.get("phys_thresholds", [3, 6, 9]),
                                mental_thresholds=stats.get("mental_thresholds", [3, 6, 9]),
                                light=stats.get("light", [False, False]),
                                serious=stats.get("serious", [False]),
                                incapacitated=bool(stats.get("incapacitated", False)),
                                stim_patch_active=bool(stats.get("stim_patch_active", False)),
                            ),
                        )
                    else:
                        c_obj = Combatant(
                            id=str(uuid.uuid4()),
                            name=stats["name"][:100],
                            disposition="friendly",
                            keep=True,
                            visible=True,
                            source_kind="character",
                            source_id=ch.id,
                            init_mod=int(stats.get("init_mod", 0)),
                            level=stats.get("level"),
                            hp_max=int(stats.get("hp_max", 10)),
                            hp_current=int(stats.get("hp_current", 10)),
                            hp_temp=int(stats.get("hp_temp", 0)),
                            ac=int(stats.get("ac", 10)),
                            dr=int(stats.get("dr", 0)),
                            vulnerabilities=str(stats.get("vulnerabilities") or "")[:500],
                            resistances=str(stats.get("resistances") or "")[:500],
                            immunities=str(stats.get("immunities") or "")[:500],
                        )
                    live_state.combatants.append(c_obj)
                await save_state(live_state)
            except Exception as exc:
                logger.exception("Failed to add characters to encounter")
                notify_error(f"Could not add character(s): {exc}")
                return
            notify_success(f"Added {len(chosen)} character(s)")
            dlg.close()

        with ui.row().classes("w-full justify-end gap-2 mt-3"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Add Selected", icon="person_add", on_click=_confirm).props("unelevated color=primary")
    dlg.open()
