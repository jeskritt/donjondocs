"""
AI Helper Docstring
Purpose: Pure domain engine for the 5e Monster Forge (zero DB or UI imports). Handles Forge of Foes CR 0–30 scaling, Tactical Role & Difficulty Dial math, Hit Dice synthesis, Equipment Catalog weapon/armor conversion & CR damage tweaking (`fof_dice`, `fof_bonus_elemental`, `raw_weapon`, `custom`), live CR-formula power resolution, custom Save/AoE action generation, System Template application/removal, Spellcasting slot/innate builders, live CR Balance Budget evaluation, canonical PHB Markdown rendering, and best-effort Markdown-to-Blueprint seeding for reskinning existing 5e creatures.
Interactions:
- `app.schemas.monster_forge`: `MonsterBlueprint` and nested models.
- `app.services.monster_forge_data`: CC-BY 4.0 Forge of Foes CR table, roles, starters, type templates, powers, and spell slot progressions.
- `app.services.combat_difficulty`: `normalize_cr`, `monster_role_badge_label`.
- `app.services.combat_parser` & `app.services.creature_parser`: guaranteed round-trip compatibility with rendered Markdown.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any

from app.schemas.monster_forge import (
    AbilityKey,
    AppliedTemplateRef,
    AttackKind,
    BudgetMetric,
    FeatureSection,
    ForgeBudgetReport,
    MonsterAttack,
    MonsterBlueprint,
    MonsterFeature,
    MonsterSpeeds,
    MonsterSpellcasting,
    SaveActionSpec,
    SlotProgression,
    TacticalRole,
    WeaponScalingMode,
)
from app.services.combat_difficulty import normalize_cr
from app.services.monster_forge_data import (
    ABILITY_KEYS,
    ABILITY_LABELS,
    CASTER_STARTER_PACKS,
    CR_ORDER,
    CREATURE_TYPE_TEMPLATES,
    ELEMENTAL_DAMAGE_TYPES,
    FORGE_OF_FOES_CR_ROWS,
    FORGE_OF_FOES_CR_TABLE,
    FORGE_POWER_BY_ID,
    FULL_CASTER_SLOTS,
    GENERAL_USE_STARTERS,
    SIZE_HIT_DIE,
    SKILLS_WITH_ABILITY,
    TACTICAL_ROLE_SPECS,
    CrBenchmark,
)

# ---------------------------------------------------------------------------
# Dice Math & CR Helpers
# ---------------------------------------------------------------------------

_DICE_TERM_RE = re.compile(r"(\d+)\s*d\s*(\d+)(?:\s*([+-])\s*(\d+))?", re.IGNORECASE)
_FLAT_INT_RE = re.compile(r"^\s*(\d+)\s*$")
_RANGE_PAIR_RE = re.compile(r"(\d+)\s*/\s*(\d+)")
_REACH_RE = re.compile(r"\breach\s*(\d+)", re.IGNORECASE)
_SINGLE_NUM_RE = re.compile(r"(\d+)")


def get_cr_benchmark(cr: str | None) -> CrBenchmark:
    """Resolve any CR string to its exact Forge of Foes benchmark row (defaults to CR 3)."""
    norm = normalize_cr(cr) or "3"
    if norm in FORGE_OF_FOES_CR_TABLE:
        return FORGE_OF_FOES_CR_TABLE[norm]
    return FORGE_OF_FOES_CR_TABLE["3"]


def step_cr(cr: str, delta: int) -> str:
    """Move `cr` up or down by `delta` steps along `CR_ORDER` (`0`..`30`)."""
    norm = normalize_cr(cr) or "3"
    try:
        idx = CR_ORDER.index(norm)
    except ValueError:
        idx = CR_ORDER.index("3")
    new_idx = max(0, min(len(CR_ORDER) - 1, idx + delta))
    return CR_ORDER[new_idx]


def fmt_signed(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def parse_dice_average(expr: str) -> float:
    """Compute the average value of a 5e dice expression like `'2d8 + 4'` or `'1d6 + 2 plus 2d6'`."""
    if not expr:
        return 0.0
    total = 0.0
    matched = False
    for m in _DICE_TERM_RE.finditer(expr):
        matched = True
        count = int(m.group(1))
        sides = int(m.group(2))
        total += count * (sides + 1) / 2.0
        if m.group(3) and m.group(4):
            mod = int(m.group(4))
            total += mod if m.group(3) == "+" else -mod
    if matched:
        return max(0.0, total)
    m_flat = _FLAT_INT_RE.match(expr)
    if m_flat:
        return float(int(m_flat.group(1)))
    return 0.0


def parse_base_die(expr: str) -> tuple[int, int]:
    """Extract `(count, sides)` from a base weapon damage expression like `'1d8'` or `'2d6'`."""
    m = _DICE_TERM_RE.search(expr or "")
    if not m:
        return (1, 8)
    count = max(1, min(12, int(m.group(1))))
    sides = int(m.group(2))
    if sides not in (4, 6, 8, 10, 12, 20):
        sides = 8
    return (count, sides)


def solve_dice_for_target(target_avg: int, die_sides: int, fixed_mod: int) -> tuple[int, str]:
    """Build a crisp `NdS + mod` expression using `die_sides` whose average lands on `target_avg`."""
    target = max(1, int(target_avg))
    sides = die_sides if die_sides in (4, 6, 8, 10, 12) else 8
    avg_per_die = (sides + 1) / 2.0

    # Keep the modifier realistic (prefer `fixed_mod`, nudging slightly if needed so average matches target cleanly).
    desired_dice = max(1, round((target - fixed_mod) / avg_per_die))
    if desired_dice > 16:
        desired_dice = 16
    dice_avg = desired_dice * avg_per_die
    mod = int(round(target - dice_avg))
    # Clamp negative modifier for clean stat blocks unless target is tiny (CR 0)
    if mod < 0 and desired_dice > 1:
        desired_dice = max(1, desired_dice - 1)
        dice_avg = desired_dice * avg_per_die
        mod = int(round(target - dice_avg))
    if mod < 0 and target <= 2:
        mod = 0

    actual_avg = max(1, int(math.floor(desired_dice * avg_per_die + mod)))
    if mod > 0:
        expr = f"{desired_dice}d{sides} + {mod}"
    elif mod < 0:
        expr = f"{desired_dice}d{sides} - {abs(mod)}"
    else:
        expr = f"{desired_dice}d{sides}"
    return actual_avg, expr


def solve_bonus_dice_for_gap(gap: int, die_sides: int = 6) -> tuple[int, str]:
    """Build a bonus elemental damage expression (`Nd6` or `Nd8`) to bridge `gap` average damage."""
    if gap <= 1:
        return (0, "")
    sides = die_sides if die_sides in (4, 6, 8, 10) else 6
    avg_per_die = (sides + 1) / 2.0
    count = max(1, min(12, round(gap / avg_per_die)))
    avg = int(math.floor(count * avg_per_die))
    return (avg, f"{count}d{sides}")


def compute_hit_dice_formula(target_hp: int, size: str, con_mod: int) -> tuple[int, str]:
    """Synthesize a clean 5e Hit Dice formula (`XdY + Z`) matching `target_hp` for `size` and `con_mod`."""
    hp = max(1, int(target_hp))
    if hp == 1:
        return (1, "1d4 - 1" if con_mod < 0 else "1d4")
    die = SIZE_HIT_DIE.get(size, 8)
    per_hd = max(1.0, (die + 1) / 2.0 + con_mod)
    hd = max(1, round(hp / per_hd))
    # Adjust HD by ±1 if that gets closer to target_hp
    best_hd = hd
    best_err = abs(math.floor(hd * per_hd) - hp)
    for cand in (max(1, hd - 1), hd + 1):
        err = abs(math.floor(cand * per_hd) - hp)
        if err < best_err:
            best_err = err
            best_hd = cand
    bonus = best_hd * con_mod
    actual_hp = max(1, int(math.floor(best_hd * (die + 1) / 2.0 + bonus)))
    if bonus > 0:
        formula = f"{best_hd}d{die} + {bonus}"
    elif bonus < 0:
        formula = f"{best_hd}d{die} - {abs(bonus)}"
    else:
        formula = f"{best_hd}d{die}"
    return (actual_hp, formula)


def compute_spell_slots(caster_level: int, progression: SlotProgression = "full") -> dict[str, int]:
    """Return official 5e spell slot counts (`{'1': 4, '2': 3, ...}`) for a caster level & progression."""
    lvl = max(1, min(20, int(caster_level)))
    if progression == "half":
        eff = max(1, math.ceil(lvl / 2))
    elif progression == "third":
        eff = max(1, math.ceil(lvl / 3))
    else:
        eff = lvl
    return dict(FULL_CASTER_SLOTS.get(eff, FULL_CASTER_SLOTS[1]))


# ---------------------------------------------------------------------------
# Effective Targets, Role Adjustments & Recalculation
# ---------------------------------------------------------------------------


def _cr_tier(cr_float: float) -> int:
    if cr_float <= 4:
        return 1
    if cr_float <= 10:
        return 2
    if cr_float <= 16:
        return 3
    return 4


def effective_role_adjustments(bp: MonsterBlueprint) -> dict[str, int]:
    """Return combined Tactical Role + Applied System Template stat deltas."""
    role = TACTICAL_ROLE_SPECS.get(bp.tactical_role, TACTICAL_ROLE_SPECS["standard"])
    tpl_ac = sum(t.ac_delta for t in bp.applied_templates)
    tpl_hp_pct = sum(t.hp_pct_delta for t in bp.applied_templates)
    return {
        "ac_delta": role.ac_delta + tpl_ac,
        "hp_pct": max(25, role.hp_pct + tpl_hp_pct),
        "atk_delta": role.atk_delta,
        "dmg_pct": role.dmg_pct,
        "dc_delta": role.dc_delta,
        "save_bonus": role.save_bonus,
        "speed_delta": role.speed_delta,
    }


def compute_equipped_armor_ac(bp: MonsterBlueprint) -> int | None:
    """Compute AC from equipped catalog `GlobalArmor` + optional Shield, or `None` if unequipped."""
    if bp.equipped_armor_base_ac is None:
        return None
    dex_mod = bp.ability_mod("dex")
    if bp.equipped_armor_dex_cap is not None:
        dex_add = min(dex_mod, bp.equipped_armor_dex_cap)
    else:
        dex_add = dex_mod
    ac = int(bp.equipped_armor_base_ac) + dex_add
    if bp.has_shield:
        ac += 2
    return max(1, ac)


def effective_attack_bonus(bp: MonsterBlueprint, ability_mode: str = "fof") -> int:
    """Compute the effective attack bonus for `ability_mode` under current CR, role, and dials."""
    bm = get_cr_benchmark(bp.cr)
    adj = effective_role_adjustments(bp)
    if ability_mode == "fof" or bp.auto_scale_attacks:
        return bm.proficient_bonus + adj["atk_delta"] + bp.atk_offset
    key: AbilityKey = ability_mode if ability_mode in ABILITY_KEYS else bp.primary_ability  # type: ignore[assignment]
    return bp.ability_mod(key) + bm.prof_bonus + adj["atk_delta"] + bp.atk_offset


def effective_save_dc(bp: MonsterBlueprint) -> int:
    """Compute the creature's baseline Save DC from Forge of Foes CR table + role + offset."""
    bm = get_cr_benchmark(bp.cr)
    adj = effective_role_adjustments(bp)
    return bm.ac_dc + adj["dc_delta"] + bp.dc_offset


def effective_num_attacks(bp: MonsterBlueprint) -> int:
    """Return the creature's Multiattack count (override if set, else FoF CR table)."""
    if bp.num_attacks_override is not None:
        return max(1, int(bp.num_attacks_override))
    return get_cr_benchmark(bp.cr).attacks


def effective_target_dpr(bp: MonsterBlueprint) -> int:
    """Return target DPR factoring in Forge of Foes CR baseline, role, and damage dial."""
    bm = get_cr_benchmark(bp.cr)
    adj = effective_role_adjustments(bp)
    raw = bm.dpr * (adj["dmg_pct"] / 100.0) * (bp.dmg_dial_pct / 100.0)
    return max(1, int(round(raw)))


def effective_save_bonus(bp: MonsterBlueprint, key: AbilityKey) -> int:
    """Return saving throw bonus for `key` (FoF proficient bonus when auto-scaled, else mod + PB)."""
    if key in bp.custom_save_bonuses:
        return int(bp.custom_save_bonuses[key])
    bm = get_cr_benchmark(bp.cr)
    adj = effective_role_adjustments(bp)
    is_prof = key in bp.proficient_saves
    if is_prof:
        if bp.auto_scale_saves:
            return bm.proficient_bonus + adj["save_bonus"]
        return bp.ability_mod(key) + bm.prof_bonus + adj["save_bonus"]
    return bp.ability_mod(key) + adj["save_bonus"]


def effective_skill_bonus(bp: MonsterBlueprint, skill: str) -> int:
    """Return skill modifier for a proficient or expertise skill."""
    bm = get_cr_benchmark(bp.cr)
    level = bp.skills.get(skill, "prof")
    ab = SKILLS_WITH_ABILITY.get(skill, "wis")
    base = bm.proficient_bonus if (bp.auto_scale_saves and ab == bp.primary_ability) else (bp.ability_mod(ab) + bm.prof_bonus)
    if level == "expertise":
        return base + bm.prof_bonus
    return base


def sync_abilities_to_cr_and_role(bp: MonsterBlueprint, *, recalculate: bool = True) -> MonsterBlueprint:
    """Shape all 6 ability scores to match `bp.tactical_role`'s priority curve and CR benchmark."""
    bm = get_cr_benchmark(bp.cr)
    role = TACTICAL_ROLE_SPECS.get(bp.tactical_role, TACTICAL_ROLE_SPECS["standard"])
    order: list[AbilityKey] = list(role.ability_priority)
    # Keep user's explicit primary ability in slot 0 when it differs from the role default
    if bp.primary_ability in order and bp.primary_ability != order[0]:
        # Defender deliberately puts CON >= STR while keeping STR as primary attack stat
        if not (bp.tactical_role == "defender" and bp.primary_ability == "str"):
            order.remove(bp.primary_ability)
            order.insert(0, bp.primary_ability)

    target_mod = max(1, min(10, bm.proficient_bonus - bm.prof_bonus))
    primary_score = min(30, 10 + target_mod * 2)
    second_score = min(28, max(10, primary_score - 2))
    third_score = min(24, max(10, primary_score - 4))
    fourth_score = 12 if bm.cr_float >= 9 else 10
    fifth_score = 10
    dump_score = 10 if (bp.tactical_role in ("standard", "leader", "controller") and bm.cr_float >= 5) else 8

    curve = (primary_score, second_score, third_score, fourth_score, fifth_score, dump_score)
    for key, val in zip(order, curve):
        bp.set_ability_score(key, val)
    return recalculate_blueprint(bp) if recalculate else bp


def recalculate_blueprint(bp: MonsterBlueprint, *, rescale_abilities: bool = False) -> MonsterBlueprint:
    """Recompute all auto-scaled stats (AC, HP, Hit Dice, Minion/Elite overrides) in-place and return `bp`."""
    bp.cr = normalize_cr(bp.cr) or "3"
    if rescale_abilities and bp.auto_scale_abilities:
        sync_abilities_to_cr_and_role(bp, recalculate=False)
    bm = get_cr_benchmark(bp.cr)
    adj = effective_role_adjustments(bp)

    # 1. Armor Class
    armor_ac = compute_equipped_armor_ac(bp)
    if armor_ac is not None:
        bp.ac = max(1, armor_ac + bp.ac_offset)
        shield_str = ", shield" if bp.has_shield else ""
        bp.ac_source = f"{bp.equipped_armor_name.lower()}{shield_str}" if bp.equipped_armor_name else ("shield" if bp.has_shield else "")
    elif bp.auto_scale_ac:
        base_ac = bm.ac_dc + adj["ac_delta"] + bp.ac_offset
        if bp.monster_role in ("minion_um5", "minion_um5_drone"):
            base_ac = max(10, base_ac - 1)
        bp.ac = max(5, min(30, base_ac))

    # 2. Hit Points & Hit Dice formula
    if bp.auto_scale_hp:
        scaled_hp = max(1, int(round(bm.hp * (adj["hp_pct"] / 100.0) * (bp.hp_dial_pct / 100.0))))
        if bp.monster_role == "minion_1hp":
            bp.hp = 1
            bp.hp_formula = "1-HP Minion"
        elif bp.monster_role == "minion_mcdm":
            cr_int = max(1, int(round(bm.cr_float)))
            bp.hp = 7 + cr_int
            bp.hp_formula = "MCDM Minion"
        elif bp.monster_role in ("minion_um5", "minion_um5_drone"):
            bp.hp = max(1, math.ceil(scaled_hp / 4))
            bp.hp_formula = "UM5 Minion (1/4 HP)"
        elif bp.monster_role == "horde":
            bp.hp = max(1, 8 + int(round(bm.cr_float)) + bp.ability_mod("con"))
            bp.hp_formula = "A5e Horde"
        elif bp.monster_role == "elite":
            target = scaled_hp * 2
            _, formula = compute_hit_dice_formula(target, bp.size, bp.ability_mod("con"))
            bp.hp = target
            bp.hp_formula = formula
        else:
            _, formula = compute_hit_dice_formula(scaled_hp, bp.size, bp.ability_mod("con"))
            bp.hp = scaled_hp
            bp.hp_formula = formula

    # 3. Ensure at least one default attack exists on fresh blueprints
    if not bp.attacks:
        bp.attacks.append(
            MonsterAttack(
                name="Strike",
                kind="melee_weapon",
                ability="fof",
                base_damage_dice="1d8",
                damage_type="slashing",
                scaling_mode="fof_dice",
            )
        )

    return bp


# ---------------------------------------------------------------------------
# Starters, Roles, Type Templates, System Templates, Armor & Weapons
# ---------------------------------------------------------------------------


def build_default_blueprint(starter_key: str = "brute") -> MonsterBlueprint:
    """Create a ready-to-edit `MonsterBlueprint` from one of the 7 Forge of Foes starters."""
    spec = GENERAL_USE_STARTERS.get(starter_key) or GENERAL_USE_STARTERS["brute"]
    scores = spec["scores"]
    atk_spec = spec["attack"]
    bp = MonsterBlueprint(
        name=spec["name"],
        size=spec["size"],
        creature_type=spec["creature_type"],
        cr=spec["cr"],
        tactical_role=spec.get("tactical_role", "standard"),
        primary_ability=spec["primary_ability"],
        str_score=scores["str"],
        dex_score=scores["dex"],
        con_score=scores["con"],
        int_score=scores["int"],
        wis_score=scores["wis"],
        cha_score=scores["cha"],
        ac_source=spec.get("ac_source", "natural armor"),
        proficient_saves=list(spec.get("saves", [])),
        skills=dict(spec.get("skills", {})),
        is_legendary=bool(spec.get("is_legendary", False)),
        attacks=[
            MonsterAttack(
                name=atk_spec["name"],
                kind=atk_spec["kind"],
                ability="fof",
                base_damage_dice=atk_spec["base_damage_dice"],
                damage_type=atk_spec["damage_type"],
                scaling_mode="fof_dice",
            )
        ],
    )
    if bp.is_legendary:
        add_default_legendary_kit(bp)
    return recalculate_blueprint(bp)


def apply_tactical_role(bp: MonsterBlueprint, role_key: TacticalRole) -> MonsterBlueprint:
    """Switch `bp.tactical_role`, reshape role ability scores/saves/speed/stealth, and recalculate."""
    old_role = TACTICAL_ROLE_SPECS.get(bp.tactical_role, TACTICAL_ROLE_SPECS["standard"])
    new_role = TACTICAL_ROLE_SPECS.get(role_key, TACTICAL_ROLE_SPECS["standard"])
    # Undo previous role speed boost and apply new role speed boost cleanly
    bp.speeds.walk = max(5, bp.speeds.walk - old_role.speed_delta + new_role.speed_delta)
    bp.tactical_role = role_key
    bp.primary_ability = new_role.recommended_primary
    if new_role.grant_stealth_expertise:
        bp.skills["Stealth"] = "expertise"
    elif old_role.grant_stealth_expertise and bp.skills.get("Stealth") == "expertise":
        bp.skills.pop("Stealth", None)
    if bp.auto_scale_saves:
        bp.proficient_saves = list(new_role.recommended_saves)
    return recalculate_blueprint(bp, rescale_abilities=True)


def apply_creature_type_template(bp: MonsterBlueprint, creature_type: str) -> MonsterBlueprint:
    """Merge Forge of Foes creature-type senses, languages, defenses, and saves onto `bp`."""
    bp.creature_type = creature_type
    tpl = CREATURE_TYPE_TEMPLATES.get(creature_type)
    if not tpl:
        return bp
    for s_key, s_val in (tpl.get("senses") or {}).items():
        bp.senses[s_key] = max(int(bp.senses.get(s_key, 0)), int(s_val))
    for lang in tpl.get("languages") or []:
        if lang not in bp.languages:
            bp.languages.append(lang)
    if tpl.get("telepathy_ft"):
        bp.telepathy_ft = max(bp.telepathy_ft, int(tpl["telepathy_ft"]))
    for r in tpl.get("resistances") or []:
        if r not in bp.resistances:
            bp.resistances.append(r)
    for im in tpl.get("immunities") or []:
        if im not in bp.immunities:
            bp.immunities.append(im)
    for ci in tpl.get("condition_immunities") or []:
        if ci not in bp.condition_immunities:
            bp.condition_immunities.append(ci)
    if tpl.get("primary_ability"):
        bp.primary_ability = tpl["primary_ability"]
    for sv in tpl.get("saves") or []:
        if sv not in bp.proficient_saves:
            bp.proficient_saves.append(sv)
    return recalculate_blueprint(bp)


def add_forge_power(bp: MonsterBlueprint, power_id: str, *, element: str = "fire") -> MonsterFeature | None:
    """Add a CC-BY Forge of Foes power from `FORGE_POWER_BY_ID` onto `bp`."""
    spec = FORGE_POWER_BY_ID.get(power_id)
    if spec is None:
        return None
    feat = MonsterFeature(
        section=spec.section,
        name=spec.name,
        recharge=spec.recharge,
        text_template=spec.text_template,
        power_id=spec.id,
        source_label=f"Forge of Foes · {spec.theme}",
        is_custom=False,
        element=element,
    )
    bp.features.append(feat)
    return feat


def add_default_legendary_kit(bp: MonsterBlueprint) -> None:
    """Ensure the 3 classic Forge of Foes basic Legendary Actions are present when Legendary is enabled."""
    existing_ids = {f.power_id for f in bp.features if f.section == "legendary_action"}
    for pid in ("leg_quick_movement", "leg_attack", "leg_blast"):
        if pid not in existing_ids:
            add_forge_power(bp, pid)


def clear_legendary_actions(bp: MonsterBlueprint) -> int:
    """Remove all Legendary Action features when Legendary mode is disabled so UI matches output."""
    before = len(bp.features)
    bp.features = [f for f in bp.features if f.section != "legendary_action"]
    return before - len(bp.features)


def add_default_lair_kit(bp: MonsterBlueprint) -> None:
    """Ensure starter Forge of Foes Lair Actions are present when Lair Actions are enabled."""
    existing_ids = {f.power_id for f in bp.features if f.section == "lair_action"}
    for pid in ("lair_elemental_damage", "lair_falling_structure", "lair_telekinetic_grasp"):
        if pid not in existing_ids:
            add_forge_power(bp, pid)


def clear_lair_actions(bp: MonsterBlueprint) -> int:
    """Remove all Lair Action features when Lair Actions are disabled so UI matches output."""
    before = len(bp.features)
    bp.features = [f for f in bp.features if f.section != "lair_action"]
    return before - len(bp.features)


def apply_system_template(bp: MonsterBlueprint, tpl: dict[str, Any]) -> AppliedTemplateRef | None:
    """Apply one of DonjonDocs' 156 seeded 5e/A5e/UM5/GeneFunk templates to `bp`."""
    tid = str(tpl.get("id") or "")
    if not tid or any(t.template_id == tid for t in bp.applied_templates):
        return None
    meta = tpl.get("meta") if isinstance(tpl.get("meta"), dict) else {}
    ac_delta = int(meta.get("ac_delta") or 0)
    hp_mult = float(meta.get("hp_mult") or 1.0)
    hp_pct_delta = int(round((hp_mult - 1.0) * 100)) if hp_mult and hp_mult != 1.0 else 0
    cr_delta = float(meta.get("cr_delta") or 0.0)

    added_res: list[str] = []
    added_imm: list[str] = []
    added_vul: list[str] = []
    added_ci: list[str] = []
    for key, dest, tracker in (
        ("resistances", bp.resistances, added_res),
        ("immunities", bp.immunities, added_imm),
        ("vulnerabilities", bp.vulnerabilities, added_vul),
        ("condition_immunities", bp.condition_immunities, added_ci),
    ):
        raw_val = meta.get(key)
        vals = raw_val if isinstance(raw_val, list) else ([s.strip() for s in str(raw_val).split(",") if s.strip()] if raw_val else [])
        for v in vals:
            if v and v not in dest:
                dest.append(v)
                tracker.append(v)

    added_fids: list[str] = []
    summary = str(tpl.get("summary") or meta.get("summary") or "").strip()
    stat_md = str(tpl.get("stat_block_md") or "").strip()
    # Extract clean bullet/trait lines from the template's markdown or summary
    body_text = summary
    if stat_md and not body_text:
        clean_lines = [re.sub(r"^\s*>?\s*", "", ln).strip() for ln in stat_md.splitlines() if ln.strip() and not ln.strip().startswith(("#", "___", "> ___", "> ##"))]
        body_text = " ".join(clean_lines)[:600]
    if body_text:
        feat = MonsterFeature(
            section="trait",
            name=f"{tpl.get('name', 'Template')} Template",
            text_template=body_text,
            source_label=str(tpl.get("source_system") or "System Template"),
            is_custom=False,
        )
        bp.features.append(feat)
        added_fids.append(feat.id)

    prev_role = bp.monster_role
    tpl_name_low = str(tpl.get("name") or "").lower()
    tpl_body_low = (summary + " " + stat_md).lower()
    new_role = None
    if "drone" in tpl_name_low and ("minion" in tpl_body_low or "4 instead of 3" in tpl_body_low):
        new_role = "minion_um5_drone"
    elif "minion" in tpl_name_low:
        new_role = "minion_um5" if "ultramodern" in str(tpl.get("source_system") or "").lower() else "minion_1hp"
    elif tpl_name_low.startswith("elite"):
        new_role = "elite"
    elif tpl_name_low.startswith("horde"):
        new_role = "horde"

    ref = AppliedTemplateRef(
        template_id=tid,
        name=str(tpl.get("name") or "Template"),
        source_system=str(tpl.get("source_system") or ""),
        cr_delta=cr_delta,
        ac_delta=ac_delta,
        hp_pct_delta=hp_pct_delta,
        added_resistances=added_res,
        added_immunities=added_imm,
        added_vulnerabilities=added_vul,
        added_condition_immunities=added_ci,
        added_feature_ids=added_fids,
        previous_monster_role=prev_role if new_role else None,
    )
    bp.applied_templates.append(ref)
    if new_role:
        bp.monster_role = new_role  # type: ignore[assignment]
    if cr_delta >= 1.0:
        bp.cr = step_cr(bp.cr, int(round(cr_delta)))
    recalculate_blueprint(bp)
    return ref


def remove_system_template(bp: MonsterBlueprint, template_id: str) -> bool:
    """Undo a previously applied System Monster Template cleanly."""
    idx = next((i for i, t in enumerate(bp.applied_templates) if t.template_id == template_id), None)
    if idx is None:
        return False
    ref = bp.applied_templates.pop(idx)
    for item in ref.added_resistances:
        if item in bp.resistances:
            bp.resistances.remove(item)
    for item in ref.added_immunities:
        if item in bp.immunities:
            bp.immunities.remove(item)
    for item in ref.added_vulnerabilities:
        if item in bp.vulnerabilities:
            bp.vulnerabilities.remove(item)
    for item in ref.added_condition_immunities:
        if item in bp.condition_immunities:
            bp.condition_immunities.remove(item)
    fids = set(ref.added_feature_ids)
    if fids:
        bp.features = [f for f in bp.features if f.id not in fids]
    if ref.previous_monster_role is not None:
        bp.monster_role = ref.previous_monster_role
    if ref.cr_delta >= 1.0:
        bp.cr = step_cr(bp.cr, -int(round(ref.cr_delta)))
    recalculate_blueprint(bp)
    return True


def equip_catalog_armor(bp: MonsterBlueprint, armor: dict[str, Any]) -> MonsterBlueprint:
    """Equip a `GlobalArmor` row (or toggle Shield) onto `bp` and recompute AC."""
    is_shield = bool(armor.get("is_shield")) or "shield" in str(armor.get("type") or "").lower()
    if is_shield:
        bp.has_shield = True
        return recalculate_blueprint(bp)
    base_ac = armor.get("base_ac")
    if base_ac is None:
        m = _SINGLE_NUM_RE.search(str(armor.get("armor_class") or ""))
        base_ac = int(m.group(1)) if m else 12
    dex_cap = armor.get("dex_cap")
    if dex_cap is None:
        a_type = str(armor.get("type") or "").lower()
        if "heavy" in a_type:
            dex_cap = 0
        elif "medium" in a_type:
            dex_cap = 2
        else:
            dex_cap = None
    bp.equipped_armor_name = str(armor.get("name") or "Armor")
    bp.equipped_armor_base_ac = int(base_ac)
    bp.equipped_armor_dex_cap = dex_cap
    return recalculate_blueprint(bp)


def clear_equipped_armor(bp: MonsterBlueprint) -> MonsterBlueprint:
    """Remove catalog armor and return AC to Forge of Foes natural armor scaling."""
    bp.equipped_armor_name = ""
    bp.equipped_armor_base_ac = None
    bp.equipped_armor_dex_cap = None
    bp.has_shield = False
    bp.ac_source = "natural armor"
    return recalculate_blueprint(bp)


def weapon_row_to_attack(
    weapon: dict[str, Any],
    bp: MonsterBlueprint,
    *,
    scaling_mode: WeaponScalingMode = "fof_dice",
) -> MonsterAttack:
    """Convert a `GlobalWeapon` dict into a `MonsterAttack` with smart Melee/Ranged/Reach/Finesse inference."""
    name = str(weapon.get("name") or "Weapon").strip()
    wtype = str(weapon.get("type") or "").lower()
    notes = str(weapon.get("notes") or "").strip()
    notes_low = notes.lower()
    rng_str = str(weapon.get("range") or "").strip()
    dmg_raw = str(weapon.get("damage") or "1d8").strip()
    dmg_type = str(weapon.get("damage_type") or "slashing").strip().lower() or "slashing"
    # Normalize multi-word or capitalized damage types cleanly
    dmg_type = dmg_type.split()[0].strip(".,;") if dmg_type else "slashing"

    is_ranged = any(tok in wtype for tok in ("ranged", "firearm", "pistol", "rifle", "shotgun", "heavy", "energy", "blaster", "bow", "crossbow"))
    is_thrown = "thrown" in notes_low
    is_finesse = "finesse" in notes_low
    has_reach = "reach" in notes_low

    if is_ranged and not is_thrown:
        kind: AttackKind = "ranged_weapon"
    elif is_thrown:
        kind = "melee_or_ranged"
    else:
        kind = "melee_weapon"

    # Extract range (normal/long) from `range` field or `thrown (20/60)` in `notes`
    range_normal, range_long = (80, 320) if is_ranged else (20, 60)
    m_rng = _RANGE_PAIR_RE.search(rng_str) or _RANGE_PAIR_RE.search(notes)
    if m_rng:
        range_normal = int(m_rng.group(1))
        range_long = int(m_rng.group(2))
    else:
        m_single = _SINGLE_NUM_RE.search(rng_str)
        if m_single and int(m_single.group(1)) >= 10:
            range_normal = int(m_single.group(1))
            range_long = range_normal * 3

    reach_ft = 10 if has_reach else 5
    m_reach = _REACH_RE.search(notes)
    if m_reach:
        reach_ft = int(m_reach.group(1))

    # Extract clean base dice (e.g. "1d8" from "1d8 slashing" or "2d6")
    cnt, sides = parse_base_die(dmg_raw)
    base_dice = f"{cnt}d{sides}"

    ability_mode: Any = "fof" if scaling_mode != "raw_weapon" else ("dex" if (is_ranged or is_finesse) else "str")

    return MonsterAttack(
        name=name,
        kind=kind,
        ability=ability_mode,
        catalog_weapon_name=name,
        catalog_system=str(weapon.get("source") or ""),
        base_damage_dice=base_dice,
        damage_type=dmg_type,
        reach_ft=reach_ft,
        range_normal=range_normal,
        range_long=range_long,
        properties_note=notes[:140],
        scaling_mode=scaling_mode,
        bonus_damage_type="fire",
        include_in_multiattack=True,
    )


# ---------------------------------------------------------------------------
# Attack & Save Action Resolution
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResolvedAttack:
    to_hit: int
    avg_damage: int
    base_avg: int
    base_expr: str
    bonus_avg: int
    bonus_expr: str
    bonus_type: str
    markdown_line: str


def resolve_attack_stats(atk: MonsterAttack, bp: MonsterBlueprint) -> ResolvedAttack:
    """Resolve an attack's exact To-Hit, damage dice, average damage, and formatted 5e Markdown text."""
    bm = get_cr_benchmark(bp.cr)
    num_attacks = effective_num_attacks(bp)
    target_dpr = effective_target_dpr(bp)
    target_per_hit = max(1, int(round(target_dpr / max(1, num_attacks))))

    # Ability modifier for raw/base weapon math
    if atk.ability in ABILITY_KEYS:
        ab_key: AbilityKey = atk.ability  # type: ignore[assignment]
        ab_mod = bp.ability_mod(ab_key)
    else:
        ab_mod = max(1, bm.proficient_bonus - bm.prof_bonus)

    # To-Hit
    if atk.scaling_mode == "custom" and atk.custom_to_hit is not None:
        to_hit = int(atk.custom_to_hit)
    elif atk.scaling_mode == "raw_weapon":
        adj = effective_role_adjustments(bp)
        to_hit = ab_mod + bm.prof_bonus + adj["atk_delta"] + bp.atk_offset
    else:
        to_hit = effective_attack_bonus(bp, atk.ability)

    # Damage computation by scaling mode
    cnt, sides = parse_base_die(atk.base_damage_dice)
    bonus_avg = 0
    bonus_expr = ""
    bonus_type = (atk.bonus_damage_type or "fire").strip().lower()

    if atk.scaling_mode == "custom" and atk.custom_damage_expr.strip():
        base_expr = atk.custom_damage_expr.strip()
        base_avg = max(1, int(math.floor(parse_dice_average(base_expr))))
        if atk.bonus_damage_dice.strip():
            bonus_expr = atk.bonus_damage_dice.strip()
            bonus_avg = max(0, int(math.floor(parse_dice_average(bonus_expr))))
    elif atk.scaling_mode == "raw_weapon":
        raw_mod = ab_mod
        base_avg = max(1, int(math.floor(cnt * (sides + 1) / 2.0 + raw_mod)))
        if raw_mod > 0:
            base_expr = f"{cnt}d{sides} + {raw_mod}"
        elif raw_mod < 0:
            base_expr = f"{cnt}d{sides} - {abs(raw_mod)}"
        else:
            base_expr = f"{cnt}d{sides}"
        if atk.bonus_damage_dice.strip():
            bonus_expr = atk.bonus_damage_dice.strip()
            bonus_avg = max(0, int(math.floor(parse_dice_average(bonus_expr))))
    elif atk.scaling_mode == "fof_bonus_elemental":
        # Keep authentic base weapon dice + mod, bridge remaining CR gap with bonus elemental dice!
        base_avg = max(1, int(math.floor(cnt * (sides + 1) / 2.0 + ab_mod)))
        if ab_mod > 0:
            base_expr = f"{cnt}d{sides} + {ab_mod}"
        elif ab_mod < 0:
            base_expr = f"{cnt}d{sides} - {abs(ab_mod)}"
        else:
            base_expr = f"{cnt}d{sides}"
        if atk.bonus_damage_dice.strip():
            bonus_expr = atk.bonus_damage_dice.strip()
            bonus_avg = max(0, int(math.floor(parse_dice_average(bonus_expr))))
        else:
            gap = target_per_hit - base_avg
            if gap >= 2:
                bonus_avg, bonus_expr = solve_bonus_dice_for_gap(gap, die_sides=6)
    else:
        # `fof_dice`: preserve weapon die size, scale die count & mod to match FoF per-hit target
        base_avg, base_expr = solve_dice_for_target(target_per_hit, sides, ab_mod)
        if atk.bonus_damage_dice.strip():
            bonus_expr = atk.bonus_damage_dice.strip()
            bonus_avg = max(0, int(math.floor(parse_dice_average(bonus_expr))))

    total_avg = base_avg + bonus_avg

    # Build canonical 5e attack type & reach/range clause
    kind_labels = {
        "melee_weapon": "Melee Weapon Attack",
        "ranged_weapon": "Ranged Weapon Attack",
        "melee_or_ranged": "Melee or Ranged Weapon Attack",
        "melee_spell": "Melee Spell Attack",
        "ranged_spell": "Ranged Spell Attack",
    }
    kind_txt = kind_labels.get(atk.kind, "Melee Weapon Attack")
    if atk.kind in ("melee_weapon", "melee_spell"):
        reach_txt = f"reach {atk.reach_ft} ft."
    elif atk.kind in ("ranged_weapon", "ranged_spell"):
        if atk.kind == "ranged_spell" or atk.range_long <= atk.range_normal:
            reach_txt = f"range {atk.range_normal} ft."
        else:
            reach_txt = f"range {atk.range_normal}/{atk.range_long} ft."
    else:
        rng_part = f"range {atk.range_normal}/{atk.range_long} ft." if atk.range_long > atk.range_normal else f"range {atk.range_normal} ft."
        reach_txt = f"reach {atk.reach_ft} ft. or {rng_part}"

    hit_txt = f"{base_avg} ({base_expr}) {atk.damage_type} damage"
    if bonus_avg > 0 and bonus_expr:
        hit_txt += f" plus {bonus_avg} ({bonus_expr}) {bonus_type} damage"
    hit_txt += "."
    if atk.extra_effect.strip():
        extra = atk.extra_effect.strip()
        if not extra.endswith("."):
            extra += "."
        hit_txt += f" {extra}"

    md_line = f"***{atk.name}.*** *{kind_txt}:* {fmt_signed(to_hit)} to hit, {reach_txt}, one target. *Hit:* {hit_txt}"
    return ResolvedAttack(
        to_hit=to_hit,
        avg_damage=total_avg,
        base_avg=base_avg,
        base_expr=base_expr,
        bonus_avg=bonus_avg,
        bonus_expr=bonus_expr,
        bonus_type=bonus_type,
        markdown_line=md_line,
    )


def resolve_save_action_text(spec: SaveActionSpec, bp: MonsterBlueprint) -> str:
    """Render a structured Save / AoE special action (Breath Weapon, Gaze, Explosion) with live CR math."""
    bm = get_cr_benchmark(bp.cr)
    dc = effective_save_dc(bp) + spec.dc_offset
    save_name = ABILITY_LABELS.get(spec.save_ability, "Dexterity")
    cr_int = max(1, int(round(bm.cr_float)))
    target_dpr = effective_target_dpr(bp)

    if spec.damage_scaling == "custom" and spec.custom_damage_expr.strip():
        dmg_expr = spec.custom_damage_expr.strip()
        dmg_avg = max(1, int(math.floor(parse_dice_average(dmg_expr))))
    elif spec.damage_scaling == "single_full_dpr":
        dmg_avg, dmg_expr = solve_dice_for_target(target_dpr, 8, 0)
    elif spec.damage_scaling == "4x_cr":
        dmg_avg, dmg_expr = solve_dice_for_target(max(4, 4 * cr_int), 6, 0)
    else:
        # Forge of Foes AoE rule: half DPR per target (assuming 2 targets)
        dmg_avg, dmg_expr = solve_dice_for_target(max(3, int(round(target_dpr / 2.0))), 6, 0)

    if spec.area_shape == "cone":
        area_txt = f"in a {spec.area_size_ft}-foot cone"
        subject = "Each creature in that area"
    elif spec.area_shape == "line":
        area_txt = f"in a {spec.area_size_ft}-foot line that is {spec.line_width_ft} feet wide"
        subject = "Each creature in that line"
    elif spec.area_shape == "sphere":
        area_txt = f"at a point it can see within {spec.range_ft} feet in a {spec.area_size_ft}-foot-radius sphere"
        subject = "Each creature in that area"
    elif spec.area_shape == "cube":
        area_txt = f"in a {spec.area_size_ft}-foot cube within {spec.range_ft} feet"
        subject = "Each creature in that area"
    elif spec.area_shape == "emanation":
        area_txt = f"within {spec.area_size_ft} feet of itself"
        subject = "Each creature in that area"
    else:
        area_txt = f"targeting one creature it can see within {spec.range_ft} feet"
        subject = "The target"

    creature_ref = f"the {bp.name.lower()}" if bp.name.strip() else "this creature"
    clause = f"{creature_ref.capitalize()} unleashes a wave of {spec.damage_type} energy {area_txt}. {subject} must make a DC {dc} {save_name} saving throw"
    if spec.half_on_success:
        clause += f", taking {dmg_avg} ({dmg_expr}) {spec.damage_type} damage on a failed save, or half as much damage on a successful one."
    else:
        clause += f" or take {dmg_avg} ({dmg_expr}) {spec.damage_type} damage."

    if spec.rider_condition.strip():
        cond = spec.rider_condition.strip().lower()
        dur = spec.rider_duration.strip() or "until the end of its next turn"
        clause += f" On a failed save, a creature is also {cond} {dur}."
    return clause


def resolve_power_text(template: str, bp: MonsterBlueprint, *, element: str = "fire") -> str:
    """Substitute Forge of Foes CR formula tokens inside a power or custom feature template."""
    if not template:
        return ""
    bm = get_cr_benchmark(bp.cr)
    cr_f = bm.cr_float
    cr_int = max(1, int(math.floor(cr_f)))
    half_cr = max(1, int(math.floor(cr_f / 2.0)))
    dc_adj = effective_role_adjustments(bp)["dc_delta"] + bp.dc_offset
    target_dpr = effective_target_dpr(bp)

    cname_low = (bp.name or "").strip().lower()
    the_name = f"the {cname_low}" if cname_low else "this creature"
    The_name = the_name[0].upper() + the_name[1:]
    if cname_low:
        if cname_low.endswith(("s", "x", "z", "ch", "sh")):
            names_low = f"{cname_low}es"
        elif cname_low.endswith("y") and len(cname_low) >= 2 and cname_low[-2] not in "aeiou":
            names_low = f"{cname_low[:-1]}ies"
        else:
            names_low = f"{cname_low}s"
    else:
        names_low = "these creatures"
    Names_cap = names_low[0].upper() + names_low[1:]

    tokens = {
        "name": cname_low or "creature",
        "the_name": the_name,
        "The_name": The_name,
        "names": names_low,
        "Names": Names_cap,
        "cr": str(cr_int),
        "half_cr": str(half_cr),
        "2cr": str(max(1, int(round(2 * cr_f)))),
        "3cr": str(max(1, int(round(3 * cr_f)))),
        "4cr": str(max(1, int(round(4 * cr_f)))),
        "2_plus_cr": str(max(1, 2 + int(math.floor(cr_f)))),
        "4_plus_cr": str(max(1, 4 + int(math.floor(cr_f)))),
        "5_plus_cr": str(max(1, 5 + int(math.floor(cr_f)))),
        "5_plus_half_cr": str(max(1, 5 + int(math.floor(cr_f / 2.0)))),
        "aura_dmg": "10" if cr_f >= 12 else "5",
        "dpr": str(target_dpr),
        "aoe_dmg": str(max(1, int(round(target_dpr / 2.0)))),
        "ac_dc": str(effective_save_dc(bp)),
        "dc_9": str(9 + int(math.floor(cr_f / 2.0)) + dc_adj),
        "dc_10": str(10 + int(math.floor(cr_f / 2.0)) + dc_adj),
        "dc_11": str(11 + int(math.floor(cr_f / 2.0)) + dc_adj),
        "dc_12": str(12 + int(math.floor(cr_f / 2.0)) + dc_adj),
        "dc_13": str(13 + int(math.floor(cr_f / 2.0)) + dc_adj),
        "element": (element or "fire").strip().lower(),
    }
    out = template
    for k, v in tokens.items():
        out = out.replace("{" + k + "}", v)
    return out


def apply_caster_starter_pack(bp: MonsterBlueprint, pack_key: str) -> MonsterBlueprint:
    """Populate `bp.spellcasting` from a CR-tiered SRD caster preset."""
    pack = CASTER_STARTER_PACKS.get(pack_key)
    if not pack:
        return bp
    bm = get_cr_benchmark(bp.cr)
    tier = _cr_tier(bm.cr_float)
    tier_spells = pack["tiers"].get(tier, pack["tiers"][1])
    sc = bp.spellcasting
    sc.enabled = True
    sc.ability = pack["ability"]
    sc.caster_class = pack["caster_class"]
    sc.caster_level = max(1, min(20, int(round(max(1.0, bm.cr_float * 1.3)))))
    sc.at_will = list(tier_spells.get("at_will", []))
    sc.per_day_3 = list(tier_spells.get("per_day_3", []))
    sc.per_day_2 = list(tier_spells.get("per_day_2", []))
    sc.per_day_1 = list(tier_spells.get("per_day_1", []))
    if sc.mode == "slots":
        sc.slot_counts = compute_spell_slots(sc.caster_level, sc.slot_progression)
        sc.cantrips = list(sc.at_will)
        # Distribute innate spells across slot levels cleanly as a starter
        sc.slot_spells = {"1": list(sc.per_day_3[:2]), "2": list(sc.per_day_3[2:] + sc.per_day_2[:1]), "3": list(sc.per_day_2[1:] + sc.per_day_1[:1]), "4": list(sc.per_day_1[1:])}
        sc.slot_spells = {k: v for k, v in sc.slot_spells.items() if v}
    return bp


# ---------------------------------------------------------------------------
# Live Forge of Foes CR Balance Budget Evaluator
# ---------------------------------------------------------------------------


def _classify_delta(delta: int, tol: int, extreme: int) -> Any:
    if delta > extreme:
        return "extreme_high"
    if delta > tol:
        return "high"
    if delta < -extreme:
        return "extreme_low"
    if delta < -tol:
        return "low"
    return "on_target"


def _interpolated_cr_index(value: float, attr: str) -> float:
    """Linearly interpolate a metric value (e.g. HP or DPR) onto CR_ORDER index space."""
    rows = FORGE_OF_FOES_CR_ROWS
    if value <= getattr(rows[0], attr):
        return 0.0
    if value >= getattr(rows[-1], attr):
        return float(len(rows) - 1)
    for idx in range(len(rows) - 1):
        v0 = getattr(rows[idx], attr)
        v1 = getattr(rows[idx + 1], attr)
        if v0 <= value <= v1:
            return idx + (0.0 if v1 == v0 else (value - v0) / (v1 - v0))
    return 0.0


def _index_to_cr_str(idx: float) -> str:
    clamped = max(0, min(len(CR_ORDER) - 1, int(idx + 0.5)))
    return CR_ORDER[clamped]


def evaluate_monster_budget(bp: MonsterBlueprint) -> ForgeBudgetReport:
    """Compare live monster AC, HP, Attack Bonus, Save DC, and Actual DPR against Forge of Foes CR targets."""
    bm = get_cr_benchmark(bp.cr)
    num_attacks = effective_num_attacks(bp)

    # Resolve all attacks to estimate actual DPR & highest attack bonus
    resolved = [resolve_attack_stats(a, bp) for a in bp.attacks]
    multi_pool = [r for a, r in zip(bp.attacks, resolved) if a.include_in_multiattack] or resolved
    if multi_pool:
        best_hit = max(r.to_hit for r in resolved)
        # Average per-attack damage across multiattack-eligible attacks * num_attacks
        avg_per_attack = sum(r.avg_damage for r in multi_pool) / len(multi_pool)
        actual_dpr = int(round(avg_per_attack * num_attacks))
    else:
        best_hit = effective_attack_bonus(bp)
        actual_dpr = 0

    # Add modest aura/damaging-weapon contribution if present
    for feat in bp.features:
        if feat.power_id in ("damaging_aura", "damaging_weapon", "elemental_aura"):
            actual_dpr += max(1, int(round(bm.cr_float)))

    actual_dc = effective_save_dc(bp)
    if bp.spellcasting.enabled and bp.spellcasting.dc_mode == "custom" and bp.spellcasting.dc_override:
        actual_dc = bp.spellcasting.dc_override

    ac_delta = bp.ac - bm.ac_dc
    hp_delta = bp.hp - bm.hp
    atk_delta = best_hit - bm.proficient_bonus
    dc_delta = actual_dc - bm.ac_dc
    dpr_delta = actual_dpr - bm.dpr

    hp_tol = max(3, int(round(bm.hp * 0.25)))
    hp_ext = max(6, int(round(bm.hp * 0.50)))
    dpr_tol = max(2, int(round(bm.dpr * 0.22)))
    dpr_ext = max(5, int(round(bm.dpr * 0.45)))

    ac_m = BudgetMetric(
        label="AC",
        actual=bp.ac,
        target=bm.ac_dc,
        delta=ac_delta,
        status=_classify_delta(ac_delta, 1, 3),
        tooltip=f"Actual AC {bp.ac} vs Forge of Foes CR {bm.cr} target {bm.ac_dc} ({fmt_signed(ac_delta)})",
    )
    hp_m = BudgetMetric(
        label="HP",
        actual=bp.hp,
        target=bm.hp,
        target_low=bm.hp_low,
        target_high=bm.hp_high,
        delta=hp_delta,
        status=_classify_delta(hp_delta, hp_tol, hp_ext),
        tooltip=f"Actual HP {bp.hp} vs FoF CR {bm.cr} target {bm.hp} (range {bm.hp_low}–{bm.hp_high})",
    )
    atk_m = BudgetMetric(
        label="Attack",
        actual=best_hit,
        target=bm.proficient_bonus,
        delta=atk_delta,
        status=_classify_delta(atk_delta, 1, 3),
        tooltip=f"Attack {fmt_signed(best_hit)} vs FoF CR {bm.cr} target {fmt_signed(bm.proficient_bonus)}",
    )
    dc_m = BudgetMetric(
        label="Save DC",
        actual=actual_dc,
        target=bm.ac_dc,
        delta=dc_delta,
        status=_classify_delta(dc_delta, 1, 3),
        tooltip=f"Save DC {actual_dc} vs FoF CR {bm.cr} target {bm.ac_dc}",
    )
    dpr_m = BudgetMetric(
        label="Est. DPR",
        actual=actual_dpr,
        target=bm.dpr,
        delta=dpr_delta,
        status=_classify_delta(dpr_delta, dpr_tol, dpr_ext),
        tooltip=f"Est. {actual_dpr} dmg/round ({num_attacks} atk) vs FoF CR {bm.cr} target {bm.dpr} DPR",
    )

    # Effective FoF CR estimate in CR_ORDER step space (50% defense [HP+AC], 50% offense [DPR+Atk])
    hp_idx = _interpolated_cr_index(bp.hp, "hp")
    dpr_idx = _interpolated_cr_index(actual_dpr, "dpr")
    def_idx = max(0.0, hp_idx + ac_delta * 0.5)
    off_idx = max(0.0, dpr_idx + atk_delta * 0.5)
    combined_idx = (def_idx + off_idx) / 2.0
    eff_cr_str = _index_to_cr_str(combined_idx)

    target_idx = CR_ORDER.index(bm.cr) if bm.cr in CR_ORDER else 4
    cr_drift = combined_idx - target_idx

    all_metrics = (ac_m, hp_m, atk_m, dc_m, dpr_m)
    extreme_metrics = [m for m in all_metrics if m.status in ("extreme_high", "extreme_low")]
    off_metrics = [m for m in all_metrics if m.status != "on_target"]

    notes: list[str] = []
    if bp.monster_role != "standard":
        summary_tag = f"Role: {bp.monster_role.replace('_', ' ').title()}"
        summary_color = "amber"
    elif not off_metrics:
        summary_tag = "On Target"
        summary_color = "green"
    elif extreme_metrics:
        if abs(cr_drift) >= 0.75 and eff_cr_str != bm.cr:
            direction = "above" if cr_drift > 0 else "below"
            summary_tag = f"Tunes like CR {eff_cr_str}"
            notes.append(f"Combined defense & offense tune {direction} target CR {bm.cr} (closer to CR {eff_cr_str}).")
        else:
            names = ", ".join(m.label for m in extreme_metrics)
            summary_tag = "Off Target"
            notes.append(f"{names} {'are' if len(extreme_metrics) > 1 else 'is'} far outside CR {bm.cr} guidelines.")
        summary_color = "red"
    elif hp_m.status in ("low", "extreme_low") and dpr_m.status in ("high", "extreme_high") and abs(cr_drift) < 2.5:
        summary_tag = "Glass Cannon"
        summary_color = "amber"
        notes.append("Low HP paired with high damage — hits hard and drops fast.")
    elif hp_m.status in ("high", "extreme_high") and ac_m.status in ("high", "extreme_high") and abs(cr_drift) < 2.5:
        summary_tag = "Juggernaut"
        summary_color = "amber"
        notes.append("High AC & HP — watch for sloggy combats if DPR is also low.")
    elif abs(cr_drift) >= 1.5 and eff_cr_str != bm.cr:
        direction = "above" if cr_drift > 0 else "below"
        summary_tag = f"Tunes like CR {eff_cr_str}"
        summary_color = "red"
        notes.append(f"Combined defense & offense tune {direction} target CR {bm.cr} (closer to CR {eff_cr_str}).")
    elif abs(cr_drift) >= 1.0 and len(off_metrics) >= 2 and eff_cr_str != bm.cr:
        direction = "above" if cr_drift > 0 else "below"
        summary_tag = f"Tunes like CR {eff_cr_str}"
        summary_color = "red"
        notes.append(f"Stats drift {direction} target CR {bm.cr} (closer to CR {eff_cr_str}).")
    else:
        summary_tag = "On Target"
        summary_color = "green"

    if bp.is_legendary:
        notes.append(f"Legendary ({bp.legendary_resistances} Resistance, {bp.legendary_actions_count} Legendary Actions).")

    return ForgeBudgetReport(
        target_cr=bm.cr,
        effective_cr=eff_cr_str,
        equiv_char_level=bm.equiv_char_level,
        xp=bm.xp,
        prof_bonus=bm.prof_bonus,
        fof_proficient_bonus=bm.proficient_bonus,
        ac=ac_m,
        hp=hp_m,
        attack_bonus=atk_m,
        save_dc=dc_m,
        dpr=dpr_m,
        summary_tag=summary_tag,
        summary_color=summary_color,
        notes=notes,
        extra_meta={"example_monsters": bm.example_monsters},
    )


def evaluate_power_budget(bp: MonsterBlueprint) -> dict[str, Any]:
    """Evaluate active trait/power count against Forge of Foes 'How Many Powers?' guidelines.

    Counts core combat features (`trait`, `action`, `bonus_action`, `reaction`) separately
    from Legendary and Lair actions so enabling boss kits does not falsely flag overload.
    """
    core_powers = [f for f in bp.features if f.section in ("trait", "action", "bonus_action", "reaction")]
    legendary_count = sum(1 for f in bp.features if f.section == "legendary_action")
    lair_count = sum(1 for f in bp.features if f.section == "lair_action")
    action_options = len(bp.attacks) + sum(
        1 for f in core_powers if f.section in ("action", "bonus_action", "reaction")
    )
    if bp.spellcasting.enabled:
        action_options += 1
    count = len(core_powers)

    if bp.monster_role.startswith("minion") or bp.monster_role == "horde":
        tier = "Minion / Horde"
        min_rec, max_rec, max_actions = 0, 1, 2
        rec_range = "0–1"
        base_tip = "Minions drop quickly — keep them to 0–1 simple passive or triggered trait so groups stay fast to run."
    elif bp.is_legendary or bp.monster_role == "elite":
        tier = "Boss / Elite"
        min_rec, max_rec, max_actions = 2, 3, 5
        rec_range = "2–3"
        base_tip = (
            "Bosses and focal foes shine with 2–3 signature core powers (plus Legendary/Lair actions, counted separately) "
            "so their theme stands out across a 3–5 round fight."
        )
    else:
        tier = "Standard"
        min_rec, max_rec, max_actions = 1, 2, 4
        rec_range = "1–2"
        base_tip = (
            "Most foes last 2–5 rounds. Forge of Foes recommends 1 signature core power (up to 2, and ≤ 3–4 total "
            "combat action options) so tactics stay sharp and memorable."
        )

    if count == 0 and min_rec > 0:
        status = "light"
        color = "cyan-3"
        badge = f"Rec: {rec_range} core powers"
    elif count <= max_rec:
        status = "good"
        color = "green-4"
        badge = f"Rec: {rec_range} core powers"
    elif count == max_rec + 1:
        status = "busy"
        color = "amber-4"
        badge = f"Busy: {count} core (rec {rec_range})"
    else:
        status = "heavy"
        color = "red-4"
        badge = f"Heavy: {count} core (rec {rec_range})"

    if legendary_count or lair_count:
        parts = [f"{count} core"]
        if legendary_count:
            parts.append(f"{legendary_count} leg")
        if lair_count:
            parts.append(f"{lair_count} lair")
        header_summary = " · ".join(parts)
    else:
        header_summary = str(count)

    action_note = (
        f" Combat action options: {action_options} (rec ≤ {max_actions})."
        if action_options > max_actions
        else ""
    )
    return {
        "tier": tier,
        "count": count,
        "legendary_count": legendary_count,
        "lair_count": lair_count,
        "header_summary": header_summary,
        "total_features": len(bp.features),
        "action_options": action_options,
        "min_rec": min_rec,
        "max_rec": max_rec,
        "max_actions": max_actions,
        "rec_range": rec_range,
        "status": status,
        "color": color,
        "badge": badge,
        "tooltip": f"{tier} ({rec_range} core powers): {base_tip}{action_note}",
    }


_ELEMENTAL_DAMAGE_SET: frozenset[str] = frozenset(e.lower() for e in ELEMENTAL_DAMAGE_TYPES)


def detect_searched_element(query: str) -> str | None:
    """Return the first elemental damage type mentioned in a power search query (e.g. 'fire damage' -> 'fire')."""
    for tok in re.findall(r"[a-z]+", (query or "").lower()):
        if tok in _ELEMENTAL_DAMAGE_SET:
            return tok
    return None


def matches_fof_power_query(power: Any, query: str, current_element: str = "fire") -> bool:
    """Tokenized full-text match against a Forge of Foes power, resolving `{element}` dynamically.

    If the user searches for any elemental damage type (e.g. 'fire', 'fire damage', 'cold breath'),
    parameterized `{element}` powers match because they can be assigned that element.
    """
    tokens = [t for t in (query or "").strip().lower().split() if t]
    if not tokens:
        return True
    searched_el = detect_searched_element(query)
    eff_el = searched_el or (current_element or "fire").lower()
    tmpl = (power.text_template or "").lower()
    if "{element}" in tmpl:
        tmpl = tmpl.replace("{element}", eff_el)
    hay = f"{power.name} {power.theme} {power.category} {tmpl}".lower()
    return all(tok in hay for tok in tokens)


def matches_bestiary_ability_query(ability: Any, query: str) -> bool:
    """Tokenized full-text match against a Bestiary Ability (name, description, source monster, type, book)."""
    tokens = [t for t in (query or "").strip().lower().split() if t]
    if not tokens:
        return True
    hay = (
        f"{ability.name} {ability.description} {ability.source_monster} "
        f"{ability.creature_type} {ability.source_book}"
    ).lower()
    return all(tok in hay for tok in tokens)


def has_custom_dials(bp: MonsterBlueprint) -> bool:
    """Return True if any Difficulty Dial or stat offset deviates from neutral baseline."""
    return (
        bp.hp_dial_pct != 100
        or bp.dmg_dial_pct != 100
        or bp.ac_offset != 0
        or bp.atk_offset != 0
        or bp.dc_offset != 0
        or bp.num_attacks_override is not None
    )


def reset_difficulty_dials(bp: MonsterBlueprint) -> MonsterBlueprint:
    """Reset all Difficulty Dials & manual stat offsets back to neutral baseline for current CR & Role."""
    bp.hp_dial_pct = 100
    bp.dmg_dial_pct = 100
    bp.ac_offset = 0
    bp.atk_offset = 0
    bp.dc_offset = 0
    bp.num_attacks_override = None
    bp.auto_scale_ac = True
    bp.auto_scale_hp = True
    bp.auto_scale_attacks = True
    bp.auto_scale_saves = True
    return recalculate_blueprint(bp)


def accept_effective_cr(bp: MonsterBlueprint, target_cr: str) -> MonsterBlueprint:
    """Adopt `target_cr` as the monster's CR and neutralize dial/offset overrides so it tunes On Target."""
    if target_cr not in FORGE_OF_FOES_CR_TABLE:
        return bp
    bp.cr = target_cr
    bp.hp_dial_pct = 100
    bp.dmg_dial_pct = 100
    bp.ac_offset = 0
    bp.atk_offset = 0
    bp.dc_offset = 0
    bp.num_attacks_override = None
    bp.auto_scale_ac = True
    bp.auto_scale_hp = True
    bp.auto_scale_attacks = True
    bp.auto_scale_saves = True
    return recalculate_blueprint(bp, rescale_abilities=bp.auto_scale_abilities)


def _lazy_benchmark_party_level(total_cr: float) -> str:
    """Return approximate 4-PC party level where `total_cr` hits the Forge of Foes Lazy Encounter Benchmark."""
    # Lazy Benchmark hard-fight total CR budget for 4 PCs:
    # Lvl 1-4: 4*L/4 = L (1..4); Lvl 5-10: 4*L/2 = 2*L (10..20); Lvl 11-20: 4*L*3/4 = 3*L (33..60)
    if total_cr <= 1.25:
        return "Lvl 1"
    if total_cr <= 4.5:
        lvl = max(1, min(4, int(round(total_cr))))
        return f"Lvl {lvl}"
    if total_cr <= 21.0:
        lvl = max(5, min(10, int(round(total_cr / 2.0))))
        return f"Lvl {lvl}"
    if total_cr <= 62.0:
        lvl = max(11, min(20, int(round(total_cr / 3.0))))
        return f"Lvl {lvl}"
    return "Lvl 20+"


def format_encounter_context(cr: str) -> str:
    """Summarize Forge of Foes Lazy Encounter Benchmark roles for a 4-PC party at `cr`."""
    bm = get_cr_benchmark(cr)
    cr_f = bm.cr_float
    if cr_f <= 0.25:
        pair_lvl = _lazy_benchmark_party_level(max(0.5, cr_f * 2))
        squad_lvl = _lazy_benchmark_party_level(max(1.0, cr_f * 4))
        swarm_lvl = _lazy_benchmark_party_level(max(1.0, cr_f * 8))
        return f"4-PC party guide: Pair vs {pair_lvl} · Squad of 4 vs {squad_lvl} · Swarm of 8 vs {swarm_lvl}"
    solo_lvl = _lazy_benchmark_party_level(cr_f)
    pair_lvl = _lazy_benchmark_party_level(cr_f * 2)
    squad_lvl = _lazy_benchmark_party_level(cr_f * 4)
    if cr_f >= 17:
        return f"4-PC party guide: Solo boss vs {solo_lvl} · Pair vs {pair_lvl}"
    return f"4-PC party guide: Solo boss vs {solo_lvl} · Pair vs {pair_lvl} · Squad of 4 vs {squad_lvl}"


# ---------------------------------------------------------------------------
# Canonical Homebrewery / PHB Markdown Renderer
# ---------------------------------------------------------------------------


def _ordinal(n: int) -> str:
    if 11 <= (n % 100) <= 13:
        return f"{n}th"
    return f"{n}" + {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _render_spellcasting_block(bp: MonsterBlueprint) -> list[str]:
    sc = bp.spellcasting
    if not sc.enabled:
        return []
    bm = get_cr_benchmark(bp.cr)
    ab_name = ABILITY_LABELS.get(sc.ability, "Intelligence")
    if sc.dc_mode == "custom" and sc.dc_override is not None:
        dc = int(sc.dc_override)
    elif sc.dc_mode == "ability_pb":
        dc = 8 + bm.prof_bonus + bp.ability_mod(sc.ability)
    else:
        dc = effective_save_dc(bp)

    if sc.attack_override is not None:
        spell_atk = int(sc.attack_override)
    elif sc.dc_mode == "ability_pb":
        spell_atk = bm.prof_bonus + bp.ability_mod(sc.ability)
    else:
        spell_atk = effective_attack_bonus(bp, sc.ability)

    cname = f"the {bp.name.lower()}" if bp.name.strip() else "this creature"
    comp_clause = ", requiring no material components" if sc.no_material_components else ""

    lines: list[str] = []
    if sc.mode == "innate":
        lines.append(
            f"> ***Spellcasting.*** {cname.capitalize()} casts one of the following spells, "
            f"using {ab_name} as the spellcasting ability (spell save DC {dc}, {fmt_signed(spell_atk)} to hit with spell attacks){comp_clause}:"
        )
        for label, items in (
            ("At will", sc.at_will),
            ("3/day each", sc.per_day_3),
            ("2/day each", sc.per_day_2),
            ("1/day each", sc.per_day_1),
        ):
            cleaned = [s.strip() for s in items if s.strip()]
            if cleaned:
                joined = ", ".join(f"*{s}*" if "*" not in s else s for s in cleaned)
                lines.append(">")
                lines.append(f"> - **{label}:** {joined}")
    else:
        cls_txt = f" {sc.caster_class}" if sc.caster_class and sc.caster_class != "innate" else ""
        lines.append(
            f"> ***Spellcasting.*** {cname.capitalize()} is a {_ordinal(sc.caster_level)}-level spellcaster. "
            f"Its spellcasting ability is {ab_name} (spell save DC {dc}, {fmt_signed(spell_atk)} to hit with spell attacks). "
            f"{cname.capitalize()} has the following{cls_txt} spells prepared:"
        )
        cantrips = [s.strip() for s in sc.cantrips if s.strip()]
        if cantrips:
            joined = ", ".join(f"*{s}*" if "*" not in s else s for s in cantrips)
            lines.append(">")
            lines.append(f"> - **Cantrips (at will):** {joined}")
        for lvl_int in range(1, 10):
            lvl_key = str(lvl_int)
            slots = int(sc.slot_counts.get(lvl_key, 0) or 0)
            spells = [s.strip() for s in (sc.slot_spells.get(lvl_key) or []) if s.strip()]
            if slots > 0 or spells:
                slot_lbl = f"{slots} slot" if slots == 1 else f"{slots} slots"
                sp_str = ", ".join(f"*{s}*" if "*" not in s else s for s in spells) if spells else "*(choose spells)*"
                lines.append(">")
                lines.append(f"> - **{_ordinal(lvl_int)} level ({slot_lbl}):** {sp_str}")
    return lines


def _build_auto_multiattack_text(bp: MonsterBlueprint) -> str:
    n = effective_num_attacks(bp)
    if n <= 1:
        return ""
    num_words = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}
    n_word = num_words.get(n, str(n))
    cname = f"The {bp.name.lower()}" if bp.name.strip() else "This creature"
    multi_atks = [a for a in bp.attacks if a.include_in_multiattack] or bp.attacks
    if not multi_atks:
        return f"{cname} makes {n_word} attacks."
    if len(multi_atks) == 1:
        return f"{cname} makes {n_word} {multi_atks[0].name} attacks."
    names = " or ".join(a.name for a in multi_atks[:3])
    return f"{cname} makes {n_word} attacks, using {names} in any combination."


def render_blueprint_to_markdown(bp: MonsterBlueprint) -> str:
    """Render `MonsterBlueprint` into canonical DonjonDocs Homebrewery PHB Markdown.

    Guaranteed to parse cleanly via both `creature_parser.parse_stat_block`
    and `combat_parser.parse_combat_stats`.
    """
    bm = get_cr_benchmark(bp.cr)
    role_prefix = ""
    if bp.monster_role in ("elite", "horde", "heroic"):
        role_prefix = f"{bp.monster_role.title()} "

    type_part = bp.creature_type.lower() if bp.creature_type else "humanoid"
    if bp.subtype_tag.strip():
        type_part = f"{type_part} ({bp.subtype_tag.strip()})"
    align_part = f", {bp.alignment}" if bp.alignment.strip() else ""
    subtitle = f"*{role_prefix}{bp.size} {type_part}{align_part}*"

    ac_line = f"{bp.ac} ({bp.ac_source})" if bp.ac_source.strip() else f"{bp.ac}"
    hp_line = f"{bp.hp} ({bp.hp_formula})" if bp.hp_formula.strip() else f"{bp.hp}"

    # Speeds
    sp_parts = [f"{bp.speeds.walk} ft."]
    if bp.speeds.burrow > 0:
        sp_parts.append(f"burrow {bp.speeds.burrow} ft.")
    if bp.speeds.climb > 0:
        sp_parts.append(f"climb {bp.speeds.climb} ft.")
    if bp.speeds.fly > 0:
        fly_s = f"fly {bp.speeds.fly} ft." + (" (hover)" if bp.speeds.hover else "")
        sp_parts.append(fly_s)
    if bp.speeds.swim > 0:
        sp_parts.append(f"swim {bp.speeds.swim} ft.")
    speed_line = ", ".join(sp_parts)

    lines: list[str] = [
        "___",
        f"> ## {bp.name.strip() or 'Forged Monster'}",
        f"> {subtitle}",
        "> ___",
        f"> - **Armor Class** {ac_line}",
        f"> - **Hit Points** {hp_line}",
        f"> - **Speed** {speed_line}",
        "> ___",
        "> |STR|DEX|CON|INT|WIS|CHA|",
        "> |:---:|:---:|:---:|:---:|:---:|:---:|",
        "> |"
        + "|".join(f"{bp.ability_score(k)} ({fmt_signed(bp.ability_mod(k))})" for k in ABILITY_KEYS)
        + "|",
        "> ___",
    ]

    # Saving Throws
    if bp.proficient_saves or bp.custom_save_bonuses:
        save_parts = []
        for k in ABILITY_KEYS:
            if k in bp.proficient_saves or k in bp.custom_save_bonuses:
                save_parts.append(f"{k.title()} {fmt_signed(effective_save_bonus(bp, k))}")
        if save_parts:
            lines.append(f"> - **Saving Throws** {', '.join(save_parts)}")

    # Skills
    if bp.skills:
        skill_parts = [f"{sk} {fmt_signed(effective_skill_bonus(bp, sk))}" for sk in sorted(bp.skills.keys())]
        lines.append(f"> - **Skills** {', '.join(skill_parts)}")

    # Defenses
    if bp.vulnerabilities:
        lines.append(f"> - **Damage Vulnerabilities** {', '.join(bp.vulnerabilities)}")
    if bp.resistances:
        lines.append(f"> - **Damage Resistances** {', '.join(bp.resistances)}")
    if bp.immunities:
        lines.append(f"> - **Damage Immunities** {', '.join(bp.immunities)}")
    if bp.condition_immunities:
        lines.append(f"> - **Condition Immunities** {', '.join(bp.condition_immunities)}")

    # Senses (auto Passive Perception)
    perc_bonus = effective_skill_bonus(bp, "Perception") if "Perception" in bp.skills else bp.ability_mod("wis")
    passive_perc = 10 + perc_bonus
    sense_parts = [f"{k} {v} ft." for k, v in bp.senses.items() if int(v or 0) > 0]
    sense_parts.append(f"passive Perception {passive_perc}")
    lines.append(f"> - **Senses** {', '.join(sense_parts)}")

    # Languages
    lang_parts = list(bp.languages)
    if bp.telepathy_ft > 0:
        lang_parts.append(f"telepathy {bp.telepathy_ft} ft.")
    lines.append(f"> - **Languages** {', '.join(lang_parts) if lang_parts else '—'}")

    # Challenge & Proficiency Bonus (with explicit minion/role marker when applicable)
    cr_suffix = " Minion" if bp.monster_role == "minion_mcdm" else ""
    lines.append(
        f"> - **Challenge** {bm.cr}{cr_suffix} ({bm.xp:,} XP) &emsp; **Proficiency Bonus** {fmt_signed(bm.prof_bonus)}"
    )
    lines.append("> ___")

    # Minion mode explicit trait when relevant
    if bp.monster_role == "minion_1hp":
        lines.append("> ***Minion (1-HP Mode).*** This creature has 1 hit point. If it takes damage from an attack or fails a saving throw against a damaging effect, it dies; it takes no damage on a successful save against a damaging effect.")
        lines.append(">")
    elif bp.monster_role == "minion_um5":
        lines.append("> ***Minion Mode Active.*** Ultramodern5 Minion (3:1 encounter budget ratio).")
        lines.append(">")
    elif bp.monster_role == "minion_um5_drone":
        lines.append("> ***Minion Mode Active (UM5 Drone).*** Ultramodern5 Drone Minion (4:1 encounter budget ratio).")
        lines.append(">")

    # Legendary Resistance trait
    if bp.is_legendary and bp.legendary_resistances > 0:
        cname = f"the {bp.name.lower()}" if bp.name.strip() else "this creature"
        lines.append(
            f"> ***Legendary Resistance ({bp.legendary_resistances}/Day).*** If {cname} fails a saving throw, it can choose to succeed instead."
        )
        lines.append(">")

    # Traits
    traits = [f for f in bp.features if f.section == "trait"]
    for feat in traits:
        usage = f" ({feat.recharge})" if feat.recharge.strip() else ""
        body = resolve_save_action_text(feat.save_action, bp) if feat.save_action else resolve_power_text(feat.text_template, bp, element=feat.element)
        lines.append(f"> ***{feat.name}{usage}.*** {body}")
        lines.append(">")

    # Spellcasting (Forge of Foes / 5e placement under Traits)
    spell_lines = _render_spellcasting_block(bp)
    if spell_lines:
        lines.extend(spell_lines)
        lines.append(">")

    # Actions
    lines.append("> ### Actions")
    ma_text = bp.multiattack_text.strip() if not bp.multiattack_auto else _build_auto_multiattack_text(bp)
    if ma_text:
        lines.append(f"> ***Multiattack.*** {ma_text}")
        lines.append(">")
    for atk in bp.attacks:
        res = resolve_attack_stats(atk, bp)
        lines.append(f"> {res.markdown_line}")
        lines.append(">")
    for feat in [f for f in bp.features if f.section == "action"]:
        usage = f" ({feat.recharge})" if feat.recharge.strip() else ""
        body = resolve_save_action_text(feat.save_action, bp) if feat.save_action else resolve_power_text(feat.text_template, bp, element=feat.element)
        lines.append(f"> ***{feat.name}{usage}.*** {body}")
        lines.append(">")

    # Bonus Actions
    bonuses = [f for f in bp.features if f.section == "bonus_action"]
    if bonuses:
        lines.append("> ### Bonus Actions")
        for feat in bonuses:
            usage = f" ({feat.recharge})" if feat.recharge.strip() else ""
            body = resolve_save_action_text(feat.save_action, bp) if feat.save_action else resolve_power_text(feat.text_template, bp, element=feat.element)
            lines.append(f"> ***{feat.name}{usage}.*** {body}")
            lines.append(">")

    # Reactions
    reactions = [f for f in bp.features if f.section == "reaction"]
    if reactions:
        lines.append("> ### Reactions")
        for feat in reactions:
            usage = f" ({feat.recharge})" if feat.recharge.strip() else ""
            body = resolve_save_action_text(feat.save_action, bp) if feat.save_action else resolve_power_text(feat.text_template, bp, element=feat.element)
            lines.append(f"> ***{feat.name}{usage}.*** {body}")
            lines.append(">")

    # Legendary Actions
    leg_actions = [f for f in bp.features if f.section == "legendary_action"]
    if bp.is_legendary and leg_actions:
        cname = f"The {bp.name.lower()}" if bp.name.strip() else "This creature"
        lines.append("> ### Legendary Actions")
        lines.append(
            f"> {cname} can take {bp.legendary_actions_count} legendary actions, choosing from the options below. "
            f"Only one legendary action option can be used at a time and only at the end of another creature's turn. "
            f"{cname} regains spent legendary actions at the start of its turn."
        )
        lines.append(">")
        for feat in leg_actions:
            usage = f" ({feat.recharge})" if feat.recharge.strip() else ""
            body = resolve_save_action_text(feat.save_action, bp) if feat.save_action else resolve_power_text(feat.text_template, bp, element=feat.element)
            lines.append(f"> ***{feat.name}{usage}.*** {body}")
            lines.append(">")

    # Lair Actions
    lair_actions = [f for f in bp.features if f.section == "lair_action"]
    if bp.has_lair_actions and lair_actions:
        lines.append("> ### Lair Actions")
        lines.append("> On initiative count 20 (losing initiative ties), this creature can take one lair action to cause one of the following effects:")
        lines.append(">")
        for feat in lair_actions:
            usage = f" ({feat.recharge})" if feat.recharge.strip() else ""
            body = resolve_save_action_text(feat.save_action, bp) if feat.save_action else resolve_power_text(feat.text_template, bp, element=feat.element)
            lines.append(f"> ***{feat.name}{usage}.*** {body}")
            lines.append(">")

    # Trim trailing bare `>` separator
    while lines and lines[-1].strip() == ">":
        lines.pop()

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Best-Effort Markdown-to-Blueprint Importer (Manual 5e & Bestiary Reskin)
# ---------------------------------------------------------------------------

_SECTION_HEADING_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
_FEATURE_LINE_RE = re.compile(r"^\*{2,3}\s*([^*.]+?)(?:\s*\(([^)]+)\))?\.?\s*\*{2,3}\s*(.+)$")
_ATTACK_LINE_RE = re.compile(
    r"(Melee or Ranged Weapon Attack|Melee Weapon Attack|Ranged Weapon Attack|Melee Spell Attack|Ranged Spell Attack)\s*:\s*([+-]?\d+)\s*to\s*hit,\s*(.+?)\.\s*\*?Hit:\*?\s*(.+)$",
    re.IGNORECASE,
)
_SPEED_MODE_RE = re.compile(r"\b(walk|burrow|climb|fly|swim)\s+(\d+)\s*ft\.?(\s*\(hover\))?", re.IGNORECASE)
_SENSE_RE = re.compile(r"\b(darkvision|blindsight|tremorsense|truesight)\s+(\d+)\s*ft\.?", re.IGNORECASE)
_TELEPATHY_RE = re.compile(r"\btelepathy\s+(\d+)\s*ft\.?", re.IGNORECASE)


def is_five_e_forgeable_markdown(body_md: str) -> bool:
    """Return False when `body_md` clearly belongs to a non-5e ruleset (SRA2, Draw Steel, Daggerheart, Shadowdark)."""
    low = (body_md or "").lower()
    if not low.strip():
        return True
    if "wound threshold" in low or "|agi|" in low.replace(" ", ""):
        return False
    if "stamina" in low and "|m|a|r|i|p|" in low.replace(" ", ""):
        return False
    if "thresholds:" in low and "difficulty:" in low and "stress:" in low:
        return False
    if re.search(r"\bac\s+\d+,\s*hp\s+\d+,\s*atk\b", low) and re.search(r"\blv\s+\d+\b", low):
        return False
    return True


def seed_blueprint_from_markdown(
    body_md: str,
    *,
    fallback_name: str = "Imported Monster",
    fallback_cr: str = "3",
    fallback_size: str = "Medium",
    fallback_type: str = "Humanoid",
    fallback_role: str = "standard",
    source_reference: str = "",
) -> MonsterBlueprint:
    """Best-effort parse an existing 5e Markdown stat block into an editable `MonsterBlueprint`."""
    from app.services.combat_parser import parse_combat_stats
    from app.services.creature_parser import parse_stat_block

    meta = parse_stat_block(body_md or "")
    combat = parse_combat_stats(body_md or "")

    name = meta.get("name") or combat.get("name") or fallback_name
    size = meta.get("size") or fallback_size or "Medium"
    ctype = (meta.get("creature_type") or fallback_type or "Humanoid").split(",")[0].strip()
    cr = normalize_cr(meta.get("challenge_rating") or combat.get("cr") or fallback_cr) or "3"
    m_role = meta.get("monster_role") or combat.get("monster_role") or fallback_role or "standard"

    lines = [re.sub(r"^\s*>?\s*", "", ln).rstrip() for ln in (body_md or "").splitlines()]

    # Ability table
    scores: dict[str, int] = {"str": 10, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10}
    for i in range(len(lines) - 2):
        if "|" in lines[i] and "---" in lines[i + 1] and "|" in lines[i + 2]:
            hdrs = [c.replace("*", "").strip().lower() for c in lines[i].strip("|").split("|")]
            vals = [c.replace("*", "").strip() for c in lines[i + 2].strip("|").split("|")]
            if set(ABILITY_KEYS) <= set(hdrs) and len(vals) >= len(hdrs):
                for h, v in zip(hdrs, vals):
                    if h in scores:
                        m_n = _SINGLE_NUM_RE.search(v)
                        if m_n:
                            scores[h] = max(1, min(30, int(m_n.group(1))))
                break

    # Speeds, AC source, Senses, Languages, Saves, Skills
    speeds = MonsterSpeeds(walk=30)
    ac_source = "natural armor"
    senses: dict[str, int] = {}
    telepathy_ft = 0
    languages: list[str] = []
    prof_saves: list[AbilityKey] = []
    skills: dict[str, Any] = {}
    alignment = "any alignment"

    for ln in lines[:24]:
        plain = ln.replace("**", "").replace("*", "").lstrip("- ").strip()
        low = plain.lower()
        if low.startswith("armor class"):
            m_paren = re.search(r"\(([^)]+)\)", plain)
            if m_paren:
                ac_source = m_paren.group(1).strip()
        elif low.startswith("speed"):
            rest = plain[5:].strip(": ")
            m_walk = re.match(r"^(\d+)\s*ft", rest, re.IGNORECASE)
            if m_walk:
                speeds.walk = int(m_walk.group(1))
            for sm in _SPEED_MODE_RE.finditer(rest):
                mode = sm.group(1).lower()
                val = int(sm.group(2))
                if mode == "fly":
                    speeds.fly = val
                    speeds.hover = bool(sm.group(3))
                elif mode in ("burrow", "climb", "swim"):
                    setattr(speeds, mode, val)
        elif low.startswith("saving throws"):
            for k in ABILITY_KEYS:
                if re.search(rf"\b{k}\b", low):
                    prof_saves.append(k)
        elif low.startswith("skills"):
            for sk in SKILLS_WITH_ABILITY:
                if sk.lower() in low:
                    skills[sk] = "prof"
        elif low.startswith("senses"):
            for sm in _SENSE_RE.finditer(plain):
                senses[sm.group(1).lower()] = int(sm.group(2))
        elif low.startswith("languages"):
            rest = plain[9:].strip(": ")
            m_tel = _TELEPATHY_RE.search(rest)
            if m_tel:
                telepathy_ft = int(m_tel.group(1))
                rest = _TELEPATHY_RE.sub("", rest).strip(" ,;")
            if rest and rest not in ("-", "—", "none"):
                languages = [p.strip() for p in rest.split(",") if p.strip()]
        elif "," in plain and any(al in low for al in ("evil", "good", "neutral", "unaligned", "any alignment")):
            alignment = plain.split(",")[-1].strip().rstrip(")").strip()

    # Parse sections (Traits, Actions, Bonus Actions, Reactions, Legendary Actions, Lair Actions)
    attacks: list[MonsterAttack] = []
    features: list[MonsterFeature] = []
    multiattack_text = ""
    is_legendary = False
    leg_res = 0
    in_body = False
    section: FeatureSection = "trait"

    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("___"):
            continue
        plain_low = s.replace("*", "").lstrip("- ").lower()
        if plain_low.startswith(("challenge", "cr ")):
            in_body = True
            continue
        m_sec = _SECTION_HEADING_RE.match(s)
        if m_sec:
            h_low = m_sec.group(1).strip().lower()
            if "legendary" in h_low:
                section = "legendary_action"
                is_legendary = True
                in_body = True
                continue
            if "lair" in h_low:
                section = "lair_action"
                in_body = True
                continue
            if "bonus action" in h_low:
                section = "bonus_action"
                in_body = True
                continue
            if "reaction" in h_low:
                section = "reaction"
                in_body = True
                continue
            if "action" in h_low:
                section = "action"
                in_body = True
                continue
            if "trait" in h_low:
                section = "trait"
                in_body = True
                continue
            if "prepared / innate" in h_low:
                in_body = False
                continue

        if not in_body:
            continue

        m_feat = _FEATURE_LINE_RE.match(s)
        if not m_feat:
            continue
        f_name = m_feat.group(1).strip().rstrip(".")
        f_usage = (m_feat.group(2) or "").strip()
        f_body = m_feat.group(3).strip()
        f_low = f_name.lower()

        if f_low == "multiattack":
            multiattack_text = f_body
            continue
        if f_low == "legendary resistance":
            is_legendary = True
            m_lr = _SINGLE_NUM_RE.search(f_usage or f_body)
            leg_res = int(m_lr.group(1)) if m_lr else 3
            continue
        if f_low in ("legendary actions",):
            is_legendary = True
            continue

        # Detect weapon/spell attacks under Actions
        if section == "action":
            m_atk = _ATTACK_LINE_RE.search(f_body)
            if m_atk:
                raw_kind = m_atk.group(1).lower()
                to_hit = int(m_atk.group(2))
                reach_chunk = m_atk.group(3)
                hit_chunk = m_atk.group(4)
                kind_map: dict[str, AttackKind] = {
                    "melee weapon attack": "melee_weapon",
                    "ranged weapon attack": "ranged_weapon",
                    "melee or ranged weapon attack": "melee_or_ranged",
                    "melee spell attack": "melee_spell",
                    "ranged spell attack": "ranged_spell",
                }
                akind = kind_map.get(raw_kind, "melee_weapon")
                m_dice = re.search(r"\(([^)]+)\)\s+([a-z]+)\s+damage", hit_chunk, re.IGNORECASE)
                custom_expr = m_dice.group(1).strip() if m_dice else "1d8 + 2"
                dmg_type = m_dice.group(2).strip().lower() if m_dice else "bludgeoning"
                cnt, sides = parse_base_die(custom_expr)
                m_reach = _REACH_RE.search(reach_chunk)
                m_rng = _RANGE_PAIR_RE.search(reach_chunk)
                attacks.append(
                    MonsterAttack(
                        name=f_name,
                        kind=akind,
                        ability="fof",
                        base_damage_dice=f"{cnt}d{sides}",
                        damage_type=dmg_type,
                        reach_ft=int(m_reach.group(1)) if m_reach else 5,
                        range_normal=int(m_rng.group(1)) if m_rng else 60,
                        range_long=int(m_rng.group(2)) if m_rng else 120,
                        scaling_mode="custom",
                        custom_to_hit=to_hit,
                        custom_damage_expr=custom_expr,
                    )
                )
                continue

        features.append(
            MonsterFeature(
                section=section,
                name=f_name,
                recharge=f_usage,
                text_template=f_body,
                is_custom=True,
                source_label=source_reference or "Imported",
            )
        )

    def _split_def(raw: Any) -> list[str]:
        if not raw:
            return []
        return [s.strip() for s in str(raw).split(",") if s.strip()]

    ac_val = int(combat.get("ac") or get_cr_benchmark(cr).ac_dc)
    hp_val = int(combat.get("hp_max") or get_cr_benchmark(cr).hp)
    _, hp_formula = compute_hit_dice_formula(hp_val, size, (scores["con"] - 10) // 2)

    bp = MonsterBlueprint(
        name=name[:120],
        size=size,
        creature_type=ctype,
        alignment=alignment,
        cr=cr,
        monster_role=m_role if m_role in ("standard", "minion_1hp", "minion_um5", "minion_um5_drone", "minion_mcdm", "horde", "elite", "heroic") else "standard",  # type: ignore[arg-type]
        auto_scale_ac=False,
        auto_scale_hp=False,
        auto_scale_attacks=False,
        auto_scale_saves=False,
        auto_scale_abilities=False,
        ac=ac_val,
        ac_source=ac_source,
        hp=hp_val,
        hp_formula=hp_formula,
        speeds=speeds,
        str_score=scores["str"],
        dex_score=scores["dex"],
        con_score=scores["con"],
        int_score=scores["int"],
        wis_score=scores["wis"],
        cha_score=scores["cha"],
        proficient_saves=prof_saves,
        skills=skills,
        vulnerabilities=_split_def(combat.get("vulnerabilities")),
        resistances=_split_def(combat.get("resistances")),
        immunities=_split_def(combat.get("immunities")),
        condition_immunities=_split_def(combat.get("condition_immunities")),
        senses=senses,
        languages=languages or ["Common"],
        telepathy_ft=telepathy_ft,
        attacks=attacks,
        multiattack_auto=not bool(multiattack_text),
        multiattack_text=multiattack_text,
        features=features,
        is_legendary=is_legendary,
        legendary_resistances=leg_res if leg_res else (3 if is_legendary else 0),
        imported_from_markdown=True,
        source_reference=source_reference,
    )
    if not bp.attacks:
        bp.attacks.append(
            MonsterAttack(name="Strike", kind="melee_weapon", base_damage_dice="1d8", damage_type="bludgeoning", scaling_mode="fof_dice")
        )
    return bp
