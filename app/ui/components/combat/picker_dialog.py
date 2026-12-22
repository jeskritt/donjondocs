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

from app.rule_systems import SheetStyle, compatible_catalog_styles, short_label_for_style
from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    DaggerheartCombatantState,
    DrawSteelCombatantState,
    InitiativeGroup,
    Sra2CombatWounds,
)
from app.services.character_service import list_user_characters
from app.services.combat_conditions import (
    is_daggerheart_style,
    is_draw_steel_style,
    is_sra2_style,
    resolve_style,
)
from app.services.combat_difficulty import (
    CR_OPTIONS,
    MONSTER_ROLE_OPTIONS,
    is_a5e_style,
    is_shadowdark_style,
    normalize_cr,
)
from app.services.combat_engine import generate_combatant_names
from app.services.combat_parser import extract_character_combat_stats, parse_combat_stats
from app.services.session import service_session
from app.services.stat_block_library import (
    StatBlockPreset,
    apply_monster_templates_and_scaling,
    list_ally_presets,
    list_monster_templates,
)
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
    draw_steel_mode = is_draw_steel_style(style)
    daggerheart_mode = is_daggerheart_style(style)
    shadowdark_mode = is_shadowdark_style(style)
    cur_state = get_state()

    compat_styles = compatible_catalog_styles(style, "monsters")
    five_e_mods_enabled = not (sra2_mode or draw_steel_mode or daggerheart_mode or shadowdark_mode)
    async with service_session() as session:
        presets = await list_ally_presets(session, style, user, include_styles=[style])
        all_templates = (
            await list_monster_templates(
                session,
                compat_styles,
                owner_id=user.id,
                primary_style=style,
            )
            if five_e_mods_enabled
            else []
        )
    template_by_id: dict[str, dict] = {t["id"]: t for t in all_templates}

    def _template_options_for_filter(
        tpl_source: str,
        active_styles: list[SheetStyle],
        selected_ids: list[str] | None = None,
    ) -> dict[str, str]:
        keep_ids = set(selected_ids or [])
        if tpl_source == "__all__":
            return {t["id"]: t["label"] for t in all_templates}
        if tpl_source and tpl_source != "__default__":
            return {
                t["id"]: t["label"]
                for t in all_templates
                if t["source_system"] == tpl_source or t["id"] in keep_ids
            }
        style_vals = {s.value for s in active_styles}
        # Voidrunner shares A5e templates; D&D 2024 shares SRD 5.1 templates
        if SheetStyle.VOIDRUNNER in active_styles and SheetStyle.A5E in compat_styles:
            style_vals.add(SheetStyle.A5E.value)
        if SheetStyle.DND5E in compat_styles and (SheetStyle.DND5E_2024 in active_styles or style != SheetStyle.UM5):
            style_vals.add(SheetStyle.DND5E.value)
        return {
            t["id"]: t["label"]
            for t in all_templates
            if t["source_system"] in style_vals or t["id"] in keep_ids
        }

    def _template_source_options() -> dict[str, str]:
        counts: dict[str, int] = {}
        for t in all_templates:
            ss = t["source_system"]
            counts[ss] = counts.get(ss, 0) + 1
        opts: dict[str, str] = {
            "__default__": "Current System",
            "__all__": f"All 5e Systems ({len(all_templates)})",
        }
        for s in compat_styles:
            if s.value in counts:
                opts[s.value] = f"{short_label_for_style(s)} ({counts[s.value]})"
        return opts

    def _scaling_options(m_ac: int | None = None, m_hp: int | None = None) -> dict[str, str]:
        um5_lbl = (
            f"UM5 Minion 3:1 (listed: AC {m_ac}, HP {m_hp})"
            if m_ac is not None and m_hp is not None
            else "UM5 Minion 3:1 (AC -1, HP ÷ 4; Drone 4:1)"
        )
        one_hp_lbl = "1-HP Minion 4:1 (1 HP, Evasion on Save)"
        mcdm_lbl = "MCDM Minion 5/8/10:1 (Flee, Mortals! 7+CR HP)"
        a5e_horde_lbl = "A5e Horde 40%/20% (HP 8 + CR + CON, +CR dmg)"
        a5e_elite_lbl = "A5e Elite 2× CR (2× HP, Elite Recovery)"
        if is_a5e_style(style):
            return {
                "normal": "Normal",
                "a5e_horde": a5e_horde_lbl,
                "a5e_elite": a5e_elite_lbl,
                "minion_1hp": one_hp_lbl,
                "minion_mcdm": mcdm_lbl,
                "minion_um5": um5_lbl,
            }
        if style == SheetStyle.UM5:
            return {
                "normal": "Normal",
                "minion_um5": um5_lbl,
                "minion_1hp": one_hp_lbl,
                "minion_mcdm": mcdm_lbl,
                "a5e_horde": a5e_horde_lbl,
                "a5e_elite": a5e_elite_lbl,
            }
        return {
            "normal": "Normal",
            "minion_1hp": one_hp_lbl,
            "minion_mcdm": mcdm_lbl,
            "minion_um5": um5_lbl,
            "a5e_horde": a5e_horde_lbl,
            "a5e_elite": a5e_elite_lbl,
        }

    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    with dlg, ui.card().classes("w-full max-w-xl max-h-[88vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
        ui.label("Add from Creature Catalog & System Stat Blocks").classes("text-lg font-bold text-white mb-1")

        if not presets and len(compat_styles) <= 1:
            ui.label(
                "No stat blocks found for this system or your Creature Catalog yet. "
                "Add creatures in the Creature Catalog or use 'Add Custom / PC'."
            ).classes("text-sm text-amber-300 my-2")
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            dlg.open()
            return

        preset_by_label: dict[str, StatBlockPreset] = {}

        def _rebuild_preset_map(loaded_presets: list[StatBlockPreset]) -> None:
            preset_by_label.clear()
            for p in loaded_presets:
                lbl = p.label
                if lbl in preset_by_label:
                    n = 2
                    while f"{lbl} ({n})" in preset_by_label:
                        n += 1
                    lbl = f"{lbl} ({n})"
                preset_by_label[lbl] = p

        _rebuild_preset_map(presets)

        source_filter = ui.toggle(
            options=(
                {"All": "All", "Adversary": "Adversaries", "Environment": "Environments", "Creature Catalog": "Creature Catalog"}
                if daggerheart_mode
                else (
                    {"All": "All", "Monster": "Monsters", "Dynamic Terrain": "Terrain", "Creature Catalog": "Creature Catalog"}
                    if draw_steel_mode
                    else {"All": "All", "Creature Catalog": "Creature Catalog", "Library": "System Stat Blocks"}
                )
            ),
            value="All",
        ).props("dense unelevated size=sm").classes("mb-2")

        tier_filter = None
        if daggerheart_mode:
            tier_filter = ui.toggle(
                options={"All": "All Tiers", "1": "Tier 1", "2": "Tier 2", "3": "Tier 3", "4": "Tier 4"},
                value="All",
            ).props("dense unelevated size=sm color=deep-purple-8").classes("mb-2")

        def _book_options() -> dict[str, str]:
            books = sorted({
                p.source_book for p in preset_by_label.values()
                if p.source_group == "Library" and p.source_book
            })
            opts = {"__all__": f"All Source Books ({len(books)})" if books else "All Source Books"}
            for b in books:
                opts[b] = b
            return opts

        systems_sel = None
        book_sel = None
        with ui.row().classes("w-full gap-2 items-center mb-2 flex-wrap"):
            if len(compat_styles) > 1:
                sys_opts = {s.value: short_label_for_style(s) for s in compat_styles}
                systems_sel = ui.select(
                    options=sys_opts,
                    value=[style.value],
                    multiple=True,
                    label="Rule Systems",
                ).props("dense outlined options-dense use-chips").classes("flex-1 min-w-[200px]")
            book_sel = ui.select(
                options=_book_options(),
                value="__all__",
                label="Source Book",
            ).props("dense outlined options-dense").classes("flex-1 min-w-[180px]")

        all_labels = list(preset_by_label.keys())
        sel = ui.select(
            options=all_labels,
            value=all_labels[0] if all_labels else None,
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

        mod_box = None
        scaling_sel = None
        tpl_source_sel = None
        templates_sel = None
        if five_e_mods_enabled:
            init_tpl_opts = _template_options_for_filter("__default__", [style])
            with ui.column().classes(
                "w-full gap-1 mt-2 p-2 rounded border border-amber-500/30 bg-amber-950/15"
            ) as mod_box:
                ui.label("Minion Scaling & Templates").classes(
                    "text-xs font-semibold uppercase tracking-wider text-amber-300"
                )
                with ui.row().classes("w-full gap-2 items-center flex-wrap"):
                    scaling_sel = ui.select(
                        options=_scaling_options(),
                        value="normal",
                        label="Minion / Scaling",
                    ).props("dense outlined options-dense").classes("flex-1 min-w-[200px]")
                    if all_templates:
                        tpl_source_sel = ui.select(
                            options=_template_source_options(),
                            value="__default__",
                            label="Template Source",
                        ).props("dense outlined options-dense").classes("flex-1 min-w-[160px]")
                if all_templates:
                    templates_sel = ui.select(
                        options=init_tpl_opts,
                        value=[],
                        multiple=True,
                        with_input=True,
                        label="Attach Templates / Traits (optional)",
                    ).props("dense outlined options-dense use-chips clearable").classes("w-full")
                    templates_sel.set_visibility(bool(init_tpl_opts))

        ui.separator().classes("my-2")
        ui.label("Auto-Parsed Combat Stats (editable before adding)").classes(
            "text-xs font-semibold uppercase tracking-wider text-gray-400"
        )

        name_in = ui.input("Display Name", value="").props("dense outlined").classes("w-full mt-1")

        # Preview fields (Daggerheart vs Draw Steel vs SRA2 vs 5e).
        hp_in = ac_in = dr_in = mod_in = None
        cr_in = lv_in = role_in = heroic_lv_in = None
        armor_in = phys_in = ment_in = None
        sra2_arch_in = sra2_tier_in = sra2_fs_in = None
        ds_org_in = ds_role_in = ds_ev_in = ds_lvl_in = ds_stam_in = None
        ds_min_cnt_in = ds_spd_in = ds_stb_in = ds_fs_in = ds_weak_in = None
        dh_type_in = dh_tier_in = dh_diff_in = dh_maj_in = dh_sev_in = None
        dh_hp_in = dh_stress_in = dh_min_cnt_in = dh_min_thr_in = None
        if daggerheart_mode:
            pc_cnt = sum(1 for c in cur_state.combatants if c.disposition == "friendly" or c.dh.adv_type == "hero")
            default_minion_cnt = max(1, min(16, pc_cnt or cur_state.difficulty.manual_party_size or 4))
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_tier_in = ui.number("Tier", value=1, min=1, max=4, step=1).props("dense outlined").classes("w-20")
                dh_type_in = ui.select(
                    options={
                        "minion": "Minion (1 BP/grp)",
                        "social": "Social (1 BP)",
                        "support": "Support (1 BP)",
                        "horde": "Horde (2 BP)",
                        "ranged": "Ranged (2 BP)",
                        "skulk": "Skulk (2 BP)",
                        "standard": "Standard (2 BP)",
                        "leader": "Leader (3 BP)",
                        "bruiser": "Bruiser (4 BP)",
                        "solo": "Solo (5 BP)",
                        "environment": "Scene Environment (0 BP)",
                    },
                    value="standard",
                    label="Adversary / Environment Type",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[160px]")
                dh_diff_in = ui.number("Difficulty", value=11, min=0, max=40, step=1).props("dense outlined").classes("w-24")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_maj_in = ui.number("Major", value=6, min=0, max=200, step=1).props("dense outlined clearable").classes("w-24")
                dh_sev_in = ui.number("Severe", value=12, min=0, max=300, step=1).props("dense outlined clearable").classes("w-24")
                dh_hp_in = ui.number("HP", value=5, min=0, max=99, step=1).props("dense outlined").classes("w-20")
                dh_stress_in = ui.number("Stress", value=3, min=0, max=99, step=1).props("dense outlined").classes("w-24")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_min_cnt_in = ui.number("Minions in Group", value=default_minion_cnt, min=1, max=24, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                dh_min_thr_in = ui.number("Minion (X) Overflow", value=3, min=0, max=50, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                dh_min_cnt_in.bind_visibility_from(dh_type_in, "value", backward=lambda v: v == "minion")
                dh_min_thr_in.bind_visibility_from(dh_type_in, "value", backward=lambda v: v == "minion")
        elif draw_steel_mode:
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                ds_lvl_in = ui.number("Level", value=1, min=1, max=10, step=1).props("dense outlined").classes("w-20")
                ds_org_in = ui.select(
                    options={
                        "minion": "Minion Squad",
                        "horde": "Horde",
                        "platoon": "Platoon",
                        "elite": "Elite",
                        "leader": "Leader",
                        "solo": "Solo",
                        "retainer": "Retainer",
                        "terrain": "Dynamic Terrain",
                    },
                    value="platoon",
                    label="Organization",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[130px]")
                ds_ev_in = ui.number("EV", value=6, min=0, max=999, step=1).props("dense outlined").classes("w-20")
                ds_stam_in = ui.number("Stamina (ea if Minion)", value=20, min=0, max=9999, step=1).props(
                    "dense outlined"
                ).classes("w-36")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                ds_min_cnt_in = ui.number("Minions in Squad", value=4, min=1, max=16, step=1).props(
                    "dense outlined"
                ).classes("w-32")
                ds_min_cnt_in.bind_visibility_from(ds_org_in, "value", backward=lambda v: v == "minion")
                ds_role_in = ui.input("Role", value="").props("dense outlined").classes("flex-1 min-w-[110px]")
                ds_spd_in = ui.number("Speed", value=5, min=0, max=30, step=1).props("dense outlined").classes("w-20")
                ds_stb_in = ui.number("Stab", value=0, min=-10, max=20, step=1).props("dense outlined").classes("w-20")
                ds_fs_in = ui.number("Free Str", value=2, min=0, max=50, step=1).props("dense outlined").classes("w-20")
            ds_weak_in = ui.input("Weaknesses", value="").props("dense outlined").classes("w-full mt-1")
        elif sra2_mode:
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                sra2_arch_in = ui.select(
                    options={"regular_npc": "Regular NPC (no Edge)", "prime_npc": "Prime NPC (has Edge)", "pc": "Runner (PC)"},
                    value="regular_npc",
                    label="Archetype",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[150px]")
                sra2_tier_in = ui.select(
                    options={
                        0: "Standard (1 Act)",
                        1: "Init T1 (+1E/1-fight)",
                        2: "Init T2 (2 Act/narr)",
                        3: "Init T3 (2 Act, +2E)",
                    },
                    value=0,
                    label="Init Amp Tier",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[150px]")
                sra2_fs_in = ui.select(
                    options={"none": "None", "null": "Null", "low": "Low", "high": "High", "extreme": "Extreme"},
                    value="low",
                    label="Fighting Spirit",
                ).props("dense outlined options-dense").classes("w-32")
            with ui.row().classes("w-full gap-2 mt-1"):
                armor_in = ui.number("Armor", value=0, min=0, step=1).props("dense outlined").classes("w-20")
                phys_in = ui.input("Phys (DV > L/S/I)", value="3 / 6 / 9").props("dense outlined").classes("flex-1")
                ment_in = ui.input("Mental (DV > L/S/I)", value="3 / 6 / 9").props("dense outlined").classes("flex-1")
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
                if not shadowdark_mode:
                    role_in = ui.select(
                        options=dict(MONSTER_ROLE_OPTIONS),
                        value="standard",
                        label="Monster Role",
                    ).props("dense outlined options-dense").classes("flex-1")
                    heroic_lv_in = ui.number("Heroic Lv", value=0, min=0, max=20, step=1).props(
                        "dense outlined"
                    ).classes("w-24")
                    heroic_lv_in.bind_visibility_from(role_in, "value", backward=lambda v: v == "heroic")

        vuln_in = None if (draw_steel_mode or daggerheart_mode) else ui.input("Vulnerabilities", value="").props("dense outlined").classes("w-full mt-1")
        res_in = None if (draw_steel_mode or daggerheart_mode) else ui.input("Resistances", value="").props("dense outlined").classes("w-full mt-1")
        imm_in = None if daggerheart_mode else ui.input("Immunities", value="").props("dense outlined").classes("w-full mt-1")
        cimm_in = None if (draw_steel_mode or daggerheart_mode) else ui.input("Condition Immunities", value="").props("dense outlined").classes("w-full mt-1")

        parsed_meta: dict = {
            "light_count": 2,
            "serious_count": 1,
            "ds_extra": {},
            "dh_extra": {},
            "um5_body_md": None,
            "monster_role": "standard",
        }

        def _sync_preview(_=None):
            preset = preset_by_label.get(sel.value)
            if preset is None:
                return
            parsed = parse_combat_stats(preset.body_md, style)
            name_in.set_value(preset.name)
            if not new_grp_name_in.value:
                new_grp_name_in.set_value(preset.name)
            if mod_in is not None:
                mod_in.set_value(parsed.get("init_mod", 2 if sra2_mode else 0))
            if vuln_in is not None:
                vuln_in.set_value(parsed.get("vulnerabilities", ""))
            if res_in is not None:
                res_in.set_value(parsed.get("resistances", ""))
            if imm_in is not None:
                imm_in.set_value(parsed.get("immunities", ""))
            if cimm_in is not None:
                cimm_in.set_value(parsed.get("condition_immunities", ""))
            if daggerheart_mode:
                dh_m = dict(preset.extra_meta or {})
                parsed_meta["dh_extra"] = {**parsed, **dh_m}
                kind = str(dh_m.get("kind") or ("environment" if parsed.get("adv_type") == "environment" else "adversary"))
                if kind == "environment":
                    adv_t = "environment"
                    disp_in.set_value("neutral")
                else:
                    adv_t = str(dh_m.get("adv_type") or parsed.get("adv_type") or "standard").lower()
                    if adv_t not in {"minion", "social", "support", "horde", "ranged", "skulk", "standard", "leader", "bruiser", "solo", "environment"}:
                        adv_t = "standard"
                    disp_in.set_value("enemy")
                dh_type_in.set_value(adv_t)
                dh_tier_in.set_value(int(dh_m.get("tier") or parsed.get("tier") or 1))
                dh_diff_in.set_value(int(dh_m.get("difficulty") if dh_m.get("difficulty") is not None else parsed.get("difficulty", 11)))
                dh_maj_in.set_value(dh_m.get("major_threshold") if "major_threshold" in dh_m else parsed.get("major_threshold"))
                dh_sev_in.set_value(dh_m.get("severe_threshold") if "severe_threshold" in dh_m else parsed.get("severe_threshold"))
                dh_hp_in.set_value(0 if adv_t == "environment" else int(dh_m.get("hp_max") or parsed.get("hp_max") or 1))
                dh_stress_in.set_value(0 if adv_t == "environment" else int(dh_m.get("stress_max") if dh_m.get("stress_max") is not None else parsed.get("stress_max", 3)))
                dh_min_thr_in.set_value(int(dh_m.get("minion_threshold") or parsed.get("minion_threshold") or 3))
            elif draw_steel_mode:
                ds_m = dict(preset.extra_meta or {})
                parsed_meta["ds_extra"] = ds_m
                org = str(ds_m.get("organization") or parsed.get("organization") or "platoon").lower()
                if org not in {"minion", "horde", "platoon", "elite", "leader", "solo", "retainer", "terrain"}:
                    org = "platoon"
                ds_org_in.set_value(org)
                ds_lvl_in.set_value(int(ds_m.get("level") or parsed.get("level") or 1))
                ds_ev_in.set_value(int(ds_m.get("ev") if ds_m.get("ev") is not None else parsed.get("ev", 6)))
                ds_stam_in.set_value(int(ds_m.get("stamina") if ds_m.get("stamina") is not None else parsed.get("hp_max", 20)))
                ds_min_cnt_in.set_value(4)
                ds_role_in.set_value(str(ds_m.get("role") or ""))
                ds_spd_in.set_value(int(ds_m.get("speed") if ds_m.get("speed") is not None else parsed.get("speed", 5)))
                ds_stb_in.set_value(int(ds_m.get("stability") if ds_m.get("stability") is not None else parsed.get("stability", 0)))
                ds_fs_in.set_value(int(ds_m.get("free_strike") if ds_m.get("free_strike") is not None else parsed.get("free_strike", 2)))
                imm_in.set_value(str(ds_m.get("immunities") or parsed.get("immunities") or ""))
                ds_weak_in.set_value(str(ds_m.get("weaknesses") or parsed.get("weaknesses") or ""))
                if org == "retainer":
                    disp_in.set_value("friendly")
                else:
                    disp_in.set_value("enemy")
            elif sra2_mode:
                armor_in.set_value(parsed.get("armor", 0))
                phys = parsed.get("phys_thresholds") or [3, 6, 9]
                ment = parsed.get("mental_thresholds") or [3, 6, 9]
                phys_in.set_value(" / ".join(str(x) for x in phys))
                ment_in.set_value(" / ".join(str(x) for x in ment))
                parsed_meta["light_count"] = int(parsed.get("light_count", 2))
                parsed_meta["serious_count"] = int(parsed.get("serious_count", 1))
                parsed_meta["sra2_init_realm"] = str(parsed.get("init_realm") or "all")
                if sra2_arch_in is not None:
                    sra2_arch_in.set_value(str(parsed.get("archetype") or "regular_npc"))
                if sra2_tier_in is not None:
                    sra2_tier_in.set_value(int(parsed.get("init_tier", 0)))
                if sra2_fs_in is not None:
                    sra2_fs_in.set_value(str(parsed.get("fighting_spirit") or "low"))
            else:
                base_hp_v = int(parsed.get("hp_max", 10))
                base_ac_v = int(parsed.get("ac", 10))
                dr_in.set_value(parsed.get("dr", 0))
                detected_cr = normalize_cr(preset.challenge_rating) or normalize_cr(parsed.get("cr")) or ""
                base_vuln_v = parsed.get("vulnerabilities", "")
                base_res_v = parsed.get("resistances", "")
                base_imm_v = parsed.get("immunities", "")
                base_cimm_v = parsed.get("condition_immunities", "")
                extra_m = preset.extra_meta if isinstance(preset.extra_meta, dict) else {}
                detected_role = str(extra_m.get("monster_role") or parsed.get("monster_role") or "standard").lower()
                if detected_role not in MONSTER_ROLE_OPTIONS:
                    detected_role = "standard"

                parsed_meta["um5_body_md"] = None
                if five_e_mods_enabled and scaling_sel is not None:
                    m_ac = extra_m.get("minion_ac")
                    m_hp = extra_m.get("minion_hp")
                    new_scale_opts = _scaling_options(
                        int(m_ac) if m_ac is not None else None,
                        int(m_hp) if m_hp is not None else None,
                    )
                    if scaling_sel.options != new_scale_opts:
                        scaling_sel.options = new_scale_opts
                        scaling_sel.update()
                    # If user picked a UM5 stat block inside a non-UM5 encounter (on default source), include UM5 traits too
                    if (
                        templates_sel is not None
                        and (tpl_source_sel is None or tpl_source_sel.value == "__default__")
                        and preset.source_system == SheetStyle.UM5.value
                    ):
                        cur_sys_vals = list(systems_sel.value or []) if systems_sel is not None else [style.value]
                        cur_styles = [SheetStyle(v) for v in cur_sys_vals if v in {s.value for s in compat_styles}] or [style]
                        if SheetStyle.UM5 not in cur_styles:
                            cur_styles.append(SheetStyle.UM5)
                        refreshed_tpls = _template_options_for_filter("__default__", cur_styles, list(templates_sel.value or []))
                        if templates_sel.options != refreshed_tpls:
                            templates_sel.options = refreshed_tpls
                            templates_sel.set_visibility(bool(refreshed_tpls))
                            templates_sel.update()

                    chosen_traits = [
                        template_by_id[tid]
                        for tid in (templates_sel.value or [] if templates_sel is not None else [])
                        if tid in template_by_id
                    ]
                    s_mode = str(scaling_sel.value or "normal")
                    if s_mode != "normal" or chosen_traits:
                        applied = apply_monster_templates_and_scaling(
                            base_name=preset.name,
                            base_ac=base_ac_v,
                            base_hp=base_hp_v,
                            base_cr=detected_cr,
                            base_vulnerabilities=base_vuln_v,
                            base_resistances=base_res_v,
                            base_immunities=base_imm_v,
                            base_condition_immunities=base_cimm_v,
                            base_monster_role=detected_role,
                            base_body_md=preset.body_md,
                            selected_traits=chosen_traits,
                            scaling_mode=s_mode,
                            minion_ac=int(m_ac) if m_ac is not None else None,
                            minion_hp=int(m_hp) if m_hp is not None else None,
                        )
                        name_in.set_value(applied["name"])
                        base_hp_v = applied["hp_max"]
                        base_ac_v = applied["ac"]
                        detected_cr = normalize_cr(applied["cr"]) or detected_cr
                        detected_role = applied["monster_role"]
                        if vuln_in is not None:
                            vuln_in.set_value(applied["vulnerabilities"])
                        if res_in is not None:
                            res_in.set_value(applied["resistances"])
                        if imm_in is not None:
                            imm_in.set_value(applied["immunities"])
                        if cimm_in is not None:
                            cimm_in.set_value(applied["condition_immunities"])
                        parsed_meta["um5_body_md"] = applied["body_md"]

                hp_in.set_value(base_hp_v)
                ac_in.set_value(base_ac_v)
                if shadowdark_mode and lv_in is not None:
                    sd_lv = parsed.get("level")
                    if sd_lv is None and preset.challenge_rating:
                        raw_lv = preset.challenge_rating.upper().replace("LV", "").strip(" :.")
                        if raw_lv.isdigit():
                            sd_lv = max(0, min(20, int(raw_lv)))
                    lv_in.set_value(sd_lv)
                elif cr_in is not None:
                    cr_in.set_value(detected_cr or "")
                parsed_meta["monster_role"] = detected_role
                if role_in is not None:
                    role_in.set_value(detected_role)
                if heroic_lv_in is not None:
                    heroic_lv_in.set_value(0)

        def _apply_source_filter(_=None):
            want = source_filter.value
            want_tier = tier_filter.value if tier_filter is not None else "All"
            want_book = book_sel.value if book_sel is not None else "__all__"
            if daggerheart_mode and want in {"Adversary", "Environment"}:
                filtered = [
                    lbl for lbl, p in preset_by_label.items()
                    if p.source_group == "Library" and p.ally_type == want
                ]
            elif draw_steel_mode and want in {"Monster", "Dynamic Terrain"}:
                filtered = [
                    lbl for lbl, p in preset_by_label.items()
                    if p.source_group == "Library" and p.ally_type == want
                ]
            else:
                filtered = [
                    lbl for lbl, p in preset_by_label.items()
                    if want == "All" or p.source_group == want
                ]
            if want_book and want_book != "__all__":
                filtered = [
                    lbl for lbl in filtered
                    if preset_by_label[lbl].source_group == "Creature Catalog"
                    or preset_by_label[lbl].source_book == want_book
                ]
            if daggerheart_mode and want_tier != "All":
                t_int = int(want_tier)
                filtered = [
                    lbl for lbl in filtered
                    if (preset_by_label[lbl].extra_meta or {}).get("tier") == t_int
                ]
            sel.options = filtered
            sel.value = filtered[0] if filtered else None
            sel.update()
            _sync_preview()

        if systems_sel is not None:
            async def _on_systems_change(_=None):
                chosen_vals = list(systems_sel.value or [])
                if not chosen_vals:
                    chosen_styles = [style]
                else:
                    chosen_styles = [SheetStyle(v) for v in chosen_vals if v in {s.value for s in compat_styles}]
                    if not chosen_styles:
                        chosen_styles = [style]
                async with service_session() as session:
                    new_presets = await list_ally_presets(
                        session, style, user, include_styles=chosen_styles
                    )
                _rebuild_preset_map(new_presets)
                if book_sel is not None:
                    new_books = _book_options()
                    book_sel.options = new_books
                    if book_sel.value not in new_books:
                        book_sel.value = "__all__"
                    book_sel.update()
                if templates_sel is not None:
                    tpl_src = str(tpl_source_sel.value or "__default__") if tpl_source_sel is not None else "__default__"
                    new_tpls = _template_options_for_filter(tpl_src, chosen_styles, list(templates_sel.value or []))
                    templates_sel.options = new_tpls
                    templates_sel.set_visibility(bool(new_tpls))
                    templates_sel.update()
                _apply_source_filter()

            systems_sel.on_value_change(_on_systems_change)

        source_filter.on_value_change(_apply_source_filter)
        if book_sel is not None:
            book_sel.on_value_change(_apply_source_filter)
        if tier_filter is not None:
            tier_filter.on_value_change(_apply_source_filter)
        if tpl_source_sel is not None and templates_sel is not None:
            def _on_tpl_source_change(_=None):
                cur_sys_vals = list(systems_sel.value or []) if systems_sel is not None else [style.value]
                cur_styles = [SheetStyle(v) for v in cur_sys_vals if v in {s.value for s in compat_styles}] or [style]
                new_tpls = _template_options_for_filter(
                    str(tpl_source_sel.value or "__default__"),
                    cur_styles,
                    list(templates_sel.value or []),
                )
                templates_sel.options = new_tpls
                templates_sel.set_visibility(bool(new_tpls))
                templates_sel.update()

            tpl_source_sel.on_value_change(_on_tpl_source_change)

        sel.on_value_change(_sync_preview)
        if scaling_sel is not None:
            scaling_sel.on_value_change(_sync_preview)
        if templates_sel is not None:
            templates_sel.on_value_change(_sync_preview)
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
            init_mod_val = int(mod_in.value or 0) if mod_in is not None else 0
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
                if daggerheart_mode:
                    dh_m = dict(parsed_meta.get("dh_extra") or {})
                    adv_t = str(dh_type_in.value or "standard")
                    m_cnt = max(1, min(24, int(dh_min_cnt_in.value or 4))) if adv_t == "minion" else 1
                    hp_max_v = m_cnt if adv_t == "minion" else (0 if adv_t == "environment" else max(1, int(dh_hp_in.value or 5)))
                    diff_v = max(0, min(40, int(dh_diff_in.value or 11)))
                    maj_v = int(dh_maj_in.value) if dh_maj_in.value not in (None, "") else None
                    sev_v = int(dh_sev_in.value) if dh_sev_in.value not in (None, "") else None
                    c_obj = Combatant(
                        id=str(uuid.uuid4()),
                        name=(f"{nm} (×{m_cnt})" if adv_t == "minion" and f"×{m_cnt}" not in nm else nm)[:100],
                        disposition=disp_in.value or ("neutral" if adv_t == "environment" else "enemy"),
                        keep=bool(keep_in.value),
                        visible=not bool(hidden_in.value),
                        source_kind=src_kind,  # type: ignore[arg-type]
                        source_id=src_id,
                        stat_block_md=parsed_meta.get("um5_body_md") or preset.body_md,
                        group_id=chosen_gid,
                        hp_max=hp_max_v,
                        hp_current=hp_max_v,
                        ac=diff_v,
                        dh=DaggerheartCombatantState(
                            adv_type=adv_t,  # type: ignore[arg-type]
                            tier=max(1, min(4, int(dh_tier_in.value or 1))),
                            difficulty=diff_v,
                            difficulty_label=str(dh_m.get("difficulty_label") or "")[:40],
                            major_threshold=maj_v,
                            severe_threshold=sev_v,
                            hp_marked=0,
                            stress_marked=0,
                            stress_max=0 if adv_t == "environment" else max(0, min(99, int(dh_stress_in.value or 0))),
                            atk_mod=str(dh_m.get("atk_mod") or "+0")[:16],
                            weapon_name=str(dh_m.get("weapon_name") or "")[:80],
                            weapon_range=str(dh_m.get("weapon_range") or "")[:40],
                            weapon_damage=str(dh_m.get("weapon_damage") or "")[:60],
                            experiences=str(dh_m.get("experiences") or "")[:240],
                            motives=str(dh_m.get("motives") or "")[:300],
                            minion_count=m_cnt,
                            minion_alive=m_cnt,
                            minion_threshold=max(0, min(50, int(dh_min_thr_in.value or 3))) if adv_t == "minion" else 0,
                            horde_reduced_damage=str(dh_m.get("horde_reduced_damage") or "")[:60],
                            relentless_max=max(1, min(6, int(dh_m.get("relentless_max") or 1))),
                            is_slow=bool(dh_m.get("is_slow", False)),
                            has_evolution=bool(dh_m.get("has_evolution", False)),
                            pool_name=str(dh_m.get("pool_name") or "")[:80],
                            env_type=str(dh_m.get("env_type") or "")[:40],
                            impulses=str(dh_m.get("impulses") or "")[:300],
                            fear_features=list(dh_m.get("fear_features") or [])[:16],
                        ),
                    )
                elif draw_steel_mode:
                    ds_m = dict(parsed_meta.get("ds_extra") or {})
                    org = str(ds_org_in.value or "platoon")
                    m_cnt = max(1, min(16, int(ds_min_cnt_in.value or 4))) if org == "minion" else 1
                    stam_val = max(0, int(ds_stam_in.value or 0))
                    pool_max = (stam_val * m_cnt) if org == "minion" else stam_val
                    ev_in_val = max(0, int(ds_ev_in.value or 0))
                    ev_per_four = ds_m.get("ev_per_four") if org == "minion" else None
                    if org == "minion" and ev_per_four is not None and ev_in_val == int(ev_per_four):
                        squad_ev = max(1, int(round(int(ev_per_four) * m_cnt / 4)))
                    else:
                        squad_ev = ev_in_val
                    c_obj = Combatant(
                        id=str(uuid.uuid4()),
                        name=(f"{nm} (×{m_cnt})" if org == "minion" and f"×{m_cnt}" not in nm else nm)[:100],
                        disposition=disp_in.value or "enemy",
                        keep=bool(keep_in.value),
                        visible=not bool(hidden_in.value),
                        source_kind=src_kind,  # type: ignore[arg-type]
                        source_id=src_id,
                        stat_block_md=parsed_meta.get("um5_body_md") or preset.body_md,
                        group_id=chosen_gid,
                        hp_max=pool_max,
                        hp_current=pool_max,
                        level=max(1, min(10, int(ds_lvl_in.value or 1))),
                        immunities=(imm_in.value or "").strip()[:500],
                        ds=DrawSteelCombatantState(
                            organization=org,  # type: ignore[arg-type]
                            role=(ds_role_in.value or "").strip()[:60],
                            ev=squad_ev,
                            ev_per_four=int(ev_per_four) if ev_per_four is not None else (ev_in_val if org == "minion" else None),
                            minion_count=m_cnt,
                            minion_stamina_each=max(1, stam_val) if org == "minion" else 5,
                            with_captain=str(ds_m.get("with_captain") or "")[:200],
                            speed=max(0, int(ds_spd_in.value or 5)),
                            stability=int(ds_stb_in.value or 0),
                            size=str(ds_m.get("size") or "1M")[:16],
                            free_strike=max(0, int(ds_fs_in.value or 0)),
                            weaknesses=(ds_weak_in.value or "").strip()[:300],
                            monster_family=str(ds_m.get("monster_family") or "")[:80],
                            turns_per_round=2 if org == "solo" else 1,
                        ),
                    )
                elif sra2_mode:
                    l_cnt = max(1, min(6, parsed_meta["light_count"]))
                    s_cnt = max(1, min(4, parsed_meta["serious_count"]))
                    arch_v = str(sra2_arch_in.value or "regular_npc") if sra2_arch_in is not None else "regular_npc"
                    init_t = max(0, min(3, int(sra2_tier_in.value or 0))) if sra2_tier_in is not None else 0
                    init_r = str(parsed_meta.get("sra2_init_realm") or "all")
                    fs_v = str(sra2_fs_in.value or "none") if sra2_fs_in is not None else "none"
                    default_edge = 3 if arch_v in ("pc", "prime_npc") else 0
                    c_obj = Combatant(
                        id=str(uuid.uuid4()),
                        name=nm[:100],
                        disposition=disp_in.value or "enemy",
                        keep=bool(keep_in.value),
                        visible=not bool(hidden_in.value),
                        source_kind=src_kind,  # type: ignore[arg-type]
                        source_id=src_id,
                        stat_block_md=parsed_meta.get("um5_body_md") or preset.body_md,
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
                            archetype=arch_v,  # type: ignore[arg-type]
                            init_tier=init_t,
                            init_realm=init_r if init_r in ("all", "physical", "astral", "vr") else "all",  # type: ignore[arg-type]
                            edge_current=default_edge,
                            edge_base=default_edge,
                            fighting_spirit=fs_v,  # type: ignore[arg-type]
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
                    role_val = (
                        (role_in.value or "standard")
                        if role_in is not None
                        else str(parsed_meta.get("monster_role") or "standard")
                    )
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
                        stat_block_md=parsed_meta.get("um5_body_md") or preset.body_md,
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
                    if is_daggerheart_style(ch.style):
                        c_obj = Combatant(
                            id=str(uuid.uuid4()),
                            name=stats["name"][:100],
                            disposition="friendly",
                            keep=True,
                            visible=True,
                            source_kind="character",
                            source_id=ch.id,
                            level=stats.get("level", 1),
                            hp_max=int(stats.get("hp_max", 6)),
                            hp_current=int(stats.get("hp_current", 6)),
                            ac=int(stats.get("ac", 10)),
                            dh=DaggerheartCombatantState(
                                adv_type="hero",
                                tier=int(stats.get("tier", 1)),
                                difficulty=int(stats.get("difficulty", 10)),
                                major_threshold=stats.get("major_threshold"),
                                severe_threshold=stats.get("severe_threshold"),
                                hp_marked=int(stats.get("hp_marked", 0)),
                                stress_marked=int(stats.get("stress_marked", 0)),
                                stress_max=int(stats.get("stress_max", 6)),
                                armor_score=int(stats.get("armor_score", 0)),
                                armor_slots_marked=int(stats.get("armor_slots_marked", 0)),
                                hope_current=int(stats.get("hope_current", 2)),
                                hope_max=int(stats.get("hope_max", 6)),
                            ),
                        )
                    elif is_draw_steel_style(ch.style):
                        c_obj = Combatant(
                            id=str(uuid.uuid4()),
                            name=stats["name"][:100],
                            disposition="friendly",
                            keep=True,
                            visible=True,
                            source_kind="character",
                            source_id=ch.id,
                            level=stats.get("level", 1),
                            hp_max=int(stats.get("hp_max", 21)),
                            hp_current=int(stats.get("hp_current", 21)),
                            hp_temp=int(stats.get("hp_temp", 0)),
                            immunities=str(stats.get("immunities") or "")[:500],
                            ds=DrawSteelCombatantState(
                                organization="hero",
                                speed=int(stats.get("speed", 5)),
                                stability=int(stats.get("stability", 0)),
                                size=str(stats.get("size") or "1M")[:16],
                                weaknesses=str(stats.get("weaknesses") or "")[:300],
                                recoveries_current=int(stats.get("recoveries_current", 0)),
                                recoveries_max=int(stats.get("recoveries_max", 0)),
                                victories=int(stats.get("victories", 0)),
                                heroic_resource_name=str(stats.get("heroic_resource_name") or "")[:40],
                                heroic_resource_current=int(stats.get("heroic_resource_current", 0)),
                            ),
                        )
                    elif is_sra2_style(ch.style):
                        init_r = str(stats.get("init_realm") or "all")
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
                                archetype="pc",
                                edge_current=int(stats.get("edge_current", 3)),
                                edge_base=int(stats.get("edge_base", 3)),
                                init_tier=max(0, min(3, int(stats.get("init_tier", 0)))),
                                init_realm=init_r if init_r in ("all", "physical", "astral", "vr") else "all",  # type: ignore[arg-type]
                                light_wound_disadv=bool(stats.get("light_wound_disadv", False)),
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
