"""
AI Helper Docstring
Purpose: Modular card face renderers for the Card System (`render_card_face`). Dispatches Draw Steel ability cards to a dedicated tactical card layout (action-type color bar, cost pill, keywords, distance/target, trigger callout, 3-tier Power Roll table, live Kit/Potency helper hints, and sanitized Markdown effects) while providing a clean universal card face for Perks, Titles, Complications, Treasures, Kits, Features, Ancestry Traits, and future Daggerheart/Crows cards.
Interactions:
- `app.schemas.card_systems.CardSystemConfig`: card type colors/icons/labels.
- `app.ui.components.sheet.helpers.render_plain_markdown`: nh3-sanitized Markdown rendering.
- Consumed by `deck_panel.py`, `pinned_strip.py`, `catalog_picker.py`, and `app/ui/pages/cards_library.py`.
"""

from __future__ import annotations

from typing import Any

from nicegui import ui

from app.builders.draw_steel import (
    draw_steel_live_hint,
    effective_draw_steel_distance,
    matching_card_notes,
)
from app.rule_systems import SystemFamily
from app.schemas.card_systems import CardSystemConfig
from app.schemas.daggerheart import DAGGERHEART_DOMAINS
from app.ui.components.sheet.helpers import render_plain_markdown


_ACTION_ACCENT: dict[str, tuple[str, str]] = {
    "main action": ("#E11D48", "bg-rose-900/60 text-rose-200 border-rose-700/60"),
    "maneuver": ("#D97706", "bg-amber-900/60 text-amber-200 border-amber-700/60"),
    "free maneuver": ("#F59E0B", "bg-amber-950/70 text-amber-200 border-amber-800/60"),
    "triggered action": ("#059669", "bg-emerald-900/60 text-emerald-200 border-emerald-700/60"),
    "free triggered action": ("#10B981", "bg-emerald-950/70 text-emerald-200 border-emerald-800/60"),
    "move action": ("#0284C7", "bg-sky-900/60 text-sky-200 border-sky-700/60"),
    "no action": ("#64748B", "bg-slate-800 text-slate-200 border-slate-600/60"),
}


def card_accent_color(card: Any, config: CardSystemConfig | None) -> str:
    """Resolve the left/top accent hex color for a card."""
    if config and config.family == SystemFamily.DRAW_STEEL and card.card_type == "ability":
        action = str((card.meta or {}).get("action_type") or card.subtype or "").strip().lower()
        if action in _ACTION_ACCENT:
            return _ACTION_ACCENT[action][0]
    if config and config.family == SystemFamily.DAGGERHEART and card.card_type == "domain":
        dom = str((card.meta or {}).get("domain") or card.category or "").strip()
        if dom in DAGGERHEART_DOMAINS:
            return DAGGERHEART_DOMAINS[dom]
    if config:
        tspec = config.type_spec(card.card_type)
        if tspec:
            return tspec.color
    return "#6366F1"


def _action_badge_classes(action_type: str) -> str:
    return _ACTION_ACCENT.get(
        action_type.strip().lower(),
        ("#6366F1", "bg-indigo-900/60 text-indigo-200 border-indigo-700/60"),
    )[1]


def _draw_steel_live_hint(card: Any, hero_vd: dict | None) -> str:
    """Compute a concise live Kit / Treasure / Potency hint line for a Draw Steel ability card."""
    return draw_steel_live_hint(card, hero_vd)


def _render_player_note_banner(card: Any) -> None:
    """Render a card's optional player annotation/choice callout (e.g. chosen damage type)."""
    note = str((getattr(card, "meta", None) or {}).get("player_note") or "").strip()
    if not note:
        return
    with ui.row().classes(
        "w-full items-start gap-1.5 px-2 py-1 rounded bg-amber-950/45 border border-amber-700/60 text-xs"
    ):
        ui.icon("sticky_note_2", size="14px").classes("text-amber-300 shrink-0 mt-0.5")
        ui.label(note).classes("text-amber-100 font-medium leading-snug")


def _render_draw_steel_ability_body(
    card: Any,
    *,
    hero_vd: dict | None = None,
    compact: bool = False,
) -> None:
    """Render structured Draw Steel ability details (flavor, tags, distance/target, trigger, tiers, effect)."""
    meta = dict(card.meta or {})
    flavor = str(meta.get("flavor") or "").strip()
    action_type = str(meta.get("action_type") or card.subtype or "").strip()
    distance = str(meta.get("distance") or "").strip()
    target = str(meta.get("target") or "").strip()
    trigger = str(meta.get("trigger") or "").strip()
    power_roll = str(meta.get("power_roll") or "").strip()
    tier1 = str(meta.get("tier1") or "").strip()
    tier2 = str(meta.get("tier2") or "").strip()
    tier3 = str(meta.get("tier3") or "").strip()
    spend = str(meta.get("spend") or "").strip()

    if flavor and not compact:
        ui.label(flavor).classes("text-xs italic text-slate-400 leading-snug")

    # Keywords + Action Type bar
    tags = [str(t) for t in (card.tags or []) if str(t).strip()]
    if tags or action_type:
        with ui.row().classes("w-full items-center justify-between gap-1.5 flex-wrap"):
            with ui.row().classes("items-center gap-1 flex-wrap"):
                for tag in tags:
                    ui.label(tag).classes(
                        "text-[10px] font-semibold uppercase tracking-wide px-1.5 py-0.5 rounded "
                        "bg-slate-800/90 text-slate-300 border border-slate-700/70"
                    )
            if action_type:
                ui.label(action_type).classes(
                    f"text-[10px] font-bold uppercase tracking-wide px-2 py-0.5 rounded border {_action_badge_classes(action_type)}"
                )

    # Distance & Target strip (auto-adds active weapon distance bonuses!)
    eff_distance, dist_tip = effective_draw_steel_distance(card, hero_vd)
    dist_modified = bool(eff_distance and eff_distance != distance)
    if eff_distance or target:
        with ui.row().classes(
            "w-full items-center justify-between gap-2 px-2 py-1 rounded bg-slate-900/80 border border-slate-800 text-xs"
        ):
            if eff_distance:
                with ui.row().classes("items-center gap-1"):
                    ui.icon("straighten", size="14px").classes("text-cyan-400" if dist_modified else "text-slate-400")
                    dist_lbl = ui.label(eff_distance).classes(
                        "text-cyan-300 font-bold cursor-help" if dist_modified else "text-slate-200 font-medium"
                    )
                    if dist_tip:
                        dist_lbl.tooltip(dist_tip)
            if target:
                with ui.row().classes("items-center gap-1"):
                    ui.icon("gps_fixed", size="14px").classes("text-slate-400")
                    ui.label(target).classes("text-slate-200 font-medium")

    # Trigger callout
    if trigger:
        with ui.row().classes(
            "w-full items-start gap-1.5 px-2 py-1.5 rounded bg-emerald-950/40 border border-emerald-800/50 text-xs"
        ):
            ui.label("Trigger:").classes("font-bold text-emerald-300 shrink-0")
            ui.label(trigger).classes("text-emerald-100 leading-snug")

    if compact:
        if power_roll:
            ui.label(power_roll).classes("text-[11px] font-semibold text-amber-300")
        return

    # Power Roll + 3-Tier outcome table
    if power_roll or tier1 or tier2 or tier3:
        with ui.column().classes("w-full gap-1 rounded bg-slate-900/70 border border-slate-800 p-2"):
            if power_roll:
                ui.label(power_roll).classes("text-xs font-bold text-amber-300 tracking-wide")
            tiers = [
                ("≤ 11", tier1, "bg-slate-800 text-slate-300"),
                ("12–16", tier2, "bg-indigo-950/90 text-indigo-200"),
                ("17+", tier3, "bg-amber-950/90 text-amber-200"),
            ]
            for badge_txt, outcome_txt, badge_cls in tiers:
                if not outcome_txt:
                    continue
                with ui.row().classes("w-full items-start gap-2 flex-nowrap"):
                    ui.label(badge_txt).classes(
                        f"text-[11px] font-bold px-1.5 py-0.5 rounded w-12 text-center shrink-0 {badge_cls}"
                    )
                    ui.label(outcome_txt).classes("text-xs text-slate-200 leading-snug flex-1")

    # Live hero bonus hint (Kit / Treasure damage + Area + Potency)
    hint = _draw_steel_live_hint(card, hero_vd)
    if hint:
        ui.label(hint).classes(
            "text-[11px] font-medium text-cyan-300/90 bg-cyan-950/30 border border-cyan-900/50 "
            "rounded px-2 py-0.5 w-full"
        )

    # Matching Treasure / Modifier notes (e.g. magic weapon hit effects)
    mod_notes = matching_card_notes(card, hero_vd)
    if mod_notes:
        with ui.column().classes("w-full gap-1"):
            for mn in mod_notes:
                with ui.row().classes(
                    "w-full items-start gap-1.5 px-2 py-1 rounded bg-indigo-950/45 border border-indigo-700/55 text-[11px]"
                ):
                    ui.icon("auto_fix_high", size="13px").classes("text-indigo-300 shrink-0 mt-0.5")
                    ui.label(f"{mn['source']}: {mn['note']}").classes("text-indigo-100 leading-snug")

    _render_player_note_banner(card)

    # Effect / Spend Markdown
    if card.body_md:
        with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
            render_plain_markdown(card.body_md)
    if spend:
        with ui.element("div").classes(
            "w-full text-xs text-rose-100 bg-rose-950/30 border border-rose-800/40 rounded px-2 py-1.5"
        ):
            render_plain_markdown(spend)


def _render_daggerheart_card_body(card: Any, *, compact: bool = False) -> None:
    """Render Daggerheart Domain, Subclass, Heritage, Transformation, Beastform & Stance details."""
    meta = dict(card.meta or {})
    accent = DAGGERHEART_DOMAINS.get(str(meta.get("domain") or card.category or ""), "#A855F7")

    chips: list[tuple[str, str]] = []
    if card.card_type == "domain":
        dom = str(meta.get("domain") or card.category or "").strip()
        kind = str(meta.get("card_kind") or card.subtype or "").strip()
        if dom:
            chips.append((dom, f"background-color: {accent}33; border: 1px solid {accent}; color: #f8fafc;"))
        if kind:
            chips.append((kind, "background-color: #1e293b; border: 1px solid #475569; color: #e2e8f0;"))
        recall = meta.get("recall_cost")
        if recall is not None:
            chips.append((f"⚡ Recall {recall}", "background-color: #451a03; border: 1px solid #d97706; color: #fde68a;"))
    elif card.card_type == "subclass":
        sc = str(meta.get("spellcast_trait") or "").strip()
        if sc:
            chips.append((f"Spellcast: {sc}", "background-color: #3b0764; border: 1px solid #9333ea; color: #e9d5ff;"))
    elif card.card_type in {"beastform", "martial_stance"}:
        tier = meta.get("tier") or card.level
        if tier:
            chips.append((f"Tier {tier}", "background-color: #064e3b; border: 1px solid #10b981; color: #a7f3d0;"))

    if chips:
        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
            for lbl, st in chips:
                ui.label(lbl).classes(
                    "text-[10px] font-bold uppercase tracking-wide px-1.5 py-0.5 rounded"
                ).style(st)

    if compact:
        _render_player_note_banner(card)
        preview = (card.body_md or "").strip().splitlines()[0] if (card.body_md or "").strip() else ""
        if preview:
            ui.label(preview[:115] + ("…" if len(preview) > 115 else "")).classes(
                "text-xs text-slate-400 leading-snug"
            )
        return

    _render_player_note_banner(card)
    if card.body_md:
        with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
            render_plain_markdown(card.body_md)


def _render_generic_card_body(card: Any, *, compact: bool = False) -> None:
    """Universal card body renderer for Perks, Titles, Treasures, Kits, Features, and future games."""
    meta = dict(card.meta or {})
    tags = [str(t) for t in (card.tags or []) if str(t).strip()]
    if tags:
        with ui.row().classes("w-full items-center gap-1 flex-wrap"):
            for tag in tags:
                ui.label(tag).classes(
                    "text-[10px] font-semibold uppercase tracking-wide px-1.5 py-0.5 rounded "
                    "bg-slate-800/90 text-slate-300 border border-slate-700/70"
                )

    if card.card_type == "kit" and meta:
        bonus_chips: list[str] = []
        if meta.get("stamina_bonus"):
            bonus_chips.append(f"Stamina +{meta['stamina_bonus']}/ech")
        if meta.get("speed_bonus"):
            bonus_chips.append(f"Speed +{meta['speed_bonus']}")
        if meta.get("stability_bonus"):
            bonus_chips.append(f"Stability +{meta['stability_bonus']}")
        if meta.get("disengage_bonus"):
            bonus_chips.append(f"Disengage +{meta['disengage_bonus']}")
        if meta.get("melee_damage_bonus"):
            bonus_chips.append(f"Melee {meta['melee_damage_bonus']}")
        if meta.get("ranged_damage_bonus"):
            bonus_chips.append(f"Ranged {meta['ranged_damage_bonus']}")
        if bonus_chips:
            with ui.row().classes("w-full gap-1 flex-wrap"):
                for chip in bonus_chips:
                    ui.label(chip).classes(
                        "text-[11px] font-semibold px-2 py-0.5 rounded bg-amber-950/60 text-amber-200 border border-amber-800/50"
                    )

    if compact:
        _render_player_note_banner(card)
        preview = (card.body_md or "").strip().splitlines()[0] if (card.body_md or "").strip() else ""
        if preview:
            ui.label(preview[:110] + ("…" if len(preview) > 110 else "")).classes(
                "text-xs text-slate-400 leading-snug"
            )
        return

    _render_player_note_banner(card)
    if card.body_md:
        with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
            render_plain_markdown(card.body_md)


def render_card_face(
    card: Any,
    *,
    config: CardSystemConfig | None = None,
    hero_vd: dict | None = None,
    compact: bool = False,
    show_header: bool = True,
) -> None:
    """Render the complete face of a `GlobalCard` or `CharacterCard`.

    Callers wrap this in their own `ui.card()` shell so deck grids, pinned strips,
    catalog previews, and `/cards` library cards can attach their own toolbars.
    """
    accent = card_accent_color(card, config)
    tspec = config.type_spec(card.card_type) if config else None
    type_label = tspec.label if tspec else card.card_type.replace("_", " ").title()

    if show_header:
        with ui.row().classes("w-full items-start justify-between gap-2"):
            with ui.column().classes("gap-0.5 min-w-0 flex-1"):
                ui.label(card.title).classes("text-sm font-bold text-white leading-tight break-words")
                meta_bits: list[str] = [type_label]
                if card.category:
                    meta_bits.append(card.category)
                if card.level is not None:
                    if config and config.family == SystemFamily.DAGGERHEART and card.card_type in {"beastform", "martial_stance"}:
                        lvl_prefix = "Tier"
                    elif card.card_type in {"title", "treasure"}:
                        lvl_prefix = "Ech"
                    else:
                        lvl_prefix = "Lvl"
                    meta_bits.append(f"{lvl_prefix} {card.level}")
                ui.label(" • ".join(meta_bits)).classes("text-[11px] text-slate-400")

            with ui.row().classes("items-center gap-1 shrink-0"):
                if card.cost:
                    ui.label(card.cost).classes(
                        "text-[11px] font-bold px-2 py-0.5 rounded-full text-white"
                    ).style(f"background-color: {accent};")
                elif card.subtype and card.card_type != "ability":
                    ui.label(card.subtype).classes(
                        "text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700"
                    )

    if config and config.family == SystemFamily.DRAW_STEEL and card.card_type == "ability":
        _render_draw_steel_ability_body(card, hero_vd=hero_vd, compact=compact)
    elif config and config.family == SystemFamily.DAGGERHEART:
        _render_daggerheart_card_body(card, compact=compact)
    else:
        _render_generic_card_body(card, compact=compact)
