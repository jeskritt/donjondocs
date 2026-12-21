"""
AI Helper Docstring
Purpose: Daggerheart bottom-half Character tab panels — Experiences (`+2` narrative modifiers with 1-click Spend 1 Hope), Class Hope Feature (1-click Spend 3 Hope) & Class Features + optional Class Resource tracker (Favor, Focus, Prayer Dice, Rally Die, etc.) + optional Beastbound Companion mini-card, Inventory & Consumables (auto-fillable from Core + Hope & Fear Loot/Consumable catalogs), Background/Connections/Biography Markdown editor, and the scoped `DAGGERHEART_DPCGL_FOOTER`.
Interactions:
- `app.schemas.card_systems.DAGGERHEART_DPCGL_FOOTER`: DPCGL attribution notice rendered strictly on Daggerheart sheets.
- `app.services.global_items_service.list_items`: Loot & Consumable catalog auto-fill.
- `app.ui.components.sheet.helpers.render_plain_markdown`: nh3-sanitized Markdown rendering.
"""

from __future__ import annotations

import uuid

from nicegui import context as nicegui_context, ui

from app.builders.daggerheart import (
    get_daggerheart_beastforms,
    get_daggerheart_martial_stances,
)
from app.rule_systems import SheetStyle
from app.schemas.card_systems import DAGGERHEART_DPCGL_FOOTER
from app.schemas.daggerheart import (
    DAGGERHEART_BACKGROUND_TEMPLATE,
    DAGGERHEART_BIOGRAPHY_TEMPLATE,
    DAGGERHEART_CLASS_DEFAULTS,
    DAGGERHEART_CLASS_DIE_OPTIONS,
    DAGGERHEART_COMPANION_DICE,
    DAGGERHEART_COMPANION_EXAMPLE_EXPERIENCES,
    DAGGERHEART_COMPANION_TRAINING_SPECS,
    DAGGERHEART_CONNECTIONS_TEMPLATE,
    DAGGERHEART_RANGES,
)
from app.services.global_items_service import list_items
from app.services.session import service_session
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success


def _render_daggerheart_experiences_and_features(state, char_id, user, _save):
    """Render Experiences, Class Features / Class Resource / Companion, Inventory, and DPCGL footer."""

    async def _spend_hope(cost: int, label: str) -> None:
        cs = state["cs"]
        if int(cs.hope_current) < cost:
            notify_error(f"Not enough Hope (need {cost}, have {cs.hope_current}).")
            return
        await _save({"hope_current": int(cs.hope_current) - cost})
        notify_success(f"Spent {cost} Hope — {label}")

    # ------------------------------------------------------------------
    # Experiences Editor
    # ------------------------------------------------------------------
    def _open_experience_dialog(existing: dict | None = None) -> None:
        init = dict(existing or {})
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Experience" if existing else "Add Experience").classes("text-lg font-bold text-white")
            nm_in = ui.input(
                "Experience Phrase *",
                value=str(init.get("name") or ""),
                placeholder="e.g. Former Guild Smuggler, Raised by Wolves, Silver Tongue",
            ).props("dense outlined dark autofocus").classes("w-full")
            mod_in = ui.number(
                "Modifier",
                value=int(init.get("modifier") if init.get("modifier") is not None else 2),
                min=-5,
                max=20,
                step=1,
            ).props("dense outlined dark").classes("w-32")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Experience phrase is required.")
                    return
                cs = state["cs"]
                exps = [e.model_dump() for e in (cs.experiences or [])]
                entry = {"id": str(init.get("id") or uuid.uuid4()), "name": nm, "modifier": int(mod_in.value or 2)}
                replaced = False
                for i, e in enumerate(exps):
                    if e["id"] == entry["id"]:
                        exps[i] = entry
                        replaced = True
                        break
                if not replaced:
                    exps.append(entry)
                await _save({"experiences": exps})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    # ------------------------------------------------------------------
    # Class Feature & Class Resource Editor
    # ------------------------------------------------------------------
    def _open_features_editor() -> None:
        cs = state["cs"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Class Features & Tracker").classes("text-lg font-bold text-white")
            hf_name = ui.input("Hope Feature Name", value=cs.hope_feature_name).props("dense outlined dark").classes("w-full")
            hf_md = ui.textarea("Hope Feature (3 Hope)", value=cs.hope_feature_md).props("dense outlined dark autogrow").classes("w-full")
            cf_md = ui.textarea("Class Features (Markdown)", value=cs.class_feature_md).props("dense outlined dark autogrow").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                res_nm = ui.input(
                    "Class Resource Name (optional)",
                    value=cs.class_resource_name,
                    placeholder="e.g. Favor, Focus, Prayer Dice, Rally Die",
                ).props("dense outlined dark").classes("flex-[2]")
                res_mx = ui.number("Max", value=cs.class_resource_max, min=0, max=99, step=1).props("dense outlined dark").classes("w-24")
            die_opts: dict[str, str] = {"": "None"}
            for d in DAGGERHEART_CLASS_DIE_OPTIONS:
                die_opts[d] = d
            cur_die = (cs.class_resource_die or "").strip()
            if cur_die and cur_die not in die_opts:
                die_opts[cur_die] = cur_die
            with ui.row().classes("w-full gap-2"):
                die_lbl_in = ui.input(
                    "Class Die Label (optional)",
                    value=cs.class_resource_die_label,
                    placeholder="e.g. Patron Die, Combo Die (blank uses resource name)",
                ).props("dense outlined dark").classes("flex-[2]")
                die_sel = ui.select(
                    options=die_opts,
                    value=cur_die if cur_die in die_opts else "",
                    label="Die Type",
                ).props("dense outlined dark").classes("w-28")
            with ui.row().classes("w-full gap-2"):
                pat_nm_in = ui.input(
                    "Patron's Name (Warlock)",
                    value=cs.patron_name,
                    placeholder="e.g. Ashen Sovereign, The Pale Stag",
                ).props("dense outlined dark").classes("flex-1")
                pat_sp_in = ui.input(
                    "Sphere of Influence (Warlock)",
                    value=cs.patron_sphere,
                    placeholder="e.g. Chaos, Shadows, War, Death",
                ).props("dense outlined dark").classes("flex-1")
            with ui.row().classes("w-full gap-2"):
                bf_in = ui.input("Active Beastform (Druid)", value=cs.active_beastform).props("dense outlined dark").classes("flex-1")
                st_in = ui.input("Active Martial Stance (Brawler)", value=cs.active_stance).props("dense outlined dark").classes("flex-1")
            comp_sw = ui.switch("Enable Beastbound Ranger Companion Panel", value=bool(cs.companion.enabled)).props("dense").classes("text-xs text-slate-300")

            async def _commit() -> None:
                comp = cs.companion.model_dump()
                comp["enabled"] = bool(comp_sw.value)
                await _save(
                    {
                        "hope_feature_name": (hf_name.value or "").strip(),
                        "hope_feature_md": (hf_md.value or "").strip(),
                        "class_feature_md": (cf_md.value or "").strip(),
                        "class_resource_name": (res_nm.value or "").strip(),
                        "class_resource_max": max(0, int(res_mx.value or 0)),
                        "class_resource_die_label": (die_lbl_in.value or "").strip(),
                        "class_resource_die": str(die_sel.value or "").strip(),
                        "patron_name": (pat_nm_in.value or "").strip(),
                        "patron_sphere": (pat_sp_in.value or "").strip(),
                        "active_beastform": (bf_in.value or "").strip(),
                        "active_stance": (st_in.value or "").strip(),
                        "companion": comp,
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    def _open_patron_editor() -> None:
        cs = state["cs"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Warlock Patron").classes("text-lg font-bold text-white")
            p_nm = ui.input(
                "Patron's Name",
                value=cs.patron_name,
                placeholder="e.g. Ashen Sovereign, The Pale Stag",
            ).props("dense outlined dark autofocus").classes("w-full")
            p_sp = ui.input(
                "Sphere of Influence",
                value=cs.patron_sphere,
                placeholder="e.g. Nature, Chaos, Wisdom, Mischief, Love, War, Justice, Death",
            ).props("dense outlined dark").classes("w-full")

            async def _commit() -> None:
                await _save(
                    {
                        "patron_name": (p_nm.value or "").strip(),
                        "patron_sphere": (p_sp.value or "").strip(),
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    def _open_manage_stances_dialog() -> None:
        cs = state["cs"]
        tier = int(state["vd"]["top_bar"]["tier"])
        all_stances = get_daggerheart_martial_stances()
        selected = {s.strip().lower(): s.strip() for s in (cs.known_stances or []) if s.strip()}
        checks: dict[str, ui.checkbox] = {}

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[85vh] flex flex-col flex-nowrap p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between shrink-0"):
                with ui.column().classes("gap-0"):
                    ui.label("Manage Known Martial Stances").classes("text-lg font-bold text-white")
                    ui.label(
                        f"Choose 2 Tier 1 stances at Level 1, plus 1 stance of your Tier (Tier {tier}) or lower each time you level up."
                    ).classes("text-[11px] text-slate-400")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            with ui.scroll_area().classes("w-full h-[54vh] pr-2"):
                with ui.column().classes("w-full gap-3"):
                    for t_num in (1, 2, 3, 4):
                        tier_stances = [s for s in all_stances if int(s["tier"]) == t_num]
                        if not tier_stances:
                            continue
                        is_unlocked = t_num <= tier
                        with ui.row().classes("w-full items-center gap-2"):
                            ui.label(f"Tier {t_num}").classes(
                                "text-xs font-bold uppercase tracking-wider "
                                + ("text-orange-300" if is_unlocked else "text-slate-500")
                            )
                            if not is_unlocked:
                                ui.badge("Higher Tier", color="blue-grey-9").classes("text-[9px]")
                        with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 gap-1.5"):
                            for st in tier_stances:
                                title = str(st["title"])
                                is_on = title.lower() in selected
                                with ui.row().classes(
                                    "w-full items-start gap-2 p-2 rounded border "
                                    + (
                                        "bg-orange-950/30 border-orange-700/60"
                                        if is_on
                                        else "bg-slate-900/70 border-slate-800"
                                    )
                                ):
                                    chk = ui.checkbox("", value=is_on).props("dense dark color=orange")
                                    checks[title] = chk
                                    with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                        ui.label(title).classes("text-xs font-bold text-white leading-tight")
                                        ui.label(str(st["body_md"])).classes("text-[11px] text-slate-400 leading-snug")

            async def _commit() -> None:
                chosen = [title for title, chk in checks.items() if bool(chk.value)]
                patch: dict = {"known_stances": chosen}
                cur_active = (state["cs"].active_stance or "").strip()
                if cur_active and cur_active.lower() not in {c.lower() for c in chosen}:
                    patch["active_stance"] = ""
                await _save(patch)
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 pt-1 border-t border-slate-800 shrink-0"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save Stances", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-orange-600 text-white px-4")
        dlg.open()

    async def _activate_stance(title: str, *, spend_focus: bool) -> None:
        cs = state["cs"]
        patch: dict = {"active_stance": title}
        if spend_focus:
            if int(cs.class_resource_current) < 1:
                notify_error("Not enough Focus (need 1 Focus to shift stance).")
                return
            patch["class_resource_current"] = int(cs.class_resource_current) - 1
        await _save(patch)
        notify_success(f"Shifted into {title} stance" + (" (−1 Focus)" if spend_focus else ""))

    async def _activate_beastform(title: str, *, cost: str) -> None:
        cs = state["cs"]
        if not title:
            notify_error("Choose a Beastform first.")
            return
        patch: dict = {"active_beastform": title}
        if cost == "stress":
            if int(cs.stress_marked) >= int(cs.stress_max):
                notify_error("Stress is already full (cannot mark a Stress to transform).")
                return
            patch["stress_marked"] = int(cs.stress_marked) + 1
            msg = f"Transformed into {title} (+1 Stress)"
        elif cost == "hope":
            if int(cs.hope_current) < 3:
                notify_error(f"Not enough Hope for Evolution (need 3, have {cs.hope_current}).")
                return
            patch["hope_current"] = int(cs.hope_current) - 3
            msg = f"Evolution: transformed into {title} (−3 Hope; choose 1 trait +1)"
        else:
            msg = f"Transformed into {title}"
        await _save(patch)
        notify_success(msg)

    def _open_companion_editor() -> None:
        comp = state["cs"].companion
        tr = comp.training
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Ranger Companion").classes("text-lg font-bold text-white")
            with ui.row().classes("w-full gap-2"):
                nm = ui.input("Name", value=comp.name, placeholder="e.g. Ash, Bramble").props("dense outlined dark").classes("flex-1")
                sp = ui.input("Species", value=comp.species, placeholder="e.g. Wolf, Hawk").props("dense outlined dark").classes("flex-1")
            with ui.row().classes("w-full gap-2"):
                ev = ui.number("Base Evasion", value=comp.evasion, min=0, max=40, step=1).props("dense outlined dark").classes("flex-1")
                smx = ui.number("Base Max Stress", value=comp.stress_max, min=1, max=20, step=1).props("dense outlined dark").classes("flex-1")
            if tr.aware or tr.resilient:
                notes = []
                if tr.aware:
                    notes.append(f"Aware +{int(tr.aware) * 2} Evasion")
                if tr.resilient:
                    notes.append(f"Resilient +{int(tr.resilient)} Max Stress")
                ui.label("Training auto-bonuses applied on top of base stats: " + ", ".join(notes) + ".").classes(
                    "text-[11px] text-emerald-300/90 -mt-1"
                )
            with ui.row().classes("w-full gap-2"):
                atk = ui.input("Standard Attack", value=comp.attack_name, placeholder="e.g. Bite, Talons").props("dense outlined dark").classes("flex-1")
                rng_opts = list(DAGGERHEART_RANGES)
                cur_rng = (comp.attack_range or "Melee").strip()
                if cur_rng and cur_rng not in rng_opts:
                    rng_opts.append(cur_rng)
                rng = ui.select(options=rng_opts, value=cur_rng or "Melee", label="Range").props("dense outlined dark").classes("w-32")
                die_opts = list(DAGGERHEART_COMPANION_DICE)
                cur_die = (comp.damage_die or "d6").strip().lower()
                if cur_die and cur_die not in die_opts:
                    die_opts.append(cur_die)
                die = ui.select(options=die_opts, value=cur_die or "d6", label="Damage Die").props("dense outlined dark").classes("w-28")

            async def _commit() -> None:
                upd = comp.model_dump()
                new_base_stress = max(1, int(smx.value or 3))
                eff_stress_max = new_base_stress + int(tr.resilient)
                upd.update(
                    {
                        "enabled": True,
                        "name": (nm.value or "").strip(),
                        "species": (sp.value or "").strip(),
                        "evasion": max(0, int(ev.value or 10)),
                        "stress_max": new_base_stress,
                        "stress_marked": min(eff_stress_max, int(comp.stress_marked)),
                        "attack_name": (atk.value or "").strip(),
                        "attack_range": str(rng.value or "Melee").strip(),
                        "damage_die": str(die.value or "d6").strip(),
                    }
                )
                await _save({"companion": upd})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-emerald-600 text-white px-4")
        dlg.open()

    def _open_companion_experience_dialog(existing: dict | None = None) -> None:
        init = dict(existing or {})
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Companion Experience" if existing else "Add Companion Experience").classes("text-lg font-bold text-white")
            nm_in = ui.input(
                "Companion Experience *",
                value=str(init.get("name") or ""),
                placeholder="e.g. Loyal Until the End, Scout, Bold Distraction",
            ).props("dense outlined dark autofocus").classes("w-full")
            if not existing:
                ex_sel = ui.select(
                    options=list(DAGGERHEART_COMPANION_EXAMPLE_EXPERIENCES),
                    value=None,
                    label="Or pick an Example Companion Experience",
                    clearable=True,
                ).props("dense outlined dark options-dense").classes("w-full")
                ex_sel.on_value_change(lambda e: nm_in.set_value(str(e.value)) if e.value else None)
            mod_in = ui.number(
                "Modifier",
                value=int(init.get("modifier") if init.get("modifier") is not None else 2),
                min=-5,
                max=20,
                step=1,
            ).props("dense outlined dark").classes("w-32")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Companion Experience phrase is required.")
                    return
                comp = state["cs"].companion.model_dump()
                exps = list(comp.get("experiences") or [])
                entry = {"id": str(init.get("id") or uuid.uuid4()), "name": nm, "modifier": int(mod_in.value or 2)}
                replaced = False
                for i, e in enumerate(exps):
                    if e.get("id") == entry["id"]:
                        exps[i] = entry
                        replaced = True
                        break
                if not replaced:
                    exps.append(entry)
                comp["experiences"] = exps
                await _save({"companion": comp})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-emerald-600 text-white px-4")
        dlg.open()

    async def _set_companion_stress(clicked_idx: int, current_val: int, max_val: int) -> None:
        target = clicked_idx if clicked_idx == current_val - 1 else clicked_idx + 1
        comp = state["cs"].companion.model_dump()
        comp["stress_marked"] = max(0, min(max_val, target))
        await _save({"companion": comp})

    def _open_intelligent_picker() -> None:
        comp = state["cs"].companion
        exps = list(comp.experiences or [])
        if not exps:
            notify_error("Add at least one Companion Experience before taking Intelligent.")
            return
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-sm p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Intelligent — Boost Experience (+1)").classes("text-base font-bold text-emerald-300")
            ui.label("Choose which Companion Experience gains a permanent +1 bonus:").classes("text-xs text-slate-300")

            async def _pick_exp(exp_id: str) -> None:
                upd = state["cs"].companion.model_dump()
                tr_d = dict(upd.get("training") or {})
                cur_cnt = int(tr_d.get("intelligent") or 0)
                if cur_cnt >= 3:
                    dlg.close()
                    return
                picked_name = "Experience"
                new_mod = 2
                for e in upd.get("experiences") or []:
                    if e.get("id") == exp_id:
                        e["modifier"] = min(20, int(e.get("modifier", 2)) + 1)
                        picked_name = e.get("name") or "Experience"
                        new_mod = e["modifier"]
                        break
                tr_d["intelligent"] = cur_cnt + 1
                choices = list(tr_d.get("intelligent_choices") or [])
                choices.append(exp_id)
                tr_d["intelligent_choices"] = choices
                upd["training"] = tr_d
                await _save({"companion": upd})
                notify_success(f"Intelligent: {picked_name} increased to +{new_mod}")
                dlg.close()

            with ui.column().classes("w-full gap-1.5"):
                for e in exps:
                    cur_s = f"+{e.modifier}" if e.modifier >= 0 else str(e.modifier)
                    nxt_s = f"+{e.modifier + 1}" if (e.modifier + 1) >= 0 else str(e.modifier + 1)
                    ui.button(
                        f"{e.name or '(Unnamed)'}  ({cur_s} → {nxt_s})",
                        on_click=lambda eid=e.id: _pick_exp(eid),
                        color=None,
                    ).props("unelevated dense no-caps").classes(
                        "w-full justify-start bg-emerald-950/70 hover:bg-emerald-900/80 border border-emerald-700/70 text-emerald-100 text-xs px-3 py-1.5"
                    )

            with ui.row().classes("w-full justify-end mt-1"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
        dlg.open()

    def _open_vicious_picker() -> None:
        comp = state["cs"].companion
        cur_die = (comp.damage_die or "d6").strip().lower()
        die_idx = DAGGERHEART_COMPANION_DICE.index(cur_die) if cur_die in DAGGERHEART_COMPANION_DICE else 0
        next_die = DAGGERHEART_COMPANION_DICE[die_idx + 1] if die_idx + 1 < len(DAGGERHEART_COMPANION_DICE) else None

        cur_rng = (comp.attack_range or "Melee").strip()
        rng_idx = DAGGERHEART_RANGES.index(cur_rng) if cur_rng in DAGGERHEART_RANGES else 0
        next_rng = DAGGERHEART_RANGES[rng_idx + 1] if rng_idx + 1 < len(DAGGERHEART_RANGES) else None

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-sm p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Vicious — Upgrade Attack").classes("text-base font-bold text-emerald-300")
            ui.label("Increase your companion's damage die or attack range by one step:").classes("text-xs text-slate-300")

            async def _pick_vicious(kind: str) -> None:
                upd = state["cs"].companion.model_dump()
                tr_d = dict(upd.get("training") or {})
                cur_cnt = int(tr_d.get("vicious") or 0)
                if cur_cnt >= 3:
                    dlg.close()
                    return
                if kind == "die" and next_die:
                    upd["damage_die"] = next_die
                    msg = f"Vicious: Damage Die stepped up to {next_die}"
                elif kind == "range" and next_rng:
                    upd["attack_range"] = next_rng
                    msg = f"Vicious: Range stepped up to {next_rng}"
                else:
                    dlg.close()
                    return
                tr_d["vicious"] = cur_cnt + 1
                choices = list(tr_d.get("vicious_choices") or [])
                choices.append(kind)
                tr_d["vicious_choices"] = choices
                upd["training"] = tr_d
                await _save({"companion": upd})
                notify_success(msg)
                dlg.close()

            with ui.column().classes("w-full gap-2"):
                die_btn = ui.button(
                    f"Step up Damage Die ({cur_die} → {next_die})" if next_die else f"Damage Die already maxed ({cur_die})",
                    icon="casino",
                    on_click=lambda: _pick_vicious("die"),
                    color=None,
                ).props("unelevated dense no-caps" + ("" if next_die else " disable")).classes(
                    "w-full justify-start bg-emerald-950/70 hover:bg-emerald-900/80 border border-emerald-700/70 text-emerald-100 text-xs px-3 py-2"
                )
                if not next_die:
                    die_btn.classes(replace="w-full justify-start bg-slate-900 border border-slate-700 text-slate-500 text-xs px-3 py-2")
                rng_btn = ui.button(
                    f"Step up Range ({cur_rng} → {next_rng})" if next_rng else f"Range already maxed ({cur_rng})",
                    icon="open_in_full",
                    on_click=lambda: _pick_vicious("range"),
                    color=None,
                ).props("unelevated dense no-caps" + ("" if next_rng else " disable")).classes(
                    "w-full justify-start bg-emerald-950/70 hover:bg-emerald-900/80 border border-emerald-700/70 text-emerald-100 text-xs px-3 py-2"
                )
                if not next_rng:
                    rng_btn.classes(replace="w-full justify-start bg-slate-900 border border-slate-700 text-slate-500 text-xs px-3 py-2")

            with ui.row().classes("w-full justify-end mt-1"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
        dlg.open()

    async def _toggle_training_box(key: str, box_idx: int, max_boxes: int) -> None:
        cs = state["cs"]
        upd = cs.companion.model_dump()
        tr_d = dict(upd.get("training") or {})

        if max_boxes == 1:
            new_val = not bool(tr_d.get(key))
            tr_d[key] = new_val
            upd["training"] = tr_d
            patch: dict = {"companion": upd}
            if key == "light_in_the_dark" and not new_val:
                new_hope_max = max(0, 6 - max(0, min(6, int(cs.scars))))
                if int(cs.hope_current) > new_hope_max:
                    patch["hope_current"] = new_hope_max
            await _save(patch)
            return

        cur_val = int(tr_d.get(key) or 0)
        is_checked = box_idx < cur_val

        # Choice-based multi-box training options: Intelligent & Vicious
        if key == "intelligent":
            if not is_checked:
                _open_intelligent_picker()
                return
            target = box_idx
            remove_n = cur_val - target
            choices = list(tr_d.get("intelligent_choices") or [])
            reverted: list[str] = []
            for _ in range(remove_n):
                if choices:
                    eid = choices.pop()
                    found = False
                    for e in upd.get("experiences") or []:
                        if e.get("id") == eid:
                            e["modifier"] = max(-5, int(e.get("modifier", 2)) - 1)
                            reverted.append(f"{e.get('name') or 'Experience'} ({e['modifier']:+d})")
                            found = True
                            break
                    if not found:
                        reverted.append("removed Experience")
            tr_d["intelligent"] = target
            tr_d["intelligent_choices"] = choices
            upd["training"] = tr_d
            await _save({"companion": upd})
            if reverted:
                notify_success("Unchecked Intelligent — reverted " + ", ".join(reverted))
            return

        if key == "vicious":
            if not is_checked:
                _open_vicious_picker()
                return
            target = box_idx
            remove_n = cur_val - target
            choices = list(tr_d.get("vicious_choices") or [])
            reverted_v: list[str] = []
            for _ in range(remove_n):
                if choices:
                    kind = choices.pop()
                    if kind == "die":
                        cd = str(upd.get("damage_die") or "d6").strip().lower()
                        if cd in DAGGERHEART_COMPANION_DICE:
                            idx = DAGGERHEART_COMPANION_DICE.index(cd)
                            if idx > 0:
                                upd["damage_die"] = DAGGERHEART_COMPANION_DICE[idx - 1]
                                reverted_v.append(f"Damage Die → {upd['damage_die']}")
                    elif kind == "range":
                        cr = str(upd.get("attack_range") or "Melee").strip()
                        if cr in DAGGERHEART_RANGES:
                            idx = DAGGERHEART_RANGES.index(cr)
                            if idx > 0:
                                upd["attack_range"] = DAGGERHEART_RANGES[idx - 1]
                                reverted_v.append(f"Range → {upd['attack_range']}")
            tr_d["vicious"] = target
            tr_d["vicious_choices"] = choices
            upd["training"] = tr_d
            await _save({"companion": upd})
            if reverted_v:
                notify_success("Unchecked Vicious — reverted " + ", ".join(reverted_v))
            return

        # Deterministic multi-box training options: Aware & Resilient
        target = box_idx if box_idx == cur_val - 1 else box_idx + 1
        target = max(0, min(max_boxes, target))
        tr_d[key] = target
        upd["training"] = tr_d
        if key == "resilient":
            eff_max = max(1, int(upd.get("stress_max", 3)) + target)
            upd["stress_marked"] = min(eff_max, int(upd.get("stress_marked", 0)))
        await _save({"companion": upd})

    # ------------------------------------------------------------------
    # Loot & Consumables Catalog Picker + Custom Item Editor
    # ------------------------------------------------------------------
    async def _open_loot_picker() -> None:
        async with service_session() as session:
            all_rows = list(await list_items(session, SheetStyle.DAGGERHEART, owner_id=user.id))
        pstate = {"kind": "All", "search": ""}

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[85vh] flex flex-col flex-nowrap p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between shrink-0"):
                ui.label("Add Daggerheart Loot or Consumable").classes("text-lg font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            with ui.row().classes("w-full gap-2 shrink-0"):
                kind_sel = ui.select(options=["All", "Item", "Consumable"], value="All", label="Type").props(
                    "dense outlined dark"
                ).classes("w-36")
                search_in = ui.input(placeholder="Search loot or consumable…").props(
                    "dense outlined dark clearable"
                ).classes("flex-1")

            async def _add_item_row(row) -> None:
                cs = state["cs"]
                inv = [it.model_dump() for it in (cs.inventory or [])]
                kind = "Consumable" if (row.is_consumable or (row.type or "").lower() == "consumable") else "Item"
                inv.append(
                    {
                        "id": str(uuid.uuid4()),
                        "name": row.name,
                        "kind": kind,
                        "quantity": 1,
                        "description": row.description or "",
                        "is_custom": False,
                    }
                )
                await _save({"inventory": inv})
                notify_success(f"Added {row.name}")

            @ui.refreshable
            def _loot_list():
                q = pstate["search"].lower()
                matches = []
                for r in all_rows:
                    rk = "Consumable" if (r.is_consumable or (r.type or "").lower() == "consumable") else "Item"
                    if pstate["kind"] != "All" and rk != pstate["kind"]:
                        continue
                    if q and q not in f"{r.name} {r.description or ''}".lower():
                        continue
                    matches.append((r, rk))
                if not matches:
                    ui.label("No matching loot found.").classes("text-xs text-slate-400 p-4")
                    return
                for r, rk in matches[:100]:
                    with ui.row().classes(
                        "w-full items-center justify-between gap-2 p-2 rounded bg-slate-900/70 border border-slate-800"
                    ):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            with ui.row().classes("items-center gap-1.5"):
                                ui.label(r.name).classes("text-xs font-bold text-white")
                                ui.badge(rk, color="teal-9" if rk == "Consumable" else "blue-grey-8").classes("text-[9px]")
                            if r.description:
                                ui.label(r.description).classes("text-[11px] text-slate-400 leading-snug")
                        ui.button("Add", on_click=lambda item=r: _add_item_row(item), color=None).props(
                            "unelevated dense no-caps size=xs"
                        ).classes("bg-purple-600 text-white px-3 shrink-0")

            def _refilter() -> None:
                pstate["kind"] = str(kind_sel.value or "All")
                pstate["search"] = str(search_in.value or "").strip()
                _loot_list.refresh()

            kind_sel.on_value_change(lambda _: _refilter())
            search_in.on_value_change(lambda _: _refilter())

            with ui.scroll_area().classes("w-full h-[48vh] pr-2"):
                with ui.column().classes("w-full gap-1.5"):
                    _loot_list()

            with ui.row().classes("w-full justify-between items-center pt-1 border-t border-slate-800 shrink-0"):
                ui.button(
                    "Custom Item",
                    icon="add",
                    on_click=lambda: (dlg.close(), _open_custom_item_dialog()),
                    color=None,
                ).props("outline dense no-caps size=sm").classes("text-purple-200 border-purple-700")
                ui.button("Done", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")
        dlg.open()

    def _open_custom_item_dialog() -> None:
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Add Custom Item / Consumable").classes("text-lg font-bold text-white")
            nm_in = ui.input("Name *").props("dense outlined dark autofocus").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                kind_in = ui.select(options=["Item", "Consumable", "Class Item"], value="Item", label="Kind").props("dense outlined dark").classes("flex-1")
                qty_in = ui.number("Qty", value=1, min=1, max=999, step=1).props("dense outlined dark").classes("w-24")
            desc_in = ui.textarea("Description").props("dense outlined dark autogrow").classes("w-full")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Item name is required.")
                    return
                cs = state["cs"]
                inv = [it.model_dump() for it in (cs.inventory or [])]
                inv.append(
                    {
                        "id": str(uuid.uuid4()),
                        "name": nm,
                        "kind": str(kind_in.value or "Item"),
                        "quantity": max(1, int(qty_in.value or 1)),
                        "description": (desc_in.value or "").strip(),
                        "is_custom": True,
                    }
                )
                await _save({"inventory": inv})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Add", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    @ui.refreshable
    def _section():
        cs = state["cs"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-12 gap-4 items-start"):
            # Left (5 cols): Experiences + Inventory & Consumables
            with ui.column().classes("lg:col-span-5 w-full gap-4"):
                # Experiences Card
                with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        with ui.column().classes("gap-0"):
                            ui.label("Experiences").classes("text-base font-bold text-white")
                            ui.label("Spend 1 Hope to add an Experience modifier to a relevant roll.").classes("text-[11px] text-slate-400")
                        ui.button("+ Add", on_click=lambda: _open_experience_dialog(None), color=None).props(
                            "flat dense no-caps size=sm"
                        ).classes("text-purple-300")

                    if not cs.experiences:
                        ui.label("No Experiences added yet.").classes("text-xs italic text-slate-500")
                    for exp in cs.experiences:
                        mod_str = f"+{exp.modifier}" if exp.modifier >= 0 else str(exp.modifier)
                        with ui.row().classes(
                            "w-full items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-[#141420] border border-slate-800"
                        ):
                            with ui.row().classes("items-center gap-2 min-w-0 flex-1"):
                                ui.badge(mod_str, color="deep-purple-8").classes("text-xs font-bold shrink-0")
                                ui.label(exp.name or "(Unnamed Experience)").classes("text-xs font-semibold text-slate-100 truncate")
                            with ui.row().classes("items-center gap-0.5 shrink-0"):
                                ui.button(
                                    "1 Hope",
                                    on_click=lambda e=exp: _spend_hope(1, f"Experience: {e.name} ({mod_str})"),
                                    color=None,
                                ).props("outline dense no-caps size=xs").classes("text-amber-200 border-amber-700/70 px-1.5")
                                ui.button(
                                    icon="edit",
                                    on_click=lambda e=exp.model_dump(): _open_experience_dialog(e),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white")
                                ui.button(
                                    icon="delete_outline",
                                    on_click=lambda eid=exp.id: _save(
                                        {"experiences": [e.model_dump() for e in cs.experiences if e.id != eid]}
                                    ),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400")

                # Inventory & Consumables Card
                with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label("Inventory & Consumables").classes("text-base font-bold text-white")
                        ui.button("+ Loot / Item", on_click=_open_loot_picker, color=None).props(
                            "flat dense no-caps size=sm"
                        ).classes("text-purple-300")

                    if not cs.inventory:
                        ui.label("Pack is empty.").classes("text-xs italic text-slate-500")
                    for item in cs.inventory:
                        with ui.row().classes(
                            "w-full items-start justify-between gap-2 p-2 rounded bg-[#141420] border border-slate-800"
                        ):
                            with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                    ui.label(item.name).classes("text-xs font-bold text-slate-100")
                                    ui.badge(
                                        item.kind,
                                        color="teal-9" if item.kind == "Consumable" else "blue-grey-8",
                                    ).classes("text-[9px]")
                                if item.description:
                                    ui.label(item.description).classes("text-[11px] text-slate-400 leading-snug")
                            with ui.row().classes("items-center gap-0.5 shrink-0"):
                                async def _adj_qty(iid=item.id, delta=-1):
                                    inv_l = [it.model_dump() for it in cs.inventory]
                                    for it in inv_l:
                                        if it["id"] == iid:
                                            it["quantity"] = max(0, int(it["quantity"]) + delta)
                                    await _save({"inventory": inv_l})

                                ui.button(icon="remove", on_click=lambda iid=item.id: _adj_qty(iid, -1), color=None).props(
                                    "flat round dense size=xs"
                                ).classes("text-slate-400")
                                ui.label(f"×{item.quantity}").classes("text-xs font-bold text-slate-200 w-6 text-center")
                                ui.button(icon="add", on_click=lambda iid=item.id: _adj_qty(iid, 1), color=None).props(
                                    "flat round dense size=xs"
                                ).classes("text-slate-300")
                                ui.button(
                                    icon="delete_outline",
                                    on_click=lambda iid=item.id: _save(
                                        {"inventory": [it.model_dump() for it in cs.inventory if it.id != iid]}
                                    ),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400")

            # Right (7 cols): Class Hope Feature, Class Features, Class Resource, Companion, Background/Connections
            with ui.column().classes("lg:col-span-7 w-full gap-4"):
                with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label(f"{cs.hero_class} Features").classes("text-base font-bold text-white")
                        ui.button("Edit", icon="edit", on_click=_open_features_editor, color=None).props(
                            "flat dense no-caps size=sm"
                        ).classes("text-purple-300")

                    # Class Hope Feature callout
                    if cs.hope_feature_name or cs.hope_feature_md:
                        with ui.column().classes(
                            "w-full gap-1 p-3 rounded-lg bg-amber-950/30 border border-amber-700/50"
                        ):
                            with ui.row().classes("w-full items-center justify-between gap-2"):
                                ui.label(
                                    f"Hope Feature: {cs.hope_feature_name or 'Class Hope Feature'}"
                                ).classes("text-xs font-bold text-amber-300 uppercase tracking-wide")
                                ui.button(
                                    "Spend 3 Hope",
                                    icon="auto_awesome",
                                    on_click=lambda: _spend_hope(3, cs.hope_feature_name or "Class Hope Feature"),
                                    color=None,
                                ).props("unelevated dense no-caps size=xs").classes("bg-amber-600 text-slate-950 font-bold px-2")
                            if cs.hope_feature_md:
                                with ui.element("div").classes("w-full text-xs text-amber-100 leading-relaxed"):
                                    render_plain_markdown(cs.hope_feature_md)

                    # Optional Class Resource & Class Die Tracker (Favor + Patron Die, Focus + Combo Die, Rally Die, etc.)
                    if cs.class_resource_name or cs.class_resource_die:
                        cls_meta = DAGGERHEART_CLASS_DEFAULTS.get(cs.hero_class, {})
                        die_hint = str(cls_meta.get("class_resource_die_hint") or "")

                        async def _set_class_die(new_die: str) -> None:
                            upd: dict = {"class_resource_die": new_die}
                            if new_die and not (cs.class_resource_die_label or "").strip():
                                def_lbl = str(cls_meta.get("class_resource_die_label") or "")
                                if def_lbl:
                                    upd["class_resource_die_label"] = def_lbl
                            await _save(upd)

                        with ui.row().classes(
                            "w-full items-center justify-between gap-2 flex-wrap px-3 py-2 rounded bg-purple-950/30 border border-purple-700/50"
                        ):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                if cs.class_resource_name:
                                    ui.label(cs.class_resource_name).classes("text-xs font-bold text-purple-200")
                                    if cs.class_resource_max:
                                        ui.label(f"{cs.class_resource_current} / {cs.class_resource_max}").classes(
                                            "text-sm font-extrabold text-white"
                                        )
                                    else:
                                        ui.label(str(cs.class_resource_current)).classes("text-sm font-extrabold text-white")

                                cur_die_val = (cs.class_resource_die or "").strip()
                                cur_die_lbl = (cs.class_resource_die_label or "").strip()
                                if cur_die_val:
                                    die_btn_text = f"{cur_die_lbl}: {cur_die_val}" if cur_die_lbl else cur_die_val
                                    die_tip = (
                                        f"Click to change die size • {die_hint}"
                                        if die_hint
                                        else "Click to change class die size"
                                    )
                                    with ui.button(
                                        die_btn_text,
                                        icon="casino",
                                        color=None,
                                    ).props("outline dense no-caps size=xs icon-right=arrow_drop_down").classes(
                                        "text-indigo-200 border-indigo-500/70 bg-indigo-950/50 px-2 font-bold"
                                    ) as die_btn:
                                        die_btn.tooltip(die_tip)
                                        with ui.menu().classes("bg-[#1b1b2b] border border-slate-700 text-slate-200"):
                                            for opt in DAGGERHEART_CLASS_DIE_OPTIONS:
                                                is_cur = cur_die_val.lower() == opt
                                                ui.menu_item(
                                                    opt,
                                                    on_click=lambda d=opt: _set_class_die(d),
                                                ).classes(
                                                    "text-xs font-bold text-purple-300 bg-purple-950/60"
                                                    if is_cur
                                                    else "text-xs"
                                                )
                                            ui.separator().classes("bg-slate-700")
                                            ui.menu_item(
                                                "Clear Die",
                                                on_click=lambda: _set_class_die(""),
                                            ).classes("text-xs text-rose-300")
                                elif cs.class_resource_name:
                                    add_tip = (
                                        f"Set class die • {die_hint}"
                                        if die_hint
                                        else "Set a class die (e.g. Patron Die, Rally Die, Combo Die)"
                                    )
                                    with ui.button(
                                        "+ Die",
                                        icon="casino",
                                        color=None,
                                    ).props("flat dense no-caps size=xs").classes(
                                        "text-slate-400 hover:text-indigo-200 px-1.5"
                                    ) as add_die_btn:
                                        add_die_btn.tooltip(add_tip)
                                        with ui.menu().classes("bg-[#1b1b2b] border border-slate-700 text-slate-200"):
                                            for opt in DAGGERHEART_CLASS_DIE_OPTIONS:
                                                ui.menu_item(
                                                    opt,
                                                    on_click=lambda d=opt: _set_class_die(d),
                                                ).classes("text-xs")

                            if cs.class_resource_name:
                                with ui.row().classes("items-center gap-1"):
                                    ui.button(
                                        icon="remove",
                                        on_click=lambda: _save({"class_resource_current": max(0, int(cs.class_resource_current) - 1)}),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-300")
                                    ui.button(
                                        icon="add",
                                        on_click=lambda: _save(
                                            {
                                                "class_resource_current": (
                                                    min(int(cs.class_resource_max), int(cs.class_resource_current) + 1)
                                                    if cs.class_resource_max
                                                    else int(cs.class_resource_current) + 1
                                                )
                                            }
                                        ),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-purple-200")

                    # Optional Warlock Patron & Sphere of Influence bar
                    is_warlock = (
                        cs.hero_class.strip().lower() == "warlock"
                        or cs.multiclass_class.strip().lower() == "warlock"
                        or bool(cs.patron_name or cs.patron_sphere)
                    )
                    if is_warlock:
                        with ui.row().classes(
                            "w-full items-center justify-between gap-2 flex-wrap px-3 py-1.5 rounded bg-rose-950/25 border border-rose-800/50"
                        ):
                            with ui.row().classes("items-center gap-3 flex-wrap text-xs"):
                                with ui.row().classes("items-center gap-1"):
                                    ui.label("PATRON:").classes("text-[10px] font-bold text-rose-300 uppercase")
                                    ui.label(cs.patron_name or "Not set").classes(
                                        "font-semibold text-white" if cs.patron_name else "italic text-slate-500"
                                    )
                                ui.label("•").classes("text-slate-600")
                                with ui.row().classes("items-center gap-1"):
                                    ui.label("SPHERE OF INFLUENCE:").classes("text-[10px] font-bold text-rose-300 uppercase")
                                    ui.label(cs.patron_sphere or "Not set").classes(
                                        "font-semibold text-white" if cs.patron_sphere else "italic text-slate-500"
                                    )
                            ui.button(
                                icon="edit",
                                on_click=_open_patron_editor,
                                color=None,
                            ).props("flat round dense size=xs").classes("text-rose-300 hover:text-white").tooltip(
                                "Edit Patron's Name & Sphere of Influence"
                            )

                    if cs.class_feature_md:
                        with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                            render_plain_markdown(cs.class_feature_md)

                    # Optional Martial Artist (Brawler) Collapsible Martial Stances Panel
                    is_martial_artist = (
                        cs.subclass.strip().lower() == "martial artist"
                        or cs.multiclass_subclass.strip().lower() == "martial artist"
                        or bool(cs.known_stances)
                        or bool(cs.active_stance)
                    )
                    if is_martial_artist:
                        state.setdefault("dh_stances_open", True)
                        stances_catalog = {str(s["title"]).lower(): s for s in get_daggerheart_martial_stances()}
                        active_st_info = state["vd"].get("active_stance_info")
                        known_list = list(cs.known_stances or [])
                        st_caption = (
                            f"Active: {active_st_info['title']} (Tier {active_st_info['tier']})"
                            if active_st_info
                            else "No active stance"
                        ) + f" • {len(known_list)} known"

                        with ui.expansion(
                            "Martial Stances",
                            caption=st_caption,
                            icon="sports_martial_arts",
                            value=bool(state["dh_stances_open"]),
                            on_value_change=lambda e: state.__setitem__("dh_stances_open", bool(e.value)),
                        ).classes(
                            "w-full rounded-lg bg-[#141422] border border-orange-800/70 text-orange-200 mt-1"
                        ).props("dense header-class='text-orange-300 font-bold text-sm'"):
                            with ui.column().classes("w-full gap-2.5 pt-1 pb-1"):
                                if active_st_info:
                                    with ui.column().classes(
                                        "w-full gap-1 p-2.5 rounded bg-orange-950/35 border border-orange-600/70"
                                    ):
                                        with ui.row().classes("w-full items-center justify-between gap-2"):
                                            with ui.row().classes("items-center gap-1.5"):
                                                ui.badge("ACTIVE STANCE", color="orange-9").classes("text-[9px] font-bold")
                                                ui.label(str(active_st_info["title"])).classes("text-xs font-bold text-white")
                                                ui.label(f"(Tier {active_st_info['tier']})").classes("text-[11px] text-orange-200/80")
                                            ui.button(
                                                "Drop Stance",
                                                icon="close",
                                                on_click=lambda: _save({"active_stance": ""}),
                                                color=None,
                                            ).props("outline dense no-caps size=xs").classes(
                                                "text-orange-200 border-orange-700 px-2"
                                            )
                                        if active_st_info.get("body_md"):
                                            ui.label(str(active_st_info["body_md"])).classes("text-xs text-orange-100 leading-snug")

                                with ui.row().classes("w-full items-center justify-between gap-2"):
                                    ui.label("Known Stances (spend 1 Focus to shift)").classes(
                                        "text-[11px] font-bold text-orange-300/90 uppercase tracking-wide"
                                    )
                                    ui.button(
                                        "Manage Stances",
                                        icon="checklist",
                                        on_click=_open_manage_stances_dialog,
                                        color=None,
                                    ).props("flat dense no-caps size=xs").classes("text-orange-300")

                                if not known_list:
                                    ui.label(
                                        "No Martial Stances selected yet. Click Manage Stances to pick your 2 starting Tier 1 stances (+1 per level)."
                                    ).classes("text-[11px] italic text-slate-400")
                                else:
                                    cur_active_low = (cs.active_stance or "").strip().lower()
                                    for st_name in known_list:
                                        smeta = stances_catalog.get(st_name.lower())
                                        s_tier = int(smeta["tier"]) if smeta else 1
                                        s_rule = str(smeta["body_md"]) if smeta else ""
                                        is_cur = st_name.lower() == cur_active_low
                                        srow = ui.row().classes(
                                            "w-full items-center justify-between gap-2 px-2.5 py-1.5 rounded border "
                                            + (
                                                "bg-orange-950/35 border-orange-600/70"
                                                if is_cur
                                                else "bg-[#10101b] border-slate-800"
                                            )
                                        )
                                        if s_rule:
                                            srow.tooltip(s_rule)
                                        with srow:
                                            with ui.column().classes("gap-0 min-w-0 flex-1"):
                                                with ui.row().classes("items-center gap-1.5"):
                                                    ui.label(st_name).classes("text-xs font-bold text-white")
                                                    ui.badge(f"T{s_tier}", color="orange-10").classes("text-[9px]")
                                                if s_rule:
                                                    ui.label(s_rule).classes("text-[10px] text-slate-400 leading-snug line-clamp-1")
                                            with ui.row().classes("items-center gap-1 shrink-0"):
                                                if is_cur:
                                                    ui.badge("Active", color="orange-8").classes("text-[10px] font-bold")
                                                else:
                                                    ui.button(
                                                        "1 Focus",
                                                        on_click=lambda n=st_name: _activate_stance(n, spend_focus=True),
                                                        color=None,
                                                    ).props("outline dense no-caps size=xs").classes(
                                                        "text-orange-200 border-orange-700/80 px-1.5"
                                                    )
                                                    ui.button(
                                                        icon="bolt",
                                                        on_click=lambda n=st_name: _activate_stance(n, spend_focus=False),
                                                        color=None,
                                                    ).props(f'flat round dense size=xs aria-label="Free shift {st_name}"').classes(
                                                        "text-slate-400 hover:text-orange-200"
                                                    ).tooltip("Shift without spending Focus (e.g. Flow State / Stress)")

                    # Optional Druid Collapsible Beastform Panel
                    is_druid = (
                        cs.hero_class.strip().lower() == "druid"
                        or cs.multiclass_class.strip().lower() == "druid"
                        or bool(cs.active_beastform)
                    )
                    if is_druid:
                        state.setdefault("dh_beastform_open", True)
                        state.setdefault("dh_bf_all_tiers", False)
                        char_tier = int(state["vd"]["top_bar"]["tier"])
                        active_bf_info = state["vd"].get("active_beastform_info")
                        all_bfs = get_daggerheart_beastforms()
                        bf_caption = (
                            f"Active: {active_bf_info['title']}"
                            + (f" ({active_bf_info['stats']})" if active_bf_info.get("stats") else "")
                            if active_bf_info
                            else f"Human Form • Tier 1–{char_tier} forms ready"
                        )

                        with ui.expansion(
                            "Beastform",
                            caption=bf_caption,
                            icon="cruelty_free",
                            value=bool(state["dh_beastform_open"]),
                            on_value_change=lambda e: state.__setitem__("dh_beastform_open", bool(e.value)),
                        ).classes(
                            "w-full rounded-lg bg-[#141422] border border-teal-800/70 text-teal-200 mt-1"
                        ).props("dense header-class='text-teal-300 font-bold text-sm'"):
                            with ui.column().classes("w-full gap-2.5 pt-1 pb-1"):
                                if active_bf_info:
                                    with ui.column().classes(
                                        "w-full gap-1.5 p-2.5 rounded bg-teal-950/35 border border-teal-600/70"
                                    ):
                                        with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                                            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                                ui.badge("BEASTFORM", color="teal-9").classes("text-[9px] font-bold")
                                                ui.label(str(active_bf_info["title"])).classes("text-xs font-bold text-white")
                                                ui.badge(f"Tier {active_bf_info['tier']}", color="teal-10").classes("text-[9px]")
                                            ui.button(
                                                "Drop Beastform",
                                                icon="close",
                                                on_click=lambda: _save({"active_beastform": ""}),
                                                color=None,
                                            ).props("outline dense no-caps size=xs").classes(
                                                "text-teal-200 border-teal-700 px-2"
                                            )
                                        if active_bf_info.get("stats") or active_bf_info.get("attack"):
                                            atk_line = str(active_bf_info.get("attack") or "")
                                            if active_bf_info.get("damage_scaled") and active_bf_info.get("damage_raw"):
                                                atk_line = atk_line.replace(
                                                    str(active_bf_info["damage_raw"]),
                                                    str(active_bf_info["damage_scaled"]),
                                                )
                                            ui.label(
                                                " • ".join(
                                                    bit for bit in (
                                                        str(active_bf_info.get("stats") or ""),
                                                        f"Attack: {atk_line}" if atk_line else "",
                                                    ) if bit
                                                )
                                            ).classes("text-xs font-semibold text-teal-200")
                                        if active_bf_info.get("body_md"):
                                            with ui.element("div").classes("w-full text-[11px] text-teal-100/90 leading-snug"):
                                                render_plain_markdown(str(active_bf_info["body_md"]))

                                avail_bfs = [
                                    b for b in all_bfs if bool(state["dh_bf_all_tiers"]) or int(b["tier"]) <= char_tier
                                ]
                                bf_opts = {
                                    str(b["title"]): f"T{b['tier']} • {b['title']}" + (f" ({b['stats']})" if b.get("stats") else "")
                                    for b in avail_bfs
                                }
                                default_bf = (
                                    str(active_bf_info["title"])
                                    if (active_bf_info and str(active_bf_info["title"]) in bf_opts)
                                    else (next(iter(bf_opts.keys())) if bf_opts else "")
                                )
                                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                                    bf_sel = ui.select(
                                        options=bf_opts,
                                        value=default_bf,
                                        label="Choose Beastform",
                                        with_input=True,
                                    ).props("dense outlined dark options-dense").classes("flex-1 min-w-[200px]")
                                    ui.button(
                                        "1 Stress",
                                        on_click=lambda s=bf_sel: _activate_beastform(str(s.value or ""), cost="stress"),
                                        color=None,
                                    ).props("unelevated dense no-caps size=xs").classes(
                                        "bg-teal-700 hover:bg-teal-600 text-white px-2.5"
                                    ).tooltip("Mark 1 Stress to transform into this Beastform")
                                    ui.button(
                                        "3 Hope",
                                        on_click=lambda s=bf_sel: _activate_beastform(str(s.value or ""), cost="hope"),
                                        color=None,
                                    ).props("outline dense no-caps size=xs").classes(
                                        "text-amber-200 border-amber-700/80 px-2"
                                    ).tooltip("Evolution: Spend 3 Hope to transform without marking Stress (+1 to a trait)")
                                    ui.button(
                                        icon="bolt",
                                        on_click=lambda s=bf_sel: _activate_beastform(str(s.value or ""), cost="free"),
                                        color=None,
                                    ).props("flat round dense size=xs").classes(
                                        "text-slate-400 hover:text-teal-200"
                                    ).tooltip("Set active Beastform without spending Stress or Hope")

                                def _toggle_bf_tiers(e) -> None:
                                    state["dh_bf_all_tiers"] = bool(e.value)
                                    _section.refresh()

                                ui.checkbox(
                                    f"Show all tiers (character is Tier {char_tier})",
                                    value=bool(state["dh_bf_all_tiers"]),
                                    on_change=_toggle_bf_tiers,
                                ).props("dense dark color=teal").classes("text-[11px] text-slate-400 -mt-1")

                    # Optional Beastbound Ranger Companion Sheet (collapsible inside Class Features card)
                    if cs.companion.enabled:
                        comp = cs.companion
                        tr = comp.training
                        cv = state["vd"]["companion"]
                        state.setdefault("dh_companion_open", True)

                        comp_title = f"Companion: {comp.name or 'Unnamed'}" + (
                            f" ({comp.species})" if comp.species else ""
                        )
                        comp_caption = (
                            f"Ev {cv['evasion']} • Stress {cv['stress_marked']}/{cv['stress_max']} • "
                            f"{cv['attack_name']} ({cv['attack_range']}, {cv['damage_scaled']})"
                            + (f" • {cv['training_total']} Training" if cv["training_total"] else "")
                        )

                        with ui.expansion(
                            comp_title,
                            caption=comp_caption,
                            icon="pets",
                            value=bool(state["dh_companion_open"]),
                            on_value_change=lambda e: state.__setitem__("dh_companion_open", bool(e.value)),
                        ).classes(
                            "w-full rounded-lg bg-[#141422] border border-emerald-800/70 text-emerald-200 mt-1"
                        ).props("dense header-class='text-emerald-300 font-bold text-sm'"):
                            with ui.column().classes("w-full gap-3 pt-1 pb-1"):
                                # Top Combat Stats Strip + Edit
                                with ui.row().classes(
                                    "w-full items-center justify-between gap-2 flex-wrap px-2.5 py-2 rounded bg-[#10101b] border border-slate-800"
                                ):
                                    with ui.row().classes("items-center gap-3 flex-wrap"):
                                        ev_chip = ui.row().classes("items-center gap-1 cursor-help")
                                        ev_chip.tooltip(cv["evasion_tooltip"])
                                        with ev_chip:
                                            ui.label("EVASION").classes("text-[10px] font-bold text-slate-400")
                                            ev_cls = "text-sm font-extrabold " + (
                                                "text-emerald-300 underline decoration-dotted decoration-emerald-400/70 underline-offset-4"
                                                if cv["evasion_bonus"]
                                                else "text-white"
                                            )
                                            ui.label(str(cv["evasion"])).classes(ev_cls)

                                        ui.label("•").classes("text-slate-600")

                                        atk_chip = ui.row().classes("items-center gap-1.5 cursor-help flex-wrap")
                                        atk_chip.tooltip(cv["damage_tooltip"])
                                        with atk_chip:
                                            ui.label(cv["attack_name"]).classes("text-xs font-bold text-slate-100")
                                            ui.badge(cv["attack_range"], color="teal-9").classes("text-[10px]")
                                            ui.badge(cv["damage_scaled"], color="emerald-9").classes("text-[10px] font-bold")

                                    ui.button("Edit", icon="edit", on_click=_open_companion_editor, color=None).props(
                                        "flat dense no-caps size=xs"
                                    ).classes("text-emerald-300")

                                # Clickable Companion Stress Pip Track
                                with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                                    s_lbl = ui.row().classes("items-center gap-1.5 cursor-help")
                                    s_lbl.tooltip(cv["stress_tooltip"])
                                    with s_lbl:
                                        ui.label("Stress").classes("text-xs font-bold text-slate-200")
                                        s_cnt_cls = "text-xs font-semibold " + (
                                            "text-rose-300"
                                            if cv["stress_full"]
                                            else (
                                                "text-emerald-300 underline decoration-dotted decoration-emerald-400/70 underline-offset-2"
                                                if cv["stress_bonus"]
                                                else "text-slate-300"
                                            )
                                        )
                                        ui.label(f"{cv['stress_marked']} / {cv['stress_max']}").classes(s_cnt_cls)
                                        ui.label(
                                            "(Fled scene!)" if cv["stress_full"] else f"({cv['stress_remaining']} left)"
                                        ).classes(
                                            "text-[11px] font-bold text-rose-400" if cv["stress_full"] else "text-[11px] text-slate-400"
                                        )
                                    with ui.row().classes("items-center gap-1 flex-wrap"):
                                        for i in range(cv["stress_max"]):
                                            is_on = i < cv["stress_marked"]
                                            ui.button(
                                                on_click=lambda idx=i, m=cv["stress_marked"], mx=cv["stress_max"]: _set_companion_stress(
                                                    idx, m, mx
                                                ),
                                                color=None,
                                            ).props(f'unelevated dense aria-label="Companion Stress {i + 1}"').classes(
                                                "w-6 h-6 min-w-0 p-0 rounded border transition-colors "
                                                + (
                                                    "bg-amber-600 border-amber-400"
                                                    if is_on
                                                    else "bg-slate-900 border-slate-600 hover:border-emerald-400"
                                                )
                                            )

                                # Companion Experiences
                                with ui.column().classes("w-full gap-1.5 pt-2 border-t border-slate-800"):
                                    with ui.row().classes("w-full items-center justify-between gap-2"):
                                        with ui.column().classes("gap-0"):
                                            ui.label("Companion Experiences").classes("text-xs font-bold text-emerald-300 uppercase tracking-wide")
                                            ui.label(
                                                "Spellcast Roll to command • Spend 1 Hope to add an applicable Companion Experience."
                                            ).classes("text-[10px] text-slate-400")
                                        ui.button(
                                            "+ Add",
                                            on_click=lambda: _open_companion_experience_dialog(None),
                                            color=None,
                                        ).props("flat dense no-caps size=xs").classes("text-emerald-300 shrink-0")

                                    if not comp.experiences:
                                        ui.label("No Companion Experiences yet (starts with two +2 Experiences).").classes(
                                            "text-[11px] italic text-slate-500"
                                        )
                                    for cexp in comp.experiences:
                                        cmod_str = f"+{cexp.modifier}" if cexp.modifier >= 0 else str(cexp.modifier)
                                        with ui.row().classes(
                                            "w-full items-center justify-between gap-2 px-2 py-1 rounded bg-[#10101b] border border-slate-800"
                                        ):
                                            with ui.row().classes("items-center gap-2 min-w-0 flex-1"):
                                                ui.badge(cmod_str, color="teal-9").classes("text-xs font-bold shrink-0")
                                                ui.label(cexp.name or "(Unnamed)").classes("text-xs font-semibold text-slate-100 truncate")
                                            with ui.row().classes("items-center gap-0.5 shrink-0"):
                                                ui.button(
                                                    "1 Hope",
                                                    on_click=lambda e=cexp, ms=cmod_str: _spend_hope(
                                                        1, f"Companion Experience: {e.name} ({ms})"
                                                    ),
                                                    color=None,
                                                ).props("outline dense no-caps size=xs").classes(
                                                    "text-amber-200 border-amber-700/70 px-1.5"
                                                )
                                                ui.button(
                                                    icon="edit",
                                                    on_click=lambda e=cexp.model_dump(): _open_companion_experience_dialog(e),
                                                    color=None,
                                                ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white")
                                                ui.button(
                                                    icon="delete_outline",
                                                    on_click=lambda eid=cexp.id: _save(
                                                        {
                                                            "companion": {
                                                                **comp.model_dump(),
                                                                "experiences": [
                                                                    e.model_dump() for e in comp.experiences if e.id != eid
                                                                ],
                                                            }
                                                        }
                                                    ),
                                                    color=None,
                                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400")

                                # Training Checkboxes (All 8 Official Level-Up Options)
                                with ui.column().classes("w-full gap-1.5 pt-2 border-t border-slate-800"):
                                    with ui.row().classes("w-full items-center justify-between"):
                                        ui.label("Training (Level-Up Options)").classes(
                                            "text-xs font-bold text-emerald-300 uppercase tracking-wide"
                                        )
                                        if cv["training_total"]:
                                            ui.badge(f"{cv['training_total']} selected", color="emerald-9").classes("text-[10px]")

                                    with ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-2 gap-1.5"):
                                        for spec in DAGGERHEART_COMPANION_TRAINING_SPECS:
                                            tkey = str(spec["key"])
                                            tlabel = str(spec["label"])
                                            tmax = int(spec["max_boxes"])
                                            tsummary = str(spec["summary"])
                                            trule = str(spec["rule"])
                                            raw_val = getattr(tr, tkey, 0)
                                            filled_n = int(bool(raw_val)) if tmax == 1 else int(raw_val or 0)
                                            is_active = filled_n > 0

                                            trow = ui.row().classes(
                                                "w-full items-start gap-2 px-2 py-1.5 rounded border cursor-help "
                                                + (
                                                    "bg-emerald-950/35 border-emerald-700/60"
                                                    if is_active
                                                    else "bg-[#10101b] border-slate-800"
                                                )
                                            )
                                            trow.tooltip(trule)
                                            with trow:
                                                with ui.row().classes("items-center gap-1 shrink-0 pt-0.5"):
                                                    for bi in range(tmax):
                                                        checked = bi < filled_n
                                                        ui.button(
                                                            icon="check" if checked else "",
                                                            on_click=lambda k=tkey, idx=bi, mx=tmax: _toggle_training_box(
                                                                k, idx, mx
                                                            ),
                                                            color=None,
                                                        ).props(f'unelevated dense size=xs aria-label="{tlabel} {bi + 1}"').classes(
                                                            "w-5 h-5 min-w-0 p-0 rounded border transition-colors "
                                                            + (
                                                                "bg-emerald-600 border-emerald-400 text-white"
                                                                if checked
                                                                else "bg-slate-900 border-slate-600 hover:border-emerald-400 text-transparent"
                                                            )
                                                        )
                                                with ui.column().classes("gap-0 min-w-0 flex-1"):
                                                    ui.label(tlabel).classes(
                                                        "text-xs font-bold leading-tight "
                                                        + ("text-emerald-200" if is_active else "text-slate-200")
                                                    )
                                                    ui.label(tsummary).classes("text-[10px] text-slate-400 leading-snug")

        # Scoped DPCGL Attribution Footer (rendered strictly on Daggerheart sheets)
        ui.label(DAGGERHEART_DPCGL_FOOTER).classes(
            "w-full text-center text-[11px] text-slate-500 pt-3 pb-2"
        )

    _section()
    return _section


def _render_daggerheart_background_card(state, char_id, user, _save):
    """Render Daggerheart Background, Connections & Biography card (mounted on the Notes tab)."""

    def _open_narrative_editor() -> None:
        cs = state["cs"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Background, Connections & Biography").classes("text-lg font-bold text-white")
            bg_in = ui.textarea("Background Answers (Markdown)", value=cs.background_md).props("dense outlined dark autogrow").classes("w-full")
            conn_in = ui.textarea("Party Connections (Markdown)", value=cs.connections_md).props("dense outlined dark autogrow").classes("w-full")
            bio_in = ui.textarea("Appearance & Biography (Markdown)", value=cs.biography_md).props("dense outlined dark autogrow").classes("w-full")

            def _load_templates() -> None:
                filled = []
                if not (bg_in.value or "").strip():
                    bg_in.set_value(DAGGERHEART_BACKGROUND_TEMPLATE)
                    filled.append("Background")
                if not (conn_in.value or "").strip():
                    conn_in.set_value(DAGGERHEART_CONNECTIONS_TEMPLATE)
                    filled.append("Connections")
                if not (bio_in.value or "").strip():
                    bio_in.set_value(DAGGERHEART_BIOGRAPHY_TEMPLATE)
                    filled.append("Appearance & Biography")
                if filled:
                    notify_success("Loaded starter template for: " + ", ".join(filled))
                else:
                    notify_success("All sections already have text (clear a field first to seed its template).")

            async def _commit() -> None:
                await _save(
                    {
                        "background_md": (bg_in.value or "").strip(),
                        "connections_md": (conn_in.value or "").strip(),
                        "biography_md": (bio_in.value or "").strip(),
                    }
                )
                dlg.close()

            with ui.row().classes("w-full items-center justify-between gap-2 mt-2"):
                ui.button(
                    "Load Template",
                    icon="description",
                    on_click=_load_templates,
                    color=None,
                ).props("flat dense no-caps size=sm").classes("text-purple-300").tooltip(
                    "Fill any blank fields with Markdown starter prompts (won't overwrite existing text)"
                )
                with ui.row().classes("items-center gap-2"):
                    ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                    ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    @ui.refreshable
    def _section():
        cs = state["cs"]
        with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Background, Connections & Biography").classes("text-base font-bold text-white")
                ui.button("Edit", icon="edit", on_click=_open_narrative_editor, color=None).props(
                    "flat dense no-caps size=sm"
                ).classes("text-purple-300")

            if not (cs.background_md or cs.connections_md or cs.biography_md):
                ui.label("Click Edit to record your Background answers, Party Connections, or character appearance.").classes(
                    "text-xs italic text-slate-500"
                )
            else:
                if cs.background_md:
                    ui.label("Background").classes("text-[11px] font-bold uppercase text-purple-300")
                    with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                        render_plain_markdown(cs.background_md)
                if cs.connections_md:
                    ui.label("Connections").classes("text-[11px] font-bold uppercase text-purple-300 mt-1")
                    with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                        render_plain_markdown(cs.connections_md)
                if cs.biography_md:
                    ui.label("Appearance & Biography").classes("text-[11px] font-bold uppercase text-purple-300 mt-1")
                    with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                        render_plain_markdown(cs.biography_md)

    _section()
    return _section
