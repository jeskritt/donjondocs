"""
AI Helper Docstring
Purpose: Modular Add/Edit Card modal (`open_card_editor_dialog`) shared between a character's Cards tab (`CharacterCard`) and the `/cards` Card Library (`GlobalCard`). Dynamically exposes structured Draw Steel ability fields (Action Type, Distance, Target, Trigger, Power Roll, Tiers 1-3, Spend, Flavor) alongside universal card metadata, uses tracking, and optional "Save to Card Library / Share Publicly" switches for DM creations & 3rd-party content.
Interactions:
- `app.schemas.card_systems.CardSystemConfig`: card types, zones, subtypes.
- `app.schemas.cards`: validates payloads before handing back to caller.
- Called by `deck_panel.py` and `app/ui/pages/cards_library.py`.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.rule_systems import SystemFamily
from app.schemas.card_systems import CardSystemConfig
from app.schemas.daggerheart import DAGGERHEART_DOMAINS, DAGGERHEART_TRAITS
from app.ui.async_helpers import single_flight
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


def open_card_editor_dialog(
    *,
    config: CardSystemConfig,
    mode: str,  # "character" | "library"
    existing: Any | None = None,
    default_card_type: str | None = None,
    default_category: str = "",
    default_zone: str = "deck",
    on_submit: Callable[[dict[str, Any]], Awaitable[None]],
) -> None:
    """Open the Add/Edit Card modal for either a CharacterCard or a GlobalCard."""
    is_edit = existing is not None
    is_draw_steel = config.family == SystemFamily.DRAW_STEEL
    is_daggerheart = config.family == SystemFamily.DAGGERHEART

    type_options = {t.key: t.label for t in config.card_types}
    init_type = (
        existing.card_type
        if existing is not None
        else (default_card_type if default_card_type in type_options else config.card_types[0].key)
    )
    if init_type not in type_options:
        type_options[init_type] = init_type.replace("_", " ").title()
    init_meta = dict(existing.meta or {}) if existing is not None else {}
    init_subtype = (
        str(existing.subtype or "")
        if existing is not None
        else ("Main Action" if init_type == "ability" else "")
    )
    subtype_options = [""] + list(config.subtype_options)
    if init_subtype and init_subtype not in subtype_options:
        subtype_options.append(init_subtype)
    zone_options = {z.key: z.label for z in config.zones}
    init_zone = (
        existing.zone
        if (existing is not None and hasattr(existing, "zone") and existing.zone in zone_options)
        else (default_zone if default_zone in zone_options else config.zones[-1].key)
    )

    dialog_title = (
        f"Edit {existing.title}"
        if is_edit
        else ("New Custom Card" if mode == "character" else "New Library Card (DM / 3rd-Party)")
    )

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-2xl max-h-[90vh] overflow-y-auto p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(dialog_title).classes("text-lg font-bold text-white")
            ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes(
                "text-slate-400"
            )

        with ui.row().classes("w-full gap-2 flex-wrap"):
            title_in = ui.input(
                "Title *",
                value=(existing.title if existing else ""),
                placeholder="e.g. Sunblade of Vasloria, Shield Bash, Slayer of Dragons…",
            ).props("dense outlined dark").classes("flex-[2] min-w-[200px]")

            type_sel = ui.select(
                options=type_options,
                value=init_type,
                label="Card Type",
            ).props("dense outlined dark").classes("flex-1 min-w-[140px]")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            subtype_in = ui.select(
                options=subtype_options,
                value=init_subtype,
                label="Subtype / Action",
                new_value_mode="add-unique",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[150px]")

            category_in = ui.input(
                "Category / Origin",
                value=(existing.category if existing else default_category),
                placeholder="e.g. Censor, Adventure Reward, 1st Echelon, Homebrew",
            ).props("dense outlined dark").classes("flex-1 min-w-[160px]")

            cost_in = ui.input(
                "Cost / Badge",
                value=(existing.cost if existing else ""),
                placeholder="e.g. 5 Wrath, Signature, 1 pt",
            ).props("dense outlined dark").classes("w-36")

            level_in = ui.number(
                "Level / Ech",
                value=(existing.level if existing and existing.level is not None else None),
                min=0,
                max=99,
                step=1,
            ).props("dense outlined dark clearable").classes("w-28")

        tags_in = ui.input(
            "Keywords / Tags (comma-separated)",
            value=", ".join(existing.tags or []) if existing else "",
            placeholder="e.g. Magic, Melee, Strike, Weapon",
        ).props("dense outlined dark").classes("w-full")

        # Character-only controls: Zone + Optional Uses/Charges tracker
        zone_sel = None
        uses_cur_in = None
        uses_max_in = None
        if mode == "character":
            with ui.row().classes("w-full gap-2 flex-wrap items-center"):
                zone_sel = ui.select(
                    options=zone_options,
                    value=init_zone,
                    label="Zone",
                ).props("dense outlined dark").classes("flex-1 min-w-[140px]")
                uses_cur_in = ui.number(
                    "Tokens (optional)" if is_daggerheart else "Uses Left (optional)",
                    value=(existing.uses_current if existing else None),
                    min=0,
                    max=999,
                    step=1,
                ).props("dense outlined dark clearable").classes("w-36")
                uses_max_in = ui.number(
                    "Max Tokens (optional)" if is_daggerheart else "Max Uses (optional)",
                    value=(existing.uses_max if existing else None),
                    min=0,
                    max=999,
                    step=1,
                ).props("dense outlined dark clearable").classes("w-36")

        # Draw Steel Ability structured fields (toggled cleanly when Card Type == 'ability')
        ds_ability_box = ui.column().classes(
            "w-full gap-2 p-3 rounded-lg bg-slate-900/70 border border-slate-700/70"
        )
        ds_fields: dict[str, Any] = {}
        with ds_ability_box:
            ui.label("Draw Steel Ability Details").classes(
                "text-xs font-bold uppercase tracking-wider text-rose-300"
            )
            with ui.row().classes("w-full gap-2 flex-wrap"):
                ds_fields["distance"] = ui.input(
                    "Distance",
                    value=str(init_meta.get("distance") or ""),
                    placeholder="e.g. Melee 1, Ranged 10, 3 cube within 5",
                ).props("dense outlined dark").classes("flex-1 min-w-[160px]")
                ds_fields["target"] = ui.input(
                    "Target",
                    value=str(init_meta.get("target") or ""),
                    placeholder="e.g. One creature, Each enemy in the area",
                ).props("dense outlined dark").classes("flex-1 min-w-[160px]")

            ds_fields["trigger"] = ui.input(
                "Trigger (for Triggered Actions)",
                value=str(init_meta.get("trigger") or ""),
                placeholder="Optional: When an ally within 5 takes damage…",
            ).props("dense outlined dark").classes("w-full")

            ds_fields["power_roll"] = ui.input(
                "Power Roll",
                value=str(init_meta.get("power_roll") or ""),
                placeholder="e.g. Power Roll + Might (leave blank if no roll)",
            ).props("dense outlined dark").classes("w-full")

            ds_fields["tier1"] = ui.input(
                "Tier 1 (≤ 11)",
                value=str(init_meta.get("tier1") or ""),
                placeholder="e.g. 3 + M damage",
            ).props("dense outlined dark").classes("w-full")
            ds_fields["tier2"] = ui.input(
                "Tier 2 (12–16)",
                value=str(init_meta.get("tier2") or ""),
                placeholder="e.g. 6 + M damage; push 1",
            ).props("dense outlined dark").classes("w-full")
            ds_fields["tier3"] = ui.input(
                "Tier 3 (17+)",
                value=str(init_meta.get("tier3") or ""),
                placeholder="e.g. 9 + M damage; push 2; M < strong, prone",
            ).props("dense outlined dark").classes("w-full")

            ds_fields["spend"] = ui.textarea(
                "Spend Heroic Resource (optional Markdown)",
                value=str(init_meta.get("spend") or ""),
                placeholder="e.g. **Spend 2 Wrath:** The target is also slowed (save ends).",
            ).props("dense outlined dark autogrow").classes("w-full")

            ds_fields["flavor"] = ui.input(
                "Flavor Text (optional)",
                value=str(init_meta.get("flavor") or ""),
            ).props("dense outlined dark").classes("w-full")

        def _sync_ds_box() -> None:
            ds_ability_box.set_visibility(is_draw_steel and type_sel.value == "ability")

        # Daggerheart structured fields (Domain + Recall Cost or Subclass Spellcast Trait)
        dh_box = ui.column().classes(
            "w-full gap-2 p-3 rounded-lg bg-slate-900/70 border border-purple-800/60"
        )
        dh_fields: dict[str, Any] = {}
        with dh_box:
            ui.label("Daggerheart Card Details").classes(
                "text-xs font-bold uppercase tracking-wider text-purple-300"
            )
            with ui.row().classes("w-full gap-2 flex-wrap"):
                init_dh_dom = str(init_meta.get("domain") or (existing.category if existing and existing.card_type == "domain" else ""))
                dh_dom_opts = [""] + sorted(DAGGERHEART_DOMAINS.keys())
                if init_dh_dom and init_dh_dom not in dh_dom_opts:
                    dh_dom_opts.append(init_dh_dom)
                dh_fields["domain"] = ui.select(
                    options=dh_dom_opts,
                    value=init_dh_dom,
                    label="Domain",
                    new_value_mode="add-unique",
                    with_input=True,
                ).props("dense outlined dark").classes("flex-1 min-w-[140px]")
                dh_fields["recall_cost"] = ui.number(
                    "Recall Cost (Stress)",
                    value=int(init_meta.get("recall_cost", 0)) if init_meta.get("recall_cost") is not None else 0,
                    min=0,
                    max=12,
                    step=1,
                ).props("dense outlined dark").classes("w-40")
                init_dh_sc = str(init_meta.get("spellcast_trait") or "")
                dh_sc_opts = [""] + [lbl for _, lbl, _ in DAGGERHEART_TRAITS]
                if init_dh_sc and init_dh_sc not in dh_sc_opts:
                    dh_sc_opts.append(init_dh_sc)
                dh_fields["spellcast_trait"] = ui.select(
                    options=dh_sc_opts,
                    value=init_dh_sc,
                    label="Spellcast Trait (Subclass)",
                ).props("dense outlined dark").classes("flex-1 min-w-[150px]")
                dh_fields["token_label"] = ui.input(
                    "Token Label (optional)",
                    value=str(init_meta.get("token_label") or ""),
                    placeholder="e.g. Tokens, Favor, Prayer Dice",
                ).props("dense outlined dark").classes("flex-1 min-w-[150px]")

        def _sync_dh_box() -> None:
            dh_box.set_visibility(is_daggerheart)
            if is_daggerheart and not is_edit and zone_sel is not None:
                tspec = config.type_spec(str(type_sel.value or ""))
                if tspec and tspec.default_zone in zone_options:
                    zone_sel.value = tspec.default_zone

        _sync_ds_box()
        _sync_dh_box()
        type_sel.on_value_change(lambda _: (_sync_ds_box(), _sync_dh_box()))

        player_note_in = None
        if mode == "character":
            player_note_in = ui.input(
                "Personal Note / Choice Annotation (optional)",
                value=str(init_meta.get("player_note") or ""),
                placeholder="e.g. Chosen Damage Immunity: Fire, or house-rule reminder…",
            ).props("dense outlined dark").classes("w-full")

        body_in = ui.textarea(
            "Effect / Rules Body (Markdown supported)",
            value=(existing.body_md if existing else ""),
            placeholder="Describe the card's effect, passive rules, prerequisite, or magic item powers…",
        ).props("dense outlined dark autogrow").classes("w-full")

        # Library / DM sharing controls
        ref_in = None
        save_lib_chk = None
        public_chk = None
        if mode == "library":
            with ui.row().classes("w-full gap-3 items-center flex-wrap"):
                ref_in = ui.input(
                    "Sourcebook / Attribution",
                    value=(existing.reference if existing else "Homebrew"),
                    placeholder="e.g. Homebrew, Campaign Loot, 3rd-Party",
                ).props("dense outlined dark").classes("flex-1 min-w-[180px]")
                public_chk = ui.switch(
                    "Public (all players can auto-fill)",
                    value=bool(existing.is_public) if existing else False,
                ).props("dense").classes("text-xs text-slate-200")
        elif not is_edit:
            with ui.row().classes("w-full gap-4 items-center flex-wrap px-2 py-1.5 rounded bg-slate-900/60 border border-slate-800"):
                save_lib_chk = ui.checkbox("Also save copy to Card Library (reusable)").props("dense").classes(
                    "text-xs text-slate-200"
                )
                public_chk = ui.checkbox("Share publicly (DM / 3rd-party)").props("dense").classes(
                    "text-xs text-slate-300"
                )
                public_chk.bind_visibility_from(save_lib_chk, "value")
                ref_in = ui.input(
                    "Sourcebook / Campaign",
                    value="Homebrew",
                ).props("dense outlined dark").classes("w-48")
                ref_in.bind_visibility_from(save_lib_chk, "value")

        @single_flight
        async def _handle_save() -> None:
            title = (title_in.value or "").strip()
            if not title:
                notify_error("Card title is required.")
                return

            ctype = str(type_sel.value or config.card_types[0].key)
            subtype = str(subtype_in.value or "").strip()
            meta = dict(init_meta)
            if is_draw_steel and ctype == "ability":
                meta["action_type"] = subtype or "Main Action"
                for k, ctrl in ds_fields.items():
                    val = str(ctrl.value or "").strip()
                    if val:
                        meta[k] = val
                    else:
                        meta.pop(k, None)
            elif is_daggerheart:
                dom_val = str(dh_fields["domain"].value or "").strip()
                rc_val = int(dh_fields["recall_cost"].value or 0) if dh_fields["recall_cost"].value not in (None, "") else 0
                sc_val = str(dh_fields["spellcast_trait"].value or "").strip()
                tl_val = str(dh_fields["token_label"].value or "").strip()
                if ctype == "domain":
                    if dom_val:
                        meta["domain"] = dom_val
                    meta["recall_cost"] = rc_val
                    meta["card_kind"] = subtype or "Ability"
                if sc_val:
                    meta["spellcast_trait"] = sc_val
                else:
                    meta.pop("spellcast_trait", None)
                if tl_val:
                    meta["token_label"] = tl_val
                else:
                    meta.pop("token_label", None)

            if player_note_in is not None:
                pnote = (player_note_in.value or "").strip()
                if pnote:
                    meta["player_note"] = pnote
                else:
                    meta.pop("player_note", None)

            lvl_val = int(level_in.value) if level_in.value not in (None, "") else None
            tags_list = [t.strip() for t in (tags_in.value or "").split(",") if t.strip()]

            cat_out = (category_in.value or "").strip()
            cost_out = (cost_in.value or "").strip()
            if is_daggerheart and ctype == "domain":
                if not cat_out and meta.get("domain"):
                    cat_out = str(meta["domain"])
                if not cost_out:
                    cost_out = f"Recall {int(meta.get('recall_cost', 0))}"

            result: dict[str, Any] = {
                "card_type": ctype,
                "subtype": subtype,
                "category": cat_out,
                "title": title,
                "level": lvl_val,
                "cost": cost_out,
                "tags": tags_list,
                "meta": meta,
                "body_md": (body_in.value or "").strip(),
            }
            if mode == "character":
                result["zone"] = str(zone_sel.value) if zone_sel else default_zone
                u_max = int(uses_max_in.value) if uses_max_in and uses_max_in.value not in (None, "") else None
                u_cur = int(uses_cur_in.value) if uses_cur_in and uses_cur_in.value not in (None, "") else u_max
                result["uses_max"] = u_max
                result["uses_current"] = u_cur
                if not is_edit:
                    result["save_to_library"] = bool(save_lib_chk.value) if save_lib_chk else False
                    result["library_is_public"] = bool(public_chk.value) if public_chk else False
                    result["library_reference"] = (ref_in.value or "Homebrew").strip() if ref_in else "Homebrew"
            else:
                result["source"] = config.style.value
                result["reference"] = (ref_in.value or "Homebrew").strip() if ref_in else "Homebrew"
                result["is_public"] = bool(public_chk.value) if public_chk else False

            await on_submit(result)
            dlg.close()

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
            ui.button(
                "Save Changes" if is_edit else "Create Card",
                icon="save" if is_edit else "add",
                on_click=_handle_save,
                color=None,
            ).props("unelevated no-caps").classes("bg-rose-600 hover:bg-rose-500 text-white px-4")

    dlg.open()
