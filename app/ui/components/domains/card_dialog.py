"""
AI Helper Docstring
Purpose: Add/Edit Card modal for the Domains Tracker. Supports Quick-Add Card Templates (Bastion, A5e, Organic Towns, Faction/Note), structured fields (Title, Category, Level, Cost, Upkeep, Qty, Status), Write | Preview Markdown tabs, soft presence indicators via `domain_sync_hub`, and HTTP 409 OCC conflict resolution.
Interactions:
- `app.services.domain_service`: `create_domain_card`, `update_domain_card`.
- `app.services.domain_templates`: `CARD_TEMPLATES`, `CARD_TEMPLATE_MAP`.
- `app.ui.domain_sync`: announces card editing start/stop and broadcasts saves.
- `app.ui.components.domains.conflict_dialog`: handles concurrent edit conflicts.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.schemas.domain import (
    DOMAIN_CARD_STATUS_LABELS,
    DomainCardCreate,
    DomainCardOut,
    DomainCardUpdate,
)
from app.services.domain_service import (
    DomainConflictError,
    DomainServiceError,
    create_domain_card,
    update_domain_card,
)
from app.services.domain_templates import CARD_TEMPLATE_MAP, CARD_TEMPLATES
from app.services.session import service_session
from app.ui.components.domains.conflict_dialog import open_conflict_dialog
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.domain_sync import domain_sync_hub
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext


def open_card_dialog(
    *,
    domain_id: str,
    domain_type: str,
    user: UserContext,
    client_id: str,
    existing: DomainCardOut | None = None,
    on_saved: Callable[[], Awaitable[None]],
) -> None:
    """Open the Add Card or Edit Card modal."""
    is_edit = existing is not None
    expected_version = existing.version if existing is not None else 1

    if is_edit and existing is not None:
        domain_sync_hub.set_editing_card(domain_id, client_id, existing.id)

    def _clear_editing() -> None:
        if is_edit:
            domain_sync_hub.set_editing_card(domain_id, client_id, None)

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-2xl p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Edit Card" if is_edit else "Add Card").classes(
                "text-lg font-bold text-slate-100"
            )
            ui.button(icon="close", on_click=dlg.close, color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        # Quick-add template selector (especially helpful when creating a new card)
        template_options = {t.key: t.label for t in CARD_TEMPLATES}
        default_tpl = "blank"
        if not is_edit:
            for t in CARD_TEMPLATES:
                if t.domain_hint == domain_type:
                    default_tpl = t.key
                    break

        tpl_select = None
        if not is_edit:
            with ui.row().classes("w-full items-center gap-2"):
                tpl_select = ui.select(
                    template_options,
                    value=default_tpl,
                    label="Card Template",
                ).props("outlined dense dark").classes("flex-1")
                ui.label("Pre-fills category, level, cost & Markdown skeleton").classes(
                    "text-xs text-slate-400 hidden sm:inline"
                )

        seed = CARD_TEMPLATE_MAP.get(default_tpl) if not is_edit else None

        title_in = ui.input(
            label="Feature / Building Name *",
            value=existing.title if existing else "",
            placeholder="e.g. Arcane Study, Town Hall, Guardhouse, Steward",
        ).props("outlined dense dark").classes("w-full")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            category_in = ui.input(
                label="Category",
                value=existing.category if existing else (seed.category if seed else ""),
                placeholder="Facility, Building, Upgrade, Follower…",
            ).props("outlined dense dark").classes("flex-1 min-w-[160px]")

            level_in = ui.input(
                label="Level / Tier",
                value=existing.level if existing else (seed.level if seed else ""),
                placeholder="Level II, Lv 5, Grade 2…",
            ).props("outlined dense dark").classes("w-32")

            status_sel = ui.select(
                DOMAIN_CARD_STATUS_LABELS,
                value=existing.status if existing else "active",
                label="Status",
            ).props("outlined dense dark").classes("w-44")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            cost_in = ui.input(
                label="Cost / Build Time",
                value=existing.cost if existing else (seed.cost if seed else ""),
                placeholder="500 gp, 15 SP / 2 mo…",
            ).props("outlined dense dark").classes("flex-1 min-w-[150px]")

            upkeep_in = ui.input(
                label="Upkeep / Maintenance",
                value=existing.upkeep if existing else (seed.upkeep if seed else ""),
                placeholder="2 SP/mo, 25 gp/mo, 1 Hireling…",
            ).props("outlined dense dark").classes("flex-1 min-w-[150px]")

            qty_in = ui.number(
                label="Qty",
                value=existing.quantity if existing else 1,
                min=0,
                max=999999,
                step=1,
            ).props("outlined dense dark").classes("w-24")

        # Markdown Write | Preview tabs
        md_state = {"tab": "write"}
        with ui.tabs().props("dense align=left active-color=indigo-4 indicator-color=indigo-4").classes(
            "w-full text-slate-400"
        ).bind_value(md_state, "tab") as tabs:
            write_tab = ui.tab("write", label="Markdown Notes", icon="edit_note")
            preview_tab = ui.tab("preview", label="Preview", icon="visibility")

        with ui.tab_panels(tabs, value="write").classes("w-full bg-transparent"):
            with ui.tab_panel(write_tab).classes("p-0 pt-2"):
                body_in = ui.textarea(
                    placeholder="Add prerequisites, benefits, hirelings, NPCs, or event notes (Markdown supported)...",
                    value=existing.body_md if existing else (seed.body_md if seed else ""),
                ).props("outlined dark rows=8").classes("w-full font-mono text-sm")
            with ui.tab_panel(preview_tab).classes("p-0 pt-2"):
                @ui.refreshable
                def _preview_box() -> None:
                    with ui.column().classes(
                        "w-full min-h-[160px] p-3 rounded-lg bg-slate-900/70 border border-slate-700/60"
                    ):
                        txt = (body_in.value or "").strip()
                        if txt:
                            render_plain_markdown(txt)
                        else:
                            ui.label("Nothing to preview yet.").classes("text-xs italic text-slate-500")

                _preview_box()

        tabs.on_value_change(lambda e: _preview_box.refresh() if e.value == "preview" else None)

        if tpl_select is not None:
            def _apply_template(e) -> None:
                tpl = CARD_TEMPLATE_MAP.get(e.value)
                if tpl is None:
                    return
                category_in.set_value(tpl.category)
                level_in.set_value(tpl.level)
                cost_in.set_value(tpl.cost)
                upkeep_in.set_value(tpl.upkeep)
                body_in.set_value(tpl.body_md)
                _preview_box.refresh()

            tpl_select.on_value_change(_apply_template)

        async def _submit(override_version: int | None = None) -> None:
            title = (title_in.value or "").strip()
            if not title:
                notify_error("Please enter a name for this card.")
                return
            qty = max(0, int(qty_in.value or 0))
            ver = override_version if override_version is not None else expected_version

            try:
                async with service_session() as session:
                    if is_edit and existing is not None:
                        payload = DomainCardUpdate(
                            expected_version=ver,
                            title=title,
                            category=category_in.value or "",
                            level=level_in.value or "",
                            cost=cost_in.value or "",
                            upkeep=upkeep_in.value or "",
                            quantity=qty,
                            status=status_sel.value or "active",
                            body_md=body_in.value or "",
                        )
                        await update_domain_card(session, domain_id, existing.id, payload, user)
                    else:
                        payload_new = DomainCardCreate(
                            title=title,
                            category=category_in.value or "",
                            level=level_in.value or "",
                            cost=cost_in.value or "",
                            upkeep=upkeep_in.value or "",
                            quantity=qty,
                            status=status_sel.value or "active",
                            body_md=body_in.value or "",
                        )
                        await create_domain_card(session, domain_id, payload_new, user)
            except DomainConflictError as conflict:
                latest = conflict.latest
                open_conflict_dialog(
                    subject_label=title,
                    message=conflict.message,
                    your_fields=[
                        ("Title", title),
                        ("Category", category_in.value or ""),
                        ("Level", level_in.value or ""),
                        ("Cost", cost_in.value or ""),
                        ("Upkeep", upkeep_in.value or ""),
                        ("Qty / Status", f"{qty} ({status_sel.value})"),
                    ],
                    latest_fields=[
                        ("Title", str(latest.get("title", ""))),
                        ("Category", str(latest.get("category", ""))),
                        ("Level", str(latest.get("level", ""))),
                        ("Cost", str(latest.get("cost", ""))),
                        ("Upkeep", str(latest.get("upkeep", ""))),
                        (
                            "Qty / Status",
                            f"{latest.get('quantity', 1)} ({latest.get('status', 'active')})",
                        ),
                    ],
                    your_markdown=body_in.value or "",
                    latest_markdown=str(latest.get("body_md", "")),
                    latest_version=int(latest.get("version", ver + 1)),
                    latest_editor=latest.get("updated_by_username"),
                    on_reload=lambda: _reload_and_close(),
                    on_overwrite=lambda latest_ver: _submit(override_version=latest_ver),
                )
                return
            except DomainServiceError as exc:
                notify_error(exc.message)
                return

            _clear_editing()
            dlg.close()
            domain_sync_hub.broadcast(
                domain_id,
                "card_updated" if is_edit else "card_created",
                actor_username=user.username,
                exclude_client_id=client_id,
                payload={"title": title},
            )
            notify_success(f"{'Updated' if is_edit else 'Added'} '{title}'.")
            await on_saved()

        async def _reload_and_close() -> None:
            _clear_editing()
            dlg.close()
            await on_saved()

        with ui.row().classes("w-full justify-end gap-2 mt-1"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes(
                "text-slate-400"
            )
            ui.button(
                "Save Changes" if is_edit else "Add Card",
                icon="save" if is_edit else "add",
                on_click=lambda: _submit(),
                color=None,
            ).props("unelevated no-caps").classes("bg-indigo-600 text-white px-4")

    dlg.on("hide", lambda: _clear_editing())
    dlg.open()
