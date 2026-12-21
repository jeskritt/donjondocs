"""
AI Helper Docstring
Purpose: Pure functions that compute the post-rest state of a character_data dict (HP, hit dice, magic resources, exhaustion, exertion, conditions). No I/O, no RBAC — safe to unit-test directly.
Interactions:
- `app.services.character_service.rest_character`: only caller; wraps these helpers with the DB session + ownership check.
- Operates on dicts shaped like the `Character` Pydantic schema; never instantiates the schema itself.
- Raises `CharacterServiceError` when the rest kind is unknown or required inputs (hit dice, classes) are malformed.
"""

"""Pure rest-mechanics helpers for character_data.

`apply_rest` is the single public entry point: given a character_data
dict, a rest kind (`"short"` or `"long"`), and optional flags, return
the post-rest dict. No DB, no RBAC — `character_service.rest_character`
wraps this in the persistence + authorization layer.
"""

from app.rule_systems import SheetStyle, SystemFamily, system_family_for
from app.services._errors import CharacterServiceError


def _hit_die_avg(die: str | None) -> int:
    """Average roll on a hit die (e.g. 'd10' → 6). Unknown/missing → 0."""
    if not die:
        return 0
    try:
        faces = int(die.lstrip("dD"))
    except ValueError:
        return 0
    # Standard 5e "half+1" average: d10 → 6, d8 → 5, d6 → 4
    return faces // 2 + 1


def _attr_mod(score_dict: dict) -> int:
    total = int(score_dict.get("base", 10)) + int(score_dict.get("racial", 0)) \
          + int(score_dict.get("level", 0)) + int(score_dict.get("misc", 0))
    return (total - 10) // 2


def _restore_hp(data: dict, kind: str, classes: list[dict],
                 con_mod: int, options: dict) -> None:
    if kind == "short":
        spends = options.get("hit_dice_spent", {}) or {}
        hp_gain = 0
        for c in classes:
            n = int(spends.get(c["name"], 0) or 0)
            avail = int(c.get("hit_dice_current") or 0)
            n = max(0, min(n, avail))
            if n:
                c["hit_dice_current"] = avail - n
                hp_gain += n * max(1, _hit_die_avg(c.get("hit_dice")) + con_mod)
        hp_max = int(data.get("hp_max", 0))
        hp_cur = int(data.get("hp_current", 0))
        data["hp_current"] = min(hp_max, hp_cur + hp_gain)
    else:
        data["hp_current"] = int(data.get("hp_max", 0))
        data["hp_temp"] = 0
        data["exhaustion"] = max(0, int(data.get("exhaustion", 0)) - 1)


def _recover_hit_dice(data: dict, classes: list[dict], options: dict) -> None:
    total_level = sum(int(c.get("level", 1)) for c in classes) or 1
    regain_budget = max(1, total_level // 2)
    regain_map = options.get("hit_dice_regain") or {}
    if not regain_map:
        remaining = regain_budget
        regain_map = {c["name"]: 0 for c in classes}
        while remaining > 0 and any(
            (c.get("hit_dice_max") or 0) - (c.get("hit_dice_current") or 0)
            > regain_map.get(c["name"], 0) for c in classes
        ):
            for c in classes:
                deficit = (c.get("hit_dice_max") or 0) - (c.get("hit_dice_current") or 0) - regain_map.get(c["name"], 0)
                if deficit > 0 and remaining > 0:
                    regain_map[c["name"]] = regain_map.get(c["name"], 0) + 1
                    remaining -= 1
    for c in classes:
        n = int(regain_map.get(c["name"], 0) or 0)
        cur = int(c.get("hit_dice_current") or 0)
        mx = int(c.get("hit_dice_max") or 0)
        c["hit_dice_current"] = min(mx, cur + n)


def _refill_magic_resources(data: dict, kind: str, options: dict) -> None:
    _LONG_REST_TYPES = frozenset((
        "Slots / Level", "Shadowdark", "Spell Points", "Hacking", "Psionics",
        "PERLEVEL", "SHADOWDARK", "POINTS", "HACKING", "PSIONICS", "Slots", "SLOTS",
    ))
    reset_window = {"short"} if kind == "short" else {"short", "long"}

    resources = []
    for r in data.get("magic_resources", []) or []:
        rd = dict(r)
        mt = rd.get("magic_type")
        if kind == "short" and options.get("regain_slots"):
            if mt in ("Slots", "SLOTS") and rd.get("maximum") is not None:
                rd["current"] = list(rd["maximum"])
        elif kind == "long":
            if mt in _LONG_REST_TYPES and rd.get("maximum") is not None:
                rd["current"] = list(rd["maximum"])
        er = rd.get("extra_resource")
        if er and er.get("reset_on") in reset_window:
            rd["extra_resource"] = {**er, "current": er.get("maximum", 0)}
        resources.append(rd)
    data["magic_resources"] = resources


def _reset_trackers(data: dict, kind: str) -> None:
    reset_window = {"short"} if kind == "short" else {"short", "long"}
    abilities = []
    for a in data.get("abilities", []) or []:
        ad = dict(a)
        t = ad.get("tracker")
        if t and t.get("reset_on") in reset_window:
            ad["tracker"] = {**t, "current": t.get("maximum", 0)}
        abilities.append(ad)
    data["abilities"] = abilities
    data["exertion_current"] = data.get("exertion_max", 0)


def _apply_anarchy_reset(data: dict, kind: str) -> dict:
    """Apply Shadowrun: Anarchy 2.0 session/downtime resets."""
    wounds = dict(data.get("wounds") or {})
    if kind == "new_run":
        data["edge_current"] = int(data.get("edge_base", 3))
        wounds["stim_patch_active"] = False
        data["wounds"] = wounds
        return data
    if kind == "heal_all":
        wounds["light"] = [False for _ in (wounds.get("light") or [False, False])]
        wounds["serious"] = [False for _ in (wounds.get("serious") or [False])]
        wounds["incapacitated"] = False
        wounds["stim_patch_active"] = False
        data["wounds"] = wounds
        return data
    raise CharacterServiceError(
        f"Rest kind {kind!r} is not supported for Shadowrun: Anarchy 2.0 (expected 'new_run' or 'heal_all')."
    )


def _apply_draw_steel_reset(data: dict, kind: str, options: dict) -> dict:
    """Apply Draw Steel combat & respite mechanics (`respite`, `start_combat`, `end_combat`, `catch_breath`)."""
    from app.builders.draw_steel import DrawSteelBuilder
    from app.schemas.draw_steel import DrawSteelCharacter

    parsed = DrawSteelCharacter(**data)
    vd = DrawSteelBuilder(parsed).build()
    vitals = vd["vitals"]
    eff_max = int(vitals["stamina_max"])
    recov_val = int(vitals["recovery_value"])

    if kind == "respite":
        data["stamina_current"] = eff_max
        data["stamina_temp"] = 0
        data["recoveries_current"] = int(data.get("recoveries_max", 0))
        victories = int(data.get("victories", 0))
        data["xp"] = int(data.get("xp", 0)) + max(0, victories)
        data["victories"] = 0
        data["heroic_resource_current"] = 0
        data["surges"] = 0
        # Clear transient combat conditions (keep "other" long-term conditions).
        data["conditions"] = [
            c for c in (data.get("conditions") or [])
            if isinstance(c, dict) and c.get("duration") == "other"
        ]
        return data

    if kind == "start_combat":
        data["heroic_resource_current"] = int(data.get("victories", 0))
        return data

    if kind == "end_combat":
        data["heroic_resource_current"] = 0
        data["surges"] = 0
        if options.get("add_victory"):
            data["victories"] = int(data.get("victories", 0)) + 1
        data["conditions"] = [
            c for c in (data.get("conditions") or [])
            if isinstance(c, dict) and c.get("duration") == "other"
        ]
        return data

    if kind == "catch_breath":
        cur_recov = int(data.get("recoveries_current", 0))
        if cur_recov <= 0:
            raise CharacterServiceError("No Recoveries remaining.", status_code=400)
        data["recoveries_current"] = cur_recov - 1
        cur_stam = int(data.get("stamina_current", 0))
        data["stamina_current"] = min(eff_max, cur_stam + recov_val)
        return data

    raise CharacterServiceError(
        f"Rest kind {kind!r} is not supported for Draw Steel "
        "(expected 'respite', 'start_combat', 'end_combat', or 'catch_breath')."
    )


def adjust_daggerheart_gold(
    gold_data: dict,
    unit: str,
    delta: int,
    *,
    auto_convert: bool = True,
) -> dict:
    """Adjust Daggerheart abstract Gold (`coins`, `handfuls`, `bags`, `chests`).

    When `auto_convert=True`, follows official SRD p.32 10-to-1 rollover rules:
    10 Coins = 1 Handful, 10 Handfuls = 1 Bag, 10 Bags = 1 Chest.
    Borrowing downward breaks higher denominations into 10 of the lower unit
    when spending below zero.
    """
    g = {
        "coins": max(0, int(gold_data.get("coins", 0) or 0)),
        "handfuls": max(0, int(gold_data.get("handfuls", 0) or 0)),
        "bags": max(0, int(gold_data.get("bags", 0) or 0)),
        "chests": max(0, int(gold_data.get("chests", 0) or 0)),
        "use_coins": bool(gold_data.get("use_coins", False)),
    }
    if unit not in {"coins", "handfuls", "bags", "chests"}:
        return g

    if not auto_convert:
        g[unit] = max(0, min(99, g[unit] + int(delta)))
        return g

    # Convert entire pouch to lowest active denomination (coins if enabled, else handfuls)
    if g["use_coins"]:
        weights = {"coins": 1, "handfuls": 10, "bags": 100, "chests": 1000}
        total = (
            g["coins"]
            + g["handfuls"] * 10
            + g["bags"] * 100
            + g["chests"] * 1000
            + int(delta) * weights[unit]
        )
        total = max(0, total)
        g["chests"], rem = divmod(total, 1000)
        g["bags"], rem = divmod(rem, 100)
        g["handfuls"], g["coins"] = divmod(rem, 10)
    else:
        weights = {"coins": 0, "handfuls": 1, "bags": 10, "chests": 100}
        total = (
            g["handfuls"]
            + g["bags"] * 10
            + g["chests"] * 100
            + int(delta) * weights[unit]
        )
        total = max(0, total)
        g["chests"], rem = divmod(total, 100)
        g["bags"], g["handfuls"] = divmod(rem, 10)
    g["chests"] = min(99, g["chests"])
    return g


def _apply_daggerheart_reset(data: dict, kind: str, options: dict) -> dict:
    """Apply Daggerheart Downtime Rest moves (`short` or `long`).

    `options` supports:
    - `moves`: list of chosen downtime move keys (up to 2):
        - Short Rest: `tend_wounds`, `clear_stress`, `repair_armor`, `prepare`, `prepare_party`
        - Long Rest: `tend_all_wounds`, `clear_all_stress`, `repair_all_armor`, `prepare`, `prepare_party`, `work_project`
    - `hp_clear`, `stress_clear`, `armor_clear`, `hope_gain`: explicit numeric amounts
      (used when the player rolled `1d4 + Tier` dice at the table; defaults to `2 + Tier` avg for short rest).
    """
    from app.builders.daggerheart import tier_for_level

    lvl = int(data.get("level", 1) or 1)
    tier = tier_for_level(lvl)
    default_short_clear = 2 + tier  # average of 1d4 (2.5 -> 2) + Tier
    moves = list(options.get("moves") or [])

    comp = data.get("companion") if isinstance(data.get("companion"), dict) else None
    comp_enabled = bool(comp and comp.get("enabled"))
    comp_tr = (comp.get("training") if isinstance(comp.get("training"), dict) else {}) if comp else {}
    light_in_dark = bool(comp_enabled and comp_tr.get("light_in_the_dark"))
    hope_base_max = 7 if light_in_dark else 6
    hope_max = max(0, hope_base_max - max(0, min(6, int(data.get("scars", 0) or 0))))

    if kind == "short":
        data["short_rests_since_long"] = min(10, int(data.get("short_rests_since_long", 0) or 0) + 1)
        hp_clear = int(options.get("hp_clear") or 0)
        stress_clear = int(options.get("stress_clear") or 0)
        armor_clear = int(options.get("armor_clear") or 0)
        hope_gain = int(options.get("hope_gain") or 0)

        for mv in moves:
            if mv == "tend_wounds":
                hp_clear += int(options.get("tend_wounds_roll") or default_short_clear)
            elif mv == "clear_stress":
                stress_clear += int(options.get("clear_stress_roll") or default_short_clear)
            elif mv == "repair_armor":
                armor_clear += int(options.get("repair_armor_roll") or default_short_clear)
            elif mv == "prepare":
                hope_gain += 1
            elif mv == "prepare_party":
                hope_gain += 2

        data["hp_marked"] = max(0, int(data.get("hp_marked", 0) or 0) - hp_clear)
        data["stress_marked"] = max(0, int(data.get("stress_marked", 0) or 0) - stress_clear)
        if comp_enabled and comp is not None and stress_clear > 0:
            # Official Ranger Companion rule: clearing Stress on yourself clears an equal amount on your companion.
            comp_copy = dict(comp)
            comp_copy["stress_marked"] = max(0, int(comp_copy.get("stress_marked", 0) or 0) - stress_clear)
            data["companion"] = comp_copy
        data["armor_slots_marked"] = max(0, int(data.get("armor_slots_marked", 0) or 0) - armor_clear)
        data["hope_current"] = min(hope_max, max(0, int(data.get("hope_current", 0) or 0) + hope_gain))
        return data

    if kind == "long":
        data["short_rests_since_long"] = 0
        # Default to clearing HP + Stress if caller passed no explicit moves (e.g. simple API call)
        effective_moves = moves if moves else ["tend_all_wounds", "clear_all_stress"]
        hope_gain = int(options.get("hope_gain") or 0)
        cleared_all_stress = False
        for mv in effective_moves:
            if mv == "tend_all_wounds":
                data["hp_marked"] = 0
            elif mv == "clear_all_stress":
                data["stress_marked"] = 0
                cleared_all_stress = True
            elif mv == "repair_all_armor":
                data["armor_slots_marked"] = 0
            elif mv == "prepare":
                hope_gain += 1
            elif mv == "prepare_party":
                hope_gain += 2
        if comp_enabled and comp is not None:
            comp_copy = dict(comp)
            comp_stress_max = max(1, int(comp_copy.get("stress_max", 3) or 3) + int(comp_tr.get("resilient", 0) or 0))
            comp_stress_cur = int(comp_copy.get("stress_marked", 0) or 0)
            if cleared_all_stress:
                comp_copy["stress_marked"] = 0
            elif comp_stress_cur >= comp_stress_max:
                # Official rule: a fled companion returns at the start of your next long rest with 1 Stress cleared.
                comp_copy["stress_marked"] = max(0, comp_stress_cur - 1)
            data["companion"] = comp_copy
        if hope_gain:
            data["hope_current"] = min(hope_max, max(0, int(data.get("hope_current", 0) or 0) + hope_gain))
        # Clear temporary conditions on a long rest
        data["conditions"] = [
            c for c in (data.get("conditions") or [])
            if isinstance(c, dict) and not c.get("is_temporary", True)
        ]
        return data

    raise CharacterServiceError(
        f"Rest kind {kind!r} is not supported for Daggerheart (expected 'short' or 'long')."
    )


def apply_rest(
    character_data: dict,
    kind: str,
    options: dict | None = None,
    style: SheetStyle | None = None,
) -> dict:
    options = options or {}
    data = dict(character_data)

    resolved_style = style
    if resolved_style is None and data.get("style"):
        try:
            resolved_style = SheetStyle(data["style"])
        except ValueError:
            resolved_style = None

    if resolved_style is not None and system_family_for(resolved_style) == SystemFamily.SHADOWRUN_ANARCHY_2:
        return _apply_anarchy_reset(data, kind)
    if resolved_style is not None and system_family_for(resolved_style) == SystemFamily.DRAW_STEEL:
        return _apply_draw_steel_reset(data, kind, options)
    if resolved_style is not None and system_family_for(resolved_style) == SystemFamily.DAGGERHEART:
        return _apply_daggerheart_reset(data, kind, options)

    con_mod = _attr_mod(data.get("con_score", {}))
    classes = [dict(c) for c in data.get("classes", [])]

    if kind == "short":
        _restore_hp(data, kind, classes, con_mod, options)
        data["classes"] = classes
        _refill_magic_resources(data, kind, options)
    elif kind == "long":
        _restore_hp(data, kind, classes, con_mod, options)
        _recover_hit_dice(data, classes, options)
        data["classes"] = classes
        _refill_magic_resources(data, kind, options)
    else:
        raise CharacterServiceError(f"Unknown rest kind: {kind}")

    _reset_trackers(data, kind)
    return data
