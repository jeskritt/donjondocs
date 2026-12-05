"""
AI Helper Docstring
Purpose: Owner/Admin Sharing & Permissions dialog for a Domain. Exposes the 4-tier sharing model cleanly: sheet-level visibility (`Private` vs `Viewable by All Users`) combined with per-user collaborator invites (`Can View` vs `Can Edit`) resolved by exact username.
Interactions:
- `app.services.domain_service`: `set_domain_visibility`, `list_domain_shares`, `upsert_domain_share`, `remove_domain_share`.
- `app.ui.pages.domains`: opens this dialog from the landing card menu or workspace top bar.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.schemas.domain import DomainShareUpsert
from app.services.domain_service import (
    DomainServiceError,
    list_domain_shares,
    remove_domain_share,
    set_domain_visibility,
    upsert_domain_share,
)
from app.services.session import service_session
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext


def open_share_dialog(
    *,
    domain_id: str,
    domain_name: str,
    initial_visibility: str,
    user: UserContext,
    on_changed: Callable[[], Awaitable[None]],
) -> None:
    """Open the owner/admin Sharing & Collaborators modal for `domain_id`."""
    local = {
        "visibility": initial_visibility,
        "shares": [],
    }

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-lg p-5 gap-4"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("share", size="sm").classes("text-indigo-400")
                ui.label(f"Share — {domain_name}").classes("text-lg font-bold text-slate-100")
            ui.button(icon="close", on_click=dlg.close, color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        # 1. Sheet-level visibility
        with ui.column().classes(
            "w-full p-3 rounded-lg bg-slate-900/70 border border-slate-700/60 gap-2"
        ):
            ui.label("General Visibility").classes(
                "text-xs font-semibold uppercase tracking-wider text-slate-400"
            )

            async def _on_vis_change(e) -> None:
                new_vis = e.value
                if new_vis == local["visibility"]:
                    return
                try:
                    async with service_session() as session:
                        await set_domain_visibility(session, domain_id, new_vis, user)
                    local["visibility"] = new_vis
                    notify_success(
                        "Domain is now viewable by all users."
                        if new_vis == "public_view"
                        else "Domain is now private (owner & invited users only)."
                    )
                    await on_changed()
                except DomainServiceError as exc:
                    notify_error(exc.message)

            ui.radio(
                {
                    "private": "Private — Only you & invited collaborators",
                    "public_view": "Viewable by All — Any logged-in user can view & copy",
                },
                value=local["visibility"],
                on_change=_on_vis_change,
            ).props("dark dense").classes("text-sm text-slate-200")

        # 2. Invite collaborator by exact username
        with ui.column().classes(
            "w-full p-3 rounded-lg bg-slate-900/70 border border-slate-700/60 gap-2"
        ):
            ui.label("Invite Collaborators").classes(
                "text-xs font-semibold uppercase tracking-wider text-slate-400"
            )
            ui.label(
                "Invite teammates by username to view or collaboratively edit this domain."
            ).classes("text-xs text-slate-400")

            with ui.row().classes("w-full items-center gap-2 no-wrap"):
                username_in = ui.input(
                    label="Username", placeholder="e.g. alice"
                ).props("outlined dense dark").classes("flex-1")
                perm_sel = ui.select(
                    {"view": "Can View", "edit": "Can Edit"},
                    value="edit",
                    label="Role",
                ).props("outlined dense dark").classes("w-32")

                async def _invite() -> None:
                    uname = (username_in.value or "").strip()
                    if not uname:
                        notify_error("Enter a username to invite.")
                        return
                    try:
                        payload = DomainShareUpsert(
                            username=uname, permission=perm_sel.value or "view"
                        )
                        async with service_session() as session:
                            share = await upsert_domain_share(session, domain_id, payload, user)
                        username_in.set_value("")
                        notify_success(
                            f"Granted '{share.username}' "
                            f"{'edit' if share.permission == 'edit' else 'view'} access."
                        )
                        await _load_shares()
                        await on_changed()
                    except DomainServiceError as exc:
                        notify_error(exc.message)

                ui.button("Invite", icon="person_add", on_click=_invite, color=None).props(
                    "unelevated no-caps dense"
                ).classes("bg-indigo-600 text-white px-3 h-10")

            @ui.refreshable
            def _shares_list() -> None:
                shares = local["shares"]
                if not shares:
                    ui.label("No invited collaborators yet.").classes(
                        "text-xs italic text-slate-500 py-1"
                    )
                    return
                with ui.column().classes("w-full gap-1.5 mt-1"):
                    for s in shares:
                        with ui.row().classes(
                            "w-full items-center justify-between px-2.5 py-1.5 rounded "
                            "bg-slate-800/70 border border-slate-700/50 gap-2"
                        ):
                            with ui.row().classes("items-center gap-2"):
                                ui.icon("person", size="xs").classes("text-slate-400")
                                ui.label(s.username).classes("text-sm font-medium text-slate-200")
                            with ui.row().classes("items-center gap-1.5"):
                                async def _change_role(e, target_uname=s.username) -> None:
                                    try:
                                        async with service_session() as session:
                                            await upsert_domain_share(
                                                session,
                                                domain_id,
                                                DomainShareUpsert(
                                                    username=target_uname,
                                                    permission=e.value,
                                                ),
                                                user,
                                            )
                                        await _load_shares()
                                        await on_changed()
                                    except DomainServiceError as exc:
                                        notify_error(exc.message)

                                ui.select(
                                    {"view": "Can View", "edit": "Can Edit"},
                                    value=s.permission,
                                    on_change=_change_role,
                                ).props("outlined dense dark").classes("w-28 text-xs")

                                async def _revoke(uid=s.user_id, uname=s.username) -> None:
                                    try:
                                        async with service_session() as session:
                                            await remove_domain_share(session, domain_id, uid, user)
                                        notify_success(f"Removed {uname}'s access.")
                                        await _load_shares()
                                        await on_changed()
                                    except DomainServiceError as exc:
                                        notify_error(exc.message)

                                ui.button(
                                    icon="person_remove", on_click=_revoke, color=None
                                ).props("flat round dense size=sm").classes(
                                    "text-red-400"
                                ).tooltip("Revoke access")

            _shares_list()

        with ui.row().classes("w-full justify-end"):
            ui.button("Done", on_click=dlg.close, color=None).props(
                "flat no-caps"
            ).classes("text-slate-300")

    async def _load_shares() -> None:
        try:
            async with service_session() as session:
                local["shares"] = await list_domain_shares(session, domain_id, user)
            _shares_list.refresh()
        except DomainServiceError as exc:
            notify_error(exc.message)

    dlg.on("show", _load_shares)
    dlg.open()
