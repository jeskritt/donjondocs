"""
AI Helper Docstring
Purpose: Pure schema → view-model builder for Shadowrun: Anarchy 2.0 (`AnarchyCharacter`). Computes Essence & cumulative threshold alerts, metatype caps, Skill/Specialization Dice Pools & Risk Reduction (`RR`, capped at 3), Wound Monitor box counts & precalculated Physical/Mental Wound Thresholds, dynamic `STR+X` Weapon DVs, Nuyen character-cost breakdown, and the official Risk/Glitch reference table.
Interactions:
- `app.schemas.shadowrun_anarchy.AnarchyCharacter`: input model.
- `app.builders.__init__.get_builder`: dispatches `SheetStyle.SHADOWRUN_ANARCHY_2` here.
- `app.ui.components.sheet_anarchy.*`: consumes the `view_data` dict produced by `build()`.
"""

from __future__ import annotations

import re
from typing import Any

from app.schemas.shadowrun_anarchy import (
    METATYPE_RULES,
    AmpType,
    AnarchyCharacter,
    Metatype,
)

# Risk Dice & Glitch reference table (Shadowrun: Anarchy 2.0 sheet, p. 322).
RISK_TABLE: list[dict[str, str]] = [
    {"rr": "0", "low": "1 die", "normal": "2 dice", "high": "4 dice", "extreme": "6+ dice"},
    {"rr": "1", "low": "3 dice", "normal": "5 dice", "high": "7 dice", "extreme": "10+ dice"},
    {"rr": "2", "low": "5 dice", "normal": "8 dice", "high": "11 dice", "extreme": "13+ dice"},
    {"rr": "3", "low": "8 dice", "normal": "12 dice", "high": "15 dice", "extreme": "N/A"},
]

GLITCH_SCALE = "Remaining 1s: 0 = no effect · 1 = minor glitch · 2 = critical glitch (+1 Edge) · 3+ = disaster (+2 Edge)"

_ATTR_FORMULA_RE = re.compile(
    r"^\s*\(?\s*(STR|AGI|WIL|LOG|CHA)\s*(?:([+-])\s*(\d+))?\s*\)?\s*$",
    re.IGNORECASE,
)
_QUALIFIED_SPEC_RE = re.compile(r"^\s*(.+?)\s*\(\s*(.+?)\s*\)\s*$")

# Canonical skill display order by category.
SKILL_CATEGORY_ORDER = ("General", "Fighting", "Technical", "Social", "Magic")

# Unambiguous canonical specialization -> (parent_skill_lower, allowed_attrs)
# derived from Shadowrun: Anarchy 2.0 Core (data/sra2/skills.json).
# Note: "matrix" is intentionally omitted because both Network and Perception
# have a "Matrix" specialization (use qualified "Network (Matrix)" / "Perception (Matrix)").
_CANONICAL_SPEC_LOOKUP: dict[str, tuple[str, tuple[str, ...]]] = {
    # Athletics
    "climbing": ("athletics", ("STR",)),
    "parkour": ("athletics", ("AGI",)),
    "ranged defense": ("athletics", ("AGI",)),
    "running": ("athletics", ("STR",)),
    "swimming": ("athletics", ("STR",)),
    # Close Combat
    "unarmed": ("close combat", ("AGI",)),
    "blades": ("close combat", ("AGI",)),
    "clubs": ("close combat", ("AGI",)),
    "defense": ("close combat", ("AGI",)),
    "astral combat": ("close combat", ("WIL",)),
    # Conjuring
    "banishing": ("conjuring", ("LOG", "CHA")),
    "spirits of air": ("conjuring", ("LOG", "CHA")),
    "spirits of beasts": ("conjuring", ("LOG", "CHA")),
    "spirits of earth": ("conjuring", ("LOG", "CHA")),
    "spirits of fire": ("conjuring", ("LOG", "CHA")),
    "spirits of kin": ("conjuring", ("LOG", "CHA")),
    "spirits of plants": ("conjuring", ("LOG", "CHA")),
    "spirits of water": ("conjuring", ("LOG", "CHA")),
    # Cracking
    "backdoor": ("cracking", ("LOG",)),
    "brute force": ("cracking", ("LOG",)),
    "cybercombat": ("cracking", ("WIL",)),
    # Electronics
    "matrix protection": ("electronics", ("LOG",)),
    "matrix search": ("electronics", ("LOG",)),
    "personal electronics": ("electronics", ("LOG",)),
    # Engineering
    "cybernetics b&r": ("engineering", ("LOG",)),
    "drones b&r": ("engineering", ("LOG",)),
    "electronics b&r": ("engineering", ("LOG",)),
    "mechanical b&r": ("engineering", ("LOG",)),
    "vehicles b&r": ("engineering", ("LOG",)),
    "electronic warfare": ("engineering", ("LOG",)),
    "demolitions": ("engineering", ("LOG",)),
    "remote-controlled weapons": ("engineering", ("LOG",)),
    # Influence
    "bluff": ("influence", ("CHA",)),
    "etiquette": ("influence", ("CHA",)),
    "impersonation": ("influence", ("CHA",)),
    "intimidation": ("influence", ("CHA",)),
    "negotiation": ("influence", ("CHA",)),
    # Network
    "academic": ("network", ("CHA",)),
    "corporate": ("network", ("CHA",)),
    "criminal": ("network", ("CHA",)),
    "engineering": ("network", ("CHA",)),
    "government": ("network", ("CHA",)),
    "magic": ("network", ("CHA",)),
    "media": ("network", ("CHA",)),
    "medical": ("network", ("CHA",)),
    "street": ("network", ("CHA",)),
    # Perception
    "astral": ("perception", ("LOG",)),
    "physical": ("perception", ("LOG",)),
    "social": ("perception", ("LOG",)),
    # Piloting
    "bikes": ("piloting", ("AGI",)),
    "cars": ("piloting", ("AGI",)),
    "trucks": ("piloting", ("AGI",)),
    "water vehicles": ("piloting", ("AGI",)),
    "flying vehicles": ("piloting", ("AGI",)),
    "ground drones": ("piloting", ("AGI",)),
    "water drones": ("piloting", ("AGI",)),
    "flying drones": ("piloting", ("AGI",)),
    # Ranged Weapons
    "throwing weapons": ("ranged weapons", ("AGI",)),
    "archery": ("ranged weapons", ("AGI",)),
    "pistols": ("ranged weapons", ("AGI",)),
    "submachine guns": ("ranged weapons", ("AGI",)),
    "rifles": ("ranged weapons", ("AGI",)),
    "grenade launchers": ("ranged weapons", ("AGI",)),
    "heavy weapons": ("ranged weapons", ("AGI",)),
    "mounted weapons": ("ranged weapons", ("AGI",)),
    # Sorcery
    "counterspelling": ("sorcery", ("WIL",)),
    "combat spells": ("sorcery", ("WIL",)),
    "detection spells": ("sorcery", ("WIL",)),
    "health spells": ("sorcery", ("WIL",)),
    "illusion spells": ("sorcery", ("WIL",)),
    "manipulation spells": ("sorcery", ("WIL",)),
    # Stealth
    "astral sneaking": ("stealth", ("AGI",)),
    "matrix sneaking": ("stealth", ("LOG",)),
    "physical sneaking": ("stealth", ("AGI",)),
    "palming": ("stealth", ("AGI",)),
    "lockpicking": ("stealth", ("AGI", "LOG")),
    # Survival
    "animals": ("survival", ("CHA",)),
    "composure": ("survival", ("WIL",)),
    "first aid": ("survival", ("LOG",)),
    "navigation": ("survival", ("LOG",)),
    "wilderness": ("survival", ("LOG",)),
}


def _parse_qualified_spec(raw_target: str) -> tuple[str, str] | None:
    """Parse 'Stealth (lockpicking)' -> ('Stealth', 'lockpicking'), or None if unqualified."""
    m = _QUALIFIED_SPEC_RE.match(raw_target or "")
    if not m:
        return None
    skill_part = m.group(1).strip()
    spec_part = m.group(2).strip()
    if not skill_part or not spec_part:
        return None
    return skill_part, spec_part


class ShadowrunAnarchyBuilder:
    """Transform an `AnarchyCharacter` into a render-ready view-model dict."""

    def __init__(self, character: AnarchyCharacter):
        self.c = character

    def _attr_map(self) -> dict[str, int]:
        return {
            "STR": self.c.strength,
            "AGI": self.c.agility,
            "WIL": self.c.willpower,
            "LOG": self.c.logic,
            "CHA": self.c.charisma,
        }

    def _metatype_info(self) -> dict[str, Any]:
        return METATYPE_RULES.get(self.c.metatype, METATYPE_RULES[Metatype.HUMAN])

    def _compute_essence(self) -> dict[str, Any]:
        lost = sum(max(0.0, float(a.essence_cost or 0.0)) for a in self.c.shadow_amps)
        current = round(max(0.0, 6.0 - lost), 2)
        penalties: list[str] = []
        magic_cancel = 0
        heal_cancel = 0
        if current <= 5:
            magic_cancel += 1
        if current <= 4:
            heal_cancel += 1
        if current <= 3:
            magic_cancel += 1
        if current <= 2:
            heal_cancel += 1
        if magic_cancel:
            penalties.append(f"Cancel {magic_cancel} hit{'s' if magic_cancel > 1 else ''} on magic Tests")
        if heal_cancel:
            penalties.append(f"Cancel {heal_cancel} hit{'s' if heal_cancel > 1 else ''} on healing Tests")
        if current <= 1:
            penalties.append("Disadvantage on most social Tests")
        if current <= 0:
            penalties.append("Essence depleted (character dies)")

        # Display clean "6" or "3.5" instead of "6.0".
        display = f"{current:g}"
        return {
            "current": current,
            "lost": round(lost, 2),
            "display": display,
            "penalties": penalties,
            "is_critical": current <= 1,
        }

    def _infer_amp_init_tier(self, amp) -> tuple[int, str]:
        """Infer Initiative Enhancement (tier 0..3, realm) from structured effects or known Amp prose."""
        best_tier = 0
        best_realm = "all"

        def _norm_realm(raw: str) -> str:
            low = (raw or "").strip().lower()
            if "vr" in low or "virtual" in low or "matrix" in low or "jumped" in low:
                return "vr"
            if "astral" in low:
                return "astral"
            if "phys" in low:
                return "physical"
            return "all"

        for eff in amp.effects:
            if eff.kind == "initiative_enhancement":
                t = max(0, min(3, int(eff.value or 0)))
                if t > best_tier:
                    best_tier = t
                    best_realm = _norm_realm(eff.target)

        if best_tier > 0:
            return best_tier, best_realm

        # Backward-compatible text fallback for pre-existing characters/JSONs (e.g. Kestrel).
        text = f"{amp.name} {amp.body_md}".lower()
        has_extra_action = (
            "+1 action per narration" in text
            or "+1 action by narration" in text
            or "+1 action/narration" in text
        )
        has_unlimited = (
            "unlimited additional actions" in text
            or "unlimited extra actions" in text
            or "no limit on extra actions" in text
            or "no limits on extra actions" in text
        )
        has_two_edge = "+2 edge per action scene" in text or "+2 edge/scene" in text
        has_one_edge = (
            "+1 edge per action scene" in text
            or "+1 edge/scene" in text
            or "+1 edge per cracking scene" in text
        )

        inferred = 0
        if has_two_edge and has_extra_action:
            inferred = 3
        elif has_extra_action:
            inferred = 2
        elif has_one_edge and has_unlimited:
            inferred = 1
        elif any(k in text for k in ("wired reflexes", "synaptic booster", "improved reflexes")):
            inferred = 2
        elif "reflexes boost" in text:
            inferred = 1

        if inferred > 0:
            realm = "all"
            if "while in vr" in text or "while jumped-in" in text or "cyberjack" in text or "milrig" in text:
                realm = "vr"
            elif "astral" in text and "physical" not in text:
                realm = "astral"
            elif "physical only" in text or "physical world" in text:
                realm = "physical"
            return inferred, realm
        return 0, "all"

    def _collect_amp_modifiers(self) -> dict[str, Any]:
        rr_attr: dict[str, int] = {}
        rr_skill: dict[str, int] = {}
        rr_spec: dict[str, int] = {}
        rr_spec_entries: dict[tuple[str | None, str], dict[str, Any]] = {}
        armor_bonus = 0
        extra_light = 0
        extra_serious = 0
        unarmed_dv_bonus = 0
        mental_protection = 0
        best_init_tier = 0
        best_init_realm = "all"
        best_init_source = ""

        for amp in self.c.shadow_amps:
            amp_tier, amp_realm = self._infer_amp_init_tier(amp)
            # SRA2 p. 61: Initiative enhancements from different sources do not stack; only the best applies.
            if amp_tier > best_init_tier or (
                amp_tier == best_init_tier and amp_tier > 0 and best_init_realm != "all" and amp_realm == "all"
            ):
                best_init_tier = amp_tier
                best_init_realm = amp_realm
                best_init_source = amp.name
            for eff in amp.effects:
                val = int(eff.value or 0)
                target_raw = (eff.target or "").strip()
                target_norm = target_raw.lower()
                if eff.kind == "rr_attr" and target_norm:
                    rr_attr[target_norm.upper()] = rr_attr.get(target_norm.upper(), 0) + val
                elif eff.kind == "rr_skill" and target_norm:
                    rr_skill[target_norm] = rr_skill.get(target_norm, 0) + val
                elif eff.kind == "rr_spec" and target_norm:
                    parsed = _parse_qualified_spec(target_raw)
                    if parsed is not None:
                        skill_part, spec_part = parsed
                        skill_k = skill_part.lower()
                        spec_k = spec_part.lower()
                        qual_k = f"{skill_k} ({spec_k})"
                        rr_spec[qual_k] = rr_spec.get(qual_k, 0) + val
                        entry_key: tuple[str | None, str] = (skill_k, spec_k)
                        display_spec = spec_part
                    else:
                        spec_k = target_norm
                        rr_spec[spec_k] = rr_spec.get(spec_k, 0) + val
                        canonical = _CANONICAL_SPEC_LOOKUP.get(spec_k)
                        entry_key = (canonical[0] if canonical else None, spec_k)
                        display_spec = target_raw
                    if val > 0:
                        existing = rr_spec_entries.get(entry_key)
                        if existing is None:
                            rr_spec_entries[entry_key] = {
                                "skill_key": entry_key[0],
                                "spec_key": entry_key[1],
                                "display_name": display_spec,
                                "raw_target": target_raw,
                                "value": val,
                                "sources": [amp.name],
                            }
                        else:
                            existing["value"] += val
                            if amp.name not in existing["sources"]:
                                existing["sources"].append(amp.name)
                elif eff.kind == "armor_bonus":
                    armor_bonus += val
                elif eff.kind == "light_wound_box":
                    extra_light += val
                elif eff.kind == "serious_wound_box":
                    extra_serious += val
                elif eff.kind == "unarmed_dv_bonus":
                    unarmed_dv_bonus += val
                elif eff.kind == "mental_protection":
                    mental_protection += val

        return {
            "rr_attr": rr_attr,
            "rr_skill": rr_skill,
            "rr_spec": rr_spec,
            "rr_spec_entries": list(rr_spec_entries.values()),
            # Rules p. 64: Armor +1 (max +1), +1 light box (max +1), +1 serious box (max +1)
            "armor_bonus": min(1, max(0, armor_bonus)),
            "extra_light": min(1, max(0, extra_light)),
            "extra_serious": min(1, max(0, extra_serious)),
            "unarmed_dv_bonus": min(2, max(0, unarmed_dv_bonus)),
            "mental_protection": max(0, mental_protection),
            "init_tier": best_init_tier,
            "init_realm": best_init_realm,
            "init_source": best_init_source,
        }

    def _compute_wounds(self, mods: dict[str, Any]) -> dict[str, Any]:
        light_max = 2 + mods["extra_light"]
        serious_max = 1 + mods["extra_serious"]

        # Normalize box lists to the derived box count without losing checked state.
        light_boxes = [
            bool(self.c.wounds.light[i]) if i < len(self.c.wounds.light) else False
            for i in range(light_max)
        ]
        serious_boxes = [
            bool(self.c.wounds.serious[i]) if i < len(self.c.wounds.serious) else False
            for i in range(serious_max)
        ]
        incap = bool(self.c.wounds.incapacitated)
        stim = bool(self.c.wounds.stim_patch_active)

        light_checked = sum(light_boxes)
        serious_checked = sum(serious_boxes)

        status_text = "Healthy"
        status_severity = "ok"
        penalty_note = ""
        if incap:
            status_text = "Incapacitated"
            status_severity = "critical"
            penalty_note = "Cannot act or attempt any Test. Stabilize if dying."
        elif serious_checked > 0:
            status_text = f"{serious_checked} Serious"
            status_severity = "warning" if stim else "danger"
            penalty_note = (
                "Stim patch active — serious wound Disadvantage suppressed (+1 light wound after 15 min)."
                if stim
                else "Disadvantage on all Tests until serious wounds are healed."
            )
        elif light_checked > 0:
            status_text = f"{light_checked} Light"
            status_severity = "warning"
            penalty_note = "Disadvantage until end of next narration after taking a light wound."

        # Precalculated Wound Thresholds (p. 70)
        amp_armor = mods["armor_bonus"]
        str_val = self.c.strength
        wil_val = self.c.willpower
        mental_prot = mods["mental_protection"]

        def _row(label: str, base: int) -> dict[str, Any]:
            return {
                "label": label,
                "light": base,
                "serious": base + 3,
                "incap": base + 6,
            }

        no_armor_label = f"No armor (+{amp_armor} Amp)" if amp_armor else "No armor"
        thresholds = [_row(no_armor_label, str_val + amp_armor)]

        main_armor = next((a for a in self.c.armor if a.slot == "main"), None)
        alt_armor = next((a for a in self.c.armor if a.slot == "alternate"), None)

        if main_armor is not None:
            tot = main_armor.rating + amp_armor
            thresholds.append(
                _row(f"Main armor ({main_armor.name} {main_armor.rating})", str_val + tot)
            )
        if alt_armor is not None:
            tot = alt_armor.rating + amp_armor
            thresholds.append(
                _row(f"Alternate armor ({alt_armor.name} {alt_armor.rating})", str_val + tot)
            )

        mental_label = f"Mental (+{mental_prot} prot.)" if mental_prot else "Mental"
        thresholds.append(_row(mental_label, wil_val + mental_prot))

        return {
            "light_boxes": light_boxes,
            "serious_boxes": serious_boxes,
            "incapacitated": incap,
            "stim_patch_active": stim,
            "status_text": status_text,
            "status_severity": status_severity,
            "penalty_note": penalty_note,
            "thresholds": thresholds,
            "amp_armor_bonus": amp_armor,
        }

    def _compute_skills(
        self, attrs: dict[str, int], mods: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        out: list[dict[str, Any]] = []
        consumed_entries: set[tuple[str | None, str]] = set()
        all_purchased_spec_keys: set[str] = {
            sp.name.strip().lower()
            for sk in self.c.skills
            for sp in sk.specializations
        }

        for idx, sk in enumerate(self.c.skills):
            attr_code = (sk.attribute or "AGI").upper()
            attr_val = attrs.get(attr_code, 0)
            skill_key = sk.name.strip().lower()

            base_rr = min(
                3,
                mods["rr_attr"].get(attr_code, 0) + mods["rr_skill"].get(skill_key, 0),
            )
            specs_out: list[dict[str, Any]] = []
            purchased_spec_keys: set[str] = set()
            for s_idx, sp in enumerate(sk.specializations):
                sp_attr = (sp.attribute or attr_code).upper()
                sp_attr_val = attrs.get(sp_attr, 0)
                spec_key = sp.name.strip().lower()
                purchased_spec_keys.add(spec_key)
                # Match either bare spec name ("pistols") or qualified ("ranged weapons (pistols)")
                qualified_key = f"{skill_key} ({spec_key})"
                sp_rr = min(
                    3,
                    mods["rr_attr"].get(sp_attr, 0)
                    + mods["rr_skill"].get(skill_key, 0)
                    + mods["rr_spec"].get(spec_key, 0)
                    + mods["rr_spec"].get(qualified_key, 0),
                )
                consumed_entries.add((skill_key, spec_key))
                consumed_entries.add((None, spec_key))
                specs_out.append({
                    "index": s_idx,
                    "name": sp.name,
                    "attribute": sp_attr,
                    "bonus": sp.bonus,
                    "dp": sk.rating + sp.bonus + sp_attr_val,
                    "rr": sp_rr,
                })

            # Surface Shadow Amp rr_spec bonuses even when the runner hasn't bought
            # the +2 specialization (no +2 DP bonus, RR still applies).
            amp_rr_specs: list[dict[str, Any]] = []
            amp_spec_keys: set[str] = set()
            for entry in mods.get("rr_spec_entries", []):
                if entry["skill_key"] != skill_key:
                    continue
                spec_k = entry["spec_key"]
                if spec_k in purchased_spec_keys:
                    consumed_entries.add((skill_key, spec_k))
                    continue
                canonical = _CANONICAL_SPEC_LOOKUP.get(spec_k)
                allowed_attrs = canonical[1] if (canonical and canonical[0] == skill_key) else ()
                if allowed_attrs and attr_code not in allowed_attrs:
                    sp_attr = allowed_attrs[0]
                else:
                    sp_attr = attr_code
                sp_attr_val = attrs.get(sp_attr, 0)
                sp_rr = min(
                    3,
                    mods["rr_attr"].get(sp_attr, 0)
                    + mods["rr_skill"].get(skill_key, 0)
                    + entry["value"],
                )
                consumed_entries.add((skill_key, spec_k))
                amp_spec_keys.add(spec_k)
                amp_rr_specs.append({
                    "name": entry["display_name"],
                    "attribute": sp_attr,
                    "dp": sk.rating + sp_attr_val,
                    "rr": sp_rr,
                    "sources": list(entry["sources"]),
                    "badge": "Amp",
                    "kind": "rr_spec",
                })

            # Realm-unlocked alternate-attribute sub-uses (no +2 specialization bonus):
            # - Astral-capable Awakened Amp -> Close Combat: astral combat (WIL)
            # - Cyberdeck Amp -> Cracking: cybercombat (WIL)
            if (
                skill_key == "close combat"
                and "astral combat" not in purchased_spec_keys
                and "astral combat" not in amp_spec_keys
            ):
                astral_sources = [
                    a.name
                    for a in self.c.shadow_amps
                    if (
                        a.amp_type == AmpType.AWAKENED
                        and not (
                            "adept" in a.name.lower()
                            and "mystic" not in a.name.lower()
                            and "astral" not in (a.body_md or "").lower()
                        )
                    )
                    or "astral perception" in f"{a.name} {a.body_md}".lower()
                    or "astral combat" in f"{a.name} {a.body_md}".lower()
                ]
                if astral_sources:
                    wil_rr = min(
                        3,
                        mods["rr_attr"].get("WIL", 0) + mods["rr_skill"].get(skill_key, 0),
                    )
                    amp_rr_specs.append({
                        "name": "astral combat",
                        "attribute": "WIL",
                        "dp": sk.rating + attrs.get("WIL", 0),
                        "rr": wil_rr,
                        "sources": astral_sources,
                        "badge": "Awakened",
                        "kind": "realm_unlock",
                    })
            elif (
                skill_key == "cracking"
                and "cybercombat" not in purchased_spec_keys
                and "cybercombat" not in amp_spec_keys
            ):
                deck_sources = [
                    a.name for a in self.c.shadow_amps if a.amp_type == AmpType.CYBERDECK
                ]
                if deck_sources:
                    wil_rr = min(
                        3,
                        mods["rr_attr"].get("WIL", 0) + mods["rr_skill"].get(skill_key, 0),
                    )
                    amp_rr_specs.append({
                        "name": "cybercombat",
                        "attribute": "WIL",
                        "dp": sk.rating + attrs.get("WIL", 0),
                        "rr": wil_rr,
                        "sources": deck_sources,
                        "badge": "Deck",
                        "kind": "realm_unlock",
                    })

            out.append({
                "index": idx,
                "name": sk.name,
                "category": sk.category,
                "rating": sk.rating,
                "attribute": attr_code,
                "alt_attributes": [a.upper() for a in sk.alt_attributes],
                "dp": sk.rating + attr_val,
                "rr": base_rr,
                "specializations": specs_out,
                "amp_rr_specs": amp_rr_specs,
                "example_uses": sk.example_uses,
                # Rules p. 60: Skills at rating 4+ also function as Knowledge Skills.
                "counts_as_knowledge": sk.rating >= 4,
            })

        unmatched_amp_rr: list[dict[str, Any]] = []
        for entry in mods.get("rr_spec_entries", []):
            key = (entry["skill_key"], entry["spec_key"])
            if key in consumed_entries:
                continue
            if entry["skill_key"] is None and entry["spec_key"] in all_purchased_spec_keys:
                continue
            unmatched_amp_rr.append({
                "target": entry["raw_target"],
                "rr": min(3, entry["value"]),
                "sources": list(entry["sources"]),
            })

        return out, unmatched_amp_rr

    def _eval_weapon_dv(
        self,
        raw_dv: str,
        is_unarmed: bool,
        unarmed_bonus: int,
        attrs: dict[str, int],
        is_astral: bool = False,
    ) -> tuple[str, str]:
        text = (raw_dv or "").strip()
        m = _ATTR_FORMULA_RE.match(text)
        if m:
            attr_code = m.group(1).upper()
            sign, offset_s = m.group(2), m.group(3)
            offset = int(offset_s) if offset_s else 0
            if sign == "-":
                offset = -offset
            base = attrs.get(attr_code, self.c.strength)
            # Physical unarmed DV bonuses (e.g. Bone Lacing) apply only to STR unarmed strikes, not Astral WIL.
            bonus = unarmed_bonus if (is_unarmed and attr_code == "STR" and not is_astral) else 0
            val = base + offset + bonus
            norm_formula = f"{attr_code}{sign}{offset_s}" if offset_s else attr_code
            return str(max(0, val)), norm_formula
        if is_unarmed and unarmed_bonus and not is_astral:
            try:
                return str(int(text) + unarmed_bonus), text
            except ValueError:
                pass
        return text or str(self.c.strength), text

    def _compute_weapons(self, attrs: dict[str, int], mods: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx, w in enumerate(self.c.weapons):
            is_unarmed = w.weapon_type.lower() == "unarmed" or w.name.strip().lower() == "unarmed"
            is_astral = "astral" in (w.name or "").lower() or "astral" in (w.notes or "").lower()
            dv_val, dv_formula = self._eval_weapon_dv(
                w.dv, is_unarmed, mods["unarmed_dv_bonus"], attrs, is_astral=is_astral
            )
            out.append({
                "index": idx,
                "id": w.id,
                "name": w.name,
                "weapon_type": w.weapon_type,
                "dv_raw": w.dv,
                "dv_formula": dv_formula,
                "dv_computed": dv_val,
                "ranges": [
                    ("Close", w.range_close),
                    ("Short", w.range_short),
                    ("Med", w.range_medium),
                    ("Long", w.range_long),
                ],
                "skill": w.skill,
                "specialization": w.specialization,
                "quantity": w.quantity,
                "ammo": w.ammo.model_dump() if w.ammo else None,
                "container_id": w.container_id,
                "notes": w.notes,
                "is_custom": w.is_custom,
            })
        return out

    def _compute_nuyen_value(self) -> dict[str, int]:
        """Compute total nuyen invested across character traits (cheat sheet p. 85)."""
        caps: dict[str, int] = self._metatype_info()["caps"]
        attrs = self._attr_map()

        attr_cost = 0
        for code, val in attrs.items():
            cap = caps.get(code, 4)
            # Base 1 is free; points 2..(cap-1) cost 10,000¥; final point (cap) costs 20,000¥.
            if val <= 1:
                continue
            if val >= cap:
                attr_cost += max(0, cap - 2) * 10_000 + 20_000
                if val > cap:
                    attr_cost += (val - cap) * 20_000
            else:
                attr_cost += (val - 1) * 10_000

        skill_cost = 0
        spec_cost = 0
        for sk in self.c.skills:
            r = sk.rating
            skill_cost += min(r, 5) * 2_500 + max(0, r - 5) * 5_000
            spec_cost += sum(1 for sp in sk.specializations if sp.bonus > 0) * 2_500

        knowledge_cost = len([k for k in self.c.knowledge_skills if k.strip()]) * 2_500
        amp_cost = sum(max(0, a.rating) * 5_000 for a in self.c.shadow_amps)
        weapon_cost = 0
        for w in self.c.weapons:
            wt = w.weapon_type.lower()
            if wt == "unarmed" or w.name.strip().lower() == "unarmed":
                continue
            weapon_cost += 5_000 if "spec" in wt else 2_500
        armor_cost = sum(max(0, ar.rating) * 2_500 for ar in self.c.armor)
        spell_cost = len(self.c.spells) * 5_000
        gear_cost = sum(max(0, eq.cost) for eq in self.c.equipment)

        total = (
            attr_cost + skill_cost + spec_cost + knowledge_cost
            + amp_cost + weapon_cost + armor_cost + spell_cost + gear_cost
        )
        return {
            "attributes": attr_cost,
            "skills": skill_cost + spec_cost + knowledge_cost,
            "shadow_amps": amp_cost,
            "gear_and_spells": weapon_cost + armor_cost + spell_cost + gear_cost,
            "total": total,
        }

    def build(self) -> dict[str, Any]:
        attrs = self._attr_map()
        meta = self._metatype_info()
        caps: dict[str, int] = meta["caps"]
        essence = self._compute_essence()
        mods = self._collect_amp_modifiers()
        wounds = self._compute_wounds(mods)
        skills, unmatched_amp_rr = self._compute_skills(attrs, mods)
        weapons = self._compute_weapons(attrs, mods)
        nuyen_audit = self._compute_nuyen_value()

        is_awakened = any(a.amp_type == AmpType.AWAKENED for a in self.c.shadow_amps) or bool(self.c.spells)
        sustained_count = sum(1 for sp in self.c.spells if sp.duration == "S" and sp.sustained_active)

        active_keywords = [k for k in self.c.keywords if k and k.strip()]

        return {
            "system_family": "sra2",
            "style_flags": {
                "show_phb_toggle": False,
                "is_awakened": is_awakened,
            },
            "top_bar": {
                "name": self.c.name,
                "metatype": self.c.metatype.value,
                "racial_quality": meta["racial_quality"],
                "keywords_summary": " · ".join(active_keywords[:3]) if active_keywords else self.c.metatype.value,
                "edge_current": self.c.edge_current,
                "edge_base": self.c.edge_base,
                "essence_display": essence["display"],
                "essence_critical": essence["is_critical"],
                "wound_status": wounds["status_text"],
                "wound_severity": wounds["status_severity"],
                "nuyen": self.c.nuyen,
            },
            "attributes": [
                {
                    "code": code,
                    "field": field,
                    "label": label,
                    "value": attrs[code],
                    "max": caps[code],
                }
                for code, field, label in (
                    ("STR", "strength", "Strength"),
                    ("AGI", "agility", "Agility"),
                    ("WIL", "willpower", "Willpower"),
                    ("LOG", "logic", "Logic"),
                    ("CHA", "charisma", "Charisma"),
                )
            ],
            "essence": essence,
            "edge": {
                "current": self.c.edge_current,
                "base": self.c.edge_base,
                "metatype_default": meta["edge_base"],
            },
            "initiative_enhancement": {
                "tier": mods["init_tier"],
                "realm": mods["init_realm"],
                "source": mods["init_source"],
                "actions_per_narration": 2 if mods["init_tier"] >= 2 else 1,
                "scene_edge_bonus": 2 if mods["init_tier"] >= 3 else (1 if mods["init_tier"] >= 1 else 0),
                "unlimited_edge_actions": mods["init_tier"] >= 1,
            },
            "wounds": wounds,
            "skills": skills,
            "unmatched_amp_rr": unmatched_amp_rr,
            "skill_categories": list(SKILL_CATEGORY_ORDER),
            "shadow_amps": [
                {
                    "index": idx,
                    "id": amp.id,
                    "name": amp.name,
                    "amp_type": amp.amp_type.value,
                    "rating": amp.rating,
                    "cost_nuyen": amp.rating * 5_000,
                    "essence_cost": amp.essence_cost,
                    "essence_display": f"{amp.essence_cost:g}" if amp.essence_cost else "—",
                    "effects": [e.model_dump() for e in amp.effects],
                    "body_md": amp.body_md,
                    "ally_id": amp.ally_id,
                    "is_custom": amp.is_custom,
                }
                for idx, amp in enumerate(self.c.shadow_amps)
            ],
            "weapons": weapons,
            "spells": [
                {
                    "index": idx,
                    "id": sp.id,
                    "name": sp.name,
                    "category": sp.category,
                    "subtype": sp.subtype,
                    "duration": sp.duration,
                    "threshold": sp.threshold,
                    "sustained_active": sp.sustained_active,
                    "notes": sp.notes,
                    "is_custom": sp.is_custom,
                }
                for idx, sp in enumerate(self.c.spells)
            ],
            "sustained_spell_count": sustained_count,
            "armor": [
                {
                    "index": idx,
                    "id": ar.id,
                    "name": ar.name,
                    "rating": ar.rating,
                    "slot": ar.slot,
                    "container_id": ar.container_id,
                    "notes": ar.notes,
                    "is_custom": ar.is_custom,
                }
                for idx, ar in enumerate(self.c.armor)
            ],
            "equipment": [
                {
                    "index": idx,
                    "id": eq.id,
                    "name": eq.name,
                    "category": eq.category,
                    "cost": eq.cost,
                    "quantity": eq.quantity,
                    "container_id": eq.container_id,
                    "notes": eq.notes,
                    "is_custom": eq.is_custom,
                }
                for idx, eq in enumerate(self.c.equipment)
            ],
            "inventory_containers": [
                c.model_dump() for c in self.c.inventory_containers
            ],
            "keywords": list(self.c.keywords),
            "dispositions": list(self.c.dispositions),
            "cues": list(self.c.cues),
            "knowledge_skills": list(self.c.knowledge_skills),
            "nuyen": self.c.nuyen,
            "nuyen_audit": nuyen_audit,
            "bio": self.c.bio,
            "risk_table": RISK_TABLE,
            "glitch_scale": GLITCH_SCALE,
        }
