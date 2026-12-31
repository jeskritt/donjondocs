"""
AI Helper Docstring
Purpose: Left-pane `Spellcasting` Builder tab for the 5e Monster Forge. Supports both Modern/Forge of Foes Innate Uses-per-Day and Traditional Spell Slots (Caster Level 1–20 with Full/Half/Third slot progression), auto-synced Spell Save DC & Spell Attack Bonus, Forge of Foes Spell Damage DPR guidance banner + 1-click Arcane/Spell Attack creator, CR-tiered Caster Starter Packs, custom/homebrew spell entry, and a searchable cross-system 5e `GlobalSpell` Catalog Picker.
Interactions:
- `app.services.monster_forge_data`: `CASTER_STARTER_PACKS`, `ABILITY_LABELS`.
- `app.services.monster_forge_engine`: `apply_caster_starter_pack`, `compute_spell_slots`, `effective_attack_bonus`, `effective_save_dc`, `effective_target_dpr`, `fmt_signed`, `get_cr_benchmark`.
- `app.services.monster_forge_library`: `FORGE_CATALOG_SYSTEM_OPTIONS`, `list_forge_spells`.
"""

from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from app.schemas.monster_forge import MonsterAttack, MonsterBlueprint
from app.services.monster_forge_data import ABILITY_LABELS, CASTER_STARTER_PACKS
from app.services.monster_forge_engine import (
    apply_caster_starter_pack,
    compute_spell_slots,
    effective_attack_bonus,
    effective_save_dc,
    effective_target_dpr,
    fmt_signed,
    get_cr_benchmark,
)
from app.services.monster_forge_library import (
    FANTASY_5E_KEY,
    FORGE_CATALOG_SYSTEM_OPTIONS,
    list_forge_spells,
)
from app.services.session import service_session
from app.ui.theme import notify_success
from app.user_context import UserContext

_CASTER_CLASSES = ["wizard", "cleric", "druid", "sorcerer", "warlock", "bard", "paladin", "ranger", "artificer", "innate"]
_INNATE_BUCKETS = {
    "at_will": "At Will",
    "per_day_3": "3/Day Each",
    "per_day_2": "2/Day Each",
    "per_day_1": "1/Day Each",
}


def build_spells_tab(
    forge_state: dict[str, Any],
    user: UserContext,
    on_change: Callable[[], None],
) -> tuple[Callable[[], None], Callable[[], Any]]:
    """Mount the Spellcasting Builder tab; returns `(refresh_fn, ensure_spells_loaded_fn)`."""
    sp_state: dict[str, Any] = {
        "system_key": FANTASY_5E_KEY,
        "loaded_key": None,
        "loading": False,
        "rows": [],
        "search": "",
        "level": "__all__",
        "show_rare": False,
        "target_bucket": "per_day_3",
    }

    async def _load_spells(system_key: str | None = None) -> None:
        key = system_key or sp_state["system_key"]
        sp_state["system_key"] = key
        if sp_state["loaded_key"] == key and sp_state["rows"]:
            return
        sp_state["loading"] = True
        _spell_catalog_list.refresh()
        async with service_session() as session:
            sp_state["rows"] = await list_forge_spells(session, key, user)
        sp_state["loaded_key"] = key
        sp_state["loading"] = False
        _spell_catalog_list.refresh()

    def _add_spell_to_bp(spell_name: str, *, spell_level: str = "1", bucket_override: str | None = None) -> None:
        nm = (spell_name or "").strip()
        if not nm:
            return
        bp: MonsterBlueprint = forge_state["bp"]
        sc = bp.spellcasting
        sc.enabled = True
        if sc.mode == "innate":
            bucket = bucket_override or ("at_will" if spell_level == "0" else sp_state["target_bucket"])
            lst = getattr(sc, bucket, sc.per_day_3)
            if nm.lower() not in {x.lower() for x in lst}:
                lst.append(nm)
        else:
            lvl_clean = spell_level if spell_level in {"0", "1", "2", "3", "4", "5", "6", "7", "8", "9"} else "1"
            if lvl_clean == "0":
                if nm.lower() not in {x.lower() for x in sc.cantrips}:
                    sc.cantrips.append(nm)
            else:
                bucket_list = sc.slot_spells.setdefault(lvl_clean, [])
                if nm.lower() not in {x.lower() for x in bucket_list}:
                    bucket_list.append(nm)
                if not sc.slot_counts.get(lvl_clean):
                    sc.slot_counts[lvl_clean] = 1
        notify_success(f"Added spell: {nm}")
        on_change()
        _spell_config.refresh()

    @ui.refreshable
    def _spell_config() -> None:
        bp: MonsterBlueprint = forge_state["bp"]
        sc = bp.spellcasting
        bm = get_cr_benchmark(bp.cr)
        dpr = effective_target_dpr(bp)

        # Effective Spell DC & Attack preview
        if sc.dc_mode == "custom" and sc.dc_override is not None:
            disp_dc = sc.dc_override
        elif sc.dc_mode == "ability_pb":
            disp_dc = 8 + bm.prof_bonus + bp.ability_mod(sc.ability)
        else:
            disp_dc = effective_save_dc(bp)
        if sc.attack_override is not None:
            disp_atk = sc.attack_override
        elif sc.dc_mode == "ability_pb":
            disp_atk = bm.prof_bonus + bp.ability_mod(sc.ability)
        else:
            disp_atk = effective_attack_bonus(bp, sc.ability)

        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                with ui.row().classes("items-center gap-3"):
                    ui.switch(
                        "Enable Spellcasting",
                        value=sc.enabled,
                        on_change=lambda e: (setattr(sc, "enabled", bool(e.value)), on_change(), _spell_config.refresh()),
                    ).props("dense color=purple")
                    if sc.enabled:
                        ui.badge(f"Save DC {disp_dc}", color="purple-3").props("outline")
                        ui.badge(f"Spell Atk {fmt_signed(disp_atk)}", color="cyan-3").props("outline")

                def _add_spell_bolt():
                    bp.attacks.append(
                        MonsterAttack(
                            name="Arcane Bolt",
                            kind="ranged_spell",
                            ability=sc.ability,
                            base_damage_dice="1d10",
                            damage_type="force",
                            range_normal=120,
                            range_long=120,
                            scaling_mode="fof_dice",
                        )
                    )
                    notify_success("Added CR-scaled Arcane Bolt to Attacks")
                    on_change()
                    forge_state["refresh_all"]()

                ui.button(
                    "+ Add Spell Attack Action",
                    icon="auto_fix_high",
                    on_click=_add_spell_bolt,
                    color=None,
                ).props("outline dense no-caps size=xs").classes("text-purple-300 border-purple-400/50").tooltip(
                    "Forge of Foes recommends giving spellcasters a CR-scaled ranged spell attack so they never run dry"
                )

            # FoF Spell Damage Target Guidance Banner
            with ui.row().classes("w-full items-center gap-2 px-2.5 py-1.5 rounded bg-purple-950/30 border border-purple-500/30 mb-2 flex-wrap cursor-help").tooltip(
                "Most combat foes last 2–5 rounds: pick 2–4 signature spells you'll actually cast rather than a bloated spell list, and match spell damage to CR DPR so spells don't spike CR unexpectedly."
            ):
                ui.icon("tips_and_updates", size="xs").classes("text-purple-300")
                ui.label(
                    f"Forge of Foes CR {bm.cr} Spell Damage Targets — Single Target: ~{dpr} dmg · "
                    f"AoE (2 targets): ~{max(1, dpr // 2)} dmg · Huge AoE (3 targets): ~{max(1, dpr // 3)} dmg"
                ).classes("text-[11px] text-purple-200")

            # CR-Tiered Caster Starter Packs
            with ui.row().classes("w-full items-center gap-1.5 flex-wrap mb-3"):
                ui.label("Starter Loadouts:").classes("text-xs text-slate-400 mr-1")
                for pk, pspec in CASTER_STARTER_PACKS.items():
                    ui.button(
                        pspec["label"],
                        on_click=lambda k=pk: (
                            apply_caster_starter_pack(bp, k),
                            notify_success(f"Loaded {CASTER_STARTER_PACKS[k]['label']} spells for CR {bp.cr}"),
                            on_change(),
                            _refresh_spells(),
                        ),
                        color=None,
                    ).props("outline dense no-caps size=xs").classes("text-purple-300 border-purple-400/40")

            if not sc.enabled:
                ui.label("Enable Spellcasting above or click any Starter Loadout to build a caster.").classes("text-xs text-slate-400 italic")
                return

            # Mode, Ability, DC & Slots controls
            with ui.row().classes("w-full gap-2 flex-wrap items-center mb-2"):
                def _on_mode_change(e):
                    sc.mode = e.value or "innate"
                    if sc.mode == "slots" and not sc.slot_counts:
                        sc.slot_counts = compute_spell_slots(sc.caster_level, sc.slot_progression)
                    on_change()
                    _refresh_spells()

                ui.toggle(
                    options={"innate": "Innate (Uses/Day · FoF)", "slots": "Spell Slots (Lvl 1–20)"},
                    value=sc.mode,
                    on_change=_on_mode_change,
                ).props("dense unelevated no-caps size=sm")

                ui.select(
                    options={"int": "INT", "wis": "WIS", "cha": "CHA", "con": "CON (Innate)"},
                    value=sc.ability,
                    label="Ability",
                    on_change=lambda e: (setattr(sc, "ability", str(e.value or "int")), on_change(), _spell_config.refresh()),
                ).props("dense outlined dark options-dense").classes("w-32")

                ui.select(
                    options={"fof": "FoF CR Table", "ability_pb": "8 + PB + Mod", "custom": "Custom DC"},
                    value=sc.dc_mode,
                    label="DC Math",
                    on_change=lambda e: (setattr(sc, "dc_mode", str(e.value or "fof")), on_change(), _spell_config.refresh()),
                ).props("dense outlined dark options-dense").classes("w-36")

                if sc.dc_mode == "custom":
                    ui.number(
                        "DC", value=sc.dc_override or disp_dc, min=5, max=35,
                        on_change=lambda e: (setattr(sc, "dc_override", int(e.value or 12)), on_change(), _spell_config.refresh()),
                    ).props("dense outlined dark").classes("w-20")
                    ui.number(
                        "Atk", value=sc.attack_override if sc.attack_override is not None else disp_atk, min=-2, max=25,
                        on_change=lambda e: (setattr(sc, "attack_override", int(e.value or 4)), on_change(), _spell_config.refresh()),
                    ).props("dense outlined dark").classes("w-20")

                if sc.mode == "innate":
                    ui.checkbox(
                        "No material components",
                        value=sc.no_material_components,
                        on_change=lambda e: (setattr(sc, "no_material_components", bool(e.value)), on_change()),
                    ).props("dense dark").classes("text-xs")

            if sc.mode == "slots":
                with ui.row().classes("w-full gap-2 flex-wrap items-center mb-2"):
                    ui.select(
                        options=_CASTER_CLASSES, value=sc.caster_class, label="Class",
                        new_value_mode="add-unique", with_input=True,
                        on_change=lambda e: (setattr(sc, "caster_class", str(e.value or "wizard")), on_change()),
                    ).props("dense outlined dark options-dense").classes("w-32")

                    def _sync_slots():
                        sc.slot_counts = compute_spell_slots(sc.caster_level, sc.slot_progression)
                        on_change()
                        _spell_config.refresh()

                    ui.number(
                        "Caster Level", value=sc.caster_level, min=1, max=20, step=1,
                        on_change=lambda e: (setattr(sc, "caster_level", max(1, min(20, int(e.value or 5)))), _sync_slots()),
                    ).props("dense outlined dark").classes("w-28")
                    ui.select(
                        options={"full": "Full Caster", "half": "Half Caster", "third": "Third Caster", "custom": "Custom Slots"},
                        value=sc.slot_progression, label="Progression",
                        on_change=lambda e: (setattr(sc, "slot_progression", str(e.value or "full")), _sync_slots()),
                    ).props("dense outlined dark options-dense").classes("w-36")

            ui.separator().classes("my-2 bg-slate-800")

            # Active Spell Buckets + Custom Spell Adder
            if sc.mode == "innate":
                for b_key, b_lbl in _INNATE_BUCKETS.items():
                    items = getattr(sc, b_key)
                    with ui.row().classes("w-full items-center gap-1.5 flex-wrap py-1"):
                        ui.label(f"{b_lbl}:").classes("text-xs font-semibold text-slate-300 w-24")
                        if not items:
                            ui.label("—").classes("text-xs text-slate-500")
                        for idx, sp_name in enumerate(items):
                            def _rm_sp(bk: str = b_key, i: int = idx):
                                getattr(sc, bk).pop(i)
                                on_change()
                                _spell_config.refresh()
                            ui.button(f"{sp_name} ×", on_click=_rm_sp, color=None).props("unelevated dense no-caps size=xs").classes("bg-purple-900/70 text-purple-100 px-2")

                with ui.row().classes("w-full items-center gap-2 mt-2 flex-wrap"):
                    custom_sp = ui.input(placeholder="Add custom / homebrew spell name…").props("dense outlined dark").classes("flex-1 min-w-[180px]")
                    custom_bkt = ui.select(options=_INNATE_BUCKETS, value="per_day_3", label="Frequency").props("dense outlined dark options-dense").classes("w-36")
                    ui.button(
                        "+ Add Custom",
                        on_click=lambda: (
                            _add_spell_to_bp(str(custom_sp.value or ""), bucket_override=str(custom_bkt.value or "per_day_3")),
                            custom_sp.set_value(""),
                        ),
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-purple-300 border-purple-400/50")
            else:
                # Traditional Slots Buckets
                with ui.row().classes("w-full items-center gap-1.5 flex-wrap py-1"):
                    ui.label("Cantrips:").classes("text-xs font-semibold text-slate-300 w-20")
                    for idx, sp_name in enumerate(sc.cantrips):
                        def _rm_c(i: int = idx):
                            sc.cantrips.pop(i)
                            on_change()
                            _spell_config.refresh()
                        ui.button(f"{sp_name} ×", on_click=_rm_c, color=None).props("unelevated dense no-caps size=xs").classes("bg-purple-900/70 text-purple-100 px-2")

                for lvl_int in range(1, 10):
                    lk = str(lvl_int)
                    cnt = int(sc.slot_counts.get(lk, 0) or 0)
                    spls = sc.slot_spells.get(lk) or []
                    if cnt == 0 and not spls and lvl_int > 5:
                        continue
                    with ui.row().classes("w-full items-center gap-1.5 flex-wrap py-0.5"):
                        ui.label(f"Lvl {lvl_int}").classes("text-xs font-semibold text-slate-300 w-12")
                        ui.number(
                            value=cnt, min=0, max=9, step=1,
                            on_change=lambda e, k=lk: (sc.slot_counts.__setitem__(k, max(0, int(e.value or 0))), on_change()),
                        ).props("dense outlined dark").classes("w-14").tooltip(f"Level {lvl_int} spell slots")
                        for idx, sp_name in enumerate(spls):
                            def _rm_s(k: str = lk, i: int = idx):
                                sc.slot_spells[k].pop(i)
                                on_change()
                                _spell_config.refresh()
                            ui.button(f"{sp_name} ×", on_click=_rm_s, color=None).props("unelevated dense no-caps size=xs").classes("bg-indigo-900/70 text-indigo-100 px-2")

                with ui.row().classes("w-full items-center gap-2 mt-2 flex-wrap"):
                    c_sp = ui.input(placeholder="Add custom / homebrew spell…").props("dense outlined dark").classes("flex-1 min-w-[180px]")
                    c_lvl = ui.select(options={str(i): ("Cantrip" if i == 0 else f"Level {i}") for i in range(10)}, value="1", label="Level").props("dense outlined dark options-dense").classes("w-28")
                    ui.button(
                        "+ Add Custom",
                        on_click=lambda: (
                            _add_spell_to_bp(str(c_sp.value or ""), spell_level=str(c_lvl.value or "1")),
                            c_sp.set_value(""),
                        ),
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-purple-300 border-purple-400/50")

    _spell_config()

    # --- 5e System Spell Catalog Picker (outside `_spell_config`) ---
    with ui.card().classes("w-full p-3 bg-[#141422] border border-purple-500/30 mt-3"):
        ui.label("Pull Spells from 5e System Catalogs").classes("text-xs font-bold uppercase tracking-wider text-purple-300 mb-2")
        with ui.row().classes("w-full items-center gap-2 flex-wrap mb-2"):
            ui.select(
                options=FORGE_CATALOG_SYSTEM_OPTIONS,
                value=sp_state["system_key"],
                label="Spell Catalog",
                on_change=lambda e: _load_spells(str(e.value or FANTASY_5E_KEY)),
            ).props("dense outlined dark options-dense").classes("min-w-[220px]")

            ui.input(
                placeholder="Search Fireball, Shield, Counterspell…",
                on_change=lambda e: (sp_state.__setitem__("search", str(e.value or "")), _spell_catalog_list.refresh()),
            ).props("dense outlined dark clearable debounce=200").classes("flex-1 min-w-[160px]")

            ui.select(
                options={"__all__": "All Levels", "0": "Cantrip", **{str(i): f"Lvl {i}" for i in range(1, 10)}},
                value=sp_state["level"],
                label="Level",
                on_change=lambda e: (sp_state.__setitem__("level", str(e.value or "__all__")), _spell_catalog_list.refresh()),
            ).props("dense outlined dark options-dense").classes("w-28")

            ui.checkbox(
                "Rare",
                value=sp_state["show_rare"],
                on_change=lambda e: (sp_state.__setitem__("show_rare", bool(e.value)), _spell_catalog_list.refresh()),
            ).props("dense dark").classes("text-xs").tooltip("Include A5e Rare Spell variants")

        @ui.refreshable
        def _spell_catalog_list() -> None:
            if sp_state["loading"]:
                ui.spinner("dots", size="sm", color="purple")
                return
            if not sp_state["rows"]:
                ui.button("Load 5e Spell Catalog", icon="download", on_click=lambda: _load_spells(), color=None).props(
                    "outline dense no-caps size=sm"
                ).classes("text-purple-300 border-purple-400/50")
                return

            q = (sp_state["search"] or "").strip().lower()
            lvl = sp_state["level"]
            show_rare = bool(sp_state["show_rare"])
            filtered = [
                r for r in sp_state["rows"]
                if (show_rare or not r["rare"])
                and (lvl == "__all__" or r["level"] == lvl)
                and (not q or q in r["name"].lower() or q in r["school"].lower())
            ]
            ui.label(f"Showing {min(len(filtered), 40)} of {len(filtered):,} spells").classes("text-[11px] text-slate-400 mb-1")
            bp: MonsterBlueprint = forge_state["bp"]
            with ui.column().classes("w-full gap-1 max-h-64 overflow-y-auto pr-1"):
                for sp in filtered[:40]:
                    lvl_lbl = "Cantrip" if sp["level"] == "0" else f"L{sp['level']}"
                    with ui.row().classes("w-full items-center justify-between px-2 py-1 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                        with ui.row().classes("items-center gap-1.5 flex-wrap flex-1 min-w-0"):
                            ui.badge(lvl_lbl, color="purple-3").props("outline")
                            ui.label(sp["name"]).classes("text-xs font-semibold text-white").tooltip(
                                (sp["description"] or "")[:360] or f"{sp['school']} · {sp['casting_time']} · {sp['range']}"
                            )
                            if sp["rare"]:
                                ui.badge("Rare", color="amber-3").props("outline")
                            if sp["concentration"]:
                                ui.badge("C", color="cyan-3").props("outline").tooltip("Concentration")
                            ui.label(f"{sp['school']} · {sp['source_short']}").classes("text-[10px] text-slate-400")

                        with ui.row().classes("gap-1 no-wrap"):
                            if bp.spellcasting.mode == "innate":
                                for bk, short_l in (("at_will", "At Will"), ("per_day_3", "3/d"), ("per_day_1", "1/d")):
                                    ui.button(
                                        f"+{short_l}",
                                        on_click=lambda s=sp, b=bk: _add_spell_to_bp(s["name"], spell_level=s["level"], bucket_override=b),
                                        color=None,
                                    ).props("outline dense no-caps size=xs").classes("text-purple-200 border-purple-400/40 px-1.5")
                            else:
                                ui.button(
                                    f"+ Add ({lvl_lbl})",
                                    on_click=lambda s=sp: _add_spell_to_bp(s["name"], spell_level=s["level"]),
                                    color=None,
                                ).props("unelevated dense no-caps size=xs").classes("bg-purple-700 text-white px-2")

        _spell_catalog_list()

    def _refresh_spells() -> None:
        _spell_config.refresh()
        if sp_state["rows"]:
            _spell_catalog_list.refresh()

    return _refresh_spells, _load_spells
