"""
AI Helper Docstring
Purpose: Reusable full-featured `Cards` tab component (`_render_cards_tab`) for any card-driven game system (Draw Steel today; Daggerheart, Crows, etc. in the future). Provides search, zone/type/subtype/category filtering, Manual vs Grouped views, SortableJS drag-and-drop reorder, Pin/Unpin zone toggles, inline Uses `+/-`, Add-from-Catalog auto-fill, Custom Card editor (with Save-to-Library / Share-Publicly), Duplicate, Delete, and per-system license footer.
Interactions:
- `app.services.card_service`: CRUD, reorder, uses updates.
- `app.ui.components.cards.{card_face, card_editor, catalog_picker}`: card rendering, editing, and catalog auto-fill.
- `app.ui.components.sheet.reorder_ui`: `render_drag_handle`, `wire_sortable_list`.
- Mounted by `app/ui/pages/character_sheet.py` with `data=False`.
"""

from __future__ import annotations

from collections import defaultdict

from nicegui import context as nicegui_context, ui

from app.rule_systems import SystemFamily
from app.schemas.card_systems import CardSystemConfig
from app.schemas.cards import CharacterCardCreate, CharacterCardUpdate
from app.services.card_service import (
    CardServiceError,
    add_card_from_catalog,
    create_character_card,
    delete_character_card,
    list_character_cards,
    list_global_cards,
    reorder_character_cards,
    swap_character_card_zones,
    update_character_card,
)
from app.services.character_seeding import modifier_from_kit_card
from app.services.session import service_session
from app.ui.async_helpers import defer_load, single_flight
from app.ui.components.cards.card_editor import open_card_editor_dialog
from app.ui.components.cards.card_face import card_accent_color, render_card_face
from app.ui.components.cards.catalog_picker import open_catalog_picker_dialog
from app.ui.components.sheet.reorder_ui import render_drag_handle, wire_sortable_list
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext


def _render_cards_tab(
    state: dict,
    char_id: str,
    user: UserContext,
    config: CardSystemConfig,
    on_save_char=None,
):
    """Mount and return the refreshable Cards tab panel for a card-based character sheet."""
    is_daggerheart = config.family == SystemFamily.DAGGERHEART
    state.setdefault("cards_rows", [])
    state.setdefault("cards_loaded", False)
    state.setdefault("cards_search", "")
    state.setdefault("cards_zone_filter", "all")
    state.setdefault("cards_type_filter", "all")
    state.setdefault("cards_subtype_filter", "")
    state.setdefault("cards_group_by", "manual")  # "manual" | "type" | "subtype"
    state.setdefault("cards_compact", False)

    async def _reload_cards() -> None:
        async with service_session() as session:
            rows = await list_character_cards(session, char_id, user)
        state["cards_rows"] = list(rows)
        state["cards_loaded"] = True
        _deck_section.refresh()
        pinned_refresh = state.get("refresh_pinned_strip")
        if callable(pinned_refresh):
            pinned_refresh()

    state["reload_cards_deck"] = _reload_cards

    async def _toggle_pin(card) -> None:
        if is_daggerheart:
            if card.zone == "loadout":
                try:
                    async with service_session() as session:
                        await update_character_card(session, card.id, CharacterCardUpdate(zone="vault"), user)
                except CardServiceError as exc:
                    notify_error(exc.message)
                    return
                notify_success(f"Moved '{card.title}' to Vault")
                await _reload_cards()
                return
            # Moving into Loadout (max 5 cards) — support Recall Cost Stress & atomic swap when full!
            loadout_cards = [r for r in (state.get("cards_rows") or []) if r.zone == "loadout"]
            recall_cost = int((card.meta or {}).get("recall_cost") or 0)
            if len(loadout_cards) < 5 and recall_cost == 0:
                try:
                    async with service_session() as session:
                        await update_character_card(session, card.id, CharacterCardUpdate(zone="loadout"), user)
                except CardServiceError as exc:
                    notify_error(exc.message)
                    return
                notify_success(f"Moved '{card.title}' into Loadout")
                await _reload_cards()
                return
            _open_daggerheart_loadout_swap_dialog(card, loadout_cards, recall_cost)
            return

        next_zone = "deck" if card.zone == config.pinned_zone_key else config.pinned_zone_key
        try:
            async with service_session() as session:
                await update_character_card(session, card.id, CharacterCardUpdate(zone=next_zone), user)
        except CardServiceError as exc:
            notify_error(exc.message)
            return
        await _reload_cards()

    def _open_daggerheart_loadout_swap_dialog(card, loadout_cards: list, recall_cost: int) -> None:
        """Move or atomically swap a Daggerheart card into Loadout, optionally marking Recall Cost Stress."""
        is_full = len(loadout_cards) >= 5
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label(f"Move '{card.title}' to Loadout").classes("text-lg font-bold text-white")
            swap_sel = None
            if is_full:
                ui.label(
                    "Your Loadout is at the 5-card limit. Choose a Loadout card to send to your Vault:"
                ).classes("text-xs text-slate-300")
                swap_opts = {c.id: f"{c.title} ({c.category or 'Domain'} L{c.level or '?'})" for c in loadout_cards}
                swap_sel = ui.select(
                    options=swap_opts,
                    value=loadout_cards[0].id,
                    label="Send to Vault",
                ).props("dense outlined dark").classes("w-full")
            else:
                ui.label(
                    f"Loadout has {len(loadout_cards)} / 5 cards."
                ).classes("text-xs text-slate-400")

            pay_stress_chk = None
            if recall_cost > 0 and callable(on_save_char):
                pay_stress_chk = ui.checkbox(
                    f"Mark {recall_cost} Stress (Recall Cost — uncheck for free Downtime swap)",
                    value=False,
                ).props("dense").classes("text-xs text-amber-200")

            async def _commit() -> None:
                try:
                    async with service_session() as session:
                        if is_full and swap_sel is not None:
                            await swap_character_card_zones(session, card.id, str(swap_sel.value), user)
                        else:
                            await update_character_card(session, card.id, CharacterCardUpdate(zone="loadout"), user)
                except CardServiceError as exc:
                    notify_error(exc.message)
                    return

                if pay_stress_chk is not None and pay_stress_chk.value and callable(on_save_char):
                    cs = state["cs"]
                    new_stress = min(int(cs.stress_max), int(cs.stress_marked) + recall_cost)
                    await on_save_char({"stress_marked": new_stress})

                dlg.close()
                notify_success(f"'{card.title}' is now in your Loadout")
                await _reload_cards()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button(
                    "Swap into Loadout" if is_full else "Move to Loadout",
                    icon="swap_horiz" if is_full else "bolt",
                    on_click=_commit,
                    color=None,
                ).props("unelevated no-caps").classes("bg-purple-600 hover:bg-purple-500 text-white px-4")
        dlg.open()

    async def _quick_add_token(card) -> None:
        """Increment a card's token counter (starts at 1 if unset)."""
        cur = int(card.uses_current or 0)
        try:
            async with service_session() as session:
                await update_character_card(
                    session, card.id, CharacterCardUpdate(uses_current=cur + 1), user
                )
        except CardServiceError as exc:
            notify_error(exc.message)
            return
        await _reload_cards()

    async def _clear_tokens(card) -> None:
        """Remove the token/uses tracker footer from a card (clears uses_current & uses_max)."""
        try:
            async with service_session() as session:
                await update_character_card(
                    session,
                    card.id,
                    CharacterCardUpdate(uses_current=None, uses_max=None),
                    user,
                )
        except CardServiceError as exc:
            notify_error(exc.message)
            return
        await _reload_cards()

    async def _adjust_uses(card, delta: int) -> None:
        cur = int(card.uses_current or 0)
        mx = card.uses_max
        new_val = max(0, cur + delta)
        if mx is not None:
            new_val = min(mx, new_val)
        try:
            async with service_session() as session:
                await update_character_card(
                    session, card.id, CharacterCardUpdate(uses_current=new_val), user
                )
        except CardServiceError as exc:
            notify_error(exc.message)
            return
        await _reload_cards()

    @single_flight
    async def _duplicate_card(card) -> None:
        payload = CharacterCardCreate(
            card_type=card.card_type,
            subtype=card.subtype,
            category=card.category,
            title=f"{card.title} (Copy)"[:140],
            level=card.level,
            cost=card.cost,
            tags=list(card.tags or []),
            meta=dict(card.meta or {}),
            body_md=card.body_md,
            zone=card.zone,
            uses_current=card.uses_current,
            uses_max=card.uses_max,
            is_custom=True,
        )
        try:
            async with service_session() as session:
                await create_character_card(session, char_id, payload, user)
        except CardServiceError as exc:
            notify_error(exc.message)
            return
        notify_success(f"Duplicated '{card.title}'")
        await _reload_cards()

    def _confirm_delete(card) -> None:
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes("w-full max-w-sm p-5 gap-3").style(
            DIALOG_CARD_STYLE
        ):
            ui.label(f"Remove '{card.title}'?").classes("text-base font-bold text-white")
            ui.label("This removes the card from this hero's deck (catalog cards stay intact).").classes(
                "text-xs text-slate-400"
            )

            async def _do_del() -> None:
                try:
                    async with service_session() as session:
                        await delete_character_card(session, card.id, user)
                except CardServiceError as exc:
                    notify_error(exc.message)
                    return
                dlg.close()
                notify_success(f"Removed '{card.title}'")
                await _reload_cards()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Remove", icon="delete", on_click=_do_del, color=None).props("unelevated no-caps").classes(
                    "bg-red-700 text-white"
                )
        dlg.open()

    def _open_edit(card) -> None:
        async def _submit(data: dict) -> None:
            payload = CharacterCardUpdate(
                card_type=data["card_type"],
                subtype=data["subtype"],
                category=data["category"],
                title=data["title"],
                level=data["level"],
                cost=data["cost"],
                tags=data["tags"],
                meta=data["meta"],
                body_md=data["body_md"],
                zone=data["zone"],
                uses_current=data["uses_current"],
                uses_max=data["uses_max"],
                is_custom=True,
            )
            try:
                async with service_session() as session:
                    await update_character_card(session, card.id, payload, user)
            except CardServiceError as exc:
                notify_error(exc.message)
                return
            notify_success(f"Saved '{data['title']}'")
            await _reload_cards()

        open_card_editor_dialog(config=config, mode="character", existing=card, on_submit=_submit)

    state["open_edit_card"] = _open_edit

    def _open_new_custom() -> None:
        default_cat = getattr(state["cs"], "hero_class", "") or ""

        async def _submit(data: dict) -> None:
            payload = CharacterCardCreate(
                card_type=data["card_type"],
                subtype=data["subtype"],
                category=data["category"],
                title=data["title"],
                level=data["level"],
                cost=data["cost"],
                tags=data["tags"],
                meta=data["meta"],
                body_md=data["body_md"],
                zone=data["zone"],
                uses_current=data["uses_current"],
                uses_max=data["uses_max"],
                is_custom=True,
            )
            try:
                async with service_session() as session:
                    await create_character_card(
                        session,
                        char_id,
                        payload,
                        user,
                        save_to_library=bool(data.get("save_to_library")),
                        library_is_public=bool(data.get("library_is_public")),
                        library_reference=str(data.get("library_reference") or "Homebrew"),
                    )
            except CardServiceError as exc:
                notify_error(exc.message)
                return
            suffix = " (also saved to Card Library)" if data.get("save_to_library") else ""
            notify_success(f"Created '{data['title']}'{suffix}")
            await _reload_cards()

        open_card_editor_dialog(
            config=config,
            mode="character",
            default_category=default_cat,
            on_submit=_submit,
        )

    async def _open_picker() -> None:
        if is_daggerheart:
            cs = state["cs"]
            hero_domains = list(getattr(cs, "domains", []) or [])
            if getattr(cs, "multiclass_domain", ""):
                hero_domains.append(cs.multiclass_domain)
            await open_catalog_picker_dialog(
                char_id=char_id,
                user=user,
                config=config,
                hero_vd=state.get("vd"),
                default_card_type="domain",
                default_category="",
                hero_domains=hero_domains,
                hero_level=int(getattr(cs, "level", 1) or 1),
                on_added=_reload_cards,
            )
            return
        async def _equip_kit_from_catalog(kit_row) -> None:
            if not callable(on_save_char):
                return
            mod_dict = modifier_from_kit_card(kit_row)
            mods = [m.model_dump() for m in state["cs"].modifiers]
            mods.append(mod_dict)
            await on_save_char({"modifiers": mods})
            sig_title = str((kit_row.meta or {}).get("signature_ability_title") or "").strip()
            if sig_title:
                async with service_session() as session:
                    ab_rows = await list_global_cards(
                        session,
                        user,
                        source=config.style.value,
                        card_type="ability",
                        search=sig_title,
                        limit=25,
                    )
                    match = next((a for a in ab_rows if a.title.lower() == sig_title.lower()), None)
                    if match is not None:
                        await add_card_from_catalog(session, char_id, match.id, user, zone="pinned")
            notify_success(f"Equipped Kit '{kit_row.title}'" + (f" & pinned '{sig_title}'" if sig_title else ""))
            await _reload_cards()

        track_treasure_fn = state.get("track_treasure_card_as_modifier")
        default_cat = getattr(state["cs"], "hero_class", "") or ""
        await open_catalog_picker_dialog(
            char_id=char_id,
            user=user,
            config=config,
            hero_vd=state.get("vd"),
            default_card_type="ability",
            default_category=default_cat,
            on_added=_reload_cards,
            on_equip_kit=_equip_kit_from_catalog if callable(on_save_char) else None,
            on_track_treasure=track_treasure_fn if callable(track_treasure_fn) else None,
        )

    state["open_card_catalog_picker"] = _open_picker

    def _render_single_card(card, *, draggable: bool) -> None:
        accent = card_accent_color(card, config)
        is_pinned = card.zone == config.pinned_zone_key
        with ui.card().classes(
            "w-full p-3.5 gap-2 bg-[#171724] border border-slate-700/80 flex flex-col justify-between"
        ).style(f"border-top: 3px solid {accent};").props(f'data-item-id="{card.id}"'):
            with ui.column().classes("w-full gap-2"):
                # Action toolbar row
                with ui.row().classes("w-full items-center justify-between gap-1 -mt-1 -mb-1"):
                    with ui.row().classes("items-center gap-1"):
                        if draggable:
                            render_drag_handle()
                        if is_daggerheart:
                            if card.zone == "loadout":
                                ui.badge("Loadout", color="deep-purple-8").classes("text-[9px]")
                            elif card.zone == "vault":
                                ui.badge("Vault", color="blue-grey-8").classes("text-[9px]")
                            else:
                                ui.badge("Active", color="teal-9").classes("text-[9px]")
                        elif is_pinned:
                            ui.badge("Pinned", color="pink-9").classes("text-[9px]")
                        if card.is_custom:
                            ui.badge("Custom", color="purple-8").classes("text-[9px]")

                    with ui.row().classes("items-center gap-0.5"):
                        if is_daggerheart and card.card_type == "domain":
                            ui.button(
                                icon="inventory_2" if is_pinned else "bolt",
                                on_click=lambda c=card: _toggle_pin(c),
                                color=None,
                            ).props("flat round dense size=xs").classes(
                                "text-amber-300" if is_pinned else "text-purple-400 hover:text-purple-200"
                            ).tooltip("Move to Vault" if is_pinned else "Move / Swap into Loadout")
                        elif not is_daggerheart:
                            ui.button(
                                icon="push_pin",
                                on_click=lambda c=card: _toggle_pin(c),
                                color=None,
                            ).props("flat round dense size=xs").classes(
                                "text-rose-400" if is_pinned else "text-slate-500 hover:text-slate-200"
                            ).tooltip("Unpin from Character tab" if is_pinned else "Pin to Character tab")

                        if is_daggerheart and card.uses_current is None and card.uses_max is None:
                            ui.button(
                                icon="toll",
                                on_click=lambda c=card: _quick_add_token(c),
                                color=None,
                            ).props(
                                f'flat round dense size=xs aria-label="Place token on {card.title}"'
                            ).classes("text-slate-500 hover:text-amber-300").tooltip(
                                "Place a Token on this card"
                            )

                        ui.button(
                            icon="edit",
                            on_click=lambda c=card: _open_edit(c),
                            color=None,
                        ).props(f'flat round dense size=xs aria-label="Edit {card.title}"').classes(
                            "text-slate-400 hover:text-white"
                        ).tooltip("Edit card")

                        ui.button(
                            icon="content_copy",
                            on_click=lambda c=card: _duplicate_card(c),
                            color=None,
                        ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white").tooltip("Duplicate card")

                        ui.button(
                            icon="delete_outline",
                            on_click=lambda c=card: _confirm_delete(c),
                            color=None,
                        ).props("flat round dense size=xs").classes("text-slate-500 hover:text-red-400").tooltip("Remove card")

                render_card_face(
                    card,
                    config=config,
                    hero_vd=state.get("vd"),
                    compact=bool(state["cards_compact"]),
                )

            # Draw Steel Treasure shortcut: 1-click track item Stamina/damage/card bonuses as a sheet Modifier
            if (
                config.family == SystemFamily.DRAW_STEEL
                and card.card_type == "treasure"
                and str(card.subtype or "").lower() != "consumable"
            ):
                track_fn = state.get("track_treasure_card_as_modifier")
                if callable(track_fn):
                    existing_mods = getattr(state["cs"], "modifiers", []) or []
                    is_tracked = any(
                        m.name.strip().lower() == card.title.strip().lower()
                        for m in existing_mods
                    )
                    with ui.row().classes(
                        "w-full items-center justify-between pt-2 mt-1 border-t border-slate-800/80"
                    ):
                        ui.label(
                            "Tracked in Modifiers ✓" if is_tracked else "Apply item bonuses to sheet?"
                        ).classes("text-[11px] " + ("text-emerald-300 font-semibold" if is_tracked else "text-slate-400"))
                        ui.button(
                            "Edit Bonus" if is_tracked else "Track Bonuses",
                            icon="tune" if is_tracked else "auto_fix_high",
                            on_click=lambda c=card: track_fn(c),
                            color=None,
                        ).props(
                            f'outline dense no-caps size=xs aria-label="Track Bonuses for {card.title}"'
                        ).classes(
                            "text-emerald-300 border-emerald-700/70 px-2"
                            if is_tracked
                            else "text-indigo-200 border-indigo-700/70 px-2"
                        )

            # Optional Uses / Tokens footer strip
            if card.uses_max is not None or card.uses_current is not None:
                cur = int(card.uses_current or 0)
                mx = card.uses_max
                tok_word = str((card.meta or {}).get("token_label") or ("Tokens" if is_daggerheart else "Uses"))
                with ui.row().classes(
                    "w-full items-center justify-between pt-2 mt-1 border-t border-slate-800/80"
                ):
                    lbl = f"{tok_word}: {cur} / {mx}" if mx is not None else f"{tok_word}: {cur}"
                    ui.label(lbl).classes("text-xs font-semibold text-amber-300")
                    with ui.row().classes("items-center gap-1"):
                        ui.button(
                            icon="remove",
                            on_click=lambda c=card: _adjust_uses(c, -1),
                            color=None,
                        ).props("flat round dense size=xs").classes("text-slate-300")
                        ui.button(
                            icon="add",
                            on_click=lambda c=card: _adjust_uses(c, 1),
                            color=None,
                        ).props("flat round dense size=xs").classes("text-slate-300")
                        ui.button(
                            icon="close",
                            on_click=lambda c=card: _clear_tokens(c),
                            color=None,
                        ).props(
                            f'flat round dense size=xs aria-label="Remove token tracker from {card.title}"'
                        ).classes("text-slate-500 hover:text-rose-400").tooltip(
                            "Remove token tracker from this card"
                        )

    @ui.refreshable
    def _deck_section():
        rows = list(state.get("cards_rows") or [])
        pinned_count = sum(1 for r in rows if r.zone == config.pinned_zone_key)

        # Header & Primary Actions
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            with ui.column().classes("gap-0"):
                ui.label(config.tab_label).classes("text-xl font-bold text-white")
                if is_daggerheart:
                    vault_count = sum(1 for r in rows if r.zone == "vault")
                    active_count = sum(1 for r in rows if r.zone == "active")
                    subtitle = f"Loadout: {pinned_count} / 5 • Vault: {vault_count} • Heritage & Features: {active_count}"
                else:
                    subtitle = f"{len(rows)} cards in deck • {pinned_count} pinned to Character tab"
                ui.label(subtitle).classes("text-xs text-slate-400")
            with ui.row().classes("items-center gap-2 flex-wrap"):
                primary_btn_cls = (
                    "bg-purple-600 hover:bg-purple-500 text-white px-3"
                    if is_daggerheart
                    else "bg-rose-600 hover:bg-rose-500 text-white px-3"
                )
                ui.button(
                    "Add from Catalog",
                    icon="auto_awesome",
                    on_click=_open_picker,
                    color=None,
                ).props("unelevated no-caps").classes(primary_btn_cls)
                ui.button(
                    "Custom Card",
                    icon="add",
                    on_click=_open_new_custom,
                    color=None,
                ).props("outline no-caps").classes("text-slate-200 border-slate-600 px-3")

        # Filter & Grouping Bar
        type_opts = {"all": "All Types", **{t.key: t.label for t in config.card_types}}
        present_subtypes = sorted({r.subtype for r in rows if r.subtype})
        with ui.row().classes(
            "w-full gap-2 items-center flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            search_in = ui.input(
                placeholder="Filter deck by title, keyword, cost, or text…",
                value=state["cards_search"],
            ).props("dense outlined dark clearable").classes("flex-1 min-w-[200px]")

            zone_opts = {"all": "All Zones", **{z.key: z.label for z in config.zones}}
            zone_sel = ui.select(
                options=zone_opts,
                value=state["cards_zone_filter"] if state["cards_zone_filter"] in zone_opts else "all",
                label="Zone",
            ).props("dense outlined dark").classes("w-44")

            type_sel = ui.select(
                options=type_opts,
                value=state["cards_type_filter"],
                label="Card Type",
            ).props("dense outlined dark").classes("w-40")

            sub_sel = ui.select(
                options={"": "All Actions / Subtypes", **{s: s for s in present_subtypes}},
                value=state["cards_subtype_filter"] if state["cards_subtype_filter"] in present_subtypes else "",
                label="Subtype",
            ).props("dense outlined dark").classes("w-44")

            grp_sel = ui.select(
                options={"manual": "Manual Order", "type": "Group by Type", "subtype": "Group by Action"},
                value=state["cards_group_by"],
                label="Layout",
            ).props("dense outlined dark").classes("w-40")

            compact_sw = ui.switch("Compact", value=bool(state["cards_compact"])).props("dense").classes(
                "text-xs text-slate-300"
            )

            def _apply_filters() -> None:
                state["cards_search"] = str(search_in.value or "").strip()
                state["cards_zone_filter"] = str(zone_sel.value or "all")
                state["cards_type_filter"] = str(type_sel.value or "all")
                state["cards_subtype_filter"] = str(sub_sel.value or "")
                state["cards_group_by"] = str(grp_sel.value or "manual")
                state["cards_compact"] = bool(compact_sw.value)
                _deck_section.refresh()

            search_in.on_value_change(lambda _: _apply_filters())
            zone_sel.on_value_change(lambda _: _apply_filters())
            type_sel.on_value_change(lambda _: _apply_filters())
            sub_sel.on_value_change(lambda _: _apply_filters())
            grp_sel.on_value_change(lambda _: _apply_filters())
            compact_sw.on_value_change(lambda _: _apply_filters())

        # Apply client-side filter against loaded deck
        q = state["cards_search"].lower()
        filtered = []
        for r in rows:
            if state["cards_zone_filter"] != "all" and r.zone != state["cards_zone_filter"]:
                continue
            if state["cards_type_filter"] != "all" and r.card_type != state["cards_type_filter"]:
                continue
            if state["cards_subtype_filter"] and r.subtype != state["cards_subtype_filter"]:
                continue
            if q:
                hay = " ".join(
                    [
                        r.title,
                        r.category,
                        r.subtype,
                        r.cost,
                        " ".join(str(t) for t in (r.tags or [])),
                        r.body_md,
                        str((r.meta or {}).get("tier1") or ""),
                        str((r.meta or {}).get("tier2") or ""),
                        str((r.meta or {}).get("tier3") or ""),
                        str((r.meta or {}).get("player_note") or ""),
                    ]
                ).lower()
                if q not in hay:
                    continue
            filtered.append(r)

        if not state["cards_loaded"]:
            ui.label("Loading cards…").classes("text-sm text-slate-400 p-6")
        elif not filtered:
            with ui.card().classes("w-full p-8 items-center text-center bg-[#161623] border border-slate-800 gap-2"):
                ui.icon("style", size="40px").classes("text-slate-600")
                ui.label(
                    "No cards yet. Add abilities, features, perks, titles, or treasures from the catalog!"
                    if not rows
                    else "No cards match your current filters."
                ).classes("text-sm text-slate-400")
        else:
            group_by = state["cards_group_by"]
            is_filtered = bool(
                q
                or state["cards_zone_filter"] != "all"
                or state["cards_type_filter"] != "all"
                or state["cards_subtype_filter"]
            )
            if group_by == "manual":
                can_drag = not is_filtered and len(filtered) > 1
                grid = ui.element("div").classes(
                    "w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 items-stretch"
                )
                with grid:
                    for card in filtered:
                        _render_single_card(card, draggable=can_drag)

                if can_drag:
                    async def _on_reorder(ordered_ids: list[str]) -> None:
                        async with service_session() as session:
                            await reorder_character_cards(session, char_id, ordered_ids, user)
                        await _reload_cards()

                    wire_sortable_list(grid, _on_reorder)
            else:
                buckets: dict[str, list] = defaultdict(list)
                for card in filtered:
                    if group_by == "type":
                        tspec = config.type_spec(card.card_type)
                        lbl = tspec.label if tspec else card.card_type.replace("_", " ").title()
                    else:
                        lbl = card.subtype or "Other"
                    buckets[lbl].append(card)

                for group_label, gcards in buckets.items():
                    with ui.expansion(
                        f"{group_label} ({len(gcards)})",
                        value=True,
                    ).classes("w-full rounded-lg bg-[#141420] border border-slate-800"):
                        with ui.element("div").classes(
                            "w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 p-2 items-stretch"
                        ):
                            for card in gcards:
                                _render_single_card(card, draggable=False)

        # System-scoped license footer (only rendered when this system declares one!)
        if config.license_footer:
            ui.label(config.license_footer).classes(
                "w-full text-center text-[11px] text-slate-500 pt-4 pb-2"
            )

    _deck_section()
    state["refresh_cards_deck"] = _deck_section.refresh
    defer_load(_reload_cards)
    return _deck_section
