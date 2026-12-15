"""
AI Helper Docstring
Purpose: Pure, zero-UI, zero-DB dice rolling & expression evaluation engine supporting DonjonDocs' four mechanical roller modes: Standard Polyhedral (5e/A5e/Shadowdark/UM5/Voidrunner/GeneFunk/Carbon with safe NdXkh/kl/dh/dl + flat modifier parsing), Shadowrun: Anarchy 2.0 (d6 dice pools with Risk Dice 2x hits, Risk Reduction RR 0-3, Advantage 4+/Normal 5+/Disadvantage 6, Glitch scale, and optional Threshold), Draw Steel (2d10 Power Rolls with Tiers 1-3, Edges/Banes/Double Edge/Double Bane, Natural 19-20 Crits, and quick 1d10 Initiative / 1d6 / 1d3 utility dice), and Daggerheart (2d12 Hope/Fear Duality Dice with Critical doubles, Advantage +1d6 / Disadvantage -1d6, and GM 1d20 rolls).
Interactions:
- `app.rule_systems`: maps `SheetStyle` to default `RollerMode`.
- `app.ui.components.dice_roller`: invokes all roll/builder functions and renders the returned JSON-serializable `DiceLogEntry` dicts.
"""

from __future__ import annotations

from datetime import datetime, timezone
import random
import re
import uuid
from typing import Any, Literal

from app.rule_systems import SheetStyle, SystemFamily, system_family_for

RollerMode = Literal["standard", "sra2", "draw_steel", "daggerheart"]
KeepMode = Literal["none", "kh", "kl"]
Sra2Condition = Literal["disadvantage", "normal", "advantage"]
Sra2RiskLevel = Literal["none", "low", "normal", "high", "extreme"]
DrawSteelEdgeBane = Literal["double_bane", "bane", "normal", "edge", "double_edge"]
DaggerheartAdv = Literal["disadvantage", "normal", "advantage"]

STANDARD_DICE_SIDES: tuple[int, ...] = (4, 6, 8, 10, 12, 20, 100)
ROLLER_MODES: tuple[RollerMode, ...] = ("standard", "sra2", "draw_steel", "daggerheart")

MAX_DICE_PER_TERM = 100
MAX_TOTAL_DICE = 200
MAX_DIE_SIDES = 1000
MAX_TERMS = 20
MAX_FLAT_VALUE = 100_000
MAX_SRA2_POOL = 40

# Canonical Shadowrun: Anarchy 2.0 Risk Dice recommendation table (p. 322).
# Values are Risk Dice counts for RR 0..3; None means "entire pool" (Extreme at RR 3).
SRA2_RISK_TABLE: dict[int, dict[Sra2RiskLevel, int | None]] = {
    0: {"none": 0, "low": 1, "normal": 2, "high": 4, "extreme": 6},
    1: {"none": 0, "low": 3, "normal": 5, "high": 7, "extreme": 10},
    2: {"none": 0, "low": 5, "normal": 8, "high": 11, "extreme": 13},
    3: {"none": 0, "low": 8, "normal": 12, "high": 15, "extreme": None},
}

_DICE_TERM_RE = re.compile(
    r"^(?P<count>\d*)d(?P<sides>\d+)(?:(?P<keep>kh|kl|dh|dl)(?P<keep_n>\d*))?(?:cs>=?(?P<crit_n>\d+))?$",
    re.IGNORECASE,
)
_INT_TERM_RE = re.compile(r"^\d+$")


class DiceExpressionError(ValueError):
    """Raised when a user-supplied dice expression is malformed or exceeds safety bounds."""


def _now_hhmmss() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _pick_rng(rng: random.Random | None) -> random.Random:
    return rng if rng is not None else random.Random()


def roller_mode_for_style(style: SheetStyle | str | None) -> RollerMode:
    """Resolve the best default roller mode for a DonjonDocs `SheetStyle`."""
    resolved: SheetStyle | None = None
    if isinstance(style, SheetStyle):
        resolved = style
    elif isinstance(style, str) and style.strip():
        raw = style.strip()
        for st in SheetStyle:
            if st.value == raw or st.name == raw:
                resolved = st
                break
    if resolved is None:
        return "standard"
    family = system_family_for(resolved)
    if family == SystemFamily.SHADOWRUN_ANARCHY_2:
        return "sra2"
    if family == SystemFamily.DRAW_STEEL:
        return "draw_steel"
    if family == SystemFamily.DAGGERHEART:
        return "daggerheart"
    return "standard"


# ---------------------------------------------------------------------------
# 1. Standard / Polyhedral Roller (5e, A5e, Shadowdark, UM5, Voidrunner, etc.)
# ---------------------------------------------------------------------------


def build_standard_formula(
    dice_counts: dict[int, int],
    modifier: int = 0,
    keep_mode: KeepMode = "none",
) -> str:
    """Assemble a clean roll formula from tray button counts, e.g. `2d20kh + 1d4 + 3`."""
    # Place d20 first (matches Foundry / 5e mental model), then ascending sides.
    ordered_sides: list[int] = []
    if int(dice_counts.get(20, 0)) > 0:
        ordered_sides.append(20)
    for sides in STANDARD_DICE_SIDES:
        if sides != 20 and int(dice_counts.get(sides, 0)) > 0:
            ordered_sides.append(sides)

    keep_suffix = keep_mode if keep_mode in ("kh", "kl") else ""
    parts: list[str] = []
    for idx, sides in enumerate(ordered_sides):
        cnt = int(dice_counts[sides])
        suffix = keep_suffix if idx == 0 and keep_suffix else ""
        parts.append(f"{cnt}d{sides}{suffix}")

    mod_int = int(modifier)
    if parts:
        formula = " + ".join(parts)
        if mod_int > 0:
            formula = f"{formula} + {mod_int}"
        elif mod_int < 0:
            formula = f"{formula} - {abs(mod_int)}"
        return formula
    if mod_int != 0:
        return f"+{mod_int}" if mod_int > 0 else str(mod_int)
    return ""


def _tokenize_standard_expr(raw: str) -> list[tuple[int, str]]:
    """Split a roll string like `2d20kh + 1d4 - 2` into `(sign, token)` pairs without `eval`."""
    text = (raw or "").strip()
    # Gracefully strip optional `/r` or `/roll` chat prefixes if pasted.
    text = re.sub(r"^/(?:roll|r)\s+", "", text, flags=re.IGNORECASE).strip()
    if not text:
        raise DiceExpressionError("Enter a dice formula (e.g., 1d20 + 5) or click a die.")

    # Remove all whitespace for simple sign-delimited parsing.
    compact = re.sub(r"\s+", "", text)
    if not compact:
        raise DiceExpressionError("Enter a dice formula (e.g., 1d20 + 5).")

    tokens: list[tuple[int, str]] = []
    idx = 0
    n = len(compact)
    while idx < n:
        sign = 1
        if compact[idx] in "+-":
            sign = 1 if compact[idx] == "+" else -1
            idx += 1
        elif tokens:
            raise DiceExpressionError(f"Expected '+' or '-' near '{compact[idx:]}'.")

        start = idx
        while idx < n and compact[idx] not in "+-":
            idx += 1
        body = compact[start:idx]
        if not body:
            raise DiceExpressionError("Trailing '+' or '-' with no die or modifier.")
        tokens.append((sign, body))

    if len(tokens) > MAX_TERMS:
        raise DiceExpressionError(f"Too many terms (max {MAX_TERMS}).")
    return tokens


def roll_standard_expression(
    expr: str,
    *,
    crit_min: int = 20,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Safely parse and roll a polyhedral dice expression (`2d20kh + 1d4 + 3`, `4d6kh3`, `1d20cs>=19`)."""
    tokens = _tokenize_standard_expr(expr)
    r = _pick_rng(rng)
    crit_threshold = max(2, min(20, int(crit_min)))

    total = 0
    total_dice = 0
    terms_out: list[dict[str, Any]] = []
    normalized_parts: list[str] = []
    has_nat20 = False
    has_nat1 = False
    expanded_crit_hit: int | None = None
    has_d20_term = False
    has_inline_crit = False

    for term_idx, (sign, body) in enumerate(tokens):
        m_dice = _DICE_TERM_RE.match(body)
        if m_dice:
            count_str = m_dice.group("count")
            count = int(count_str) if count_str else 1
            sides = int(m_dice.group("sides"))
            keep_op = (m_dice.group("keep") or "").lower()
            keep_n_str = m_dice.group("keep_n") or ""
            crit_n_str = m_dice.group("crit_n") or ""

            if count < 1 or count > MAX_DICE_PER_TERM:
                raise DiceExpressionError(
                    f"Dice count must be between 1 and {MAX_DICE_PER_TERM} (got '{body}')."
                )
            if sides < 2 or sides > MAX_DIE_SIDES:
                raise DiceExpressionError(
                    f"Die sides must be between 2 and {MAX_DIE_SIDES} (got 'd{sides}')."
                )
            total_dice += count
            if total_dice > MAX_TOTAL_DICE:
                raise DiceExpressionError(
                    f"Total dice in one roll cannot exceed {MAX_TOTAL_DICE}."
                )

            term_crit_min = crit_threshold
            if crit_n_str:
                parsed_crit = int(crit_n_str)
                if parsed_crit < 2 or parsed_crit > sides:
                    raise DiceExpressionError(
                        f"Crit threshold must be between 2 and {sides} in '{body}'."
                    )
                term_crit_min = min(term_crit_min, parsed_crit) if sides == 20 else parsed_crit
                has_inline_crit = True

            raw_rolls = [r.randint(1, sides) for _ in range(count)]
            kept_indices: set[int] = set(range(count))

            if keep_op:
                k_val = int(keep_n_str) if keep_n_str else 1
                if k_val < 1:
                    raise DiceExpressionError(f"Keep/drop count must be >= 1 in '{body}'.")
                # Sort indices by value (ascending or descending) to pick kept dice cleanly.
                if keep_op == "kh":
                    k_clamped = min(count, k_val)
                    ranked = sorted(range(count), key=lambda i: raw_rolls[i], reverse=True)
                    kept_indices = set(ranked[:k_clamped])
                elif keep_op == "kl":
                    k_clamped = min(count, k_val)
                    ranked = sorted(range(count), key=lambda i: raw_rolls[i])
                    kept_indices = set(ranked[:k_clamped])
                elif keep_op == "dh":
                    drop_n = min(count, k_val)
                    ranked = sorted(range(count), key=lambda i: raw_rolls[i], reverse=True)
                    kept_indices = set(ranked[drop_n:])
                elif keep_op == "dl":
                    drop_n = min(count, k_val)
                    ranked = sorted(range(count), key=lambda i: raw_rolls[i])
                    kept_indices = set(ranked[drop_n:])

            if sides == 20 and sign > 0:
                has_d20_term = True

            rolls_detail: list[dict[str, Any]] = []
            subtotal = 0
            for i, val in enumerate(raw_rolls):
                kept = i in kept_indices
                is_crit_die = False
                if kept:
                    subtotal += val
                    if sides == 20 and sign > 0:
                        if val == 20:
                            has_nat20 = True
                            is_crit_die = True
                        elif val >= term_crit_min:
                            is_crit_die = True
                            if expanded_crit_hit is None or term_crit_min < expanded_crit_hit:
                                expanded_crit_hit = term_crit_min
                        elif val == 1:
                            has_nat1 = True
                rolls_detail.append(
                    {
                        "value": val,
                        "sides": sides,
                        "kept": kept,
                        "is_max": val == sides,
                        "is_min": val == 1,
                        "is_crit": is_crit_die,
                    }
                )

            total += sign * subtotal
            keep_label = f"{keep_op}{keep_n_str}" if keep_op else ""
            crit_label = f"cs>={crit_n_str}" if crit_n_str else ""
            term_expr = f"{count}d{sides}{keep_label}{crit_label}"
            if term_idx == 0:
                normalized_parts.append(f"-{term_expr}" if sign < 0 else term_expr)
            else:
                normalized_parts.append(f"- {term_expr}" if sign < 0 else f"+ {term_expr}")

            terms_out.append(
                {
                    "kind": "dice",
                    "sign": sign,
                    "expr": term_expr,
                    "sides": sides,
                    "subtotal": subtotal,
                    "rolls": rolls_detail,
                }
            )
            continue

        if _INT_TERM_RE.match(body):
            val = int(body)
            if val > MAX_FLAT_VALUE:
                raise DiceExpressionError(f"Modifier too large (max {MAX_FLAT_VALUE}).")
            total += sign * val
            if term_idx == 0:
                normalized_parts.append(f"-{val}" if sign < 0 else str(val))
            else:
                normalized_parts.append(f"- {val}" if sign < 0 else f"+ {val}")
            terms_out.append({"kind": "flat", "sign": sign, "value": val})
            continue

        raise DiceExpressionError(f"Unrecognized term '{body}'. Use formats like 2d20kh + 1d4 + 3.")

    clean_formula = " ".join(normalized_parts)
    display_formula = (
        f"{clean_formula} · Crit {crit_threshold}+"
        if crit_threshold < 20 and has_d20_term and not has_inline_crit
        else clean_formula
    )
    badges: list[dict[str, str]] = []
    if has_nat20:
        badges.append({"label": "NAT 20!", "tone": "crit"})
    elif expanded_crit_hit is not None:
        badges.append({"label": f"CRIT! ({expanded_crit_hit}+)", "tone": "crit"})
    if has_nat1:
        badges.append({"label": "NAT 1", "tone": "fumble"})

    return {
        "id": _new_id(),
        "timestamp": _now_hhmmss(),
        "mode": "standard",
        "mode_label": "d20",
        "formula": display_formula,
        "headline": str(total),
        "total": total,
        "crit_min": crit_threshold,
        "badges": badges,
        "terms": terms_out,
        "reroll_payload": {
            "mode": "standard",
            "expr": clean_formula,
            "crit_min": crit_threshold,
        },
    }


# ---------------------------------------------------------------------------
# 2. Shadowrun: Anarchy 2.0 Dice Pool Roller
# ---------------------------------------------------------------------------


def sra2_recommended_risk_dice(
    rr: int,
    level: Sra2RiskLevel,
    pool: int,
) -> int:
    """Return the SRA2 Risk Table recommended Risk Dice count clamped to `[0, pool]`."""
    rr_clamped = max(0, min(3, int(rr)))
    pool_clamped = max(0, int(pool))
    rec = SRA2_RISK_TABLE[rr_clamped].get(level, 0)
    if rec is None:
        return pool_clamped
    return max(0, min(pool_clamped, rec))


def roll_sra2_pool(
    pool: int,
    risk_dice: int = 0,
    risk_reduction: int = 0,
    condition: Sra2Condition = "normal",
    threshold: int | None = None,
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a Shadowrun: Anarchy 2.0 d6 dice pool with Risk Dice, RR, Adv/Disadv & Glitch scale.

    Rules (Shadowrun: Anarchy 2.0, pp. 64-72):
    - Hit threshold: Advantage = 4+, Normal = 5+, Disadvantage = 6.
    - Risk Dice replace dice from the pool (pool size unchanged); Risk hits count TWICE (2 hits).
    - Only 1s rolled on Risk Dice trigger glitches (1s on normal dice have no effect).
    - Risk Reduction (RR 0-3) cancels up to RR 1s on Risk Dice.
    - Remaining Risk 1s: 0 = Clean, 1 = Minor Glitch, 2 = Critical Glitch (+1 Edge), 3+ = Disaster (+2 Edge).
    """
    pool_n = max(1, min(MAX_SRA2_POOL, int(pool)))
    risk_n = max(0, min(pool_n, int(risk_dice)))
    normal_n = pool_n - risk_n
    rr = max(0, min(3, int(risk_reduction)))
    thr = int(threshold) if threshold is not None and int(threshold) > 0 else None

    hit_min = 4 if condition == "advantage" else (6 if condition == "disadvantage" else 5)
    target_label = "4+" if hit_min == 4 else ("6" if hit_min == 6 else "5+")

    r = _pick_rng(rng)
    normal_vals = [r.randint(1, 6) for _ in range(normal_n)]
    risk_vals = [r.randint(1, 6) for _ in range(risk_n)]

    normal_hits = 0
    normal_ones = 0
    normal_dice_detail: list[dict[str, Any]] = []
    for v in normal_vals:
        is_hit = v >= hit_min
        if is_hit:
            normal_hits += 1
        if v == 1:
            normal_ones += 1
        normal_dice_detail.append(
            {"value": v, "is_risk": False, "is_hit": is_hit, "hits": 1 if is_hit else 0, "is_one": v == 1, "canceled": False}
        )

    risk_hit_dice = 0
    risk_ones_raw = 0
    canceled_left = rr
    risk_dice_detail: list[dict[str, Any]] = []
    for v in risk_vals:
        is_hit = v >= hit_min
        if is_hit:
            risk_hit_dice += 1
        is_one = v == 1
        canceled = False
        if is_one:
            risk_ones_raw += 1
            if canceled_left > 0:
                canceled = True
                canceled_left -= 1
        risk_dice_detail.append(
            {
                "value": v,
                "is_risk": True,
                "is_hit": is_hit,
                "hits": 2 if is_hit else 0,
                "is_one": is_one,
                "canceled": canceled,
            }
        )

    risk_hits = risk_hit_dice * 2
    total_hits = normal_hits + risk_hits
    remaining_ones = max(0, risk_ones_raw - rr)
    canceled_ones = risk_ones_raw - remaining_ones

    if remaining_ones == 0:
        glitch_level = "none"
        glitch_label = "No Glitch"
    elif remaining_ones == 1:
        glitch_level = "minor"
        glitch_label = "Minor Glitch"
    elif remaining_ones == 2:
        glitch_level = "critical"
        glitch_label = "Critical Glitch (+1 Edge)"
    else:
        glitch_level = "disaster"
        glitch_label = "Disaster (+2 Edge)"

    badges: list[dict[str, str]] = []
    if glitch_level == "minor":
        badges.append({"label": glitch_label, "tone": "warning"})
    elif glitch_level in ("critical", "disaster"):
        badges.append({"label": glitch_label, "tone": "fumble"})

    net_hits: int | None = None
    if thr is not None:
        net_hits = total_hits - thr
        if net_hits >= 4:
            badges.append({"label": f"Exceptional (+{net_hits} Net)", "tone": "crit"})
        elif net_hits >= 0:
            badges.append({"label": f"Success (+{net_hits} Net)", "tone": "hope"})
        else:
            badges.append({"label": f"Failed ({total_hits}/{thr})", "tone": "muted"})

    parts = [f"{pool_n}d6"]
    if risk_n > 0:
        parts.append(f"{risk_n} Risk")
    if rr > 0:
        parts.append(f"RR {rr}")
    parts.append(f"Hits {target_label}")
    if thr is not None:
        parts.append(f"Thr {thr}")
    formula = " · ".join(parts)

    footnote = ""
    if risk_n == 0 and normal_ones > 0:
        footnote = f"{normal_ones}× 1s on normal dice (no SRA2 glitch)"
    elif canceled_ones > 0:
        footnote = f"RR {rr} canceled {canceled_ones} Risk 1{'s' if canceled_ones != 1 else ''}"

    hit_word = "Hit" if total_hits == 1 else "Hits"
    return {
        "id": _new_id(),
        "timestamp": _now_hhmmss(),
        "mode": "sra2",
        "mode_label": "SRA2",
        "formula": formula,
        "headline": f"{total_hits} {hit_word}",
        "total_hits": total_hits,
        "normal_hits": normal_hits,
        "risk_hits": risk_hits,
        "risk_ones_raw": risk_ones_raw,
        "canceled_ones": canceled_ones,
        "remaining_ones": remaining_ones,
        "normal_ones": normal_ones,
        "glitch_level": glitch_level,
        "glitch_label": glitch_label,
        "threshold": thr,
        "net_hits": net_hits,
        "hit_min": hit_min,
        "normal_dice": normal_dice_detail,
        "risk_dice": risk_dice_detail,
        "footnote": footnote,
        "badges": badges,
        "reroll_payload": {
            "mode": "sra2",
            "pool": pool_n,
            "risk_dice": risk_n,
            "risk_reduction": rr,
            "condition": condition,
            "threshold": thr,
        },
    }


# ---------------------------------------------------------------------------
# 3. Draw Steel Power Roll & Utility Dice
# ---------------------------------------------------------------------------


_DS_EDGE_LABELS: dict[DrawSteelEdgeBane, str] = {
    "double_bane": "Double Bane (-1 Tier)",
    "bane": "Bane (-2)",
    "normal": "Normal",
    "edge": "Edge (+2)",
    "double_edge": "Double Edge (+1 Tier)",
}


def roll_draw_steel_power(
    modifier: int = 0,
    edge_bane: DrawSteelEdgeBane = "normal",
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a Draw Steel `2d10 + Characteristic` Power Roll with Tiers, Edges/Banes & Nat 19-20 Crits."""
    mod = max(-20, min(20, int(modifier)))
    r = _pick_rng(rng)
    d1 = r.randint(1, 10)
    d2 = r.randint(1, 10)
    natural_sum = d1 + d2
    is_crit = natural_sum in (19, 20)

    edge_bonus = 2 if edge_bane == "edge" else (-2 if edge_bane == "bane" else 0)
    total = natural_sum + mod + edge_bonus

    base_tier = 1 if total <= 11 else (2 if total <= 16 else 3)
    if edge_bane == "double_edge":
        shifted_tier = min(3, base_tier + 1)
    elif edge_bane == "double_bane":
        shifted_tier = max(1, base_tier - 1)
    else:
        shifted_tier = base_tier

    # A natural 19 or 20 is always a Critical Hit (Tier 3 + extra action/benefit).
    final_tier = 3 if is_crit else shifted_tier

    tier_label = f"Tier {final_tier}"
    if shifted_tier != base_tier and not is_crit:
        tier_label = f"Tier {base_tier} → Tier {final_tier}"

    badges: list[dict[str, str]] = [
        {"label": tier_label, "tone": "tier3" if final_tier == 3 else ("tier2" if final_tier == 2 else "tier1")}
    ]
    if is_crit:
        badges.insert(0, {"label": f"CRITICAL! (Nat {natural_sum})", "tone": "crit"})

    mod_part = f" + {mod}" if mod > 0 else (f" - {abs(mod)}" if mod < 0 else "")
    edge_part = f" · {_DS_EDGE_LABELS[edge_bane]}" if edge_bane != "normal" else ""
    formula = f"Power Roll 2d10{mod_part}{edge_part}"

    return {
        "id": _new_id(),
        "timestamp": _now_hhmmss(),
        "mode": "draw_steel",
        "mode_label": "Draw Steel",
        "subkind": "power",
        "formula": formula,
        "headline": f"{total} · Tier {final_tier}",
        "total": total,
        "dice": [d1, d2],
        "natural_sum": natural_sum,
        "modifier": mod,
        "edge_bane": edge_bane,
        "edge_bonus": edge_bonus,
        "base_tier": base_tier,
        "final_tier": final_tier,
        "is_crit": is_crit,
        "badges": badges,
        "reroll_payload": {
            "mode": "draw_steel",
            "subkind": "power",
            "modifier": mod,
            "edge_bane": edge_bane,
        },
    }


def roll_draw_steel_die(
    sides: int = 10,
    *,
    count: int = 1,
    purpose: str = "",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a quick Draw Steel utility die (`1d10` Initiative, `1d10`, `1d6`, `1d3`, or raw `2d10`)."""
    sides_n = max(2, min(100, int(sides)))
    count_n = max(1, min(10, int(count)))
    r = _pick_rng(rng)
    rolls = [r.randint(1, sides_n) for _ in range(count_n)]
    total = sum(rolls)

    badges: list[dict[str, str]] = []
    if purpose == "initiative" and count_n == 1 and sides_n == 10:
        if total >= 6:
            badges.append({"label": "Heroes Go First (6+)", "tone": "hope"})
        else:
            badges.append({"label": "Director Goes First (1–5)", "tone": "fear"})
        formula = "Initiative Roll (1d10)"
    else:
        if count_n == 2 and sides_n == 10 and total in (19, 20):
            badges.append({"label": f"CRITICAL! (Nat {total})", "tone": "crit"})
        elif count_n == 1 and sides_n == 10 and total == 10:
            badges.append({"label": "MAX 10!", "tone": "crit"})
        formula = f"Quick {count_n}d{sides_n}"

    return {
        "id": _new_id(),
        "timestamp": _now_hhmmss(),
        "mode": "draw_steel",
        "mode_label": "Draw Steel",
        "subkind": "quick_die",
        "formula": formula,
        "headline": str(total),
        "total": total,
        "dice": rolls,
        "sides": sides_n,
        "purpose": purpose,
        "badges": badges,
        "reroll_payload": {
            "mode": "draw_steel",
            "subkind": "quick_die",
            "sides": sides_n,
            "count": count_n,
            "purpose": purpose,
        },
    }


# ---------------------------------------------------------------------------
# 4. Daggerheart Duality Dice & GM d20
# ---------------------------------------------------------------------------


def roll_daggerheart_duality(
    modifier: int = 0,
    advantage: DaggerheartAdv = "normal",
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll Daggerheart Duality Dice (`2d12`: Hope + Fear + mod ± Adv/Disadv d6)."""
    mod = max(-20, min(30, int(modifier)))
    r = _pick_rng(rng)
    hope = r.randint(1, 12)
    fear = r.randint(1, 12)

    adv_die: int | None = None
    adv_signed = 0
    if advantage == "advantage":
        adv_die = r.randint(1, 6)
        adv_signed = adv_die
    elif advantage == "disadvantage":
        adv_die = r.randint(1, 6)
        adv_signed = -adv_die

    total = hope + fear + mod + adv_signed

    if hope == fear:
        outcome = "critical"
        outcome_label = "CRITICAL SUCCESS!"
        outcome_detail = "+1 Hope · Clear 1 Stress"
        badge_tone = "crit"
    elif hope > fear:
        outcome = "hope"
        outcome_label = "with Hope"
        outcome_detail = "+1 Hope"
        badge_tone = "hope"
    else:
        outcome = "fear"
        outcome_label = "with Fear"
        outcome_detail = "GM +1 Fear"
        badge_tone = "fear"

    mod_part = f" + {mod}" if mod > 0 else (f" - {abs(mod)}" if mod < 0 else "")
    adv_part = (
        " + Adv (1d6)" if advantage == "advantage"
        else (" - Disadv (1d6)" if advantage == "disadvantage" else "")
    )
    formula = f"Duality 2d12{mod_part}{adv_part}"

    badges = [{"label": f"{outcome_label} ({outcome_detail})", "tone": badge_tone}]

    return {
        "id": _new_id(),
        "timestamp": _now_hhmmss(),
        "mode": "daggerheart",
        "mode_label": "Daggerheart",
        "subkind": "duality",
        "formula": formula,
        "headline": f"{total} {outcome_label}",
        "total": total,
        "hope": hope,
        "fear": fear,
        "modifier": mod,
        "advantage": advantage,
        "adv_die": adv_die,
        "adv_signed": adv_signed,
        "outcome": outcome,
        "outcome_label": outcome_label,
        "outcome_detail": outcome_detail,
        "badges": badges,
        "reroll_payload": {
            "mode": "daggerheart",
            "subkind": "duality",
            "modifier": mod,
            "advantage": advantage,
        },
    }


def roll_daggerheart_gm_d20(
    modifier: int = 0,
    advantage: DaggerheartAdv = "normal",
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Roll a Daggerheart GM / Adversary `1d20` (with Adv `2d20kh` or Disadv `2d20kl`)."""
    mod = max(-20, min(30, int(modifier)))
    r = _pick_rng(rng)
    if advantage == "advantage":
        raw = [r.randint(1, 20), r.randint(1, 20)]
        kept_idx = 0 if raw[0] >= raw[1] else 1
        dice_label = "GM 2d20kh"
    elif advantage == "disadvantage":
        raw = [r.randint(1, 20), r.randint(1, 20)]
        kept_idx = 0 if raw[0] <= raw[1] else 1
        dice_label = "GM 2d20kl"
    else:
        raw = [r.randint(1, 20)]
        kept_idx = 0
        dice_label = "GM 1d20"

    kept_val = raw[kept_idx]
    total = kept_val + mod
    rolls_detail = [
        {"value": v, "sides": 20, "kept": i == kept_idx, "is_max": v == 20, "is_min": v == 1}
        for i, v in enumerate(raw)
    ]

    badges: list[dict[str, str]] = []
    if kept_val == 20:
        badges.append({"label": "CRIT! (Nat 20)", "tone": "crit"})
    elif kept_val == 1:
        badges.append({"label": "NAT 1", "tone": "fumble"})

    mod_part = f" + {mod}" if mod > 0 else (f" - {abs(mod)}" if mod < 0 else "")
    formula = f"{dice_label}{mod_part}"

    return {
        "id": _new_id(),
        "timestamp": _now_hhmmss(),
        "mode": "daggerheart",
        "mode_label": "Daggerheart",
        "subkind": "gm_d20",
        "formula": formula,
        "headline": str(total),
        "total": total,
        "modifier": mod,
        "advantage": advantage,
        "rolls": rolls_detail,
        "badges": badges,
        "reroll_payload": {
            "mode": "daggerheart",
            "subkind": "gm_d20",
            "modifier": mod,
            "advantage": advantage,
        },
    }


# ---------------------------------------------------------------------------
# 5. Unified Re-roll Dispatcher
# ---------------------------------------------------------------------------


def reroll_entry(
    entry: dict[str, Any],
    *,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Repeat a previous roll directly from its stored `reroll_payload`."""
    payload = entry.get("reroll_payload") or {}
    mode = payload.get("mode") or entry.get("mode") or "standard"

    if mode == "sra2":
        return roll_sra2_pool(
            pool=int(payload.get("pool", 8)),
            risk_dice=int(payload.get("risk_dice", 0)),
            risk_reduction=int(payload.get("risk_reduction", 0)),
            condition=payload.get("condition", "normal"),
            threshold=payload.get("threshold"),
            rng=rng,
        )
    if mode == "draw_steel":
        if payload.get("subkind") == "quick_die":
            return roll_draw_steel_die(
                sides=int(payload.get("sides", 10)),
                count=int(payload.get("count", 1)),
                purpose=str(payload.get("purpose", "")),
                rng=rng,
            )
        return roll_draw_steel_power(
            modifier=int(payload.get("modifier", 0)),
            edge_bane=payload.get("edge_bane", "normal"),
            rng=rng,
        )
    if mode == "daggerheart":
        if payload.get("subkind") == "gm_d20":
            return roll_daggerheart_gm_d20(
                modifier=int(payload.get("modifier", 0)),
                advantage=payload.get("advantage", "normal"),
                rng=rng,
            )
        return roll_daggerheart_duality(
            modifier=int(payload.get("modifier", 0)),
            advantage=payload.get("advantage", "normal"),
            rng=rng,
        )
    expr = str(payload.get("expr") or entry.get("formula") or "1d20")
    return roll_standard_expression(expr, crit_min=int(payload.get("crit_min", 20)), rng=rng)
