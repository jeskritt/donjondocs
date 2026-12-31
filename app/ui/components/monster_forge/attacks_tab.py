"""
AI Helper Docstring
Purpose: Left-pane `Attacks & Gear` tab for the 5e Monster Forge. Manages the creature's melee, ranged, and spell attacks with live CR scaling modes (`FoF Dice`, `FoF +Elemental`, `Raw Weapon`, `Custom`), Multiattack auto-generation/override, and an integrated cross-system 5e Equipment Weapon Catalog picker (`GlobalWeapon`) allowing GMs to pull real weapons onto NPCs/humanoids and optionally auto-tweak them for CR.
Interactions:
- `app.services.monster_forge_engine`: `resolve_attack_stats`, `weapon_row_to_attack`, `effective_num_attacks`, `fmt_signed`.
- `app.services.monster_forge_library`: `FORGE_CATALOG_SYSTEM_OPTIONS`, `list_forge_weapons`.
"""

from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from app.schemas.monster_forge import MonsterAttack, MonsterBlueprint
from app.services.monster_forge_data import DAMAGE_TYPES, ELEMENTAL_DAMAGE_TYPES
from app.services.monster_forge_engine import (
    effective_num_attacks,
    effective_target_dpr,
    fmt_signed,
    get_cr_benchmark,
    recalculate_blueprint,
    resolve_attack_stats,
    weapon_row_to_attack,
)
from app.services.monster_forge_library import (
    FANTASY_5E_KEY,
    FORGE_CATALOG_SYSTEM_OPTIONS,
    list_forge_weapons,
)
from app.services.session import service_session
from app.ui.theme import notify_success
from app.user_context import UserContext

_KIND_OPTIONS = {
    "melee_weapon": "Melee Weapon",
    "ranged_weapon": "Ranged Weapon",
    "melee_or_ranged": "Melee / Thrown",
    "melee_spell": "Melee Spell",
    "ranged_spell": "Ranged Spell",
}

_SCALING_OPTIONS = {
    "fof_dice": "FoF Scale Dice to CR",
    "fof_bonus_elemental": "FoF + Elemental Dmg",
    "raw_weapon": "Raw Weapon Dice",
    "custom": "Custom Manual",
}

_ABILITY_OPTIONS = {
    "fof": "FoF CR Bonus",
    "str": "STR",
    "dex": "DEX",
    "int": "INT",
    "wis": "WIS",
    "cha": "CHA",
}


def build_attacks_tab(
    forge_state: dict[str, Any],
    user: UserContext,
    on_change: Callable[[], None],
) -> tuple[Callable[[], None], Callable[[], Any]]:
    """Mount the Attacks & Gear tab; returns `(refresh_fn, ensure_weapons_loaded_fn)`."""
    w_state: dict[str, Any] = {
        "system_key": FANTASY_5E_KEY,
        "loaded_key": None,
        "rows": [],
        "search": "",
        "type_filter": "__all__",
        "pull_mode": "fof_dice",
        "loading": False,
    }

    async def _load_weapons(system_key: str | None = None) -> None:
        key = system_key or w_state["system_key"]
        w_state["system_key"] = key
        if w_state["loaded_key"] == key and w_state["rows"]:
            return
        w_state["loading"] = True
        _weapon_catalog_list.refresh()
        async with service_session() as session:
            w_state["rows"] = await list_forge_weapons(session, key, user)
        w_state["loaded_key"] = key
        w_state["loading"] = False
        _weapon_catalog_list.refresh()

    @ui.refreshable
    def _attacks_list() -> None:
        bp: MonsterBlueprint = forge_state["bp"]
        bm = get_cr_benchmark(bp.cr)
        num_atks = effective_num_attacks(bp)
        target_dpr = effective_target_dpr(bp)
        per_hit = max(1, int(round(target_dpr / max(1, num_atks))))

        # --- Multiattack Card (synced 2-way with Core & Dials Attacks / Round) ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    title = "Single Attack (No Multiattack)" if num_atks == 1 else f"Multiattack ({num_atks} attacks/round)"
                    ui.label(title).classes("text-xs font-bold uppercase tracking-wider text-amber-300")
                    ui.icon("help_outline", size="14px").classes("text-slate-500 cursor-help").tooltip(
                        f"Focus on total DPR (~{target_dpr} at CR {bm.cr}): 1 heavy strike or {max(2, num_atks)} smaller hits stay equally balanced when combined damage matches target DPR."
                    )
                    ui.badge(f"~{per_hit} dmg/hit · {target_dpr} DPR target", color="amber-3").props("outline").tooltip(
                        "Synced with Core & Dials — changing Attacks / Round automatically splits or combines target DPR across hits"
                    )
                if num_atks > 1:
                    ui.checkbox(
                        "Auto-generate Multiattack prose",
                        value=bp.multiattack_auto,
                        on_change=lambda e: (setattr(bp, "multiattack_auto", bool(e.value)), on_change(), _attacks_list.refresh()),
                    ).props("dense dark").classes("text-xs")

            with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                def _set_num_attacks(val: int) -> None:
                    bp.num_attacks_override = None if val == 0 else val
                    recalculate_blueprint(bp)
                    on_change()
                    forge_state["refresh_all"]()

                ui.select(
                    options={
                        0: f"Auto ({bm.attacks})",
                        1: "1 atk (Single big hit)",
                        2: "2 atk",
                        3: "3 atk",
                        4: "4 atk",
                        5: "5 atk",
                        6: "6 atk",
                    },
                    value=bp.num_attacks_override or 0,
                    label="Attacks / Round",
                    on_change=lambda e: _set_num_attacks(int(e.value or 0)),
                ).props("dense outlined dark options-dense").classes("w-48").tooltip(
                    "Synced with Core & Dials → Attacks / Round. Pick 1 atk to remove Multiattack and consolidate DPR into one big blow."
                )

                if num_atks > 1 and not bp.multiattack_auto:
                    ui.input(
                        "Custom Multiattack Text",
                        value=bp.multiattack_text,
                        placeholder="The monster makes two Longsword attacks and one Shield Bash.",
                        on_change=lambda e: (setattr(bp, "multiattack_text", str(e.value or "")), on_change()),
                    ).props("dense outlined dark debounce=150").classes("flex-1 min-w-[220px]")

        # --- Active Attacks ---
        with ui.row().classes("w-full items-center justify-between mt-1"):
            ui.label(f"Configured Attacks ({len(bp.attacks)})").classes("text-xs font-bold uppercase tracking-wider text-indigo-300")
            with ui.row().classes("gap-1.5"):
                def _add_custom_attack(kind: str = "melee_weapon"):
                    if kind == "ranged_spell":
                        atk = MonsterAttack(name="Arcane Bolt", kind="ranged_spell", base_damage_dice="1d10", damage_type="force", range_normal=120, range_long=120)
                    elif kind == "ranged_weapon":
                        atk = MonsterAttack(name="Ranged Strike", kind="ranged_weapon", base_damage_dice="1d8", damage_type="piercing", range_normal=80, range_long=320)
                    else:
                        atk = MonsterAttack(name="Claw / Slam", kind="melee_weapon", base_damage_dice="1d8", damage_type="slashing")
                    bp.attacks.append(atk)
                    on_change()
                    _attacks_list.refresh()

                ui.button("+ Melee", on_click=lambda: _add_custom_attack("melee_weapon"), color=None).props("outline dense no-caps size=xs").classes("text-indigo-300 border-indigo-400/50")
                ui.button("+ Ranged", on_click=lambda: _add_custom_attack("ranged_weapon"), color=None).props("outline dense no-caps size=xs").classes("text-cyan-300 border-cyan-400/50")
                ui.button("+ Spell Atk", on_click=lambda: _add_custom_attack("ranged_spell"), color=None).props("outline dense no-caps size=xs").classes("text-purple-300 border-purple-400/50")

        for idx, atk in enumerate(bp.attacks):
            res = resolve_attack_stats(atk, bp)
            with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.label(atk.name).classes("text-sm font-bold text-white")
                        ui.badge(f"{fmt_signed(res.to_hit)} to hit", color="green-4").props("outline")
                        ui.badge(f"Avg {res.avg_damage} ({res.base_expr}" + (f" + {res.bonus_expr} {res.bonus_type}" if res.bonus_expr else "") + ")", color="amber-3").props("outline")
                        if atk.catalog_weapon_name:
                            ui.badge(f"Catalog: {atk.catalog_weapon_name}", color="cyan-3").props("outline").tooltip(
                                f"Pulled from {atk.catalog_system or '5e'} Equipment Catalog"
                            )
                    with ui.row().classes("items-center gap-1"):
                        ui.checkbox(
                            "Multi",
                            value=atk.include_in_multiattack,
                            on_change=lambda e, a=atk: (setattr(a, "include_in_multiattack", bool(e.value)), on_change()),
                        ).props("dense dark").classes("text-xs").tooltip("Include in Multiattack & DPR calculation")
                        if len(bp.attacks) > 1:
                            def _del_atk(i: int = idx):
                                bp.attacks.pop(i)
                                on_change()
                                _attacks_list.refresh()

                            ui.button(icon="delete", on_click=_del_atk, color=None).props("flat round dense size=xs").classes("text-rose-400")

                with ui.row().classes("w-full gap-2 flex-wrap"):
                    ui.input(
                        "Attack Name", value=atk.name,
                        on_change=lambda e, a=atk: (setattr(a, "name", str(e.value or "Attack")), on_change()),
                    ).props("dense outlined dark debounce=150").classes("flex-1 min-w-[140px]")

                    ui.select(
                        options=_KIND_OPTIONS, value=atk.kind, label="Kind",
                        on_change=lambda e, a=atk: (setattr(a, "kind", str(e.value or "melee_weapon")), on_change(), _attacks_list.refresh()),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    ui.select(
                        options=_SCALING_OPTIONS, value=atk.scaling_mode, label="CR Scaling Mode",
                        on_change=lambda e, a=atk: (setattr(a, "scaling_mode", str(e.value or "fof_dice")), on_change(), _attacks_list.refresh()),
                    ).props("dense outlined dark options-dense").classes("w-44").tooltip(
                        "FoF Scale Dice scales die count to hit CR DPR; FoF + Elemental keeps raw weapon dice and adds bonus elemental dice"
                    )

                    ui.select(
                        options=_ABILITY_OPTIONS, value=atk.ability, label="Stat",
                        on_change=lambda e, a=atk: (setattr(a, "ability", str(e.value or "fof")), on_change(), _attacks_list.refresh()),
                    ).props("dense outlined dark options-dense").classes("w-32")

                with ui.row().classes("w-full gap-2 flex-wrap mt-2"):
                    if atk.scaling_mode == "custom":
                        ui.number(
                            "To Hit", value=atk.custom_to_hit if atk.custom_to_hit is not None else res.to_hit,
                            min=-5, max=30, step=1,
                            on_change=lambda e, a=atk: (setattr(a, "custom_to_hit", int(e.value or 0)), on_change(), _attacks_list.refresh()),
                        ).props("dense outlined dark").classes("w-24")
                        ui.input(
                            "Damage Expr", value=atk.custom_damage_expr or res.base_expr,
                            placeholder="2d8 + 4",
                            on_change=lambda e, a=atk: (setattr(a, "custom_damage_expr", str(e.value or "")), on_change(), _attacks_list.refresh()),
                        ).props("dense outlined dark debounce=150").classes("w-32")
                    else:
                        ui.input(
                            "Base Die", value=atk.base_damage_dice,
                            placeholder="1d8",
                            on_change=lambda e, a=atk: (setattr(a, "base_damage_dice", str(e.value or "1d8")), on_change(), _attacks_list.refresh()),
                        ).props("dense outlined dark debounce=150").classes("w-24").tooltip("Weapon base die (e.g. 1d8, 2d6)")

                    ui.select(
                        options=list(DAMAGE_TYPES[:13]),
                        value=atk.damage_type if atk.damage_type in DAMAGE_TYPES[:13] else "slashing",
                        label="Damage Type",
                        new_value_mode="add-unique",
                        with_input=True,
                        on_change=lambda e, a=atk: (setattr(a, "damage_type", str(e.value or "slashing")), on_change(), _attacks_list.refresh()),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    if atk.kind in ("melee_weapon", "melee_spell", "melee_or_ranged"):
                        ui.number(
                            "Reach (ft)", value=atk.reach_ft, min=5, max=60, step=5,
                            on_change=lambda e, a=atk: (setattr(a, "reach_ft", max(5, int(e.value or 5))), on_change()),
                        ).props("dense outlined dark").classes("w-24")
                    if atk.kind in ("ranged_weapon", "ranged_spell", "melee_or_ranged"):
                        ui.number(
                            "Range", value=atk.range_normal, min=5, max=1200, step=10,
                            on_change=lambda e, a=atk: (setattr(a, "range_normal", max(5, int(e.value or 60))), on_change()),
                        ).props("dense outlined dark").classes("w-24")
                        ui.number(
                            "Long", value=atk.range_long, min=0, max=2400, step=10,
                            on_change=lambda e, a=atk: (setattr(a, "range_long", max(0, int(e.value or 0))), on_change()),
                        ).props("dense outlined dark").classes("w-24")

                    if atk.scaling_mode == "fof_bonus_elemental" or atk.bonus_damage_dice:
                        ui.select(
                            options=list(ELEMENTAL_DAMAGE_TYPES),
                            value=atk.bonus_damage_type if atk.bonus_damage_type in ELEMENTAL_DAMAGE_TYPES else "fire",
                            label="Bonus Element",
                            on_change=lambda e, a=atk: (setattr(a, "bonus_damage_type", str(e.value or "fire")), on_change(), _attacks_list.refresh()),
                        ).props("dense outlined dark options-dense").classes("w-32")
                        ui.input(
                            "Bonus Dice (auto if blank)", value=atk.bonus_damage_dice,
                            placeholder="auto",
                            on_change=lambda e, a=atk: (setattr(a, "bonus_damage_dice", str(e.value or "")), on_change(), _attacks_list.refresh()),
                        ).props("dense outlined dark debounce=150").classes("w-36")

                ui.input(
                    "Extra Hit Effect (optional)",
                    value=atk.extra_effect,
                    placeholder="e.g. Target must succeed on a DC 14 STR save or be knocked prone.",
                    on_change=lambda e, a=atk: (setattr(a, "extra_effect", str(e.value or "")), on_change()),
                ).props("dense outlined dark debounce=150").classes("w-full mt-2")

    _attacks_list()

    # --- 5e Equipment Catalog Weapon Picker (stable outside `_attacks_list`) ---
    with ui.card().classes("w-full p-3 bg-[#141422] border border-cyan-500/30 mt-3"):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("swords", size="xs").classes("text-cyan-300")
                ui.label("Pull Weapons from 5e Equipment Catalogs").classes("text-xs font-bold uppercase tracking-wider text-cyan-300")
            ui.label("Great for humanoid NPCs, guards, mercenaries & sci-fi troopers").classes("text-[11px] text-slate-400")

        with ui.row().classes("w-full items-center gap-2 flex-wrap mb-2"):
            ui.select(
                options=FORGE_CATALOG_SYSTEM_OPTIONS,
                value=w_state["system_key"],
                label="Weapon Catalog",
                on_change=lambda e: _load_weapons(str(e.value or FANTASY_5E_KEY)),
            ).props("dense outlined dark options-dense").classes("min-w-[220px]")

            ui.input(
                placeholder="Search Longsword, Heavy Crossbow, Plasma Rifle…",
                on_change=lambda e: (w_state.__setitem__("search", str(e.value or "")), _weapon_catalog_list.refresh()),
            ).props("dense outlined dark clearable debounce=200").classes("flex-1 min-w-[180px]")

            ui.select(
                options={
                    "fof_dice": "Pull: FoF Scale Dice",
                    "fof_bonus_elemental": "Pull: Raw + Elemental",
                    "raw_weapon": "Pull: Raw Weapon",
                },
                value=w_state["pull_mode"],
                label="Default Mode",
                on_change=lambda e: w_state.__setitem__("pull_mode", str(e.value or "fof_dice")),
            ).props("dense outlined dark options-dense").classes("w-44")

        @ui.refreshable
        def _weapon_catalog_list() -> None:
            if w_state["loading"]:
                ui.spinner("dots", size="sm", color="cyan")
                return
            if not w_state["rows"]:
                ui.button(
                    "Load 5e Weapons Catalog",
                    icon="download",
                    on_click=lambda: _load_weapons(),
                    color=None,
                ).props("outline dense no-caps size=sm").classes("text-cyan-300 border-cyan-400/50")
                return

            q = (w_state["search"] or "").strip().lower()
            filtered = [
                r for r in w_state["rows"]
                if not q
                or q in r["name"].lower()
                or q in r["type"].lower()
                or q in r["damage_type"].lower()
                or q in r["notes"].lower()
            ]
            ui.label(f"Showing {min(len(filtered), 40)} of {len(filtered)} weapons").classes("text-[11px] text-slate-400 mb-1")
            with ui.column().classes("w-full gap-1 max-h-64 overflow-y-auto pr-1"):
                for w in filtered[:40]:
                    def _pull(weapon_row: dict = w, mode_override: str | None = None):
                        bp: MonsterBlueprint = forge_state["bp"]
                        mode = mode_override or w_state["pull_mode"]
                        atk = weapon_row_to_attack(weapon_row, bp, scaling_mode=mode)  # type: ignore[arg-type]
                        # Replace untouched generic starter strike if it's the only attack
                        if len(bp.attacks) == 1 and not bp.attacks[0].catalog_weapon_name and bp.attacks[0].name in ("Strike", "Attack", "Weapon Strike", "Heavy Strike"):
                            bp.attacks[0] = atk
                        else:
                            bp.attacks.append(atk)
                        notify_success(f"Added {atk.name} ({_SCALING_OPTIONS.get(mode, mode)})")
                        on_change()
                        _attacks_list.refresh()

                    with ui.row().classes("w-full items-center justify-between px-2 py-1 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                ui.label(w["name"]).classes("text-xs font-semibold text-white")
                                ui.badge(f"{w['damage']} {w['damage_type']}", color="amber-3").props("outline")
                                if w["type"]:
                                    ui.label(w["type"]).classes("text-[11px] text-slate-400")
                                ui.label(w["source_short"]).classes("text-[10px] text-slate-500")
                            if w["notes"] or (w["range"] and w["range"] not in ("-", "—")):
                                meta_bits = [b for b in (w["range"] if w["range"] not in ("-", "—") else "", w["notes"]) if b]
                                ui.label(" · ".join(meta_bits)).classes("text-[10px] text-slate-400 truncate")
                        with ui.row().classes("gap-1 no-wrap"):
                            ui.button(
                                "+ Pull",
                                on_click=lambda wr=w: _pull(wr),
                                color=None,
                            ).props("unelevated dense no-caps size=xs").classes("bg-cyan-700 text-white px-2").tooltip(
                                "Add weapon using selected Default Mode"
                            )
                            ui.button(
                                "Raw",
                                on_click=lambda wr=w: _pull(wr, "raw_weapon"),
                                color=None,
                            ).props("outline dense no-caps size=xs").classes("text-slate-300 border-slate-600 px-1.5").tooltip(
                                "Add using unmodified raw catalog dice"
                            )

        _weapon_catalog_list()

    return _attacks_list.refresh, _load_weapons
