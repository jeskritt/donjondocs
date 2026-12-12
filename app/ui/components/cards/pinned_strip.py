"""
AI Helper Docstring
Purpose: Compact "Pinned / Hand" cards strip (`_render_pinned_cards_strip`) mounted on the `Character` tab for card-driven game systems. Keeps a hero's go-to combat abilities (Free Strikes, Signature Abilities, favorite Heroic/Triggered cards) 1 click away on the main sheet without cluttering stats, with click-to-inspect modals and a quick jump to the full `Cards` tab.
Interactions:
- `app.ui.components.cards.card_face`: renders compact chips and the full inspect dialog.
- `app.ui.components.cards.deck_panel`: shares `state["cards_rows"]` and triggers `state["refresh_pinned_strip"]`.
"""

from __future__ import annotations

from nicegui import context as nicegui_context, ui

from app.schemas.card_systems import CardSystemConfig
from app.ui.components.cards.card_face import card_accent_color, render_card_face
from app.ui.theme import DIALOG_CARD_STYLE


def _render_pinned_cards_strip(
    state: dict,
    config: CardSystemConfig,
    *,
    cards_tab_name: str,
):
    """Mount and return a refreshable Pinned Combat Cards panel on the Character tab."""

    def _open_inspect(card) -> None:
        accent = card_accent_color(card, config)
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-lg p-5 gap-3"
        ).style(DIALOG_CARD_STYLE + f" border-top: 3px solid {accent};"):
            render_card_face(card, config=config, hero_vd=state.get("vd"), compact=False)
            with ui.row().classes("w-full justify-end mt-2"):
                ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")
        dlg.open()

    def _jump_to_cards() -> None:
        state["active_page"] = cards_tab_name

    async def _quick_add() -> None:
        fn = state.get("open_card_catalog_picker")
        if callable(fn):
            await fn()
        else:
            state["active_page"] = cards_tab_name

    @ui.refreshable
    def _strip():
        rows = list(state.get("cards_rows") or [])
        pinned = [r for r in rows if r.zone == config.pinned_zone_key]

        with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("push_pin", size="18px").classes("text-rose-400")
                    ui.label(config.pinned_strip_title).classes("text-base font-bold text-white")
                    ui.badge(f"{len(pinned)} pinned / {len(rows)} total", color="slate-8").classes("text-[11px]")
                with ui.row().classes("items-center gap-1.5"):
                    ui.button(
                        "Add Card",
                        icon="add",
                        on_click=_quick_add,
                        color=None,
                    ).props("flat dense no-caps size=sm").classes("text-rose-300")
                    ui.button(
                        f"Open {config.tab_label}",
                        icon="style",
                        on_click=_jump_to_cards,
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-slate-200 border-slate-600 px-2")

            if not pinned:
                ui.label(
                    f"Pin your favorite abilities or items in the {config.tab_label} tab for quick combat reference here."
                ).classes("text-xs text-slate-400")
                return

            with ui.element("div").classes(
                "w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5"
            ):
                for card in pinned:
                    accent = card_accent_color(card, config)
                    meta = card.meta or {}
                    action = str(meta.get("action_type") or card.subtype or "")
                    dist = str(meta.get("distance") or "")
                    roll = str(meta.get("power_roll") or "")

                    with ui.card().classes(
                        "w-full p-2.5 gap-1 cursor-pointer bg-[#141420] hover:bg-[#1e1e30] "
                        "border border-slate-700/70 transition-colors"
                    ).style(f"border-left: 3px solid {accent};").on("click", lambda c=card: _open_inspect(c)):
                        with ui.row().classes("w-full items-center justify-between gap-1 flex-nowrap"):
                            ui.label(card.title).classes("text-xs font-bold text-white truncate flex-1")
                            if card.cost:
                                ui.label(card.cost).classes(
                                    "text-[10px] font-bold px-1.5 py-0.5 rounded-full text-white shrink-0"
                                ).style(f"background-color: {accent};")
                        sub_bits = [b for b in (action, dist, roll) if b]
                        if sub_bits:
                            ui.label(" • ".join(sub_bits)).classes("text-[11px] text-slate-400 truncate")
                        if card.uses_max is not None:
                            ui.label(f"Uses: {int(card.uses_current or 0)}/{card.uses_max}").classes(
                                "text-[10px] font-semibold text-amber-300"
                            )

    _strip()
    state["refresh_pinned_strip"] = _strip.refresh
    return _strip
