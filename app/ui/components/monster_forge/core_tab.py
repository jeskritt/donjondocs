"""
AI Helper Docstring
Purpose: Left-pane `Core & Dials` tab for the 5e Monster Forge. Covers creature identity (Name, Size, Type + 1-click Apply Type Template, Subtype, Alignment, Habitat, Combat Difficulty Role), Tactical Role selection with live stat trade-offs, Forge of Foes Difficulty Dials (HP %, DPR %, AC/Atk/DC offsets, Multiattack count, auto-scale locks), 5e Equipment Armor & Shield picker (`GlobalArmor`), and Movement Speeds.
Interactions:
- `app.services.monster_forge_engine`: `recalculate_blueprint`, `apply_tactical_role`, `apply_creature_type_template`, `equip_catalog_armor`, `clear_equipped_armor`, `get_cr_benchmark`.
- `app.services.monster_forge_library`: `FORGE_CATALOG_SYSTEM_OPTIONS`, `list_forge_armor`.
- `app.ui.pages.monster_forge`: supplies `forge_state` and `on_change` callback.
"""

from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from app.schemas.char_sheet_global import CREATURE_SIZES, CREATURE_TYPES
from app.schemas.monster_forge import MonsterBlueprint
from app.services.combat_difficulty import MONSTER_ROLE_OPTIONS
from app.services.monster_forge_data import ALIGNMENTS, CREATURE_TYPE_TEMPLATES, TACTICAL_ROLE_SPECS
from app.services.monster_forge_engine import (
    apply_creature_type_template,
    apply_tactical_role,
    clear_equipped_armor,
    equip_catalog_armor,
    get_cr_benchmark,
    recalculate_blueprint,
)
from app.services.monster_forge_library import (
    FANTASY_5E_KEY,
    FORGE_CATALOG_SYSTEM_OPTIONS,
    list_forge_armor,
)
from app.services.session import service_session
from app.ui.theme import notify_success
from app.user_context import UserContext


def build_core_tab(
    forge_state: dict[str, Any],
    user: UserContext,
    on_change: Callable[[], None],
) -> Callable[[], None]:
    """Mount the Core & Dials tab and return a refresh hook."""
    armor_state: dict[str, Any] = {
        "system_key": FANTASY_5E_KEY,
        "loaded_key": None,
        "rows": [],
        "search": "",
        "open": False,
    }

    async def _ensure_armor_loaded(system_key: str | None = None) -> None:
        key = system_key or armor_state["system_key"]
        armor_state["system_key"] = key
        if armor_state["loaded_key"] == key and armor_state["rows"]:
            return
        async with service_session() as session:
            armor_state["rows"] = await list_forge_armor(session, key, user)
        armor_state["loaded_key"] = key
        _armor_list.refresh()

    @ui.refreshable
    def _core_body() -> None:
        bp: MonsterBlueprint = forge_state["bp"]
        bm = get_cr_benchmark(bp.cr)

        # --- Identity Card ---
        type_guidance = CREATURE_TYPE_TEMPLATES.get(bp.creature_type, {}).get("guidance", "")
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between gap-2 mb-2"):
                with ui.row().classes("items-center gap-1.5"):
                    ui.label("Identity & Classification").classes("text-xs font-bold uppercase tracking-wider text-indigo-300")
                    if type_guidance:
                        ui.icon("help_outline", size="14px").classes("text-slate-500 cursor-help").tooltip(
                            f"Forge of Foes {bp.creature_type} tendencies: {type_guidance}"
                        )
            with ui.row().classes("w-full gap-2 flex-wrap"):
                ui.input(
                    "Name",
                    value=bp.name,
                    on_change=lambda e: (setattr(bp, "name", str(e.value or "")), on_change()),
                ).props("dense outlined dark debounce=150").classes("flex-1 min-w-[200px]")

                ui.select(
                    options=list(CREATURE_SIZES),
                    value=bp.size if bp.size in CREATURE_SIZES else "Medium",
                    label="Size",
                    on_change=lambda e: (setattr(bp, "size", str(e.value or "Medium")), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                ).props("dense outlined dark options-dense").classes("w-36")

                ui.select(
                    options=list(CREATURE_TYPES),
                    value=bp.creature_type if bp.creature_type in CREATURE_TYPES else "Humanoid",
                    label="Creature Type",
                    with_input=True,
                    on_change=lambda e: (setattr(bp, "creature_type", str(e.value or "Humanoid")), on_change(), forge_state["refresh_all"]()),
                ).props("dense outlined dark options-dense").classes("w-44")

                if bp.creature_type in CREATURE_TYPE_TEMPLATES:
                    def _apply_type_tpl():
                        apply_creature_type_template(bp, bp.creature_type)
                        notify_success(f"Applied {bp.creature_type} senses, languages, defenses & saves")
                        on_change()
                        forge_state["refresh_all"]()

                    ui.button(
                        "Apply Type Template",
                        icon="auto_awesome",
                        on_click=_apply_type_tpl,
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-amber-300 border-amber-400/50 self-center").tooltip(
                        f"Merge Forge of Foes {bp.creature_type} senses, languages, resistances/immunities & saves"
                        + (f" — {type_guidance}" if type_guidance else "")
                    )

            with ui.row().classes("w-full gap-2 flex-wrap mt-2"):
                ui.input(
                    "Subtype / Tag",
                    value=bp.subtype_tag,
                    placeholder="e.g. goblinoid, demon, shapechanger",
                    on_change=lambda e: (setattr(bp, "subtype_tag", str(e.value or "")), on_change()),
                ).props("dense outlined dark debounce=150").classes("flex-1 min-w-[160px]")

                ui.select(
                    options=list(ALIGNMENTS),
                    value=bp.alignment if bp.alignment in ALIGNMENTS else "any alignment",
                    label="Alignment",
                    new_value_mode="add-unique",
                    with_input=True,
                    on_change=lambda e: (setattr(bp, "alignment", str(e.value or "")), on_change()),
                ).props("dense outlined dark options-dense").classes("w-48")

                ui.select(
                    options=dict(MONSTER_ROLE_OPTIONS),
                    value=bp.monster_role if bp.monster_role in MONSTER_ROLE_OPTIONS else "standard",
                    label="Encounter Role (Minion / Elite)",
                    on_change=lambda e: (
                        setattr(bp, "monster_role", str(e.value or "standard")),
                        recalculate_blueprint(bp),
                        on_change(),
                        forge_state["refresh_all"](),
                    ),
                ).props("dense outlined dark options-dense").classes("flex-1 min-w-[190px]").tooltip(
                    "Carried into Creature Catalog & Combat Difficulty Calculators (1-HP, UM5, MCDM Minion, A5e Horde/Elite)"
                )

            with ui.row().classes("w-full gap-2 flex-wrap mt-2 items-center"):
                ui.input(
                    "Habitat",
                    value=bp.habitat,
                    placeholder="Any, Underdark, Forest, Coastal…",
                    on_change=lambda e: (setattr(bp, "habitat", str(e.value or "Any")), on_change()),
                ).props("dense outlined dark debounce=150").classes("flex-1 min-w-[180px]")

                ui.checkbox(
                    "Public in Creature Catalog",
                    value=bp.is_public,
                    on_change=lambda e: (setattr(bp, "is_public", bool(e.value)), on_change()),
                ).props("dense dark").classes("text-xs text-slate-300")

        # --- Forge of Foes Tactical Role ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label("Forge of Foes Tactical Role").classes("text-xs font-bold uppercase tracking-wider text-amber-300")
                cur_role = TACTICAL_ROLE_SPECS[bp.tactical_role]
                ui.label(cur_role.short_summary).classes("text-xs text-slate-400")
            with ui.row().classes("w-full gap-1.5 flex-wrap"):
                for r_key, spec in TACTICAL_ROLE_SPECS.items():
                    active = bp.tactical_role == r_key
                    ui.button(
                        spec.label,
                        on_click=lambda rk=r_key: (
                            apply_tactical_role(bp, rk),
                            on_change(),
                            forge_state["refresh_all"](),
                        ),
                        color=None,
                    ).props(("unelevated" if active else "outline") + " dense no-caps size=sm").classes(
                        "bg-amber-600 text-white font-semibold px-2.5"
                        if active
                        else "text-slate-300 border-slate-700 hover:border-amber-400/60 px-2.5"
                    ).tooltip(spec.short_summary)

        # --- Forge of Foes Difficulty Dials & Auto-Scale ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between mb-2 flex-wrap gap-2"):
                with ui.row().classes("items-center gap-1.5"):
                    ui.label("Difficulty Dials & CR Auto-Scaling").classes("text-xs font-bold uppercase tracking-wider text-emerald-300")
                    ui.icon("help_outline", size="14px").classes("text-slate-500 cursor-help").tooltip(
                        "Rule of thumb: halve or double HP (50%–200%) for weaker or tougher variants, or slide mid-fight to tune combat pacing."
                    )
                ui.label(f"CR {bm.cr} Baseline: AC/DC {bm.ac_dc} · HP {bm.hp} ({bm.hp_low}–{bm.hp_high}) · Atk +{bm.proficient_bonus} · DPR {bm.dpr} ({bm.attacks} atk)").classes(
                    "text-[11px] text-slate-400"
                )

            with ui.row().classes("w-full gap-4 flex-wrap items-center mb-2"):
                ui.checkbox(
                    "Auto AC", value=bp.auto_scale_ac,
                    on_change=lambda e: (setattr(bp, "auto_scale_ac", bool(e.value)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                ).props("dense dark").tooltip("Automatically adjust AC when CR or Tactical Role changes")
                ui.checkbox(
                    "Auto HP", value=bp.auto_scale_hp,
                    on_change=lambda e: (setattr(bp, "auto_scale_hp", bool(e.value)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                ).props("dense dark").tooltip("Automatically adjust HP and Hit Dice when CR or Tactical Role changes")
                ui.checkbox(
                    "Auto Attacks", value=bp.auto_scale_attacks,
                    on_change=lambda e: (setattr(bp, "auto_scale_attacks", bool(e.value)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                ).props("dense dark").tooltip("Sync attack bonus to Forge of Foes Proficient Ability Bonus")
                ui.checkbox(
                    "Auto Saves", value=bp.auto_scale_saves,
                    on_change=lambda e: (setattr(bp, "auto_scale_saves", bool(e.value)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                ).props("dense dark").tooltip("Use Forge of Foes Proficient Ability Bonus & role saves")
                ui.checkbox(
                    "Auto Abilities", value=bp.auto_scale_abilities,
                    on_change=lambda e: (
                        setattr(bp, "auto_scale_abilities", bool(e.value)),
                        recalculate_blueprint(bp, rescale_abilities=bool(e.value)),
                        on_change(),
                        forge_state["refresh_all"](),
                    ),
                ).props("dense dark").tooltip("Reshape STR–CHA automatically when changing Tactical Role or CR (turns off automatically if you hand-edit a score)")

            with ui.grid(columns=2).classes("w-full gap-3"):
                # HP Dial
                with ui.column().classes("gap-1"):
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(f"Hit Point Dial: {bp.hp_dial_pct}%").classes("text-xs text-slate-300 font-medium")
                        ui.label(f"{bp.hp} HP ({bp.hp_formula})").classes("text-xs text-emerald-300 font-mono")
                    ui.slider(
                        min=50, max=200, step=5, value=bp.hp_dial_pct,
                        on_change=lambda e: (setattr(bp, "hp_dial_pct", int(e.value or 100)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                    ).props("dense color=green-4")

                # Damage Dial
                with ui.column().classes("gap-1"):
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.label(f"Damage Dial: {bp.dmg_dial_pct}%").classes("text-xs text-slate-300 font-medium")
                        ui.label(f"Target {int(round(bm.dpr * bp.dmg_dial_pct / 100))} DPR").classes("text-xs text-amber-300 font-mono")
                    ui.slider(
                        min=50, max=200, step=5, value=bp.dmg_dial_pct,
                        on_change=lambda e: (setattr(bp, "dmg_dial_pct", int(e.value or 100)), recalculate_blueprint(bp), on_change(), forge_state["refresh_all"]()),
                    ).props("dense color=amber")

            with ui.row().classes("w-full gap-2 flex-wrap mt-2 items-center"):
                ui.number(
                    "AC Offset", value=bp.ac_offset, min=-6, max=8, step=1,
                    on_change=lambda e: (setattr(bp, "ac_offset", int(e.value or 0)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                ).props("dense outlined dark").classes("w-24")
                ui.number(
                    "Atk Offset", value=bp.atk_offset, min=-6, max=8, step=1,
                    on_change=lambda e: (setattr(bp, "atk_offset", int(e.value or 0)), recalculate_blueprint(bp), on_change(), forge_state["refresh_all"]()),
                ).props("dense outlined dark").classes("w-24")
                ui.number(
                    "DC Offset", value=bp.dc_offset, min=-6, max=8, step=1,
                    on_change=lambda e: (setattr(bp, "dc_offset", int(e.value or 0)), recalculate_blueprint(bp), on_change(), forge_state["refresh_all"]()),
                ).props("dense outlined dark").classes("w-24")
                ui.select(
                    options={0: f"Auto ({bm.attacks})", 1: "1 atk (Single)", 2: "2 atk", 3: "3 atk", 4: "4 atk", 5: "5 atk", 6: "6 atk"},
                    value=bp.num_attacks_override or 0,
                    label="Attacks / Round",
                    on_change=lambda e: (
                        setattr(bp, "num_attacks_override", None if not int(e.value or 0) else int(e.value)),
                        recalculate_blueprint(bp),
                        on_change(),
                        forge_state["refresh_all"](),
                    ),
                ).props("dense outlined dark options-dense").classes("w-36").tooltip(
                    "Synced with Attacks & Gear → Multiattack. Pick 1 atk to remove Multiattack and consolidate DPR into one big attack."
                )

                if not bp.auto_scale_ac:
                    ui.number(
                        "Manual AC", value=bp.ac, min=1, max=35, step=1,
                        on_change=lambda e: (setattr(bp, "ac", max(1, int(e.value or 10))), on_change()),
                    ).props("dense outlined dark").classes("w-24")
                if not bp.auto_scale_hp:
                    ui.number(
                        "Manual HP", value=bp.hp, min=1, max=5000, step=1,
                        on_change=lambda e: (setattr(bp, "hp", max(1, int(e.value or 10))), on_change()),
                    ).props("dense outlined dark").classes("w-28")

        # --- Armor & Equipment AC ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                ui.label("Armor & Protection").classes("text-xs font-bold uppercase tracking-wider text-cyan-300")
                with ui.row().classes("items-center gap-2"):
                    if bp.equipped_armor_name:
                        ui.badge(f"Equipped: {bp.equipped_armor_name} (AC {bp.ac})", color="cyan-4").props("outline")
                        ui.button(
                            "Clear Armor",
                            icon="close",
                            on_click=lambda: (clear_equipped_armor(bp), on_change(), _core_body.refresh()),
                            color=None,
                        ).props("flat dense no-caps size=sm").classes("text-rose-300")
                    ui.checkbox(
                        "Shield (+2 AC)",
                        value=bp.has_shield,
                        on_change=lambda e: (setattr(bp, "has_shield", bool(e.value)), recalculate_blueprint(bp), on_change(), _core_body.refresh()),
                    ).props("dense dark").classes("text-xs")

            with ui.row().classes("w-full gap-2 items-center flex-wrap"):
                ui.input(
                    "AC Source Label",
                    value=bp.ac_source,
                    placeholder="natural armor, chain mail, mage armor…",
                    on_change=lambda e: (setattr(bp, "ac_source", str(e.value or "")), on_change()),
                ).props("dense outlined dark debounce=150").classes("flex-1 min-w-[180px]")

                async def _toggle_armor_picker():
                    armor_state["open"] = not armor_state["open"]
                    armor_drawer.set_visibility(armor_state["open"])
                    if armor_state["open"]:
                        await _ensure_armor_loaded()

                ui.button(
                    "Equip from Armor Catalog…",
                    icon="shield",
                    on_click=_toggle_armor_picker,
                    color=None,
                ).props("outline dense no-caps size=sm").classes("text-cyan-300 border-cyan-400/50")

        # --- Movement Speeds ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            ui.label("Movement Speeds (ft.)").classes("text-xs font-bold uppercase tracking-wider text-indigo-300 mb-2")
            with ui.row().classes("w-full gap-2 flex-wrap items-center"):
                for lbl, attr in (("Walk", "walk"), ("Fly", "fly"), ("Swim", "swim"), ("Climb", "climb"), ("Burrow", "burrow")):
                    ui.number(
                        lbl,
                        value=getattr(bp.speeds, attr),
                        min=0, max=300, step=5,
                        on_change=lambda e, a=attr: (setattr(bp.speeds, a, max(0, int(e.value or 0))), on_change()),
                    ).props("dense outlined dark").classes("w-24")
                ui.checkbox(
                    "Hover",
                    value=bp.speeds.hover,
                    on_change=lambda e: (setattr(bp.speeds, "hover", bool(e.value)), on_change()),
                ).props("dense dark").classes("text-xs")

    _core_body()

    # Collapsible Armor Catalog Picker (outside `_core_body` so search input keeps focus)
    armor_drawer = ui.card().classes("w-full p-3 bg-[#141422] border border-cyan-500/40 mt-2")
    armor_drawer.set_visibility(False)
    with armor_drawer:
        with ui.row().classes("w-full items-center gap-2 flex-wrap mb-2"):
            ui.select(
                options=FORGE_CATALOG_SYSTEM_OPTIONS,
                value=armor_state["system_key"],
                label="Armor Catalog System",
                on_change=lambda e: _ensure_armor_loaded(str(e.value or FANTASY_5E_KEY)),
            ).props("dense outlined dark options-dense").classes("min-w-[230px]")
            ui.input(
                placeholder="Search armor or shield…",
                on_change=lambda e: (armor_state.__setitem__("search", str(e.value or "")), _armor_list.refresh()),
            ).props("dense outlined dark clearable debounce=200").classes("flex-1 min-w-[160px]")

        @ui.refreshable
        def _armor_list() -> None:
            q = (armor_state["search"] or "").strip().lower()
            rows = [r for r in armor_state["rows"] if not q or q in r["name"].lower() or q in r["type"].lower()]
            if not rows:
                ui.label("No armor entries match.").classes("text-xs text-slate-400 italic py-2")
                return
            with ui.column().classes("w-full gap-1 max-h-56 overflow-y-auto pr-1"):
                for arm in rows[:40]:
                    with ui.row().classes("w-full items-center justify-between px-2 py-1 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                        with ui.row().classes("items-center gap-2 flex-wrap"):
                            ui.label(arm["name"]).classes("text-xs font-semibold text-white")
                            ui.badge(f"AC {arm['armor_class'] or arm['base_ac'] or '?'}", color="cyan-4").props("outline")
                            if arm["type"]:
                                ui.label(arm["type"]).classes("text-[11px] text-slate-400")
                            ui.label(arm["source_short"]).classes("text-[10px] text-slate-500")
                        ui.button(
                            "Equip",
                            on_click=lambda a=arm: (
                                equip_catalog_armor(forge_state["bp"], a),
                                notify_success(f"Equipped {a['name']}"),
                                on_change(),
                                _core_body.refresh(),
                            ),
                            color=None,
                        ).props("unelevated dense no-caps size=xs").classes("bg-cyan-700 text-white px-2")

        _armor_list()

    return _core_body.refresh
