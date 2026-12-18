"""
AI Helper Docstring
Purpose: NiceGUI dialog allowing users in the Creature Catalog (`/creatures`) to seed/clone any built-in monster, adversary, environment, or vehicle from DonjonDocs' seeded system libraries (D&D 5e '14/'24, Kobold Press, A5e, UM5, Voidrunner, GeneFunk, Carbon, Draw Steel, Daggerheart, Shadowrun) directly into the Creature Catalog editor — with optional 5e-family Minion/Horde/Elite scaling and cross-system Templates/Traits baked into the seeded Markdown.
Interactions:
- `app.ui.pages.creatures`: launches `open_creature_library_seed_dialog` from both the toolbar ("Clone from Library") and the New Creature editor ("Seed from Library").
- `app.services.stat_block_library`: `list_ally_presets`, `list_monster_templates`, `apply_monster_templates_and_scaling`.
- `app.services.combat_parser.parse_combat_stats` & `app.services.creature_parser.parse_stat_block`.
- `app.rule_systems`: `SheetStyle`, `compatible_catalog_styles`, `is_a5e_style`, `short_label_for_style`.
"""

from __future__ import annotations

import re
from typing import Callable

from nicegui import ui

from app.rule_systems import (
    A5E_MANEUVER_STYLES,
    FIVE_E_CATALOG_STYLES,
    SheetStyle,
    compatible_catalog_styles,
    short_label_for_style,
)
from app.services.combat_parser import parse_combat_stats
from app.services.creature_parser import parse_stat_block
from app.services.session import service_session
from app.services.stat_block_library import (
    StatBlockPreset,
    apply_monster_templates_and_scaling,
    list_ally_presets,
    list_monster_templates,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error
from app.user_context import UserContext

_LIBRARY_SYSTEM_OPTIONS: dict[str, str] = {
    SheetStyle.DND5E.value: "Dungeons & Dragons 5e (2014 / Kobold Press)",
    SheetStyle.DND5E_2024.value: "Dungeons & Dragons 5e (2024 / SRD 5.2)",
    SheetStyle.A5E.value: "Level Up: Advanced 5e",
    SheetStyle.UM5.value: "Ultramodern5",
    SheetStyle.VOIDRUNNER.value: "Voidrunner",
    SheetStyle.GENEFUNK.value: "GeneFunk 2090",
    SheetStyle.CARBON.value: "Carbon 2185",
    SheetStyle.DRAW_STEEL.value: "Draw Steel",
    SheetStyle.DAGGERHEART.value: "Daggerheart (Core + Hope & Fear)",
    SheetStyle.SHADOWRUN_ANARCHY_2.value: "Shadowrun: Anarchy 2.0",
}

_HEADING_RE = re.compile(r"^(\s*>?\s*#{1,4}\s+).+$", re.MULTILINE)
_AC_LINE_RE = re.compile(r"^(\s*>?\s*[-*]\s*\*\*Armor Class\*\*\s*)\d+(.*)$", re.MULTILINE | re.IGNORECASE)
_HP_LINE_RE = re.compile(r"^(\s*>?\s*[-*]\s*\*\*Hit Points\*\*\s*)\d+(.*)$", re.MULTILINE | re.IGNORECASE)
_CR_LINE_RE = re.compile(r"^(\s*>?\s*[-*]\s*\*\*(?:Challenge|CR)\*\*\s*)\S+(.*)$", re.MULTILINE | re.IGNORECASE)


def _sync_baked_stat_lines(
    md: str,
    *,
    base_ac: int,
    new_ac: int,
    base_hp: int,
    new_hp: int,
    base_cr: str,
    new_cr: str,
    resistances: str,
    immunities: str,
    vulnerabilities: str,
    condition_immunities: str,
) -> str:
    """Sync top stat-block header lines when scaling or templates modify AC/HP/CR/defenses."""
    out = md
    if new_ac != base_ac:
        out = _AC_LINE_RE.sub(lambda m: f"{m.group(1)}{new_ac}{m.group(2)}", out, count=1)
    if new_hp != base_hp:
        out = _HP_LINE_RE.sub(lambda m: f"{m.group(1)}{new_hp}", out, count=1)
    if new_cr and new_cr != base_cr:
        out = _CR_LINE_RE.sub(lambda m: f"{m.group(1)}{new_cr}", out, count=1)

    # Sync or insert Damage Vulnerabilities / Resistances / Immunities / Condition Immunities before Challenge.
    defense_rows = [
        ("Damage Vulnerabilities", vulnerabilities),
        ("Damage Resistances", resistances),
        ("Damage Immunities", immunities),
        ("Condition Immunities", condition_immunities),
    ]
    for label, val in defense_rows:
        clean_val = (val or "").strip()
        if not clean_val:
            continue
        line_re = re.compile(
            rf"^(\s*>?\s*[-*]\s*\*\*{re.escape(label)}\*\*\s*).*$",
            re.MULTILINE | re.IGNORECASE,
        )
        if line_re.search(out):
            out = line_re.sub(lambda m, v=clean_val: f"{m.group(1)}{v}", out, count=1)
        elif _CR_LINE_RE.search(out):
            out = _CR_LINE_RE.sub(
                lambda m, lbl=label, v=clean_val: f"> - **{lbl}** {v}\n{m.group(0)}",
                out,
                count=1,
            )
    return out


def build_seeded_creature_payload(
    preset: StatBlockPreset,
    style: SheetStyle,
    *,
    scaling_mode: str = "normal",
    selected_templates: list[dict] | None = None,
) -> dict[str, str]:
    """Compute the final Creature Catalog editor payload from a system library preset.

    Optionally applies 5e-family Minion/Horde/Elite scaling and Templates/Traits,
    updates the top stat-block heading and modified stat lines, and extracts canonical
    metadata (`name`, `size`, `creature_type`, `challenge_rating`).
    """
    final_md = preset.body_md or ""
    final_name = preset.name
    final_cr = preset.challenge_rating or ""
    meta = preset.extra_meta or {}
    final_role = str(meta.get("monster_role") or "standard").strip().lower() or "standard"

    is_5e_moddable = style in FIVE_E_CATALOG_STYLES
    chosen_tpls = list(selected_templates or [])
    if is_5e_moddable and (scaling_mode != "normal" or chosen_tpls):
        parsed_combat = parse_combat_stats(final_md, style)
        base_ac = int(parsed_combat.get("ac") or 10)
        base_hp = int(parsed_combat.get("hp_max") or 10)
        base_cr = str(parsed_combat.get("cr") or preset.challenge_rating or "")
        applied = apply_monster_templates_and_scaling(
            base_name=preset.name,
            base_ac=base_ac,
            base_hp=base_hp,
            base_cr=base_cr,
            base_resistances=str(parsed_combat.get("resistances") or ""),
            base_immunities=str(parsed_combat.get("immunities") or ""),
            base_vulnerabilities=str(parsed_combat.get("vulnerabilities") or ""),
            base_condition_immunities=str(parsed_combat.get("condition_immunities") or ""),
            base_monster_role=final_role,
            base_body_md=final_md,
            scaling_mode=scaling_mode,
            minion_ac=meta.get("minion_ac"),
            minion_hp=meta.get("minion_hp"),
            selected_traits=chosen_tpls,
        )
        final_name = str(applied.get("name") or preset.name)
        final_cr = str(applied.get("cr") or final_cr)
        final_role = str(applied.get("monster_role") or final_role)
        final_md = str(applied.get("body_md") or final_md)
        if final_name != preset.name:
            final_md = _HEADING_RE.sub(lambda m: f"{m.group(1)}{final_name}", final_md, count=1)
        final_md = _sync_baked_stat_lines(
            final_md,
            base_ac=base_ac,
            new_ac=int(applied.get("ac") or base_ac),
            base_hp=base_hp,
            new_hp=int(applied.get("hp_max") or base_hp),
            base_cr=base_cr,
            new_cr=final_cr,
            resistances=str(applied.get("resistances") or ""),
            immunities=str(applied.get("immunities") or ""),
            vulnerabilities=str(applied.get("vulnerabilities") or ""),
            condition_immunities=str(applied.get("condition_immunities") or ""),
        )

    parsed_meta = parse_stat_block(final_md)
    size = parsed_meta.get("size", "")
    creature_type = parsed_meta.get("creature_type", "")
    cr = final_cr or parsed_meta.get("challenge_rating", "")
    name = final_name or parsed_meta.get("name") or preset.name
    monster_role = final_role if final_role != "standard" else parsed_meta.get("monster_role", "standard")

    return {
        "name": name,
        "body_md": final_md,
        "size": size,
        "creature_type": creature_type,
        "challenge_rating": cr,
        "monster_role": monster_role,
        "source_label": preset.source_book or short_label_for_style(style),
    }


async def open_creature_library_seed_dialog(
    user: UserContext,
    on_seed: Callable[[dict[str, str]], None],
    *,
    default_style: SheetStyle = SheetStyle.DND5E,
    initial_preset_key: str | None = None,
) -> None:
    """Open the Seed from System Library modal and invoke `on_seed(payload)` on confirm."""
    all_5e_styles = compatible_catalog_styles(SheetStyle.DND5E, "monsters")

    async def _load_library_presets(style: SheetStyle) -> list[StatBlockPreset]:
        async with service_session() as session:
            rows = await list_ally_presets(session, style, user)
        return [p for p in rows if p.source_group == "Library"]

    async with service_session() as session:
        initial_presets = [
            p for p in await list_ally_presets(session, default_style, user) if p.source_group == "Library"
        ]
        all_templates = await list_monster_templates(
            session, all_5e_styles, owner_id=user.id, primary_style=default_style
        )
    template_by_id: dict[str, dict] = {t["id"]: t for t in all_templates}

    state: dict = {
        "style": default_style,
        "presets": initial_presets,
        "preset_by_label": {},
    }

    def _rebuild_preset_map(loaded: list[StatBlockPreset]) -> None:
        state["presets"] = loaded
        mapping: dict[str, StatBlockPreset] = {}
        for p in loaded:
            lbl = p.label
            if lbl in mapping:
                n = 2
                while f"{lbl} ({n})" in mapping:
                    n += 1
                lbl = f"{lbl} ({n})"
            mapping[lbl] = p
        state["preset_by_label"] = mapping

    _rebuild_preset_map(initial_presets)

    def _book_options() -> dict[str, str]:
        books = sorted({p.source_book for p in state["presets"] if p.source_book})
        opts = {"__all__": f"All Source Books ({len(books)})" if books else "All Source Books"}
        for b in books:
            opts[b] = b
        return opts

    def _is_5e_moddable(style: SheetStyle) -> bool:
        return style in FIVE_E_CATALOG_STYLES

    def _scaling_options(style: SheetStyle, m_ac: int | None = None, m_hp: int | None = None) -> dict[str, str]:
        um5_lbl = (
            f"UM5 Minion 3:1 (listed: AC {m_ac}, HP {m_hp})"
            if m_ac is not None and m_hp is not None
            else "UM5 Minion 3:1 (AC -1, HP ÷ 4; Drone 4:1)"
        )
        one_hp_lbl = "1-HP Minion 4:1 (1 HP, Evasion on Save)"
        mcdm_lbl = "MCDM Minion 5/8/10:1 (Flee, Mortals! 7+CR HP)"
        a5e_horde_lbl = "A5e Horde 40%/20% (HP 8 + CR + CON, +CR dmg)"
        a5e_elite_lbl = "A5e Elite 2× CR (2× HP, Elite Recovery)"
        if style in A5E_MANEUVER_STYLES:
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

    def _template_source_options() -> dict[str, str]:
        counts: dict[str, int] = {}
        for t in all_templates:
            ss = t["source_system"]
            counts[ss] = counts.get(ss, 0) + 1
        opts: dict[str, str] = {
            "__default__": "Current System",
            "__all__": f"All 5e Systems ({len(all_templates)})",
        }
        for s in all_5e_styles:
            if s.value in counts:
                opts[s.value] = f"{short_label_for_style(s)} ({counts[s.value]})"
        return opts

    def _template_options_for_filter(tpl_source: str, style: SheetStyle, selected_ids: list[str] | None = None) -> dict[str, str]:
        keep = set(selected_ids or [])
        if tpl_source == "__all__":
            return {t["id"]: t["label"] for t in all_templates}
        if tpl_source and tpl_source != "__default__":
            return {
                t["id"]: t["label"]
                for t in all_templates
                if t["source_system"] == tpl_source or t["id"] in keep
            }
        style_vals = {style.value}
        if style == SheetStyle.VOIDRUNNER:
            style_vals.add(SheetStyle.A5E.value)
        if style in {SheetStyle.DND5E_2024, SheetStyle.CARBON}:
            style_vals.add(SheetStyle.DND5E.value)
        return {
            t["id"]: t["label"]
            for t in all_templates
            if t["source_system"] in style_vals or t["id"] in keep
        }

    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)

    with dlg, ui.card().classes("w-full max-w-xl max-h-[88vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
        ui.label("Seed Creature from System Library").classes("text-lg font-bold text-white")
        ui.label(
            "Copy any built-in monster, adversary, or vehicle into the Creature Catalog editor "
            "to customize, homebrew, or port to another system."
        ).classes("text-xs text-gray-400 mb-2")

        with ui.row().classes("w-full gap-2 items-center flex-wrap"):
            system_sel = ui.select(
                options=_LIBRARY_SYSTEM_OPTIONS,
                value=default_style.value,
                label="Rule System",
            ).props("dense outlined options-dense").classes("flex-1 min-w-[210px]")

            book_sel = ui.select(
                options=_book_options(),
                value="__all__",
                label="Source Book",
            ).props("dense outlined options-dense").classes("flex-1 min-w-[180px]")

        def _filtered_labels() -> list[str]:
            b = book_sel.value or "__all__"
            return [
                lbl
                for lbl, p in state["preset_by_label"].items()
                if b == "__all__" or p.source_book == b
            ]

        init_labels = _filtered_labels()
        init_val = init_labels[0] if init_labels else None
        if initial_preset_key:
            for lbl, p in state["preset_by_label"].items():
                if p.key == initial_preset_key and lbl in init_labels:
                    init_val = lbl
                    break
        picker_in = ui.select(
            options=init_labels,
            value=init_val,
            label="Choose monster / stat block",
            with_input=True,
        ).props("dense outlined options-dense").classes("w-full mt-1")

        with ui.column().classes(
            "w-full gap-1 mt-2 p-2 rounded border border-amber-500/30 bg-amber-950/15"
        ) as mod_box:
            ui.label("Optional 5e Scaling & Templates (baked into Markdown)").classes(
                "text-xs font-semibold uppercase tracking-wider text-amber-300"
            )
            with ui.row().classes("w-full gap-2 items-center flex-wrap"):
                scaling_sel = ui.select(
                    options=_scaling_options(default_style),
                    value="normal",
                    label="Minion / Scaling",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[200px]")

                tpl_source_sel = ui.select(
                    options=_template_source_options(),
                    value="__default__",
                    label="Template Source",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[160px]")

            templates_sel = ui.select(
                options=_template_options_for_filter("__default__", default_style),
                value=[],
                multiple=True,
                with_input=True,
                label="Attach Templates / Traits (optional)",
            ).props("dense outlined options-dense use-chips clearable").classes("w-full")

        mod_box.set_visibility(_is_5e_moddable(default_style))

        preview_lbl = ui.label("").classes("text-xs text-indigo-300 mt-1")

        def _selected_preset() -> StatBlockPreset | None:
            return state["preset_by_label"].get(picker_in.value or "")

        def _refresh_preview() -> None:
            preset = _selected_preset()
            if not preset:
                preview_lbl.set_text("No matching stat blocks found in this source.")
                return
            style = state["style"]
            is_5e = _is_5e_moddable(style)
            meta = preset.extra_meta or {}
            if is_5e:
                scaling_sel.options = _scaling_options(style, meta.get("minion_ac"), meta.get("minion_hp"))
                scaling_sel.update()
            chosen_tpls = [template_by_id[tid] for tid in (templates_sel.value or []) if tid in template_by_id]
            payload = build_seeded_creature_payload(
                preset,
                style,
                scaling_mode=(scaling_sel.value or "normal") if is_5e else "normal",
                selected_templates=chosen_tpls if is_5e else [],
            )
            bits = [payload["name"]]
            if payload["size"] or payload["creature_type"]:
                bits.append(" ".join(x for x in (payload["size"], payload["creature_type"]) if x))
            if payload["challenge_rating"]:
                bits.append(f"CR {payload['challenge_rating']}")
            if payload["source_label"]:
                bits.append(payload["source_label"])
            preview_lbl.set_text("Preview: " + " · ".join(bits))

        def _on_book_change() -> None:
            opts = _filtered_labels()
            picker_in.options = opts
            picker_in.value = opts[0] if opts else None
            picker_in.update()
            _refresh_preview()

        async def _on_system_change() -> None:
            try:
                new_style = SheetStyle(system_sel.value)
            except ValueError:
                return
            state["style"] = new_style
            loaded = await _load_library_presets(new_style)
            _rebuild_preset_map(loaded)
            book_sel.options = _book_options()
            book_sel.value = "__all__"
            book_sel.update()

            is_5e = _is_5e_moddable(new_style)
            mod_box.set_visibility(is_5e)
            if is_5e:
                scaling_sel.options = _scaling_options(new_style)
                scaling_sel.value = "normal"
                scaling_sel.update()
                tpl_source_sel.value = "__default__"
                tpl_source_sel.update()
                templates_sel.options = _template_options_for_filter("__default__", new_style)
                templates_sel.value = []
                templates_sel.update()

            _on_book_change()

        def _on_tpl_source_change() -> None:
            cur_ids = list(templates_sel.value or [])
            templates_sel.options = _template_options_for_filter(
                tpl_source_sel.value or "__default__", state["style"], cur_ids
            )
            templates_sel.update()

        system_sel.on_value_change(_on_system_change)
        book_sel.on_value_change(lambda _: _on_book_change())
        picker_in.on_value_change(lambda _: _refresh_preview())
        scaling_sel.on_value_change(lambda _: _refresh_preview())
        tpl_source_sel.on_value_change(lambda _: _on_tpl_source_change())
        templates_sel.on_value_change(lambda _: _refresh_preview())
        _refresh_preview()

        def _confirm() -> None:
            preset = _selected_preset()
            if not preset:
                notify_error("Please select a stat block to seed.")
                return
            style = state["style"]
            is_5e = _is_5e_moddable(style)
            chosen_tpls = [template_by_id[tid] for tid in (templates_sel.value or []) if tid in template_by_id]
            payload = build_seeded_creature_payload(
                preset,
                style,
                scaling_mode=(scaling_sel.value or "normal") if is_5e else "normal",
                selected_templates=chosen_tpls if is_5e else [],
            )
            dlg.close()
            on_seed(payload)

        with ui.row().classes("w-full justify-end gap-2 mt-3"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Load into Editor", icon="library_add", on_click=_confirm).props(
                "unelevated color=primary"
            )

    dlg.open()
