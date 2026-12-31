"""
AI Helper Docstring
Purpose: Left-pane `Stats & Defenses` tab for the 5e Monster Forge. Interactive 6-ability score tiles with live modifiers and 1-click Sync to CR & Role, Saving Throw proficiency pills, Skill proficiency/expertise manager, Damage Vulnerabilities / Resistances / Immunities & Condition Immunities multi-selects, Senses (with live Passive Perception), and Languages + Telepathy.
Interactions:
- `app.services.monster_forge_engine`: `sync_abilities_to_cr_and_role`, `effective_save_bonus`, `effective_skill_bonus`, `fmt_signed`, `recalculate_blueprint`.
- `app.services.monster_forge_data`: `ABILITY_KEYS`, `ABILITY_LABELS`, `CONDITIONS`, `COMMON_LANGUAGES`, `DAMAGE_TYPES`, `SKILLS_WITH_ABILITY`.
"""

from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from app.schemas.monster_forge import AbilityKey, MonsterBlueprint
from app.services.monster_forge_data import (
    ABILITY_KEYS,
    ABILITY_LABELS,
    COMMON_LANGUAGES,
    CONDITIONS,
    DAMAGE_TYPES,
    SKILLS_WITH_ABILITY,
)
from app.services.monster_forge_engine import (
    effective_save_bonus,
    effective_skill_bonus,
    fmt_signed,
    recalculate_blueprint,
    sync_abilities_to_cr_and_role,
)
from app.ui.theme import notify_success


def build_stats_tab(
    forge_state: dict[str, Any],
    on_change: Callable[[], None],
) -> Callable[[], None]:
    """Mount the Stats & Defenses tab and return a refresh hook."""

    @ui.refreshable
    def _stats_body() -> None:
        bp: MonsterBlueprint = forge_state["bp"]

        # --- Ability Scores ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                ui.label("Ability Scores & Primary Stat").classes("text-xs font-bold uppercase tracking-wider text-indigo-300")
                with ui.row().classes("items-center gap-2"):
                    ui.select(
                        options={k: k.upper() for k in ABILITY_KEYS},
                        value=bp.primary_ability,
                        label="Primary",
                        on_change=lambda e: (setattr(bp, "primary_ability", str(e.value or "str")), on_change(), _stats_body.refresh()),
                    ).props("dense outlined dark options-dense").classes("w-28")

                    def _sync_scores():
                        bp.auto_scale_abilities = True
                        sync_abilities_to_cr_and_role(bp)
                        notify_success(f"Synced ability scores to CR {bp.cr} ({bp.primary_ability.upper()}-focused)")
                        on_change()
                        forge_state["refresh_all"]()

                    ui.button(
                        "Sync to CR & Role",
                        icon="sync",
                        on_click=_sync_scores,
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-indigo-300 border-indigo-400/50").tooltip(
                        "Set primary ability so Ability Mod + PB matches Forge of Foes Proficient Bonus"
                    )

            with ui.grid(columns=6).classes("w-full gap-2"):
                for key in ABILITY_KEYS:
                    score = bp.ability_score(key)
                    mod = bp.ability_mod(key)
                    is_prim = bp.primary_ability == key
                    border_cls = "border-indigo-400/70 bg-indigo-950/30" if is_prim else "border-slate-700 bg-[#141422]"
                    with ui.column().classes(f"items-center p-2 rounded-lg border {border_cls} gap-1"):
                        ui.label(key.upper()).classes("text-[11px] font-bold text-slate-300")
                        ui.label(fmt_signed(mod)).classes("text-base font-bold text-white")
                        with ui.row().classes("items-center gap-0.5"):
                            ui.button(
                                icon="remove",
                                on_click=lambda k=key: (
                                    setattr(bp, "auto_scale_abilities", False),
                                    bp.set_ability_score(k, bp.ability_score(k) - 1),
                                    recalculate_blueprint(bp),
                                    on_change(),
                                    _stats_body.refresh(),
                                ),
                                color=None,
                            ).props("flat round dense size=xs").classes("text-slate-400")
                            ui.label(str(score)).classes("text-xs font-mono text-slate-200 w-5 text-center")
                            ui.button(
                                icon="add",
                                on_click=lambda k=key: (
                                    setattr(bp, "auto_scale_abilities", False),
                                    bp.set_ability_score(k, bp.ability_score(k) + 1),
                                    recalculate_blueprint(bp),
                                    on_change(),
                                    _stats_body.refresh(),
                                ),
                                color=None,
                            ).props("flat round dense size=xs").classes("text-slate-400")

        # --- Saving Throws & Skills ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            ui.label("Proficient Saving Throws").classes("text-xs font-bold uppercase tracking-wider text-emerald-300 mb-2")
            with ui.row().classes("w-full gap-1.5 flex-wrap mb-3"):
                for key in ABILITY_KEYS:
                    active = key in bp.proficient_saves
                    bonus = effective_save_bonus(bp, key)

                    def _toggle_save(k: AbilityKey = key):
                        if k in bp.proficient_saves:
                            bp.proficient_saves.remove(k)
                        else:
                            bp.proficient_saves.append(k)
                        on_change()
                        _stats_body.refresh()

                    ui.button(
                        f"{key.upper()} {fmt_signed(bonus)}",
                        on_click=_toggle_save,
                        color=None,
                    ).props(("unelevated" if active else "outline") + " dense no-caps size=sm").classes(
                        "bg-emerald-700 text-white px-2.5" if active else "text-slate-400 border-slate-700 px-2.5"
                    ).tooltip(f"Toggle {ABILITY_LABELS[key]} saving throw proficiency")

            ui.separator().classes("my-2 bg-slate-800")
            ui.label("Skills (Click chip to cycle: Proficient → Expertise → Remove)").classes(
                "text-xs font-bold uppercase tracking-wider text-cyan-300 mb-2"
            )
            with ui.row().classes("w-full items-center gap-2 mb-2 flex-wrap"):
                avail_skills = [s for s in sorted(SKILLS_WITH_ABILITY.keys()) if s not in bp.skills]
                sk_sel = ui.select(
                    options=avail_skills,
                    label="Add Skill Proficiency",
                    with_input=True,
                ).props("dense outlined dark options-dense").classes("min-w-[200px]")

                def _add_skill():
                    if sk_sel.value and sk_sel.value not in bp.skills:
                        bp.skills[str(sk_sel.value)] = "prof"
                        on_change()
                        _stats_body.refresh()

                ui.button("Add Skill", icon="add", on_click=_add_skill, color=None).props(
                    "outline dense no-caps size=sm"
                ).classes("text-cyan-300 border-cyan-400/50")

            if bp.skills:
                with ui.row().classes("w-full gap-1.5 flex-wrap"):
                    for sk in sorted(bp.skills.keys()):
                        lvl = bp.skills[sk]
                        bon = effective_skill_bonus(bp, sk)
                        tag = "★ " if lvl == "expertise" else ""

                        def _cycle_skill(s: str = sk):
                            if bp.skills.get(s) == "prof":
                                bp.skills[s] = "expertise"
                            else:
                                bp.skills.pop(s, None)
                            on_change()
                            _stats_body.refresh()

                        ui.button(
                            f"{tag}{sk} {fmt_signed(bon)}",
                            on_click=_cycle_skill,
                            color=None,
                        ).props("unelevated dense no-caps size=sm").classes(
                            "bg-amber-700 text-white px-2.5" if lvl == "expertise" else "bg-cyan-800 text-white px-2.5"
                        ).tooltip("Expertise (2× PB) — click to remove" if lvl == "expertise" else "Proficient — click for Expertise")

        # --- Damage & Condition Defenses ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            ui.label("Damage & Condition Defenses").classes("text-xs font-bold uppercase tracking-wider text-rose-300 mb-2")
            with ui.column().classes("w-full gap-2"):
                ui.select(
                    options=list(DAMAGE_TYPES),
                    value=list(bp.resistances),
                    label="Damage Resistances",
                    multiple=True,
                    with_input=True,
                    new_value_mode="add-unique",
                    on_change=lambda e: (setattr(bp, "resistances", list(e.value or [])), on_change()),
                ).props("dense outlined dark use-chips options-dense").classes("w-full")

                ui.select(
                    options=list(DAMAGE_TYPES),
                    value=list(bp.immunities),
                    label="Damage Immunities",
                    multiple=True,
                    with_input=True,
                    new_value_mode="add-unique",
                    on_change=lambda e: (setattr(bp, "immunities", list(e.value or [])), on_change()),
                ).props("dense outlined dark use-chips options-dense").classes("w-full")

                ui.select(
                    options=list(DAMAGE_TYPES),
                    value=list(bp.vulnerabilities),
                    label="Damage Vulnerabilities",
                    multiple=True,
                    with_input=True,
                    new_value_mode="add-unique",
                    on_change=lambda e: (setattr(bp, "vulnerabilities", list(e.value or [])), on_change()),
                ).props("dense outlined dark use-chips options-dense").classes("w-full")

                ui.select(
                    options=list(CONDITIONS),
                    value=list(bp.condition_immunities),
                    label="Condition Immunities",
                    multiple=True,
                    with_input=True,
                    new_value_mode="add-unique",
                    on_change=lambda e: (setattr(bp, "condition_immunities", list(e.value or [])), on_change()),
                ).props("dense outlined dark use-chips options-dense").classes("w-full")

        # --- Senses & Languages ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            perc = effective_skill_bonus(bp, "Perception") if "Perception" in bp.skills else bp.ability_mod("wis")
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label("Senses & Languages").classes("text-xs font-bold uppercase tracking-wider text-purple-300")
                ui.badge(f"Passive Perception {10 + perc}", color="purple-3").props("outline")

            with ui.row().classes("w-full gap-2 flex-wrap mb-2"):
                for s_key, s_lbl in (
                    ("darkvision", "Darkvision (ft)"),
                    ("blindsight", "Blindsight (ft)"),
                    ("tremorsense", "Tremorsense (ft)"),
                    ("truesight", "Truesight (ft)"),
                ):
                    def _set_sense(e, sk=s_key):
                        val = max(0, int(e.value or 0))
                        if val > 0:
                            bp.senses[sk] = val
                        else:
                            bp.senses.pop(sk, None)
                        on_change()

                    ui.number(
                        s_lbl, value=int(bp.senses.get(s_key, 0)), min=0, max=300, step=10,
                        on_change=_set_sense,
                    ).props("dense outlined dark").classes("w-32")

            with ui.row().classes("w-full gap-2 flex-wrap items-center"):
                ui.select(
                    options=list(COMMON_LANGUAGES),
                    value=list(bp.languages),
                    label="Languages",
                    multiple=True,
                    with_input=True,
                    new_value_mode="add-unique",
                    on_change=lambda e: (setattr(bp, "languages", list(e.value or [])), on_change()),
                ).props("dense outlined dark use-chips options-dense").classes("flex-1 min-w-[220px]")

                ui.number(
                    "Telepathy (ft)", value=bp.telepathy_ft, min=0, max=500, step=10,
                    on_change=lambda e: (setattr(bp, "telepathy_ft", max(0, int(e.value or 0))), on_change()),
                ).props("dense outlined dark").classes("w-32")

    _stats_body()
    return _stats_body.refresh
