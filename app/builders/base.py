"""
AI Helper Docstring
Purpose: Interface and Factory for interpreting character data into Frontend-ready View models via the `BaseSheetBuilder`. Includes armor-driven AC computation (`_compute_ac`), archetype-aware class display, defense fields (resistances/immunities/vulnerabilities), and extra magic resource passthrough.
Interactions:
- `app.schemas.char_sheet_specific.py`: The factory intakes `Character` payloads.
- `app.ui.pages.character_sheet.py`: Outputs normalized dictionaries dictating exactly how NiceGUI cards should render.
"""

import re
from typing import Dict, Any, Mapping, Sequence

from app.schemas.char_sheet_specific import Character, AbilityScore, DarkParams
from app.schemas.char_sheet_global import SheetStyle, MagicType
from app.services.inventory_helpers import parse_armor_strength_req

_PROF_MULT = {0: 0.0, 1: 0.5, 2: 1.0, 3: 2.0}
_DR_RE = re.compile(r"\bDR\s*/?\s*(\d+)\b", re.IGNORECASE)


def parse_dr_from_notes(notes: str | None) -> int:
    """Extract numeric Damage Reduction from item notes (e.g. 'DR 4' or 'DR/3 Ballistic')."""
    if not notes:
        return 0
    m = _DR_RE.search(notes)
    return int(m.group(1)) if m else 0


def compute_damage_reduction(
    character: Character,
    *,
    allow_stacking_upgrades: bool = True,
) -> dict[str, Any]:
    """Derive Damage Reduction (DR) from equipped armor, installed upgrades/augmentations, and misc.

    Shared by GeneFunk 2090 (`allow_stacking_upgrades=False`: Dermal Weave does
    not stack with armor) and Carbon 2185 (`allow_stacking_upgrades=True`:
    augmentations flagged `stacks_dr` add on top of worn armor).
    """
    equipped_armor = next(
        (
            i for i in character.inventory
            if i.equipped and i.item_type == "armor" and not i.is_shield
        ),
        None,
    )
    armor_dr = 0
    armor_name = None
    if equipped_armor is not None:
        armor_dr = (
            int(equipped_armor.damage_reduction)
            if equipped_armor.damage_reduction is not None
            else parse_dr_from_notes(equipped_armor.item_notes)
        )
        armor_name = equipped_armor.name

    stacking_aug_dr = 0
    non_stacking_aug_dr = 0
    non_stacking_aug_name = None
    stacking_sources: list[str] = []

    for it in character.inventory:
        if it.item_type == "upgrade" and it.equipped and it.damage_reduction:
            val = int(it.damage_reduction)
            if allow_stacking_upgrades and it.stacks_dr:
                stacking_aug_dr += val
                stacking_sources.append(it.name)
            elif val > non_stacking_aug_dr:
                non_stacking_aug_dr = val
                non_stacking_aug_name = it.name

    if non_stacking_aug_dr > armor_dr:
        base_dr = non_stacking_aug_dr
        base_source = non_stacking_aug_name
    elif armor_dr > 0:
        base_dr = armor_dr
        base_source = armor_name
    else:
        base_dr = 0
        base_source = None

    misc = int(character.dr_misc or 0)
    total = max(0, base_dr + stacking_aug_dr + misc)
    source_parts = [p for p in [base_source, *stacking_sources] if p]
    return {
        "total": total,
        "armor": armor_dr,
        "upgrade": stacking_aug_dr + non_stacking_aug_dr,
        "base": base_dr + stacking_aug_dr,
        "base_source": " + ".join(source_parts) if source_parts else None,
        "misc": misc,
    }


def compute_weapon_mastery_limit(
    character: Any,
    tier_rules: Mapping[str, Sequence[tuple[int, int]]],
) -> int:
    """Compute a class-level Weapon Mastery cap from descending ``(min_level, count)`` tiers."""
    total = 0
    for ce in getattr(character, "classes", []) or []:
        cname = (ce.name or "").strip().lower()
        lvl = int(ce.level or 1)
        for min_lvl, count in tier_rules.get(cname, ()):
            if lvl >= min_lvl:
                total += count
                break
    return total


MAGIC_VOCAB_PRESETS: dict[str, dict[str, Any]] = {
    "exploit": {
        "spell_noun": "Exploit",
        "dc_label": "Exploit Save DC",
        "atk_label": "Exploit Attack",
        "resource_noun": "Hacking Resource",
        "cast_label": "Action",
        "school_label": "Exploit Tier",
        "ritual_label": "Ritual",
        "is_hacking": True,
        "is_exploits": True,
    },
    "freediver": {
        "spell_noun": "Talent / Program",
        "dc_label": "Dive Save DC",
        "atk_label": "Firewall Attack",
        "resource_noun": "Hacking Resource",
        "cast_label": "Activation",
        "school_label": "Type",
        "ritual_label": "Ritual",
        "is_hacking": True,
        "is_exploits": False,
    },
    "hacking": {
        "spell_noun": "Hack",
        "dc_label": "Hack Save DC",
        "atk_label": "Hack Attack",
        "resource_noun": "Hacking Resource",
        "cast_label": "Launch Time",
        "school_label": "Hack Type",
        "ritual_label": "Take Your Time",
        "is_hacking": True,
        "is_exploits": False,
    },
    "psionics": {
        "spell_noun": "Power",
        "dc_label": "Power DC",
        "atk_label": "Manifest Atk",
        "resource_noun": "Magic Resource",
        "cast_label": "Casting Time",
        "school_label": "School",
        "ritual_label": "Ritual",
        "is_hacking": False,
        "is_exploits": False,
    },
    "spell": {
        "spell_noun": "Spell",
        "dc_label": "Save DC",
        "atk_label": "Attack",
        "resource_noun": "Magic Resource",
        "cast_label": "Casting Time",
        "school_label": "School",
        "ritual_label": "Ritual",
        "is_hacking": False,
        "is_exploits": False,
    },
}


def resolve_magic_vocab(
    style_flags: Mapping[str, Any],
    resources: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Return the active magic/hacking/psionics vocabulary bundle for the Magic tab."""
    spell_noun = style_flags.get("spell_noun")
    if spell_noun == "Exploit":
        key = "exploit"
    elif spell_noun == "Talent / Program":
        key = "freediver"
    elif spell_noun == "Hack" or any(r.get("magic_type") == MagicType.HACKING.value for r in resources):
        key = "hacking"
    elif any(r.get("magic_type") == MagicType.PSIONICS.value for r in resources):
        key = "psionics"
    else:
        key = "spell"
    return dict(MAGIC_VOCAB_PRESETS[key])

# Default saves for all 6 attributes when a character has none saved yet
_DEFAULT_ATTRS = ["STR", "DEX", "CON", "INT", "WIS", "CHA"]


def _score_total(s: AbilityScore) -> int:
    return s.base + s.racial + s.level + s.misc


def _modifier(total: int) -> int:
    return (total - 10) // 2


def _fmt_mod(mod: int) -> str:
    return f"+{mod}" if mod >= 0 else str(mod)


def _compute_ac(character: Character) -> dict:
    """Derive total AC from (equipped armor, equipped shield, DEX, misc).

    When an armor item is equipped, it locks the base: the wearer's manually
    set `c.ac.base` no longer applies, and the DEX contribution is clamped by
    the armor's dex_cap (None = uncapped). Shields stack on top of whatever
    is already there. With nothing equipped, the user's `c.ac.base` is the
    floor so unarmored characters (monks, Shadowdark) still render correctly.
    """
    dex_mod = _modifier(_score_total(character.dex_score))

    equipped_armor = next(
        (i for i in character.inventory
         if i.equipped and i.item_type == "armor" and not i.is_shield),
        None,
    )
    equipped_shield = next(
        (i for i in character.inventory if i.equipped and i.is_shield),
        None,
    )

    if equipped_armor and equipped_armor.base_ac is not None:
        base = equipped_armor.base_ac
        dex_contrib = dex_mod if equipped_armor.dex_cap is None else min(dex_mod, equipped_armor.dex_cap)
        armor_locked = True
        armor_name = equipped_armor.name
    else:
        base = character.ac.base
        dex_contrib = dex_mod
        armor_locked = False
        armor_name = None

    shield_bonus = equipped_shield.base_ac if (equipped_shield and equipped_shield.base_ac is not None) else 0
    misc = character.ac.misc
    total = base + dex_contrib + shield_bonus + misc

    return {
        "total": total,
        "base": base,
        "dex": dex_contrib,
        "shield": shield_bonus,
        "misc": misc,
        "armor_locked": armor_locked,
        "armor_name": armor_name,
        "shield_name": equipped_shield.name if equipped_shield else None,
    }


def _compute_armor_penalties(character: Character, speed_unit: str = "") -> dict[str, Any]:
    """Derive Speed penalty (unmet armor STR requirement) and Stealth disadvantage from equipped armor."""
    str_total = _score_total(character.str_score)
    ignore_str = bool(character.ignore_armor_str_penalty)
    ignore_stealth = bool(character.ignore_armor_stealth_disadv)
    equipped_armors = [
        it for it in character.inventory
        if it.equipped and it.item_type == "armor"
    ]

    raw_stealth_sources = [a.name for a in equipped_armors if a.stealth_disadvantage]
    stealth_sources = [] if ignore_stealth else raw_stealth_sources
    stealth_disadvantage = bool(stealth_sources)
    stealth_tooltip = (
        f"Disadvantage on Stealth checks from equipped {', '.join(stealth_sources)}"
        if stealth_disadvantage
        else ""
    )

    str_required: int | None = None
    str_armor_name: str | None = None
    if not ignore_str:
        for a in equipped_armors:
            req = parse_armor_strength_req(a.strength_requirement)
            if req is not None and req > str_total:
                if str_required is None or req > str_required:
                    str_required = req
                    str_armor_name = a.name

    str_unmet = str_required is not None
    is_metric = speed_unit == "m" or character.style == SheetStyle.GENEFUNK
    speed_penalty = (3 if is_metric else 10) if str_unmet else 0
    base_speed = int(character.speed or 0)
    effective_speed = max(0, base_speed - speed_penalty)
    unit_lbl = "m" if is_metric else "ft"
    speed_tooltip = (
        f"Base {base_speed} {unit_lbl} − {speed_penalty} {unit_lbl} "
        f"({str_armor_name} requires STR {str_required}; current STR {str_total})"
        if str_unmet
        else ""
    )

    return {
        "str_current": str_total,
        "str_unmet": str_unmet,
        "str_required": str_required,
        "str_armor_name": str_armor_name,
        "speed_penalty": speed_penalty,
        "base_speed": base_speed,
        "effective_speed": effective_speed,
        "speed_tooltip": speed_tooltip,
        "stealth_disadvantage": stealth_disadvantage,
        "stealth_sources": stealth_sources,
        "stealth_tooltip": stealth_tooltip,
        "ignore_str_penalty": ignore_str,
        "ignore_stealth_disadv": ignore_stealth,
    }


def format_speed_modes(
    *,
    walk: int,
    swim: int = 0,
    climb: int = 0,
    fly: int = 0,
    custom_label: str = "",
    custom_speed: int = 0,
    speed_unit: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    """Format 5e movement speeds for the Defenses card display.

    - Only non-zero modes are listed (falling back to ``0`` when all modes are 0).
    - When only walking speed is active (the common default), keeps the compact
      unlabeled format (``"30"``, ``"9 m"``, ``"30 ft"``).
    - When any extra movement mode is non-zero, labels every non-zero mode
      (e.g. ``"Walk 30, Swim 30, Fly 60, Burrow 15"`` or ``"Fly 60"`` if Walk is 0).
    """
    unit = (speed_unit or "").strip()

    def _fmt(val: int) -> str:
        return f"{val} {unit}" if unit else str(val)

    walk_v = max(0, int(walk or 0))
    swim_v = max(0, int(swim or 0))
    climb_v = max(0, int(climb or 0))
    fly_v = max(0, int(fly or 0))
    custom_v = max(0, int(custom_speed or 0))
    custom_lbl = (custom_label or "").strip() or "Other"

    extras: list[dict[str, Any]] = []
    if swim_v > 0:
        extras.append({"key": "swim", "label": "Swim", "value": swim_v, "text": f"Swim {_fmt(swim_v)}"})
    if climb_v > 0:
        extras.append({"key": "climb", "label": "Climb", "value": climb_v, "text": f"Climb {_fmt(climb_v)}"})
    if fly_v > 0:
        extras.append({"key": "fly", "label": "Fly", "value": fly_v, "text": f"Fly {_fmt(fly_v)}"})
    if custom_v > 0:
        extras.append({"key": "custom", "label": custom_lbl, "value": custom_v, "text": f"{custom_lbl} {_fmt(custom_v)}"})

    if not extras:
        modes = (
            [{"key": "walk", "label": "Walk", "value": walk_v, "text": _fmt(walk_v)}]
            if walk_v > 0
            else []
        )
        return _fmt(walk_v), modes

    modes: list[dict[str, Any]] = []
    if walk_v > 0:
        modes.append({"key": "walk", "label": "Walk", "value": walk_v, "text": f"Walk {_fmt(walk_v)}"})
    modes.extend(extras)
    return ", ".join(m["text"] for m in modes), modes


class BaseSheetBuilder:
    def __init__(self, character: Character):
        self.character = character
        self.view_data: Dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _attr_totals(self) -> dict[str, int]:
        c = self.character
        return {
            "STR": _score_total(c.str_score),
            "DEX": _score_total(c.dex_score),
            "CON": _score_total(c.con_score),
            "INT": _score_total(c.int_score),
            "WIS": _score_total(c.wis_score),
            "CHA": _score_total(c.cha_score),
            # Vigor is always computed (harmless when hidden) so VIG-keyed skills
            # and actions get the right modifier as soon as the character enables it.
            "VIG": _score_total(c.vig_score),
            # Carbon 2185 Technology & People (harmless when hidden on other styles).
            "TEC": _score_total(c.tec_score),
            "PEO": _score_total(c.peo_score),
        }

    def _attr_mods(self) -> dict[str, int]:
        return {k: _modifier(v) for k, v in self._attr_totals().items()}

    # ------------------------------------------------------------------
    # Build steps
    # ------------------------------------------------------------------

    def build_top_bar(self):
        c = self.character
        # Build display string with archetypes when present.
        # Single class: "Fighter (Champion)". Multi: "Fighter 3 (Champion) / Wizard 2 (Evoker)".
        if len(c.classes) == 1:
            only = c.classes[0]
            class_display = f"{only.name} ({only.archetype})" if only.archetype else only.name
        else:
            parts = []
            for ce in c.classes:
                label = f"{ce.name} {ce.level}"
                if ce.archetype:
                    label += f" ({ce.archetype})"
                parts.append(label)
            class_display = " / ".join(parts)

        ac_breakdown = _compute_ac(c)
        self.view_data['ac_breakdown'] = ac_breakdown

        style_flags = self.view_data.get("style_flags", {})
        speed_unit = style_flags.get("speed_unit", "")
        show_speed_modes = bool(style_flags.get("show_speed_modes", True))
        armor_penalties = _compute_armor_penalties(c, speed_unit=speed_unit)
        self.view_data['armor_penalties'] = armor_penalties

        speed_display, speed_modes = format_speed_modes(
            walk=armor_penalties["effective_speed"],
            swim=c.speed_swim if show_speed_modes else 0,
            climb=c.speed_climb if show_speed_modes else 0,
            fly=c.speed_fly if show_speed_modes else 0,
            custom_label=c.speed_custom_label if show_speed_modes else "",
            custom_speed=c.speed_custom if show_speed_modes else 0,
            speed_unit=speed_unit,
        )
        has_extra_speeds = any(m["key"] != "walk" for m in speed_modes)
        bar_tip_parts: list[str] = []
        if has_extra_speeds:
            bar_tip_parts.append(speed_display)
        if armor_penalties["speed_tooltip"]:
            bar_tip_parts.append(armor_penalties["speed_tooltip"])
        speed_bar_tooltip = " • ".join(bar_tip_parts)

        self.view_data['top_bar'] = {
            'name': c.name,
            'race': f"{c.race.ancestry} {c.race.culture or ''}".strip(),
            'character_class': class_display,
            'level': c.level,
            'classes': [
                {
                    'name': ce.name,
                    'archetype': ce.archetype,
                    'level': ce.level,
                }
                for ce in c.classes
            ],
            'prof_bonus': f"+{c.prof_bonus}",
            'ac': ac_breakdown["total"],
            'hp_current': c.hp_current,
            'hp_max': c.hp_max,
            'initiative': _fmt_mod(self._attr_mods()['DEX'] + c.initiative.misc),
            'speed': armor_penalties["effective_speed"],
            'speed_base': armor_penalties["base_speed"],
            'speed_penalty': armor_penalties["speed_penalty"],
            'speed_tooltip': armor_penalties["speed_tooltip"],
            'speed_display': speed_display,
            'speed_modes': speed_modes,
            'has_extra_speeds': has_extra_speeds,
            'speed_bar_tooltip': speed_bar_tooltip,
            'inspiration': c.inspiration,
            'conditions': c.conditions,
            'rest_options': ['Short Rest', 'Long Rest'],
        }
        return self

    def build_attributes(self):
        """Build the six ability scores with their saving throw data merged in.

        Saving throws are always 1-per-attribute. If the character has no saved
        saving_throws list (legacy characters), defaults to proficiency=0, misc=0
        so the save bonus equals just the ability modifier.
        """
        c = self.character

        # Build a map of attribute → save data (fallback to unproficient zero defaults)
        save_map = {st.attribute: st for st in c.saving_throws}

        scores = [
            ("STR", c.str_score),
            ("DEX", c.dex_score),
            ("CON", c.con_score),
            ("INT", c.int_score),
            ("WIS", c.wis_score),
            ("CHA", c.cha_score),
        ]
        # Vigor is an optional 7th attribute (UM5): show it only when the
        # character has opted in. Surfaced as a view flag so UI dropdowns can
        # gate on it without checking style.
        self.view_data['vigor_enabled'] = c.vigor_enabled
        if c.vigor_enabled:
            scores.append(("VIG", c.vig_score))

        attributes = []
        for label, s in scores:
            total = _score_total(s)
            mod = _modifier(total)

            st = save_map.get(label)
            save_prof = st.proficiency if st else 0
            save_misc = st.misc if st else 0
            save_bonus = int(c.prof_bonus * _PROF_MULT.get(save_prof, 0))
            save_total = mod + save_bonus + save_misc

            attributes.append({
                "label": label,
                "total": total,
                "modifier": mod,
                "base": s.base,
                "racial": s.racial,
                "level": s.level,
                "misc": s.misc,
                # Save data merged in — always in sync with the ability score
                "save_proficiency": save_prof,
                "save_misc": save_misc,
                "save_total": save_total,
            })

        self.view_data['attributes'] = attributes
        return self

    def build_skills_view(self):
        c = self.character
        mods = self._attr_mods()
        armor_penalties = self.view_data.get("armor_penalties") or _compute_armor_penalties(c)
        stealth_disadv = bool(armor_penalties.get("stealth_disadvantage"))
        stealth_reason = armor_penalties.get("stealth_tooltip", "")
        skills = []
        for sk in c.skills:
            # Vigor-keyed skills only appear when the character has enabled Vigor
            # (they may linger in the blob after an enable→disable toggle).
            if sk.attribute == "VIG" and not c.vigor_enabled:
                continue
            attr_mod = mods.get(sk.attribute, 0)
            prof_bonus = int(c.prof_bonus * _PROF_MULT.get(sk.proficiency, 0))
            total = attr_mod + prof_bonus + sk.misc
            is_stealth_disadv = stealth_disadv and sk.name.strip().lower() == "stealth"
            skills.append({
                "name": sk.name,
                "attribute": sk.attribute,
                "total": total,
                "proficiency": sk.proficiency,
                "misc": sk.misc,
                "notes": sk.notes,
                "disadvantage": is_stealth_disadv,
                "disadvantage_reason": stealth_reason if is_stealth_disadv else "",
            })
        self.view_data['skills'] = skills
        return self

    def build_combat_stats(self):
        c = self.character
        self.view_data['combat'] = {
            "saves": [],
            "defenses": [],
            "hp_temp": c.hp_temp,
            "exhaustion": c.exhaustion,
            "exhaustion_label": "Fatigue",
            "strife": c.strife,
            "show_strife": False,
            "death_save_successes": c.death_save_successes,
            "death_save_failures": c.death_save_failures,
            "show_death_saves": True,
            "resistances": c.resistances,
            "immunities": c.immunities,
            "vulnerabilities": c.vulnerabilities,
            # Per-class hit dice for HP / short-rest consumption. Empty list if
            # the character has no class entries with seeded hit dice.
            "hit_dice": [
                {
                    "class_name": ce.name,
                    "die": ce.hit_dice,
                    "current": ce.hit_dice_current if ce.hit_dice_current is not None else ce.level,
                    "maximum": ce.hit_dice_max if ce.hit_dice_max is not None else ce.level,
                }
                for ce in c.classes
                if ce.hit_dice
            ],
        }
        return self

    def build_features(self):
        c = self.character
        self.view_data['features'] = [
            {
                "id": a.id,
                "name": a.name,
                "source": a.source,
                "description": a.description,
                "sub_abilities": [
                    {"name": s.name, "description": s.description, "effect": s.effect}
                    for s in a.sub_abilities
                ],
                "tracker": a.tracker.model_dump() if a.tracker else None,
            }
            for a in c.abilities
        ]
        return self

    def build_inventory(self):
        c = self.character
        self.view_data['inventory'] = [item.model_dump() for item in c.inventory]
        return self

    def build_actions(self):
        """Emit quick-reference actions with derived attack_bonus / attack_dc.

        For each CharacterAction, compute:
          attr_mod   = _modifier(score_for(attribute).total) if attribute set, else 0
          attack_bonus = attr_mod + (prof_bonus if proficient) + attack_misc
          attack_dc    = 8 + attr_mod + (prof_bonus if proficient) + dc_misc

        The show_attack_bonus / show_attack_dc flags are passed through; the UI
        decides whether to render the derived fields.
        """
        c = self.character
        mods = self._attr_mods()
        actions_view = []
        for a in c.actions:
            attr_mod = mods.get(a.attribute, 0) if a.attribute else 0
            prof = c.prof_bonus if a.proficient else 0
            attack_bonus = attr_mod + prof + a.attack_misc
            attack_dc = 8 + attr_mod + prof + a.dc_misc
            actions_view.append({
                "id": a.id,
                "name": a.name,
                "attribute": a.attribute,
                "proficient": a.proficient,
                "damage": a.damage,
                "range": a.range,
                "notes": a.notes,
                "show_attack_bonus": a.show_attack_bonus,
                "show_attack_dc": a.show_attack_dc,
                "attack_bonus": attack_bonus,
                "attack_dc": attack_dc,
            })
        self.view_data['actions'] = actions_view
        return self

    def build_magic(self):
        """Emit `view_data['magic']` with derived spell_attack / spell_dc per resource.

        For each `MagicResource` on the character:
          attr_mod     = _modifier(score_for(attribute).total) if attribute set, else 0
          spell_attack = prof_bonus + attr_mod + spell_attack_misc
          spell_dc     = 8 + prof_bonus + attr_mod + spell_dc_misc

        Spells are emitted as-is (grouped under their resource_name on the UI side).
        """
        c = self.character
        mods = self._attr_mods()
        resources_view = []
        for r in c.magic_resources:
            attr_mod = mods.get(r.attribute, 0) if r.attribute else 0
            spell_attack = c.prof_bonus + attr_mod + r.spell_attack_misc
            spell_dc = 8 + c.prof_bonus + attr_mod + r.spell_dc_misc
            row = {
                "id": r.id,
                "name": r.name,
                "source": r.source,
                "magic_type": r.magic_type.value if hasattr(r.magic_type, "value") else r.magic_type,
                "attribute": r.attribute,
                "spell_attack_total": spell_attack,
                "spell_dc_total": spell_dc,
                "current": r.current,
                "maximum": r.maximum,
                "extra_resource": r.extra_resource.model_dump() if r.extra_resource else None,
            }
            # DARK (Ultramodern5): derive vessel/river/VR with their misc bonuses.
            # The pool reuses current[0]=dark, maximum[0]=vessel base; river is the
            # Vigor modifier plus any bonus.
            if r.magic_type == MagicType.DARK:
                dp = r.dark or DarkParams()
                vessel_base = r.maximum[0] if r.maximum else 0
                row["dark"] = {
                    "dark_current": r.current[0] if r.current else 0,
                    "vessel_total": vessel_base + dp.vessel_misc,
                    "river_total": mods.get("VIG", 0) + dp.river_misc,
                    "vr_total": dp.vr_base + dp.vr_misc,
                    "vessel_misc": dp.vessel_misc,
                    "vr_base": dp.vr_base,
                    "vr_misc": dp.vr_misc,
                    "river_misc": dp.river_misc,
                }
            resources_view.append(row)
        self.view_data['magic'] = {
            "resources": resources_view,
            "spells": [s.model_dump() for s in c.spells],
        }
        return self

    def build_combat_maneuvers(self):
        """Emit `view_data['combat_maneuvers']` as a dict with header stats and maneuver list.

        Computes maneuver DC (8 + prof + max(STR,DEX) + misc) and attack bonus
        (prof + max(STR,DEX) + misc), mirroring spell attack/DC on magic resources.

        Subclasses may override this to emit None when the rule system doesn't
        support combat maneuvers (e.g. DnD 5e, Shadowdark).
        """
        c = self.character
        mods = self._attr_mods()
        best_mod = max(mods.get("STR", 0), mods.get("DEX", 0))
        attack = c.prof_bonus + best_mod + c.maneuver_attack_misc
        dc = 8 + c.prof_bonus + best_mod + c.maneuver_dc_misc
        self.view_data['combat_maneuvers'] = {
            "maneuvers": [m.model_dump() for m in c.combat_maneuvers],
            "known_traditions": c.known_traditions,
            "maneuver_dc": dc,
            "maneuver_attack": attack,
            "exertion_current": c.exertion_current,
            "exertion_max": c.exertion_max,
            "maneuvers_known": c.maneuvers_known,
            "max_degree": c.max_degree,
        }
        return self

    def build_details(self):
        c = self.character
        self.view_data['details'] = {
            'destiny': c.destiny.model_dump() if c.destiny and c.destiny.name else None,
            'background': c.background,
            'size': c.size,
            'experience_points': c.experience_points,
            'personality': c.personality,
            'ideals': c.ideals,
            'bonds': c.bonds,
            'flaws': c.flaws,
            'appearance': c.appearance,
            'backstory': c.backstory,
            'age': c.age,
            'gender': c.gender,
            'height': c.height,
            'weight': c.weight,
            'eyes': c.eyes,
            'hair': c.hair,
            'skin': c.skin,
            'alignment': c.alignment,
            'title': c.title,
            'deity': c.deity,
        }
        return self

    def build_style_flags(self):
        """Per-style capability flags consumed by the UI layer.

        Defaults assume the D&D 5e / A5E family; ShadowdarkBuilder overrides
        those that don't apply (skill system, proficiency bonus).
        """
        self.view_data['style_flags'] = {
            'has_skills': True,
            'show_prof_bonus': True,
            'show_attunement': True,
            'show_weapon_mastery': False,
            'show_upgrades': False,
            'show_damage_reduction': False,
            'show_extra_senses': False,
            'magic_tab_label': 'Magic',
            'spell_noun': 'Spell',
            'speed_unit': '',
            'show_speed_modes': True,
        }
        return self

    def build(self):
        self.build_style_flags()
        self.build_top_bar()
        self.build_attributes()   # saves now embedded per attribute
        self.build_skills_view()
        self.build_combat_stats()
        self.build_features()
        self.build_actions()
        self.build_magic()
        self.build_combat_maneuvers()
        self.build_inventory()
        self.build_details()
        return self.view_data


