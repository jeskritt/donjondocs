"""
AI Helper Docstring
Purpose: Standalone Card Library page (`/cards`) mirroring `/creatures`. Lets players and DMs browse official seeded cards, author custom/3rd-party/adventure reward cards (magic items, titles, homebrew abilities), toggle `Public` sharing for their table, duplicate official cards into editable homebrew, and import/export JSON card packs. Dynamically displays the active system's `license_footer` so Draw Steel's Creator License notice stays scoped strictly to Draw Steel.
Interactions:
- `app.services.card_service`: all catalog reads/writes, pack export/import, owner map.
- `app.schemas.card_systems`: registered card systems & per-system license footer.
- `app.ui.components.cards.{card_face, card_editor}`: card rendering & authoring modal.
"""

from __future__ import annotations

import json

from nicegui import context as nicegui_context, ui

from app.schemas.card_systems import card_system_for_source, registered_card_systems
from app.schemas.cards import GlobalCardCreate, GlobalCardUpdate
from app.services.card_service import (
    CardServiceError,
    create_global_card,
    delete_global_card,
    duplicate_global_card,
    export_custom_card_pack,
    get_card_owner_username_map,
    import_custom_card_pack,
    list_global_card_categories,
    list_global_cards,
    update_global_card,
)
from app.services.session import service_session
from app.ui.async_helpers import defer_load
from app.ui.auth import current_user_context
from app.ui.components.cards.card_editor import open_card_editor_dialog
from app.ui.components.cards.card_face import card_accent_color, render_card_face
from app.ui.components.header import build_header
from app.ui.components.sidebar import build_sidebar
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success
from app.user_roles import UserRole


@ui.page("/cards")
async def cards_library_page():
    """Browse official & DM/3rd-party custom cards across card-based game systems."""
    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Card Library — DonjonDocs")

    build_header()
    build_sidebar()

    user = current_user_context()
    systems = registered_card_systems()
    default_source = systems[0].style.value if systems else "Draw Steel"

    state: dict = {
        "source": default_source,
        "scope": "all",
        "card_type": "all",
        "category": "",
        "search": "",
        "cards": [],
        "categories": [],
        "owners": {},
        "loaded": False,
        "limit": 60,
    }

    async def _load_cards() -> None:
        async with service_session() as session:
            cats = await list_global_card_categories(
                session,
                user,
                source=state["source"],
                card_type=None if state["card_type"] == "all" else state["card_type"],
            )
            rows = await list_global_cards(
                session,
                user,
                source=state["source"],
                card_type=None if state["card_type"] == "all" else state["card_type"],
                category=state["category"] or None,
                scope=state["scope"],
                search=state["search"] or None,
                limit=state["limit"],
            )
            owners = await get_card_owner_username_map(session, rows)
        state["categories"] = cats
        state["cards"] = list(rows)
        state["owners"] = owners
        state["loaded"] = True
        _content.refresh()

    def _active_config():
        return card_system_for_source(state["source"]) or systems[0]

    def _open_create() -> None:
        cfg = _active_config()

        async def _submit(data: dict) -> None:
            payload = GlobalCardCreate(**data)
            try:
                async with service_session() as session:
                    await create_global_card(session, user, payload)
            except CardServiceError as exc:
                notify_error(exc.message)
                return
            notify_success(f"Created '{payload.title}' in Card Library")
            await _load_cards()

        open_card_editor_dialog(config=cfg, mode="library", on_submit=_submit)

    def _open_edit(card) -> None:
        cfg = _active_config()

        async def _submit(data: dict) -> None:
            payload = GlobalCardUpdate(
                card_type=data["card_type"],
                subtype=data["subtype"],
                category=data["category"],
                title=data["title"],
                level=data["level"],
                cost=data["cost"],
                tags=data["tags"],
                meta=data["meta"],
                body_md=data["body_md"],
                reference=data["reference"],
                is_public=data["is_public"],
            )
            try:
                async with service_session() as session:
                    await update_global_card(session, card.id, payload, user)
            except CardServiceError as exc:
                notify_error(exc.message)
                return
            notify_success(f"Updated '{data['title']}'")
            await _load_cards()

        open_card_editor_dialog(config=cfg, mode="library", existing=card, on_submit=_submit)

    async def _do_duplicate(card) -> None:
        try:
            async with service_session() as session:
                clone = await duplicate_global_card(session, card.id, user)
        except CardServiceError as exc:
            notify_error(exc.message)
            return
        notify_success(f"Cloned '{clone.title}' to My Custom cards")
        await _load_cards()

    def _confirm_delete(card) -> None:
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes("w-full max-w-sm p-5 gap-3").style(
            DIALOG_CARD_STYLE
        ):
            ui.label(f"Delete '{card.title}'?").classes("text-base font-bold text-white")
            ui.label("Characters that already copied this card will keep their copies.").classes(
                "text-xs text-slate-400"
            )

            async def _do_del() -> None:
                try:
                    async with service_session() as session:
                        await delete_global_card(session, card.id, user)
                except CardServiceError as exc:
                    notify_error(exc.message)
                    return
                dlg.close()
                notify_success(f"Deleted '{card.title}'")
                await _load_cards()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Delete", icon="delete", on_click=_do_del, color=None).props("unelevated no-caps").classes(
                    "bg-red-700 text-white"
                )
        dlg.open()

    async def _export_pack() -> None:
        async with service_session() as session:
            pack = await export_custom_card_pack(session, user, source=state["source"])
        if not pack["cards"]:
            notify_error("You have no custom cards to export for this system.")
            return
        ui.download(
            json.dumps(pack, indent=2, ensure_ascii=False).encode("utf-8"),
            filename=f"{state['source'].lower().replace(' ', '_')}_custom_cards.json",
        )
        notify_success(f"Exported {len(pack['cards'])} custom cards")

    def _open_import_dialog() -> None:
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-5 gap-3").style(
            DIALOG_CARD_STYLE
        ):
            ui.label("Import Custom Card Pack (.json)").classes("text-lg font-bold text-white")
            ui.label("Import DM homebrew or 3rd-party card packs into your library.").classes("text-xs text-slate-400")
            pub_sw = ui.switch("Mark imported cards Public (share with all players)", value=False).props("dense")

            async def _on_upload(e) -> None:
                try:
                    raw = await e.file.read()
                    envelope = json.loads(raw.decode("utf-8"))
                    async with service_session() as session:
                        created = await import_custom_card_pack(
                            session, envelope, user, default_public=bool(pub_sw.value)
                        )
                except CardServiceError as exc:
                    notify_error(exc.message)
                    return
                except Exception as exc:
                    notify_error(f"Failed to import pack: {exc}")
                    return
                dlg.close()
                notify_success(f"Imported {len(created)} cards!")
                state["scope"] = "mine"
                await _load_cards()

            ui.upload(on_upload=_on_upload, auto_upload=True, max_file_size=1024 * 1024).props(
                'accept=".json" flat bordered dark'
            ).classes("w-full")

            with ui.row().classes("w-full justify-end mt-2"):
                ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
        dlg.open()

    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-4"):
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            with ui.column().classes("gap-0"):
                ui.label("Card Library").classes("text-3xl font-bold text-white")
                ui.label(
                    "Browse official rulebook cards or publish custom DM rewards, adventure treasures, titles, and 3rd-party cards."
                ).classes("text-sm text-slate-400")
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button("Import Pack", icon="upload", on_click=_open_import_dialog, color=None).props(
                    "outline no-caps"
                ).classes("text-slate-200 border-slate-600")
                ui.button("Export My Cards", icon="download", on_click=_export_pack, color=None).props(
                    "outline no-caps"
                ).classes("text-slate-200 border-slate-600")
                ui.button("New Custom Card", icon="add", on_click=_open_create, color=None).props(
                    "unelevated no-caps"
                ).classes("bg-rose-600 hover:bg-rose-500 text-white px-4")

        @ui.refreshable
        def _content():
            cfg = _active_config()
            type_opts = {"all": "All Types", **{t.key: t.label for t in cfg.card_types}}
            cat_opts = {"": "All Categories", **{c: c for c in state["categories"]}}

            with ui.row().classes(
                "w-full gap-2 items-center flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
            ):
                if len(systems) > 1:
                    sys_sel = ui.select(
                        options=[s.style.value for s in systems],
                        value=state["source"],
                        label="Game System",
                    ).props("dense outlined dark").classes("w-44")
                else:
                    sys_sel = None

                scope_sel = ui.select(
                    options={
                        "all": "All Visible",
                        "official": "Official Seeded",
                        "mine": "My Custom",
                        "community": "Shared DM / Public",
                    },
                    value=state["scope"],
                    label="Scope",
                ).props("dense outlined dark").classes("w-44")

                type_sel = ui.select(
                    options=type_opts,
                    value=state["card_type"] if state["card_type"] in type_opts else "all",
                    label="Card Type",
                ).props("dense outlined dark").classes("w-40")

                cat_sel = ui.select(
                    options=cat_opts,
                    value=state["category"] if state["category"] in cat_opts else "",
                    label="Category / Class",
                    with_input=True,
                ).props("dense outlined dark").classes("w-48")

                search_in = ui.input(
                    placeholder="Search title, cost, keyword, or effect…",
                    value=state["search"],
                ).props("dense outlined dark clearable").classes("flex-1 min-w-[200px]")

                async def _on_filter() -> None:
                    system_changed = False
                    if sys_sel is not None:
                        new_src = str(sys_sel.value or default_source)
                        if new_src != state["source"]:
                            state["source"] = new_src
                            state["card_type"] = "all"
                            state["category"] = ""
                            system_changed = True
                    if not system_changed:
                        state["card_type"] = str(type_sel.value or "all")
                        state["category"] = str(cat_sel.value or "")
                    state["scope"] = str(scope_sel.value or "all")
                    state["search"] = str(search_in.value or "").strip()
                    state["limit"] = 60
                    await _load_cards()

                if sys_sel is not None:
                    sys_sel.on_value_change(lambda _: _on_filter())
                scope_sel.on_value_change(lambda _: _on_filter())
                type_sel.on_value_change(lambda _: _on_filter())
                cat_sel.on_value_change(lambda _: _on_filter())
                search_in.on("keydown.enter", lambda _: _on_filter())
                ui.button("Filter", icon="search", on_click=_on_filter, color=None).props(
                    "unelevated no-caps dense"
                ).classes("bg-indigo-600 text-white px-3")

            if not state["loaded"]:
                ui.label("Loading Card Library…").classes("text-sm text-slate-400 p-6")
                return

            cards = state["cards"]
            if not cards:
                with ui.card().classes("w-full p-8 items-center text-center bg-[#161623] border border-slate-800"):
                    ui.label("No cards match your current filters.").classes("text-sm text-slate-400")
            else:
                with ui.element("div").classes(
                    "w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 items-stretch"
                ):
                    for card in cards:
                        accent = card_accent_color(card, cfg)
                        can_edit = card.owner_id is not None and (
                            card.owner_id == user.id or user.role == UserRole.ADMIN
                        )
                        with ui.card().classes(
                            "w-full p-3.5 gap-2 bg-[#171724] border border-slate-700/80 flex flex-col justify-between"
                        ).style(f"border-top: 3px solid {accent};"):
                            with ui.column().classes("w-full gap-2"):
                                with ui.row().classes("w-full items-center justify-between gap-1 -mt-1 -mb-1"):
                                    with ui.row().classes("items-center gap-1"):
                                        if card.owner_id is None:
                                            ui.badge("Official", color="blue-grey-8").classes("text-[9px]")
                                        elif card.is_public:
                                            author = state["owners"].get(card.owner_id, "DM")
                                            ui.badge(f"Public • {author}", color="teal-9").classes("text-[9px]")
                                        else:
                                            ui.badge("Private", color="deep-purple-8").classes("text-[9px]")

                                    with ui.row().classes("items-center gap-0.5"):
                                        ui.button(
                                            icon="content_copy",
                                            on_click=lambda c=card: _do_duplicate(c),
                                            color=None,
                                        ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white").tooltip(
                                            "Duplicate to editable custom card"
                                        )
                                        if can_edit:
                                            ui.button(
                                                icon="edit",
                                                on_click=lambda c=card: _open_edit(c),
                                                color=None,
                                            ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white").tooltip("Edit")
                                            ui.button(
                                                icon="delete_outline",
                                                on_click=lambda c=card: _confirm_delete(c),
                                                color=None,
                                            ).props("flat round dense size=xs").classes("text-slate-500 hover:text-red-400").tooltip("Delete")

                                render_card_face(card, config=cfg, compact=False)

                            if card.reference:
                                ui.label(card.reference).classes("text-[10px] text-slate-500 pt-1 border-t border-slate-800/70")

                if len(cards) >= state["limit"]:
                    async def _load_more() -> None:
                        state["limit"] += 60
                        await _load_cards()

                    with ui.row().classes("w-full justify-center mt-2"):
                        ui.button(
                            f"Load more (showing {len(cards)})",
                            icon="expand_more",
                            on_click=_load_more,
                            color=None,
                        ).props("outline no-caps").classes("text-slate-300 border-slate-600")

            # Per-system license footer (only renders when the active system declares one)
            if cfg.license_footer:
                ui.label(cfg.license_footer).classes(
                    "w-full text-center text-[11px] text-slate-500 pt-4"
                )

        _content()
        defer_load(_load_cards)
