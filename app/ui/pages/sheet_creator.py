"""New Sheet Selection Page — /sheet/new"""

from nicegui import ui

from app.services.session import service_session
from app.schemas.char_sheet_global import SheetStyle
from app.schemas.char_sheet_specific import CharacterClassEntry
from app.services.card_service import list_global_cards
from app.services.character_service import create_character, CharacterServiceError
from app.services.global_items_service import list_classes
from app.services.library_browser_service import load_character_editor_options
from app.ui.async_helpers import single_flight
from app.ui.auth import current_user_context
from app.ui.theme import apply_global_styles, notify_error, notify_success
from app.ui.components.header import build_header
from app.ui.components.sidebar import build_sidebar
from app.ui.components.character_editor import open_character_editor
from app.ui.components.anarchy_editor import open_anarchy_character_editor
from app.ui.components.daggerheart_editor import open_daggerheart_character_editor
from app.ui.components.draw_steel_editor import open_draw_steel_character_editor
from app.rule_systems import CREATOR_SYSTEM_SPECS, SystemFamily, system_family_for, system_spec_for


@ui.page("/sheet/new")
async def sheet_creator_page():
    """Select a game system and initialize a new character."""
    user = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("New Character — DonjonDocs")

    build_header()
    build_sidebar()

    with ui.column().classes("page-content items-center pt-6 gap-2"):
        ui.label("Select Game System").classes("text-3xl font-bold text-white tracking-tight")
        ui.label("Choose the ruleset for your new character sheet.").classes("text-sm text-slate-400 mb-6")

        with ui.element("div").classes(
            "w-full max-w-6xl grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5"
        ):

            # Cards share grid cell width and full height with `flex-nowrap` so a
            # taller title/description pins every Select button cleanly to the bottom.
            def system_card(title: str, description: str, style: SheetStyle, icon: str, color: str):
                with ui.card().classes(
                    "w-full h-full min-h-[268px] flex flex-col flex-nowrap justify-between p-5 gap-3 "
                    "bg-[#1a1a28] border border-slate-700/70 rounded-xl cursor-pointer "
                    "hover:-translate-y-1 transition-all duration-150"
                ).style(
                    f"border-top: 3px solid {color};"
                ).on("click", lambda s=style: do_create(s)):
                    with ui.column().classes("w-full items-center gap-2.5"):
                        with ui.element("div").classes(
                            "w-12 h-12 rounded-xl flex items-center justify-center"
                        ).style(f"background: {color}20; border: 1px solid {color}55;"):
                            ui.icon(icon, size="md").style(f"color: {color};")
                        ui.label(title).classes("text-lg font-bold text-white text-center leading-tight")
                        ui.label(description).classes("text-xs text-slate-400 text-center leading-relaxed")
                    ui.button("Select", color=None).props("outline no-caps dense").classes(
                        "w-full rounded-lg py-1 font-semibold"
                    ).style(f"color: {color}; border-color: {color}70;")

            for spec in CREATOR_SYSTEM_SPECS:
                system_card(
                    spec.card_title,
                    spec.card_description,
                    spec.style,
                    spec.card_icon,
                    spec.card_color,
                )

    @single_flight
    async def do_create(style: SheetStyle):
        if system_family_for(style) == SystemFamily.DAGGERHEART:
            form = await open_daggerheart_character_editor(
                title="New Daggerheart Character",
                confirm_label="Create",
            )
            if form is None:
                return
            async with service_session() as session:
                try:
                    new_char = await create_character(
                        session,
                        form["name"],
                        style,
                        user,
                        hero_class=form["hero_class"],
                        subclass=form["subclass"],
                        ancestry=form["ancestry"],
                        mixed_ancestry=form["mixed_ancestry"],
                        community=form["community"],
                        transformation=form["transformation"],
                        pronouns=form["pronouns"],
                        level=form["level"],
                    )
                    notify_success(f"Created {form['name']}!")
                    ui.navigate.to(f"/character/{new_char.id}")
                except CharacterServiceError as e:
                    notify_error(e.message)
                except Exception as e:
                    notify_error(f"Failed to create character: {str(e)}")
            return

        if system_family_for(style) == SystemFamily.DRAW_STEEL:
            async with service_session() as session:
                kit_rows = await list_global_cards(
                    session,
                    user,
                    source=SheetStyle.DRAW_STEEL.value,
                    card_type="kit",
                    limit=200,
                )
            kit_names = [k.title for k in kit_rows]
            form = await open_draw_steel_character_editor(
                available_kits=kit_names,
                title="New Draw Steel Hero",
                confirm_label="Create",
            )
            if form is None:
                return
            async with service_session() as session:
                try:
                    new_char = await create_character(
                        session,
                        form["name"],
                        style,
                        user,
                        ancestry=form["ancestry"],
                        hero_class=form["hero_class"],
                        subclass=form["subclass"],
                        career=form["career"],
                        level=form["level"],
                        kit_name=form["kit_name"],
                        second_kit_name=form.get("second_kit_name"),
                    )
                    notify_success(f"Created {form['name']}!")
                    ui.navigate.to(f"/character/{new_char.id}")
                except CharacterServiceError as e:
                    notify_error(e.message)
                except Exception as e:
                    notify_error(f"Failed to create character: {str(e)}")
            return

        if system_family_for(style) == SystemFamily.SHADOWRUN_ANARCHY_2:
            form = await open_anarchy_character_editor(
                title="New Shadowrun: Anarchy 2.0 Runner",
                confirm_label="Create",
            )
            if form is None:
                return
            async with service_session() as session:
                try:
                    new_char = await create_character(
                        session,
                        form["name"],
                        style,
                        user,
                        metatype=form["metatype"],
                        keywords=form["keywords"],
                    )
                    notify_success(f"Created {form['name']}!")
                    ui.navigate.to(f"/character/{new_char.id}")
                except CharacterServiceError as e:
                    notify_error(e.message)
                except Exception as e:
                    notify_error(f"Failed to create character: {str(e)}")
            return

        spec = system_spec_for(style)
        edition_options: list[tuple[str, SheetStyle]] | None = list(spec.edition_options) if spec.edition_options else None
        classes_by_style: dict[SheetStyle, list[str]] | None = None
        dialog_style = spec.default_edition or style
        dialog_title = spec.dialog_title_override or f"New {style.value.upper()} Character"

        editor_options: dict | None = None
        editor_options_by_style: dict[SheetStyle, dict] | None = None
        if edition_options:
            classes_by_style = {}
            editor_options_by_style = {}
            class_rows = []
            async with service_session() as session:
                for _, ed_style in edition_options:
                    rows = await list_classes(session, ed_style, owner_id=user.id)
                    classes_by_style[ed_style] = [c.name for c in rows]
                    editor_options_by_style[ed_style] = await load_character_editor_options(
                        session, ed_style, owner_id=user.id
                    )
                    if ed_style == dialog_style:
                        class_rows = rows
                        editor_options = editor_options_by_style[ed_style]
        else:
            async with service_session() as session:
                class_rows = await list_classes(session, style, owner_id=user.id)
                editor_options = await load_character_editor_options(session, style, owner_id=user.id)

        class_names = [c.name for c in class_rows]
        from app.services.character_seeding import vigor_class_names_from
        vigor_class_names = vigor_class_names_from(class_rows)

        form = await open_character_editor(
            style=dialog_style,
            available_classes=class_names,
            title=dialog_title,
            confirm_label="Create",
            vigor_class_names=vigor_class_names,
            edition_options=edition_options,
            classes_by_style=classes_by_style,
            editor_options=editor_options,
            editor_options_by_style=editor_options_by_style,
        )
        if form is None:
            return

        chosen_style = form.get("style", dialog_style)
        async with service_session() as session:
            try:
                entries = [CharacterClassEntry(**c) for c in form["classes"]]
                new_char = await create_character(
                    session,
                    form["name"],
                    chosen_style,
                    user,
                    classes=entries,
                    ancestry=form["ancestry"],
                    culture=form["culture"],
                    background=form["background"],
                    vigor_enabled=form.get("vigor_enabled", False),
                    weapon_mastery_enabled=form.get("weapon_mastery_enabled", False),
                )
                notify_success(f"Created {form['name']}!")
                ui.navigate.to(f"/character/{new_char.id}")
            except CharacterServiceError as e:
                notify_error(e.message)
            except Exception as e:
                notify_error(f"Failed to create character: {str(e)}")
