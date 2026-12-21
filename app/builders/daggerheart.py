"""
AI Helper Docstring
Purpose: Pure schema -> view_data builder for Daggerheart (Core + Hope & Fear) characters (`DaggerheartBuilder`). Derives Tier (1-4), effective Evasion, Armor Score (capped at 12), Major & Severe Damage Thresholds (armored vs unarmored + level + bonuses), Proficiency-scaled weapon damage expressions (including Brawler dual-die `d8+d6`), Hope cap (`6 - scars`), Burden status, Gold summary, and an inline Daggerheart rules reference with zero DB access.
Interactions:
- `app.schemas.daggerheart.DaggerheartCharacter`: input model.
- `app.builders.__init__.get_builder`: dispatches `SheetStyle.DAGGERHEART` here.
- `app.ui.components.sheet_daggerheart.*` & `app.ui.components.cards.card_face`: consumes `view_data`.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

from app.schemas.daggerheart import (
    DAGGERHEART_DOMAINS,
    DAGGERHEART_TRAITS,
    DaggerheartCharacter,
    DaggerheartWeapon,
)


_DATA_FORMS_STANCES_PATH = Path(__file__).resolve().parents[2] / "data" / "daggerheart" / "cards_forms_stances.json"
_BF_TRAIT_STAT_RE = re.compile(r"\b(Agility|Strength|Finesse|Instinct|Presence|Knowledge)\s*([+-]\d+)", re.I)
_BF_EVASION_STAT_RE = re.compile(r"\bEvasion\s*([+-]\d+)", re.I)
_BF_DAMAGE_EXPR_RE = re.compile(r"(d\d+(?:\s*[+-]\s*\d+)?(?:\s+(?:phy|mag|phy/mag))?)", re.I)


@lru_cache(maxsize=1)
def _load_forms_and_stances_catalog() -> tuple[tuple[dict[str, object], ...], tuple[dict[str, object], ...]]:
    """Load and parse official Daggerheart Martial Stances (16) and Beastforms (24) from JSON."""
    if not _DATA_FORMS_STANCES_PATH.is_file():
        return (), ()
    raw = json.loads(_DATA_FORMS_STANCES_PATH.read_text(encoding="utf-8"))
    stances: list[dict[str, object]] = []
    beastforms: list[dict[str, object]] = []
    for item in raw.get("items") or []:
        ctype = item.get("card_type")
        tier = int(item.get("level") or (item.get("meta") or {}).get("tier") or 1)
        if ctype == "martial_stance":
            stances.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "tier": tier,
                    "cost": str(item.get("cost") or "1 Focus"),
                    "body_md": str(item.get("body_md") or "").strip(),
                }
            )
        elif ctype == "beastform":
            meta = item.get("meta") or {}
            stats_str = str(meta.get("stats") or "").strip()
            atk_str = str(meta.get("attack") or "").strip()
            tm = _BF_TRAIT_STAT_RE.search(stats_str)
            em = _BF_EVASION_STAT_RE.search(stats_str)
            dm = _BF_DAMAGE_EXPR_RE.search(atk_str)
            beastforms.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "tier": tier,
                    "stats": stats_str,
                    "attack": atk_str,
                    "damage_raw": dm.group(1).strip() if dm else "",
                    "trait_key": tm.group(1).lower() if tm else "",
                    "trait_label": tm.group(1).title() if tm else "",
                    "trait_bonus": int(tm.group(2)) if tm else 0,
                    "evasion_bonus": int(em.group(1)) if em else 0,
                    "body_md": str(item.get("body_md") or "").strip(),
                }
            )
    return tuple(stances), tuple(beastforms)


def get_daggerheart_martial_stances() -> tuple[dict[str, object], ...]:
    """Return all 16 official Daggerheart Martial Stances ordered by Tier 1-4."""
    return _load_forms_and_stances_catalog()[0]


def get_daggerheart_beastforms() -> tuple[dict[str, object], ...]:
    """Return all 24 official Daggerheart Beastforms ordered by Tier 1-4."""
    return _load_forms_and_stances_catalog()[1]


_DIE_TERM_RE = re.compile(r"(?<!\d)d(\d+)", re.I)
_TRAILING_MOD_RE = re.compile(r"([+-]\s*\d+)(\s+[a-z]+)?$", re.I)
_DAMAGE_SUFFIX_RE = re.compile(r"(\s+[a-z]+)$", re.I)

_TRAIT_KEYS: tuple[str, ...] = tuple(k for k, _lbl, _kw in DAGGERHEART_TRAITS)
_TRAIT_LABELS: dict[str, str] = {k: lbl for k, lbl, _kw in DAGGERHEART_TRAITS}
_TRAIT_ALT = "|".join(_TRAIT_KEYS)

_FEAT_PREFIX_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9'’\-\s]{0,30}):\s*(.+)$")
_DIFFICULT_RE = re.compile(r"^([+-]\d+)\s+to\s+all\s+(?:character\s+)?traits\s+and\s+evasion\b", re.I)
_TRAIT_MOD_RE = re.compile(rf"^([+-]\d+)\s+(?:to\s+)?({_TRAIT_ALT})\b", re.I)
_EVASION_MOD_RE = re.compile(r"^([+-]\d+)\s+(?:to\s+)?evasion\b", re.I)
_ARMOR_SCORE_MOD_RE = re.compile(r"^([+-]\d+)\s+(?:to\s+)?(?:your\s+)?armor\s+score\b", re.I)
_BOTH_THRESH_MOD_RE = re.compile(r"^([+-]\d+)\s+(?:to\s+)?(?:your\s+)?damage\s+thresholds\b", re.I)
_SINGLE_THRESH_MOD_RE = re.compile(r"^([+-]\d+)\s+(?:to\s+)?(?:your\s+)?(major|severe)\s+damage\s+threshold\b", re.I)
_SELF_ATK_MOD_RE = re.compile(r"^([+-]\d+)\s+to\s+attack\s+rolls?$", re.I)
_PRIMARY_ATK_MOD_RE = re.compile(r"^([+-]\d+)\s+to\s+attack\s+rolls?\s+made\s+with\s+your\s+primary\s+weapon\b", re.I)
_PRIMARY_RANGE_DMG_RE = re.compile(
    r"^([+-]\d+)\s+to\s+primary\s+weapon\s+damage(?:\s+to\s+targets)?\s+within\s+(melee|very close|close|far|very far)\s+range\b",
    re.I,
)
_MAGNIFICENT_RE = re.compile(
    rf"gain\s+a\s+bonus\s+to\s+your\s+armor\s+score\s+equal\s+to\s+your\s+({_TRAIT_ALT})\b",
    re.I,
)
_ENCHANTED_RE = re.compile(
    r"gain\s+a\s+bonus\s+to\s+your\s+damage\s+thresholds\s+equal\s+to\s+your\s+spellcast\s+trait\b",
    re.I,
)
_ATTUNED_THRESH_RE = re.compile(
    r"gain\s+a\s+bonus\s+to\s+your\s+damage\s+thresholds\s+equal\s+to\s+your\s+tier\b",
    re.I,
)
_ATTUNED_LOADOUT_RE = re.compile(
    r"maximum\s+number\s+of\s+domain\s+cards\s+in\s+your\s+loadout\s+is\s+reduced\s+by\s+(one|two|three|\d+)\b",
    re.I,
)
_REINFORCED_RE = re.compile(
    r"when\s+you\s+mark\s+your\s+last\s+armor\s+slot,\s*increase\s+your\s+damage\s+thresholds\s+by\s+([+-]?\d+)\b",
    re.I,
)
_BONDED_DMG_RE = re.compile(r"gain\s+a\s+bonus\s+to\s+your\s+damage\s+rolls\s+equal\s+to\s+your\s+level\b", re.I)
_TRAIT_DMG_RE = re.compile(
    rf"gain\s+a\s+bonus\s+to\s+your\s+damage\s+rolls\s+equal\s+to\s+your\s+({_TRAIT_ALT})\b",
    re.I,
)

_WORD_NUMS = {"one": 1, "two": 2, "three": 3}


def _fmt_signed(val: int) -> str:
    return f"+{val}" if val >= 0 else f"−{abs(val)}"


def _format_source_note(source: str, feature_name: str, delta: int, extra: str = "") -> str:
    signed = _fmt_signed(delta)
    if feature_name and extra:
        return f"{source} ({feature_name} {signed}, {extra})"
    if feature_name:
        return f"{source} ({feature_name} {signed})"
    if extra:
        return f"{source} ({signed}, {extra})"
    return f"{source} ({signed})"


def _normalize_feature_text(text: str) -> str:
    return (text or "").replace("\u2212", "-").replace("\u2013", "-").strip()


def _split_feature_clauses(feature_text: str) -> tuple[str, str, list[str]]:
    """Return `(feature_name, normalized_body, semicolon_clauses)` from a Daggerheart feature string."""
    norm = _normalize_feature_text(feature_text)
    if not norm:
        return "", "", []
    m = _FEAT_PREFIX_RE.match(norm)
    if m:
        feat_name = m.group(1).strip()
        body = m.group(2).strip()
    else:
        feat_name = ""
        body = norm
    clauses = [c.strip().rstrip(".") for c in body.split(";") if c.strip().rstrip(".")]
    return feat_name, body, clauses


def _apply_flat_damage_bonus(damage_expr: str, bonus: int) -> str:
    """Fold a flat damage bonus into a Daggerheart damage expression (e.g. `2d8+1 phy` + 3 -> `2d8+4 phy`)."""
    expr = (damage_expr or "").strip()
    if not expr or bonus == 0:
        return expr
    m = _TRAILING_MOD_RE.search(expr)
    if m:
        cur = int(m.group(1).replace(" ", ""))
        new_mod = cur + bonus
        suffix = m.group(2) or ""
        prefix = expr[: m.start()]
        if new_mod == 0:
            return f"{prefix}{suffix}"
        sign = "+" if new_mod > 0 else "-"
        return f"{prefix}{sign}{abs(new_mod)}{suffix}"
    sign = "+" if bonus > 0 else "-"
    sm = _DAMAGE_SUFFIX_RE.search(expr)
    if sm:
        return f"{expr[: sm.start()]}{sign}{abs(bonus)}{sm.group(1)}"
    return f"{expr}{sign}{abs(bonus)}"


def parse_daggerheart_equipment_modifiers(
    *,
    active_armor_name: str = "",
    active_armor_feature: str = "",
    primary_weapon_name: str = "",
    primary_weapon_feature: str = "",
    secondary_weapon_name: str = "",
    secondary_weapon_feature: str = "",
    base_traits: dict[str, int] | None = None,
    spellcast_trait: str = "",
    level: int = 1,
    tier: int = 1,
) -> dict[str, object]:
    """Parse passive stat modifiers from equipped Daggerheart armor and weapons.

    Returns a pure dictionary with deltas, breakdown note lists, and deferred
    conditional/armor-dependent specs (`reinforced_specs`, `magnificent_specs`, etc.)
    so `DaggerheartBuilder` can apply traits before trait-dependent bonuses and
    compute tooltips transparently.
    """
    equipped: list[tuple[str, str, str]] = []
    if active_armor_name and active_armor_feature:
        equipped.append(("armor", active_armor_name, active_armor_feature))
    if primary_weapon_name and primary_weapon_feature:
        equipped.append(("primary", primary_weapon_name, primary_weapon_feature))
    if secondary_weapon_name and secondary_weapon_feature:
        equipped.append(("secondary", secondary_weapon_name, secondary_weapon_feature))

    trait_deltas: dict[str, int] = {k: 0 for k in _TRAIT_KEYS}
    trait_notes: dict[str, list[str]] = {k: [] for k in _TRAIT_KEYS}

    evasion_delta = 0
    evasion_notes: list[str] = []

    armor_score_delta = 0
    armor_score_notes: list[str] = []

    major_delta = 0
    major_notes: list[str] = []
    severe_delta = 0
    severe_notes: list[str] = []

    loadout_max_delta = 0
    loadout_notes: list[str] = []

    weapon_attack_deltas: dict[str, int] = {"primary": 0, "secondary": 0}
    weapon_attack_notes: dict[str, list[str]] = {"primary": [], "secondary": []}
    weapon_damage_deltas: dict[str, int] = {"primary": 0, "secondary": 0}
    weapon_damage_notes: dict[str, list[str]] = {"primary": [], "secondary": []}
    primary_conditional_damage: list[dict[str, object]] = []

    magnificent_specs: list[tuple[str, str, str]] = []
    enchanted_specs: list[tuple[str, str]] = []
    reinforced_specs: list[tuple[str, str, int]] = []
    weapon_trait_damage_specs: list[tuple[str, str, str, str]] = []

    for slot, src_name, feat_text in equipped:
        feat_name, body, clauses = _split_feature_clauses(feat_text)
        if not body:
            continue

        # Clause-level flat modifiers (safe against conditional prose in later clauses)
        for clause in clauses:
            m = _DIFFICULT_RE.match(clause)
            if m:
                delta = int(m.group(1))
                note = _format_source_note(src_name, feat_name, delta)
                evasion_delta += delta
                evasion_notes.append(note)
                for tk in _TRAIT_KEYS:
                    trait_deltas[tk] += delta
                    trait_notes[tk].append(note)
                continue

            m = _TRAIT_MOD_RE.match(clause)
            if m:
                delta = int(m.group(1))
                tk = m.group(2).lower()
                trait_deltas[tk] += delta
                trait_notes[tk].append(_format_source_note(src_name, feat_name, delta))
                continue

            m = _EVASION_MOD_RE.match(clause)
            if m:
                delta = int(m.group(1))
                evasion_delta += delta
                evasion_notes.append(_format_source_note(src_name, feat_name, delta))
                continue

            m = _ARMOR_SCORE_MOD_RE.match(clause)
            if m:
                delta = int(m.group(1))
                armor_score_delta += delta
                armor_score_notes.append(_format_source_note(src_name, feat_name, delta))
                continue

            m = _BOTH_THRESH_MOD_RE.match(clause)
            if m:
                delta = int(m.group(1))
                note = _format_source_note(src_name, feat_name, delta)
                major_delta += delta
                major_notes.append(note)
                severe_delta += delta
                severe_notes.append(note)
                continue

            m = _SINGLE_THRESH_MOD_RE.match(clause)
            if m:
                delta = int(m.group(1))
                kind = m.group(2).lower()
                note = _format_source_note(src_name, feat_name, delta)
                if kind == "major":
                    major_delta += delta
                    major_notes.append(note)
                else:
                    severe_delta += delta
                    severe_notes.append(note)
                continue

            if slot in ("primary", "secondary"):
                m = _SELF_ATK_MOD_RE.match(clause)
                if m:
                    delta = int(m.group(1))
                    weapon_attack_deltas[slot] += delta
                    weapon_attack_notes[slot].append(_format_source_note(src_name, feat_name, delta))
                    continue

                m = _PRIMARY_ATK_MOD_RE.match(clause)
                if m:
                    delta = int(m.group(1))
                    weapon_attack_deltas["primary"] += delta
                    weapon_attack_notes["primary"].append(_format_source_note(src_name, feat_name, delta))
                    continue

                m = _PRIMARY_RANGE_DMG_RE.match(clause)
                if m:
                    delta = int(m.group(1))
                    rng = m.group(2).title()
                    primary_conditional_damage.append(
                        {
                            "delta": delta,
                            "range": rng,
                            "source": src_name,
                            "feature": feat_name,
                            "label": f"{_fmt_signed(delta)} dmg ({rng})",
                            "tooltip": f"{src_name} ({feat_name}): {_fmt_signed(delta)} to primary weapon damage within {rng} range",
                        }
                    )
                    continue

        # Body-level dynamic / scaling passive features
        m = _MAGNIFICENT_RE.search(body)
        if m:
            magnificent_specs.append((src_name, feat_name, m.group(1).lower()))

        if _ENCHANTED_RE.search(body):
            enchanted_specs.append((src_name, feat_name))

        if _ATTUNED_THRESH_RE.search(body):
            note = _format_source_note(src_name, feat_name, tier, f"Tier {tier}")
            major_delta += tier
            major_notes.append(note)
            severe_delta += tier
            severe_notes.append(note)

        m = _ATTUNED_LOADOUT_RE.search(body)
        if m:
            raw_n = m.group(1).lower()
            red = _WORD_NUMS.get(raw_n) or int(raw_n)
            loadout_max_delta -= red
            loadout_notes.append(_format_source_note(src_name, feat_name, -red, "Loadout cap"))

        m = _REINFORCED_RE.search(body)
        if m:
            reinforced_specs.append((src_name, feat_name, int(m.group(1))))

        if slot in ("primary", "secondary"):
            if _BONDED_DMG_RE.search(body):
                weapon_damage_deltas[slot] += level
                weapon_damage_notes[slot].append(_format_source_note(src_name, feat_name, level, f"Lvl {level}"))
            m = _TRAIT_DMG_RE.search(body)
            if m:
                weapon_trait_damage_specs.append((slot, src_name, feat_name, m.group(1).lower()))

    # Compute effective traits first so trait-dependent bonuses read updated traits
    eff_traits: dict[str, int] = {}
    base_map = base_traits or {}
    for tk in _TRAIT_KEYS:
        eff_traits[tk] = int(base_map.get(tk, 0)) + trait_deltas[tk]

    # Trait-dependent Armor Score (Magnificent)
    for src_name, feat_name, tk in magnificent_specs:
        bonus = max(0, eff_traits.get(tk, 0))
        if bonus > 0:
            armor_score_delta += bonus
            armor_score_notes.append(_format_source_note(src_name, feat_name, bonus, _TRAIT_LABELS.get(tk, tk.title())))

    # Trait-dependent Damage Thresholds (Enchanted — Spellcast trait)
    spell_key = (spellcast_trait or "").strip().lower()
    for src_name, feat_name in enchanted_specs:
        if spell_key in eff_traits:
            bonus = max(0, eff_traits[spell_key])
            if bonus > 0:
                note = _format_source_note(src_name, feat_name, bonus, _TRAIT_LABELS.get(spell_key, spell_key.title()))
                major_delta += bonus
                major_notes.append(note)
                severe_delta += bonus
                severe_notes.append(note)

    # Trait-dependent Weapon Damage (Sharpwing — Agility)
    for slot, src_name, feat_name, tk in weapon_trait_damage_specs:
        bonus = max(0, eff_traits.get(tk, 0))
        if bonus > 0:
            weapon_damage_deltas[slot] += bonus
            weapon_damage_notes[slot].append(_format_source_note(src_name, feat_name, bonus, _TRAIT_LABELS.get(tk, tk.title())))

    return {
        "trait_deltas": trait_deltas,
        "trait_notes": trait_notes,
        "effective_traits": eff_traits,
        "evasion_delta": evasion_delta,
        "evasion_notes": evasion_notes,
        "armor_score_delta": armor_score_delta,
        "armor_score_notes": armor_score_notes,
        "major_delta": major_delta,
        "major_notes": major_notes,
        "severe_delta": severe_delta,
        "severe_notes": severe_notes,
        "loadout_max_delta": loadout_max_delta,
        "loadout_notes": loadout_notes,
        "reinforced_specs": reinforced_specs,
        "weapon_attack_deltas": weapon_attack_deltas,
        "weapon_attack_notes": weapon_attack_notes,
        "weapon_damage_deltas": weapon_damage_deltas,
        "weapon_damage_notes": weapon_damage_notes,
        "primary_conditional_damage": primary_conditional_damage,
    }


def tier_for_level(level: int) -> int:
    """Official Daggerheart Tiers: L1 = Tier 1, L2-4 = Tier 2, L5-7 = Tier 3, L8-10 = Tier 4."""
    lvl = max(1, min(10, int(level)))
    if lvl == 1:
        return 1
    if lvl <= 4:
        return 2
    if lvl <= 7:
        return 3
    return 4


def scale_weapon_damage(damage_expr: str, proficiency: int) -> str:
    """Apply Daggerheart Proficiency to a weapon's damage dice expression.

    Examples:
        - `d8+1 phy` with prof 2 -> `2d8+1 phy`
        - `d8+d6 phy` (Brawler's Strike) with prof 3 -> `3d8+3d6 phy`
        - `2d6+3 mag` (already has explicit count) -> unchanged
    """
    expr = (damage_expr or "").strip()
    if not expr:
        return ""
    prof = max(1, int(proficiency or 1))
    return _DIE_TERM_RE.sub(lambda m: f"{prof}d{m.group(1)}", expr)


def evaluate_damage_severity(raw_damage: int, major: int, severe: int) -> dict[str, object]:
    """Classify incoming raw damage against Major & Severe thresholds (SRD p.20)."""
    dmg = max(0, int(raw_damage))
    if dmg <= 0:
        return {"severity": "None", "hp_loss": 0, "reduced_severity": "None", "reduced_hp_loss": 0}
    if dmg >= severe:
        return {"severity": "Severe", "hp_loss": 3, "reduced_severity": "Major", "reduced_hp_loss": 2}
    if dmg >= major:
        return {"severity": "Major", "hp_loss": 2, "reduced_severity": "Minor", "reduced_hp_loss": 1}
    return {"severity": "Minor", "hp_loss": 1, "reduced_severity": "None", "reduced_hp_loss": 0}


def _burden_hands(weapon: DaggerheartWeapon | None) -> int:
    if weapon is None:
        return 0
    low = (weapon.burden or "").lower()
    if "two" in low or "2" in low:
        return 2
    if "one" in low or "1" in low:
        return 1
    return 0


DAGGERHEART_RULES_REFERENCE: dict[str, object] = {
    "duality_outcomes": [
        {"outcome": "Critical Success", "rule": "Doubles on Hope & Fear dice — automatic success, gain 1 Hope, clear 1 Stress, and deal max possible die damage + rolled damage!"},
        {"outcome": "Success with Hope", "rule": "Total ≥ Difficulty and Hope > Fear — you succeed and gain 1 Hope."},
        {"outcome": "Success with Fear", "rule": "Total ≥ Difficulty and Fear > Hope — you succeed with a complication/cost; GM gains 1 Fear."},
        {"outcome": "Failure with Hope", "rule": "Total < Difficulty and Hope > Fear — you fail with a minor consequence, but still gain 1 Hope."},
        {"outcome": "Failure with Fear", "rule": "Total < Difficulty and Fear > Hope — things go badly; GM gains 1 Fear and makes a hard move."},
    ],
    "hope_uses": [
        "Help an Ally (1 Hope): roll a d6 Advantage Die and add to their roll.",
        "Utilize an Experience (1 Hope): add an applicable Experience modifier to your roll.",
        "Tag Team Roll (3 Hope, 1/session): combine actions with an ally and pick the better roll.",
        "Class Hope Feature (3 Hope): trigger your class's signature Hope Feature.",
    ],
    "ranges": [
        {"range": "Melee", "desc": "Within reach (touching / 1 sq)"},
        {"range": "Very Close", "desc": "5–10 ft (card length / 3 sq) — move to Melee free as part of an action"},
        {"range": "Close", "desc": "10–30 ft (pencil length / 6 sq) — move to Melee free as part of an action"},
        {"range": "Far", "desc": "30–100 ft (paper length / 12 sq) — Agility Roll required to sprint in danger"},
        {"range": "Very Far", "desc": "100–300 ft (13+ sq) — Agility Roll required to reposition in danger"},
    ],
    "death_moves": [
        {"move": "Blaze of Glory", "desc": "Take one final action that automatically critically succeeds (with GM approval), then cross the veil of death."},
        {"move": "Avoid Death", "desc": "Drop unconscious; roll Hope Die — if ≤ Level, gain a Scar (permanently cross out 1 Hope slot)."},
        {"move": "Risk It All", "desc": "Roll Duality Dice — if Hope > Fear, stay up and clear HP/Stress equal to Hope Die; if Fear > Hope, cross the veil of death; on doubles, clear ALL HP & Stress!"},
    ],
    "downtime_moves": {
        "Short Rest (Pick 2, max 3 in a row)": [
            "Tend to Wounds: Clear 1d4 + Tier Hit Points (self or ally).",
            "Clear Stress: Clear 1d4 + Tier Stress.",
            "Repair Armor: Clear 1d4 + Tier Armor Slots (self or ally).",
            "Prepare: Gain 1 Hope (or 2 Hope each if preparing with 1+ allies).",
        ],
        "Long Rest (Pick 2)": [
            "Tend to All Wounds: Clear ALL Hit Points (self or ally).",
            "Clear All Stress: Clear ALL Stress.",
            "Repair All Armor: Clear ALL Armor Slots (self or ally).",
            "Prepare: Gain 1 Hope (or 2 Hope each with allies).",
            "Work on a Project: Advance a long-term countdown.",
        ],
    },
}


class DaggerheartBuilder:
    """Pure schema -> view_data builder for `DaggerheartCharacter`."""

    def __init__(self, character: DaggerheartCharacter):
        self.c = character

    def build(self) -> dict:
        c = self.c
        tier = tier_for_level(c.level)

        has_armor = c.active_armor is not None and bool((c.active_armor.name or "").strip())
        base_traits: dict[str, int] = {key: int(getattr(c, key, 0)) for key, _lbl, _kw in DAGGERHEART_TRAITS}

        # Parse passive modifiers from equipped Active Armor, Primary Weapon, and Secondary Weapon
        eq = parse_daggerheart_equipment_modifiers(
            active_armor_name=c.active_armor.name if has_armor and c.active_armor else "",
            active_armor_feature=c.active_armor.feature if has_armor and c.active_armor else "",
            primary_weapon_name=c.primary_weapon.name if c.primary_weapon else "",
            primary_weapon_feature=c.primary_weapon.feature if c.primary_weapon else "",
            secondary_weapon_name=c.secondary_weapon.name if c.secondary_weapon else "",
            secondary_weapon_feature=c.secondary_weapon.feature if c.secondary_weapon else "",
            base_traits=base_traits,
            spellcast_trait=c.spellcast_trait,
            level=c.level,
            tier=tier,
        )

        # Traits list (Base + Equipment passive modifiers + active Beastform modifier)
        marked_set = {m.strip().lower() for m in (c.marked_traits or [])}
        trait_deltas: dict[str, int] = dict(eq["trait_deltas"])  # type: ignore[arg-type]
        trait_notes: dict[str, list[str]] = {k: list(v) for k, v in eq["trait_notes"].items()}  # type: ignore[union-attr]
        traits_map: dict[str, int] = dict(eq["effective_traits"])  # type: ignore[arg-type]

        # Active Martial Stance & Druid Beastform catalog resolution
        stances_by_key = {str(s["title"]).lower(): s for s in get_daggerheart_martial_stances()}
        bfs_by_key = {str(b["title"]).lower(): b for b in get_daggerheart_beastforms()}

        active_stance_name = (c.active_stance or "").strip()
        active_stance_info: dict[str, object] | None = None
        if active_stance_name:
            st_match = stances_by_key.get(active_stance_name.lower())
            if st_match:
                active_stance_info = dict(st_match)
            else:
                active_stance_info = {"title": active_stance_name, "tier": tier, "cost": "1 Focus", "body_md": ""}

        active_bf_name = (c.active_beastform or "").strip()
        active_beastform_info: dict[str, object] | None = None
        bf_evasion_delta = 0
        bf_evasion_notes: list[str] = []
        bf_thresh_delta = 0
        bf_thresh_notes: list[str] = []
        if active_bf_name:
            bf_match = bfs_by_key.get(active_bf_name.lower())
            if bf_match:
                bf_info = dict(bf_match)
                if bf_info.get("damage_raw"):
                    bf_info["damage_scaled"] = scale_weapon_damage(str(bf_info["damage_raw"]), c.proficiency)
                else:
                    bf_info["damage_scaled"] = ""
                active_beastform_info = bf_info
                bf_tk = str(bf_info.get("trait_key") or "")
                bf_tb = int(bf_info.get("trait_bonus") or 0)
                if bf_tk and bf_tb and bf_tk in trait_deltas:
                    trait_deltas[bf_tk] += bf_tb
                    traits_map[bf_tk] += bf_tb
                    trait_notes[bf_tk].append(f"Beastform: {bf_info['title']} ({_fmt_signed(bf_tb)})")
                bf_eb = int(bf_info.get("evasion_bonus") or 0)
                if bf_eb:
                    bf_evasion_delta += bf_eb
                    bf_evasion_notes.append(f"Beastform: {bf_info['title']} ({_fmt_signed(bf_eb)})")
                if str(bf_info["title"]).lower() == "powerful beast":
                    bf_thresh_delta += 2
                    bf_thresh_notes.append("Beastform: Powerful Beast (Thick Hide +2)")
            else:
                active_beastform_info = {
                    "title": active_bf_name,
                    "tier": tier,
                    "stats": "",
                    "attack": "",
                    "damage_scaled": "",
                    "body_md": "",
                }

        # Active Martial Stance passive modifiers (Reliable +1 atk, Aggressive -1 Evasion, Anchored +2 Thresholds)
        stance_evasion_delta = 0
        stance_evasion_notes: list[str] = []
        stance_thresh_delta = 0
        stance_thresh_notes: list[str] = []
        stance_atk_delta = 0
        stance_atk_notes: list[str] = []
        if active_stance_info:
            st_low = str(active_stance_info["title"]).lower()
            if st_low == "aggressive":
                stance_evasion_delta = -1
                stance_evasion_notes.append("Stance: Aggressive (−1)")
            elif st_low == "anchored":
                stance_thresh_delta = 2
                stance_thresh_notes.append("Stance: Anchored (+2)")
            elif st_low == "reliable":
                stance_atk_delta = 1
                stance_atk_notes.append("Stance: Reliable (+1)")

        # Brawler "I Am the Weapon": +1 Evasion while no other Active Weapons are equipped
        is_brawler = c.hero_class.strip().lower() == "brawler" or c.multiclass_class.strip().lower() == "brawler"
        brawler_unarmed_evasion = 1 if (is_brawler and c.primary_weapon is None and c.secondary_weapon is None) else 0
        brawler_evasion_notes = ["I Am the Weapon (unarmed +1)"] if brawler_unarmed_evasion else []

        traits_list = []
        for key, label, keywords in DAGGERHEART_TRAITS:
            base_val = base_traits[key]
            eq_delta = trait_deltas[key]
            val = traits_map[key]
            t_tip = ""
            if trait_notes[key]:
                t_tip = f"Base {_fmt_signed(base_val)} • " + " • ".join(trait_notes[key]) + f" = {_fmt_signed(val)}"
            traits_list.append(
                {
                    "key": key,
                    "label": label,
                    "keywords": keywords,
                    "base_value": base_val,
                    "equip_bonus": eq_delta,
                    "value": val,
                    "display": f"+{val}" if val >= 0 else str(val),
                    "marked": key in marked_set,
                    "tooltip": t_tip,
                }
            )

        # Effective Evasion (Base + Equipment + Beastform + Stance + Brawler Unarmed + Manual Bonus)
        evasion_equip = int(eq["evasion_delta"]) + bf_evasion_delta + stance_evasion_delta + brawler_unarmed_evasion  # type: ignore[operator]
        evasion_notes: list[str] = (
            list(eq["evasion_notes"]) + bf_evasion_notes + stance_evasion_notes + brawler_evasion_notes  # type: ignore[arg-type]
        )
        evasion = max(0, int(c.evasion_base) + evasion_equip + int(c.evasion_bonus))
        ev_parts = [f"Base {int(c.evasion_base)}"] + evasion_notes
        if int(c.evasion_bonus) != 0:
            ev_parts.append(f"Manual {_fmt_signed(int(c.evasion_bonus))}")
        evasion_tooltip = " • ".join(ev_parts) + f" = {evasion}" if len(ev_parts) > 1 else ""

        # Effective Armor Score (hard cap 12 per SRD p.29)
        base_armor_score = int(c.active_armor.base_armor_score) if has_armor and c.active_armor else 0
        armor_score_equip = int(eq["armor_score_delta"])  # type: ignore[arg-type]
        armor_score_notes: list[str] = list(eq["armor_score_notes"])  # type: ignore[arg-type]
        armor_score_raw = base_armor_score + armor_score_equip + int(c.armor_score_bonus)
        armor_score = max(0, min(12, armor_score_raw))
        armor_marked = max(0, min(armor_score, int(c.armor_slots_marked)))
        armor_remaining = max(0, armor_score - armor_marked)

        arm_parts = [
            f"{c.active_armor.name} Base {base_armor_score}" if has_armor and c.active_armor else "Unarmored Base 0"
        ] + armor_score_notes
        if int(c.armor_score_bonus) != 0:
            arm_parts.append(f"Manual {_fmt_signed(int(c.armor_score_bonus))}")
        armor_score_tooltip = ""
        if len(arm_parts) > 1 or armor_score_raw > 12:
            cap_note = " (capped at 12)" if armor_score_raw > 12 else ""
            armor_score_tooltip = " • ".join(arm_parts) + f" = {armor_score}{cap_note}"

        # Damage Thresholds (SRD p.29: Armored = base + level + equip + stance/form + manual; Unarmored = level / 2*level + ...)
        major_equip = int(eq["major_delta"]) + stance_thresh_delta + bf_thresh_delta  # type: ignore[operator]
        severe_equip = int(eq["severe_delta"]) + stance_thresh_delta + bf_thresh_delta  # type: ignore[operator]
        major_notes: list[str] = list(eq["major_notes"]) + stance_thresh_notes + bf_thresh_notes  # type: ignore[arg-type]
        severe_notes: list[str] = list(eq["severe_notes"]) + stance_thresh_notes + bf_thresh_notes  # type: ignore[arg-type]

        # Reinforced armor (e.g. Irontree Breastplate): +2 thresholds while last Armor Slot is marked
        for src_name, feat_name, r_delta in eq["reinforced_specs"]:  # type: ignore[attr-defined]
            if armor_score > 0 and armor_marked >= armor_score:
                r_note = _format_source_note(src_name, feat_name, r_delta, "all armor slots marked")
                major_equip += r_delta
                severe_equip += r_delta
                major_notes.append(r_note)
                severe_notes.append(r_note)

        if has_armor and c.active_armor:
            major_base = int(c.active_armor.base_major)
            severe_base = int(c.active_armor.base_severe)
            major_threshold = max(1, major_base + c.level + major_equip + int(c.major_threshold_bonus))
            severe_threshold = max(
                major_threshold + 1,
                severe_base + c.level + severe_equip + int(c.severe_threshold_bonus),
            )
            maj_parts = [f"{c.active_armor.name} Base {major_base}", f"Level +{c.level}"] + major_notes
            sev_parts = [f"{c.active_armor.name} Base {severe_base}", f"Level +{c.level}"] + severe_notes
        else:
            major_threshold = max(1, c.level + major_equip + int(c.major_threshold_bonus))
            severe_threshold = max(
                major_threshold + 1,
                (2 * c.level) + severe_equip + int(c.severe_threshold_bonus),
            )
            maj_parts = [f"Unarmored Level {c.level}"] + major_notes
            sev_parts = [f"Unarmored 2×Level {2 * c.level}"] + severe_notes

        if int(c.major_threshold_bonus) != 0:
            maj_parts.append(f"Manual {_fmt_signed(int(c.major_threshold_bonus))}")
        if int(c.severe_threshold_bonus) != 0:
            sev_parts.append(f"Manual {_fmt_signed(int(c.severe_threshold_bonus))}")

        major_threshold_tooltip = " • ".join(maj_parts) + f" = {major_threshold}"
        severe_threshold_tooltip = " • ".join(sev_parts) + f" = {severe_threshold}"
        has_threshold_equip_mod = bool(major_notes or severe_notes)

        loadout_max = max(1, 5 + int(eq["loadout_max_delta"]))  # type: ignore[arg-type]
        loadout_notes: list[str] = list(eq["loadout_notes"])  # type: ignore[arg-type]

        # HP, Stress, Hope & Scars (upward marking with remaining shown clearly)
        hp_marked = max(0, min(c.hp_max, int(c.hp_marked)))
        hp_remaining = max(0, c.hp_max - hp_marked)
        stress_marked = max(0, min(c.stress_max, int(c.stress_marked)))
        stress_remaining = max(0, c.stress_max - stress_marked)
        stress_full = stress_marked >= c.stress_max
        hp_full = hp_marked >= c.hp_max

        comp = c.companion
        tr = comp.training
        light_in_dark = bool(comp.enabled and tr.light_in_the_dark)
        hope_total_slots = 7 if light_in_dark else 6
        hope_max = max(0, hope_total_slots - max(0, min(6, int(c.scars))))
        hope_current = max(0, min(hope_max, int(c.hope_current)))

        # Derived Beastbound Companion view (base stats + Training bonuses)
        comp_evasion_bonus = int(tr.aware) * 2
        comp_evasion = max(0, int(comp.evasion) + comp_evasion_bonus)
        comp_evasion_tooltip = (
            f"Base {int(comp.evasion)} • Aware (×{int(tr.aware)}) +{comp_evasion_bonus} = {comp_evasion}"
            if comp_evasion_bonus
            else "Starts at 10 (+2 per Aware training)"
        )
        comp_stress_bonus = int(tr.resilient)
        comp_stress_max = max(1, int(comp.stress_max) + comp_stress_bonus)
        comp_stress_marked = max(0, min(comp_stress_max, int(comp.stress_marked)))
        comp_stress_remaining = max(0, comp_stress_max - comp_stress_marked)
        comp_stress_full = comp_stress_marked >= comp_stress_max
        comp_stress_tooltip = (
            f"Base {int(comp.stress_max)} • Resilient +{comp_stress_bonus} = {comp_stress_max}"
            if comp_stress_bonus
            else "Starts at 3 (+1 per Resilient training). Marking the last Stress sends your companion out of the scene until your next Long Rest."
        )
        comp_die = (comp.damage_die or "d6").strip()
        comp_dmg_scaled = scale_weapon_damage(f"{comp_die} phy", c.proficiency)
        comp_dmg_tooltip = f"Uses Ranger Proficiency ({c.proficiency}) × {comp_die} = {comp_dmg_scaled}"
        comp_training_total = (
            int(tr.intelligent)
            + int(bool(tr.light_in_the_dark))
            + int(bool(tr.creature_comfort))
            + int(bool(tr.armored))
            + int(tr.vicious)
            + int(tr.resilient)
            + int(bool(tr.bonded))
            + int(tr.aware)
        )
        companion_view = {
            "enabled": bool(comp.enabled),
            "name": comp.name,
            "species": comp.species,
            "evasion_base": int(comp.evasion),
            "evasion_bonus": comp_evasion_bonus,
            "evasion": comp_evasion,
            "evasion_tooltip": comp_evasion_tooltip,
            "stress_base_max": int(comp.stress_max),
            "stress_bonus": comp_stress_bonus,
            "stress_max": comp_stress_max,
            "stress_marked": comp_stress_marked,
            "stress_remaining": comp_stress_remaining,
            "stress_full": comp_stress_full,
            "stress_tooltip": comp_stress_tooltip,
            "attack_name": comp.attack_name or "Strike",
            "attack_range": comp.attack_range or "Melee",
            "damage_die": comp_die,
            "damage_scaled": comp_dmg_scaled,
            "damage_tooltip": comp_dmg_tooltip,
            "training_total": comp_training_total,
            "light_in_the_dark": light_in_dark,
        }

        # Active Domains (including optional Multiclass domain)
        active_domains: list[dict[str, str]] = []
        seen_dom: set[str] = set()
        for dom in list(c.domains or []) + ([c.multiclass_domain] if c.multiclass_domain else []):
            clean_dom = (dom or "").strip()
            if clean_dom and clean_dom.lower() not in seen_dom:
                seen_dom.add(clean_dom.lower())
                active_domains.append(
                    {"name": clean_dom, "color": DAGGERHEART_DOMAINS.get(clean_dom, "#A855F7")}
                )

        # Weapon views with Proficiency-scaled dice, passive attack/damage modifiers & Burden calculation
        w_atk_deltas: dict[str, int] = eq["weapon_attack_deltas"]  # type: ignore[assignment]
        w_atk_notes: dict[str, list[str]] = eq["weapon_attack_notes"]  # type: ignore[assignment]
        w_dmg_deltas: dict[str, int] = eq["weapon_damage_deltas"]  # type: ignore[assignment]
        w_dmg_notes: dict[str, list[str]] = eq["weapon_damage_notes"]  # type: ignore[assignment]
        primary_cond_dmg: list[dict[str, object]] = list(eq["primary_conditional_damage"])  # type: ignore[arg-type]

        def _weapon_view(w: DaggerheartWeapon | None, slot: str | None = None) -> dict | None:
            if w is None:
                return None
            trait_key = (w.trait or "").strip().lower()
            t_mod = traits_map.get(trait_key, 0)
            atk_bonus = (w_atk_deltas.get(slot, 0) if slot in ("primary", "secondary") else 0) + stance_atk_delta
            atk_notes = (list(w_atk_notes.get(slot, [])) if slot in ("primary", "secondary") else []) + list(stance_atk_notes)
            atk_total = t_mod + atk_bonus
            atk_tooltip = ""
            if atk_notes or (trait_key in trait_notes and trait_notes[trait_key]):
                parts = [f"{w.trait} {_fmt_signed(t_mod)}"] + list(atk_notes)
                atk_tooltip = " • ".join(parts) + f" = {_fmt_signed(atk_total)}"

            base_scaled = scale_weapon_damage(w.damage, c.proficiency)
            dmg_bonus = w_dmg_deltas.get(slot, 0) if slot in ("primary", "secondary") else 0
            dmg_notes = w_dmg_notes.get(slot, []) if slot in ("primary", "secondary") else []
            dmg_scaled = _apply_flat_damage_bonus(base_scaled, dmg_bonus) if dmg_bonus else base_scaled
            dmg_tooltip = ""
            if dmg_notes:
                dmg_tooltip = f"Base ({base_scaled}) • " + " • ".join(dmg_notes) + f" = {dmg_scaled}"

            return {
                "id": w.id,
                "name": w.name,
                "category": w.category,
                "tier": w.tier,
                "trait": w.trait,
                "trait_mod": f"+{t_mod}" if t_mod >= 0 else str(t_mod),
                "attack_bonus": atk_bonus,
                "attack_mod": atk_total,
                "attack_mod_display": f"+{atk_total}" if atk_total >= 0 else str(atk_total),
                "attack_tooltip": atk_tooltip,
                "range": w.range,
                "damage_raw": w.damage,
                "damage_scaled": dmg_scaled,
                "damage_bonus": dmg_bonus,
                "damage_tooltip": dmg_tooltip,
                "conditional_damage_bonuses": primary_cond_dmg if slot == "primary" else [],
                "burden": w.burden,
                "hands": _burden_hands(w),
                "feature": w.feature,
                "is_custom": w.is_custom,
            }

        primary_view = _weapon_view(c.primary_weapon, "primary")
        secondary_view = _weapon_view(c.secondary_weapon, "secondary")
        inv_weapon_views = [_weapon_view(w, None) for w in (c.inventory_weapons or [])]
        total_hands = _burden_hands(c.primary_weapon) + _burden_hands(c.secondary_weapon)
        # Warrior's Combat Training ignores burden; everyone else maxes at 2 hands.
        burden_warning = total_hands > 2 and c.hero_class.strip().lower() != "warrior"

        # Heritage & Class display
        ancestry_display = (
            f"{c.ancestry} / {c.mixed_ancestry}" if c.mixed_ancestry.strip() else c.ancestry
        )
        heritage_bits = [b for b in (c.community, ancestry_display, c.transformation) if b and b.strip()]
        heritage_display = " • ".join(heritage_bits)
        class_display = f"{c.hero_class} ({c.subclass})" if c.subclass else c.hero_class
        if c.multiclass_class:
            mc = f"{c.multiclass_class} ({c.multiclass_subclass})" if c.multiclass_subclass else c.multiclass_class
            class_display = f"{class_display} / {mc}"

        # Gold summary
        g = c.gold
        total_handfuls_equiv = (g.chests * 100) + (g.bags * 10) + g.handfuls + (g.coins / 10.0 if g.use_coins else 0.0)
        gold_parts = []
        if g.chests:
            gold_parts.append(f"{g.chests} Chest" + ("s" if g.chests != 1 else ""))
        if g.bags:
            gold_parts.append(f"{g.bags} Bag" + ("s" if g.bags != 1 else ""))
        if g.handfuls or not gold_parts:
            gold_parts.append(f"{g.handfuls} Handful" + ("s" if g.handfuls != 1 else ""))
        if g.use_coins and g.coins:
            gold_parts.append(f"{g.coins} Coin" + ("s" if g.coins != 1 else ""))

        return {
            "style": c.style.value,
            "top_bar": {
                "name": c.name,
                "pronouns": c.pronouns,
                "heritage_display": heritage_display,
                "ancestry_display": ancestry_display,
                "community": c.community,
                "transformation": c.transformation,
                "hero_class": c.hero_class,
                "subclass": c.subclass,
                "class_display": class_display,
                "level": c.level,
                "tier": tier,
                "tier_label": f"Tier {tier}",
                "evasion": evasion,
                "evasion_equip_bonus": evasion_equip,
                "evasion_tooltip": evasion_tooltip,
                "armor_score": armor_score,
                "armor_score_equip_bonus": armor_score_equip,
                "armor_score_tooltip": armor_score_tooltip,
                "armor_marked": armor_marked,
                "armor_remaining": armor_remaining,
                "hp_marked": hp_marked,
                "hp_max": c.hp_max,
                "hp_remaining": hp_remaining,
                "hp_full": hp_full,
                "stress_marked": stress_marked,
                "stress_max": c.stress_max,
                "stress_remaining": stress_remaining,
                "stress_full": stress_full,
                "hope_current": hope_current,
                "hope_max": hope_max,
                "hope_total_slots": hope_total_slots,
                "hope_light_in_the_dark": light_in_dark,
                "scars": c.scars,
                "proficiency": c.proficiency,
                "domains": active_domains,
                "spellcast_trait": c.spellcast_trait,
                "short_rests_since_long": c.short_rests_since_long,
                "loadout_max": loadout_max,
                "loadout_notes": loadout_notes,
            },
            "traits": traits_list,
            "traits_map": traits_map,
            "vitals": {
                "evasion": evasion,
                "evasion_base": c.evasion_base,
                "evasion_bonus": c.evasion_bonus,
                "evasion_equip_bonus": evasion_equip,
                "evasion_tooltip": evasion_tooltip,
                "armor_score": armor_score,
                "armor_score_equip_bonus": armor_score_equip,
                "armor_score_tooltip": armor_score_tooltip,
                "armor_marked": armor_marked,
                "armor_remaining": armor_remaining,
                "hp_marked": hp_marked,
                "hp_max": c.hp_max,
                "hp_remaining": hp_remaining,
                "hp_full": hp_full,
                "stress_marked": stress_marked,
                "stress_max": c.stress_max,
                "stress_remaining": stress_remaining,
                "stress_full": stress_full,
                "hope_current": hope_current,
                "hope_max": hope_max,
                "hope_total_slots": hope_total_slots,
                "hope_light_in_the_dark": light_in_dark,
                "scars": c.scars,
                "major_threshold": major_threshold,
                "severe_threshold": severe_threshold,
                "major_equip_bonus": major_equip,
                "severe_equip_bonus": severe_equip,
                "major_threshold_tooltip": major_threshold_tooltip,
                "severe_threshold_tooltip": severe_threshold_tooltip,
                "has_threshold_equip_mod": has_threshold_equip_mod,
                "loadout_max": loadout_max,
                "loadout_notes": loadout_notes,
                "unarmored": not has_armor,
            },
            "combat": {
                "proficiency": c.proficiency,
                "primary_weapon": primary_view,
                "secondary_weapon": secondary_view,
                "inventory_weapons": inv_weapon_views,
                "total_hands": total_hands,
                "burden_warning": burden_warning,
                "active_armor": c.active_armor.model_dump() if has_armor and c.active_armor else None,
            },
            "gold": {
                "coins": g.coins,
                "handfuls": g.handfuls,
                "bags": g.bags,
                "chests": g.chests,
                "use_coins": g.use_coins,
                "summary": ", ".join(gold_parts),
                "total_handfuls_equiv": round(total_handfuls_equiv, 1),
                "over_chest_limit": g.chests > 1,
            },
            "companion": companion_view,
            "active_stance_info": active_stance_info,
            "active_beastform_info": active_beastform_info,
            "domains": active_domains,
            "rules_reference": DAGGERHEART_RULES_REFERENCE,
        }
