"""
AI Helper Docstring
Purpose: NiceGUI pages for the Domains Tracker:
- `/domains`: Landing page listing all Bastions, Strongholds, Towns, and Custom Domains visible to the user (owned + shared with me + public), with search/type/scope filters, template-seeded creation dialog, JSON import/export, copy, share, and delete actions.
- `/domains/{domain_id}`: Focused collaborative Domain workspace with sticky header bar, live viewer presence chips, 4-tier permission badges, header details + customizable stat pills (`header_panel.py`), sortable feature/building card grid (`card_grid.py`), and live in-process sync (`domain_sync_hub`).
Interactions:
- `app.services.domain_service`: all DB reads/writes, 4-tier RBAC, OCC, copy, export/import.
- `app.services.domain_templates`: starter template metadata for the New Domain dialog.
- `app.ui.domain_sync`: live collaborative updates and soft presence indicators.
- `app.ui.components.domains.*`: modular panels & dialogs.
"""

from __future__ import annotations

import json

from nicegui import context as nicegui_context, ui

from app.schemas.domain import (
    DOMAIN_TYPE_LABELS,
    DOMAIN_TYPE_SHORT_LABELS,
    DomainCreate,
    DomainDetailOut,
    DomainSummaryOut,
)
from app.services.domain_io import MAX_IMPORT_BYTES, export_domain_filename
from app.services.domain_service import (
    DomainServiceError,
    copy_domain,
    create_domain,
    delete_domain,
    export_domain,
    get_domain_detail,
    import_domain,
    list_domains_visible_to,
)
from app.services.domain_templates import DOMAIN_TEMPLATES
from app.services.session import service_session
from app.ui.async_helpers import defer_load, single_flight
from app.ui.auth import current_user_context
from app.ui.components.domains.card_grid import render_domain_cards_section
from app.ui.components.domains.header_panel import (
    open_edit_header_dialog,
    render_domain_header_panel,
)
from app.ui.components.domains.share_dialog import open_share_dialog
from app.ui.components.header import build_header
from app.ui.components.sidebar import build_sidebar
from app.ui.domain_sync import domain_sync_hub
from app.ui.theme import DIALOG_CARD_STYLE, apply_global_styles, notify_error, notify_success
from app.user_context import UserContext


_TYPE_BADGE_STYLE: dict[str, str] = {
    "bastion": "bg-indigo-900/70 text-indigo-200 border-indigo-600/50",
    "stronghold": "bg-amber-900/60 text-amber-200 border-amber-600/50",
    "town": "bg-emerald-900/60 text-emerald-200 border-emerald-600/50",
    "mcdm_stronghold": "bg-rose-900/60 text-rose-200 border-rose-600/50",
    "mcdm_kingdom": "bg-purple-900/70 text-purple-200 border-purple-600/50",
    "custom": "bg-slate-800 text-slate-300 border-slate-600/60",
}


def _access_chip_info(row: DomainSummaryOut, user: UserContext) -> tuple[str, str]:
    """Return `(label, tailwind_classes)` describing visibility/access for a Domain card."""
    if row.owner_id == user.id:
        if row.visibility == "public_view":
            return "Public (Owner)", "bg-emerald-950/70 text-emerald-300 border-emerald-700/50"
        if row.share_count > 0:
            return (
                f"Shared ({row.share_count})",
                "bg-indigo-950/70 text-indigo-300 border-indigo-700/50",
            )
        return "Private", "bg-slate-800 text-slate-400 border-slate-700"
    if row.my_permission == "edit":
        return "Can Edit", "bg-indigo-900/70 text-indigo-200 border-indigo-500/50"
    if row.my_permission == "owner":
        return "Admin Access", "bg-purple-900/70 text-purple-200 border-purple-500/50"
    return "View Only", "bg-slate-800 text-slate-300 border-slate-700"


# ---------------------------------------------------------------------------
# 1. Landing Page — /domains
# ---------------------------------------------------------------------------

@ui.page("/domains")
async def domains_landing_page():
    """Domains landing page listing owned, invited, and public domains."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Domains — DonjonDocs")

    build_header()
    build_sidebar()

    state: dict = {
        "loaded": False,
        "rows": [],
        "filter_q": "",
        "filter_type": "",
        "filter_scope": "all",
    }

    async def _reload() -> None:
        async with service_session() as session:
            state["rows"] = await list_domains_visible_to(session, user)
        state["loaded"] = True
        _grid.refresh()

    def _filtered_rows() -> list[DomainSummaryOut]:
        rows: list[DomainSummaryOut] = state["rows"]
        q = (state["filter_q"] or "").strip().lower()
        t = state["filter_type"] or ""
        scope = state["filter_scope"] or "all"

        out: list[DomainSummaryOut] = []
        for r in rows:
            if t and r.domain_type != t:
                continue
            if scope == "mine" and r.owner_id != user.id:
                continue
            if scope == "shared":
                if r.owner_id == user.id:
                    continue
                if r.visibility == "public_view" and r.my_permission == "view":
                    continue
            if scope == "public" and r.visibility != "public_view":
                continue
            if q and not (
                q in r.name.lower()
                or q in r.location.lower()
                or q in r.owner_display.lower()
                or q in r.owner_username.lower()
            ):
                continue
            out.append(r)
        return out

    with ui.column().classes("page-content gap-4"):
        # Title & actions
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap"):
            with ui.column().classes("gap-0.5"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("fort", size="md").classes("text-indigo-400")
                    ui.label("Domains").classes("text-3xl font-bold text-slate-100")
                ui.label(
                    "Track D&D 2024 Bastions, Level Up A5e Strongholds, Organic Towns, MCDM Strongholds & Followers, Kingdoms & Warfare, and custom holdings."
                ).classes("text-sm text-slate-400")

            with ui.row().classes("items-center gap-2"):
                ui.button(
                    "Import JSON",
                    icon="upload",
                    on_click=lambda: _open_import_dialog(user=user, on_imported=_reload),
                    color=None,
                ).props("outline no-caps").classes("text-slate-200 border-slate-600")
                ui.button(
                    "New Domain",
                    icon="add",
                    on_click=lambda: _open_new_domain_dialog(user=user),
                    color=None,
                ).props("unelevated no-caps").classes("bg-indigo-600 text-white px-4")

        # Filter bar
        with ui.row().classes("w-full items-center gap-2 flex-wrap"):
            ui.input(
                placeholder="Search by name, location, ruler…",
                on_change=lambda e: (state.__setitem__("filter_q", e.value or ""), _grid.refresh()),
            ).props("outlined dense dark clearable").classes("w-64")

            ui.select(
                {"": "All Types", **DOMAIN_TYPE_LABELS},
                value="",
                on_change=lambda e: (
                    state.__setitem__("filter_type", e.value or ""),
                    _grid.refresh(),
                ),
            ).props("outlined dense dark").classes("w-56")

            ui.select(
                {
                    "all": "All Visible",
                    "mine": "Owned by Me",
                    "shared": "Shared With Me",
                    "public": "Public",
                },
                value="all",
                on_change=lambda e: (
                    state.__setitem__("filter_scope", e.value or "all"),
                    _grid.refresh(),
                ),
            ).props("outlined dense dark").classes("w-44")

        @ui.refreshable
        def _grid() -> None:
            if not state["loaded"]:
                with ui.row().classes("w-full justify-center py-12"):
                    ui.spinner(size="lg", color="indigo")
                return

            rows = _filtered_rows()
            if not rows:
                with ui.card().classes(
                    "w-full p-10 items-center justify-center bg-slate-900/50 "
                    "border border-dashed border-slate-700 rounded-xl gap-2"
                ):
                    ui.icon("fort", size="xl").classes("text-slate-600")
                    ui.label(
                        "No domains found." if state["rows"] else "You haven't created any domains yet."
                    ).classes("text-base font-semibold text-slate-300")
                    ui.label(
                        "Create a Bastion, Stronghold, Organic Town, or Custom Domain to start tracking facilities and buildings."
                    ).classes("text-xs text-slate-500")
                return

            with ui.element("div").classes(
                "w-full grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4"
            ):
                for r in rows:
                    _render_landing_card(row=r, user=user, on_mutated=_reload)

        _grid()

    defer_load(_reload)


def _render_landing_card(
    *,
    row: DomainSummaryOut,
    user: UserContext,
    on_mutated,
) -> None:
    is_owner = row.my_permission == "owner"
    type_cls = _TYPE_BADGE_STYLE.get(row.domain_type, _TYPE_BADGE_STYLE["custom"])
    access_label, access_cls = _access_chip_info(row, user)

    with ui.card().classes(
        "w-full p-4 gap-3 bg-slate-900/80 border border-slate-700/70 "
        "hover:border-indigo-500/60 rounded-xl transition-colors cursor-pointer"
    ).on("click", lambda rid=row.id: ui.navigate.to(f"/domains/{rid}")):
        with ui.row().classes("w-full items-start justify-between gap-2 no-wrap"):
            with ui.column().classes("gap-1 flex-1 min-w-0"):
                ui.label(row.name).classes("text-lg font-bold text-slate-100 truncate w-full")
                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                    ui.label(DOMAIN_TYPE_SHORT_LABELS.get(row.domain_type, row.domain_type)).classes(
                        f"px-2 py-0.5 rounded text-[11px] font-medium border {type_cls}"
                    )
                    ui.label(access_label).classes(
                        f"px-2 py-0.5 rounded text-[11px] font-medium border {access_cls}"
                    )

            menu_btn = ui.button(icon="more_vert", color=None).props(
                "flat round dense size=sm"
            ).classes("text-slate-400 shrink-0")
            menu_btn.on("click.stop", lambda: None)
            with menu_btn:
                with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                    ui.menu_item(
                        "Open", on_click=lambda rid=row.id: ui.navigate.to(f"/domains/{rid}")
                    ).props("dense")
                    if is_owner:
                        ui.menu_item(
                            "Share & Permissions",
                            on_click=lambda r=row: open_share_dialog(
                                domain_id=r.id,
                                domain_name=r.name,
                                initial_visibility=r.visibility,
                                user=user,
                                on_changed=on_mutated,
                            ),
                        ).props("dense")

                    async def _copy(rid: str = row.id) -> None:
                        try:
                            async with service_session() as session:
                                copied = await copy_domain(session, rid, user)
                            notify_success(f"Copied '{copied.name}' to your domains.")
                            await on_mutated()
                        except DomainServiceError as exc:
                            notify_error(exc.message)

                    ui.menu_item("Copy to My Domains", on_click=_copy).props("dense")

                    async def _export(rid: str = row.id) -> None:
                        try:
                            async with service_session() as session:
                                envelope = await export_domain(session, rid, user)
                            fname = export_domain_filename(envelope["domain"]["name"])
                            ui.download(
                                json.dumps(envelope, indent=2, ensure_ascii=False).encode("utf-8"),
                                filename=fname,
                            )
                        except DomainServiceError as exc:
                            notify_error(exc.message)

                    ui.menu_item("Export JSON", on_click=_export).props("dense")

                    if is_owner:
                        ui.separator().classes("opacity-20")
                        ui.menu_item(
                            "Delete",
                            on_click=lambda r=row: _confirm_delete_domain(
                                domain_id=r.id,
                                domain_name=r.name,
                                user=user,
                                on_deleted=on_mutated,
                            ),
                        ).props("dense").classes("text-red-400")

        with ui.column().classes("gap-1 text-xs text-slate-400"):
            if row.location:
                with ui.row().classes("items-center gap-1.5"):
                    ui.icon("place", size="xs").classes("text-slate-500")
                    ui.label(row.location)
            if row.owner_display:
                with ui.row().classes("items-center gap-1.5"):
                    ui.icon("account_balance", size="xs").classes("text-slate-500")
                    ui.label(row.owner_display)

        with ui.row().classes(
            "w-full items-center justify-between pt-2 border-t border-slate-800 text-[11px] text-slate-500"
        ):
            ui.label(f"{row.card_count} {'card' if row.card_count == 1 else 'cards'}")
            owner_txt = f"by {row.owner_username}" if row.owner_username else ""
            updated_txt = row.updated_at.strftime("%Y-%m-%d") if row.updated_at else ""
            ui.label(" · ".join(p for p in (owner_txt, updated_txt) if p))


def _open_new_domain_dialog(*, user: UserContext) -> None:
    with ui.dialog() as dlg, ui.card().classes("w-full max-w-lg p-5 gap-3").style(
        DIALOG_CARD_STYLE
    ):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Create New Domain").classes("text-lg font-bold text-slate-100")
            ui.button(icon="close", on_click=dlg.close, color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        type_sel = ui.select(
            DOMAIN_TYPE_LABELS,
            value="bastion",
            label="Template / Domain Type",
        ).props("outlined dense dark").classes("w-full")

        desc_lbl = ui.label(DOMAIN_TEMPLATES["bastion"].description).classes(
            "text-xs text-slate-400 -mt-1"
        )
        type_sel.on_value_change(
            lambda e: desc_lbl.set_text(
                DOMAIN_TEMPLATES.get(e.value, DOMAIN_TEMPLATES["custom"]).description
            )
        )

        name_in = ui.input(
            label="Domain Name *",
            placeholder="e.g. Pinecaller Keep, Foolshope, Highspire Bastion",
        ).props("outlined dense dark").classes("w-full")

        location_in = ui.input(
            label="Location / Region",
            placeholder="e.g. Sword Coast, Northern Frontier",
        ).props("outlined dense dark").classes("w-full")

        owner_in = ui.input(
            label="In-World Owner / Ruler / Faction",
            placeholder="e.g. The Party, Lady Evelyn",
        ).props("outlined dense dark").classes("w-full")

        seed_cb = ui.checkbox(
            "Seed starter header stats, card groups & example cards from template", value=True
        ).props("dark dense").classes("text-sm text-slate-300")

        @single_flight
        async def _create() -> None:
            name = (name_in.value or "").strip()
            if not name:
                notify_error("Please enter a domain name.")
                return
            try:
                payload = DomainCreate(
                    name=name,
                    domain_type=type_sel.value or "custom",
                    location=location_in.value or "",
                    owner_display=owner_in.value or "",
                    seed_template=bool(seed_cb.value),
                )
                async with service_session() as session:
                    created = await create_domain(session, user, payload)
                dlg.close()
                notify_success(f"Created '{created.name}'.")
                ui.navigate.to(f"/domains/{created.id}")
            except DomainServiceError as exc:
                notify_error(exc.message)

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )
            ui.button("Create Domain", icon="add", on_click=_create, color=None).props(
                "unelevated no-caps"
            ).classes("bg-indigo-600 text-white px-4")

    dlg.open()


def _open_import_dialog(*, user: UserContext, on_imported) -> None:
    with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-5 gap-3").style(
        DIALOG_CARD_STYLE
    ):
        ui.label("Import Domain JSON").classes("text-lg font-bold text-slate-100")
        ui.label(
            "Upload a DonjonDocs `.domain.json` file. Imported domains always start private under your account."
        ).classes("text-xs text-slate-400")

        async def _handle_upload(e) -> None:
            try:
                content = await e.file.read()
                if len(content) > MAX_IMPORT_BYTES:
                    notify_error("File is too large (max 512 KB).")
                    return
                raw = json.loads(content.decode("utf-8"))
                async with service_session() as session:
                    imported = await import_domain(session, raw, user)
                dlg.close()
                notify_success(f"Imported '{imported.name}'.")
                await on_imported()
            except (UnicodeDecodeError, json.JSONDecodeError):
                notify_error("Invalid JSON file.")
            except DomainServiceError as exc:
                notify_error(exc.message)

        ui.upload(
            label="Drop or select .json file",
            on_upload=_handle_upload,
            auto_upload=True,
            max_file_size=MAX_IMPORT_BYTES,
        ).props("accept='.json,application/json' flat bordered dark").classes("w-full")

        with ui.row().classes("w-full justify-end"):
            ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )

    dlg.open()


def _confirm_delete_domain(
    *,
    domain_id: str,
    domain_name: str,
    user: UserContext,
    on_deleted,
) -> None:
    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-sm p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        ui.label(f"Delete '{domain_name}'?").classes("text-base font-bold text-slate-100")
        ui.label(
            "This permanently deletes the domain, all of its cards, and all collaborator shares."
        ).classes("text-xs text-slate-400")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )

            async def _do_delete() -> None:
                try:
                    async with service_session() as session:
                        await delete_domain(session, domain_id, user)
                    dlg.close()
                    notify_success(f"Deleted '{domain_name}'.")
                    await on_deleted()
                except DomainServiceError as exc:
                    notify_error(exc.message)

            ui.button("Delete", icon="delete", on_click=_do_delete, color=None).props(
                "unelevated no-caps"
            ).classes("bg-red-600 text-white")

    dlg.open()


# ---------------------------------------------------------------------------
# 2. Workspace Page — /domains/{domain_id}
# ---------------------------------------------------------------------------

@ui.page("/domains/{domain_id}")
async def domain_workspace_page(domain_id: str):
    """Collaborative Domain workspace for a Bastion, Stronghold, Town, or Custom Domain."""
    user = current_user_context()
    client = nicegui_context.client

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Domain — DonjonDocs")

    build_header()
    build_sidebar()

    state: dict = {
        "loaded": False,
        "error": None,
        "detail": None,
        "client_id": str(getattr(client, "id", id(client))),
        "summary_expanded": {"open": True},
        "filters": {"q": "", "group": "", "category": "", "status": "", "collapsed_groups": set()},
    }

    async def _reload() -> None:
        try:
            async with service_session() as session:
                detail = await get_domain_detail(session, domain_id, user)
            state["detail"] = detail
            state["error"] = None
        except DomainServiceError as exc:
            state["error"] = exc.message
            state["detail"] = None
        state["loaded"] = True
        with client:
            if state["detail"] is not None:
                ui.page_title(f"{state['detail'].name} — DonjonDocs")
            _top_bar.refresh()
            _body.refresh()

    async def _on_sync_event(event_type: str, actor_username: str, payload: dict) -> None:
        with client:
            if event_type == "presence_changed":
                _top_bar.refresh()
                _cards_area.refresh()
                return
            # Remote mutation — refresh fresh state from DB without interrupting open modals.
            await _reload()
            if actor_username:
                ui.notify(
                    f"Updated by {actor_username}",
                    type="info",
                    position="bottom-right",
                    timeout=2200,
                )

    state["client_id"] = domain_sync_hub.subscribe(
        domain_id,
        client,
        user_id=user.id,
        username=user.username,
        on_event=_on_sync_event,
    )

    with ui.column().classes("page-content gap-4"):
        @ui.refreshable
        def _top_bar() -> None:
            detail: DomainDetailOut | None = state["detail"]
            with ui.row().classes(
                "w-full items-center justify-between gap-2 flex-wrap "
                "pb-3 border-b border-slate-800"
            ):
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    ui.button(
                        "Domains",
                        icon="arrow_back",
                        on_click=lambda: ui.navigate.to("/domains"),
                        color=None,
                    ).props("flat dense no-caps").classes("text-slate-300")
                    if detail is not None:
                        ui.label("/").classes("text-slate-600")
                        ui.label(detail.name).classes("text-2xl font-bold text-slate-100")
                        t_cls = _TYPE_BADGE_STYLE.get(
                            detail.domain_type, _TYPE_BADGE_STYLE["custom"]
                        )
                        ui.label(
                            DOMAIN_TYPE_SHORT_LABELS.get(detail.domain_type, detail.domain_type)
                        ).classes(f"px-2 py-0.5 rounded text-xs font-medium border {t_cls}")

                        perm_label = {
                            "owner": "Owner",
                            "edit": "Editor",
                            "view": "View Only",
                        }.get(detail.my_permission, "View Only")
                        perm_cls = (
                            "bg-indigo-950/80 text-indigo-300 border-indigo-600/50"
                            if detail.my_permission in ("owner", "edit")
                            else "bg-slate-800 text-slate-400 border-slate-700"
                        )
                        ui.label(perm_label).classes(
                            f"px-2 py-0.5 rounded text-xs font-medium border {perm_cls}"
                        )

                if detail is not None:
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        viewers = domain_sync_hub.get_viewers(
                            domain_id, exclude_client_id=state["client_id"]
                        )
                        if viewers:
                            with ui.row().classes(
                                "items-center gap-1 px-2 py-0.5 rounded-full "
                                "bg-emerald-950/70 border border-emerald-700/50 text-xs text-emerald-300"
                            ):
                                ui.icon("group", size="xs")
                                ui.label(f"Live: {', '.join(viewers)}")

                        if detail.my_permission == "owner":
                            ui.button(
                                "Share",
                                icon="share",
                                on_click=lambda d=detail: open_share_dialog(
                                    domain_id=d.id,
                                    domain_name=d.name,
                                    initial_visibility=d.visibility,
                                    user=user,
                                    on_changed=_reload,
                                ),
                                color=None,
                            ).props("outline dense no-caps").classes(
                                "text-indigo-300 border-indigo-500/50 px-3"
                            )

                        with ui.button(icon="more_vert", color=None).props(
                            "flat round dense"
                        ).classes("text-slate-300"):
                            with ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                                if detail.my_permission in ("owner", "edit"):
                                    ui.menu_item(
                                        "Edit Details",
                                        on_click=lambda d=detail: open_edit_header_dialog(
                                            detail=d,
                                            user=user,
                                            client_id=state["client_id"],
                                            on_saved=_reload,
                                        ),
                                    ).props("dense")

                                ui.menu_item("Refresh", on_click=_reload).props("dense")

                                async def _copy_here(d_id: str = detail.id) -> None:
                                    try:
                                        async with service_session() as session:
                                            copied = await copy_domain(session, d_id, user)
                                        notify_success(f"Copied '{copied.name}' to your domains.")
                                        ui.navigate.to(f"/domains/{copied.id}")
                                    except DomainServiceError as exc:
                                        notify_error(exc.message)

                                ui.menu_item("Copy to My Domains", on_click=_copy_here).props("dense")

                                async def _export_here(d_id: str = detail.id) -> None:
                                    try:
                                        async with service_session() as session:
                                            env = await export_domain(session, d_id, user)
                                        fname = export_domain_filename(env["domain"]["name"])
                                        ui.download(
                                            json.dumps(env, indent=2, ensure_ascii=False).encode("utf-8"),
                                            filename=fname,
                                        )
                                    except DomainServiceError as exc:
                                        notify_error(exc.message)

                                ui.menu_item("Export JSON", on_click=_export_here).props("dense")

                                if detail.my_permission == "owner":
                                    ui.separator().classes("opacity-20")

                                    async def _go_back_after_delete() -> None:
                                        ui.navigate.to("/domains")

                                    ui.menu_item(
                                        "Delete Domain",
                                        on_click=lambda d=detail: _confirm_delete_domain(
                                            domain_id=d.id,
                                            domain_name=d.name,
                                            user=user,
                                            on_deleted=_go_back_after_delete,
                                        ),
                                    ).props("dense").classes("text-red-400")

        @ui.refreshable
        def _cards_area() -> None:
            detail: DomainDetailOut | None = state["detail"]
            if detail is None:
                return
            render_domain_cards_section(
                detail=detail,
                can_edit=detail.my_permission in ("owner", "edit"),
                user=user,
                client_id=state["client_id"],
                filters=state["filters"],
                on_mutated=_reload,
                on_filter_changed=lambda: _cards_area.refresh(),
            )

        @ui.refreshable
        def _body() -> None:
            if not state["loaded"]:
                with ui.row().classes("w-full justify-center py-16"):
                    ui.spinner(size="lg", color="indigo")
                return

            if state["error"]:
                with ui.card().classes(
                    "w-full p-8 items-center justify-center bg-slate-900/70 "
                    "border border-red-700/50 rounded-xl gap-3"
                ):
                    ui.icon("lock", size="lg").classes("text-red-400")
                    ui.label(state["error"]).classes("text-base font-semibold text-slate-200")
                    ui.button(
                        "Back to Domains",
                        on_click=lambda: ui.navigate.to("/domains"),
                        color=None,
                    ).props("outline no-caps").classes("text-slate-300 border-slate-600")
                return

            detail: DomainDetailOut = state["detail"]
            render_domain_header_panel(
                detail=detail,
                can_edit=detail.my_permission in ("owner", "edit"),
                user=user,
                client_id=state["client_id"],
                summary_expanded=state["summary_expanded"],
                on_mutated=_reload,
            )
            _cards_area()

        _top_bar()
        _body()

    defer_load(_reload)
