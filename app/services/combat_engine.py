"""
AI Helper Docstring
Purpose: Pure domain engine for the Combat Tracker & Encounter Builder (zero UI or DB dependencies). Computes turn slots with mixed-creature InitiativeGroup support, rolls initiatives, advances turns with automatic Start/End-of-turn condition duration expiry, applies 5e HP/Temp/DR/Half/Double damage with Bloodied status & Concentration DC calculation, applies Shadowrun: Anarchy 2.0 threshold damage & wound escalation, handles drag-to-group moves, and performs Clear Non-Keeps / Copy Keeps Only operations.
Interactions:
- `app.schemas.combat`: data models mutated/returned as validated Pydantic copies.
- `app.ui.components.combat.*`: delegates all mechanical rules here so UI components stay thin.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
import uuid
from typing import Literal, Sequence

from app.schemas.combat import (
    ActiveCondition,
    CombatEncounterState,
    Combatant,
    DrawSteelSide,
    InitiativeGroup,
    Sra2CombatWounds,
)
from app.services.reorder_helpers import reorder_by_ordered_ids

HpStatus = Literal["healthy", "bloodied", "down"]
DamageMode = Literal["damage", "heal", "temp"]
DamageModifier = Literal["normal", "half", "double"]


@dataclass(frozen=True)
class TurnSlot:
    """One turn slot in the initiative order (either a squad `InitiativeGroup` or a solo `Combatant`)."""

    slot_id: str
    is_group: bool
    name: str
    initiative: int | None
    tie_breaker: int
    members: tuple[Combatant, ...]
    group: InitiativeGroup | None = None
    init_mod: int = 0


def is_bloodied(combatant: Combatant) -> bool:
    """Return True when a 5e-family combatant is alive and at or below half max HP."""
    return combatant.hp_max > 0 and 0 < combatant.hp_current <= (combatant.hp_max // 2)


def hp_status(combatant: Combatant) -> HpStatus:
    """Return `'down'`, `'bloodied'`, or `'healthy'` for 5e-family health display."""
    if combatant.hp_max > 0 and combatant.hp_current <= 0:
        return "down"
    if is_bloodied(combatant):
        return "bloodied"
    return "healthy"


def sra2_wound_penalty(wounds: Sra2CombatWounds) -> tuple[int, str]:
    """Compute SRA2 wound dice-pool penalty `(penalty_int, short_label)` respecting Stim Patch."""
    if wounds.incapacitated:
        return (-99, "Incap")
    if wounds.stim_patch_active:
        return (0, "Stim")
    serious_checked = sum(1 for b in wounds.serious if b)
    if serious_checked > 0:
        return (-2, "-2")
    light_checked = sum(1 for b in wounds.light if b)
    if light_checked > 0:
        return (-1, "-1")
    return (0, "")


def generate_combatant_names(
    base_name: str,
    quantity: int,
    *,
    number_copies: bool = False,
) -> list[str]:
    """Generate `quantity` combatant names. Duplicate names are allowed when `number_copies=False`."""
    qty = max(1, min(20, int(quantity)))
    clean = (base_name or "Combatant").strip() or "Combatant"
    if not number_copies or qty == 1:
        return [clean] * qty
    return [f"{clean} {i}" for i in range(1, qty + 1)]


def build_turn_slots(
    state: CombatEncounterState,
    *,
    include_hidden: bool = False,
) -> list[TurnSlot]:
    """Build the initiative-sorted list of turn slots (grouped squads + solo combatants).

    Hidden (`visible=False`) combatants are excluded unless `include_hidden=True`.
    """
    eligible = [c for c in state.combatants if include_hidden or c.visible]
    groups_by_id = {g.id: g for g in state.init_groups}
    grouped_members: dict[str, list[Combatant]] = {}
    slots: list[TurnSlot] = []

    for c in eligible:
        if c.group_id and c.group_id in groups_by_id:
            grouped_members.setdefault(c.group_id, []).append(c)
        else:
            slots.append(
                TurnSlot(
                    slot_id=c.id,
                    is_group=False,
                    name=c.name,
                    initiative=c.initiative,
                    tie_breaker=c.tie_breaker,
                    members=(c,),
                    group=None,
                    init_mod=c.init_mod,
                )
            )

    for g in state.init_groups:
        members = grouped_members.get(g.id)
        if not members:
            continue
        slots.append(
            TurnSlot(
                slot_id=g.id,
                is_group=True,
                name=g.name,
                initiative=g.initiative,
                tie_breaker=g.tie_breaker,
                members=tuple(members),
                group=g,
                init_mod=g.init_mod,
            )
        )

    # Higher initiative first; ties break by explicit integer tie_breaker, then init_mod, then name.
    # Unrolled (`None`) slots sort cleanly after rolled slots.
    slots.sort(
        key=lambda s: (
            0 if s.initiative is not None else 1,
            -(s.initiative if s.initiative is not None else 0),
            -s.tie_breaker,
            -s.init_mod,
            s.name.lower(),
            s.slot_id,
        )
    )
    return slots


def roll_initiatives(
    state: CombatEncounterState,
    *,
    reroll_all: bool = False,
    die_sides: int = 20,
    include_hidden: bool = False,
    rng: random.Random | None = None,
) -> CombatEncounterState:
    """Roll initiative once per `InitiativeGroup` and once per ungrouped combatant."""
    r = rng or random
    out = state.model_copy(deep=True)
    active_group_ids = {
        c.group_id
        for c in out.combatants
        if c.group_id and (include_hidden or c.visible)
    }

    for g in out.init_groups:
        if g.id not in active_group_ids:
            continue
        if reroll_all or g.initiative is None:
            g.initiative = r.randint(1, die_sides) + g.init_mod
            g.tie_breaker = 0

    groups_by_id = {g.id: g for g in out.init_groups}
    for c in out.combatants:
        if not include_hidden and not c.visible:
            continue
        if c.group_id and c.group_id in groups_by_id:
            # Mirror group initiative onto member for convenience while keeping group authoritative.
            c.initiative = groups_by_id[c.group_id].initiative
            if reroll_all:
                c.tie_breaker = 0
        elif reroll_all or c.initiative is None:
            c.initiative = r.randint(1, die_sides) + c.init_mod
            c.tie_breaker = 0

    return out


def reorder_turn_slots(
    state: CombatEncounterState,
    new_slot_order_ids: Sequence[str],
    moved_slot_id: str,
) -> tuple[CombatEncounterState, str]:
    """Reorder visible turn slots in Play Mode via drag-and-drop.

    - Reordering within a tie preserves the original initiative number and normalizes
      integer `tie_breaker` values (`k, k-1, ..., 1`) across all slots sharing that
      initiative so even 4+ way ties stay in the exact chosen order.
    - Dragging across different initiatives adopts the neighbor's initiative (neighbor
      above when delaying downward, neighbor below when moving upward) and normalizes
      tie-breakers for the target initiative cluster.
    Returns `(new_state, summary_notice)`.
    """
    old_slots = build_turn_slots(state, include_hidden=False)
    old_ids = [s.slot_id for s in old_slots]
    slot_by_id = {s.slot_id: s for s in old_slots}

    if moved_slot_id not in slot_by_id:
        return state, ""

    # Deduplicate and keep only valid visible slot IDs; append any omitted visible slots cleanly.
    seen: set[str] = set()
    new_ids: list[str] = []
    for sid in new_slot_order_ids:
        if sid in slot_by_id and sid not in seen:
            seen.add(sid)
            new_ids.append(sid)
    for sid in old_ids:
        if sid not in seen:
            seen.add(sid)
            new_ids.append(sid)

    if new_ids == old_ids:
        return state, ""

    old_idx = old_ids.index(moved_slot_id)
    new_idx = new_ids.index(moved_slot_id)
    moved = slot_by_id[moved_slot_id]
    above = slot_by_id[new_ids[new_idx - 1]] if new_idx > 0 else None
    below = slot_by_id[new_ids[new_idx + 1]] if new_idx + 1 < len(new_ids) else None

    old_init = moved.initiative
    hi = above.initiative if above is not None else None
    lo = below.initiative if below is not None else None

    # Keep original initiative whenever it already respects descending order relative to neighbors.
    if old_init is not None:
        fits_above = above is None or (hi is not None and hi >= old_init)
        fits_below = below is None or lo is None or old_init >= lo
        keep_init = fits_above and fits_below
    else:
        keep_init = below is None or lo is None

    if keep_init:
        target_init = old_init
    elif new_idx > old_idx:
        # Dragged downward (Delay): act after `above` at `above`'s initiative.
        target_init = above.initiative if above is not None else None
    else:
        # Dragged upward (Ready / move ahead): act before `below` at `below`'s initiative.
        if below is not None and below.initiative is not None:
            target_init = below.initiative
        else:
            target_init = above.initiative if above is not None else None

    out = state.model_copy(deep=True)
    groups_by_id = {g.id: g for g in out.init_groups}
    combatants_by_id = {c.id: c for c in out.combatants}

    def _set_slot_init(sid: str, val: int | None) -> None:
        sl = slot_by_id[sid]
        if sl.is_group:
            if sid in groups_by_id:
                groups_by_id[sid].initiative = val
            for c in out.combatants:
                if c.group_id == sid:
                    c.initiative = val
        elif sid in combatants_by_id:
            combatants_by_id[sid].initiative = val

    def _set_slot_tie(sid: str, tb: int) -> None:
        sl = slot_by_id[sid]
        if sl.is_group:
            if sid in groups_by_id:
                groups_by_id[sid].tie_breaker = tb
        elif sid in combatants_by_id:
            combatants_by_id[sid].tie_breaker = tb

    _set_slot_init(moved_slot_id, target_init)

    # Effective initiative per visible slot after applying `target_init`.
    eff_init = {sid: (target_init if sid == moved_slot_id else slot_by_id[sid].initiative) for sid in new_ids}

    # Assign clean descending integer tie-breakers (k, k-1, ..., 1) for every slot at `target_init`.
    if target_init is not None:
        tied_ids = [sid for sid in new_ids if eff_init[sid] == target_init]
        if len(tied_ids) <= 1:
            for sid in tied_ids:
                _set_slot_tie(sid, 0)
        else:
            total = len(tied_ids)
            for pos, sid in enumerate(tied_ids):
                _set_slot_tie(sid, total - pos)
    else:
        _set_slot_tie(moved_slot_id, 0)

    # If `moved` left another initiative value behind and only 1 slot remains there, reset its tie_breaker.
    if old_init is not None and old_init != target_init:
        remaining_old = [sid for sid in new_ids if eff_init[sid] == old_init]
        if len(remaining_old) == 1:
            _set_slot_tie(remaining_old[0], 0)

    if target_init == old_init:
        if target_init is not None:
            notice = f"{moved.name}: tie order updated (Init {target_init})"
        else:
            notice = f"{moved.name}: order updated"
    else:
        old_s = str(old_init) if old_init is not None else "—"
        new_s = str(target_init) if target_init is not None else "—"
        if new_idx > old_idx and above is not None:
            notice = f"{moved.name}: Initiative {old_s} → {new_s} (after {above.name})"
        elif new_idx < old_idx and below is not None:
            notice = f"{moved.name}: Initiative {old_s} → {new_s} (before {below.name})"
        else:
            notice = f"{moved.name}: Initiative {old_s} → {new_s}"

    return out, notice


def _tick_conditions_for_members(
    combatants: list[Combatant],
    member_ids: set[str],
    timing: Literal["start", "end"],
) -> list[str]:
    """Decrement timed conditions matching `timing` on `member_ids`; auto-remove at 0."""
    notices: list[str] = []
    for c in combatants:
        if c.id not in member_ids:
            continue
        kept: list[ActiveCondition] = []
        for cond in c.conditions:
            if cond.rounds_remaining is not None and cond.tick_on == timing:
                next_r = cond.rounds_remaining - 1
                if next_r <= 0:
                    notices.append(f"{c.name}: {cond.name} expired")
                    continue
                kept.append(cond.model_copy(update={"rounds_remaining": next_r}))
            else:
                kept.append(cond)
        c.conditions = kept
    return notices


def advance_turn(
    state: CombatEncounterState,
    delta: int = 1,
) -> tuple[CombatEncounterState, list[str]]:
    """Advance (delta=+1) or rewind (delta=-1) the active turn across visible slots.

    When moving forward (`delta > 0`):
    - Ticks `tick_on == "end"` conditions on the leaving slot's member(s).
    - Wraps past the last slot and increments `round`.
    - Ticks `tick_on == "start"` conditions on the newly active slot's member(s).
    Returns `(new_state, expired_notices)`.
    """
    out = state.model_copy(deep=True)
    slots = build_turn_slots(out, include_hidden=False)
    if not slots:
        out.active_slot_id = None
        return out, []

    slot_ids = [s.slot_id for s in slots]
    notices: list[str] = []

    if out.active_slot_id not in slot_ids:
        # Start combat on slot 0 (or last slot if stepping backward from unset).
        target_slot = slots[0] if delta >= 0 else slots[-1]
        out.active_slot_id = target_slot.slot_id
        if delta > 0:
            notices.extend(
                _tick_conditions_for_members(
                    out.combatants, {m.id for m in target_slot.members}, "start"
                )
            )
        return out, notices

    cur_idx = slot_ids.index(out.active_slot_id)
    leaving_slot = slots[cur_idx]

    if delta > 0:
        notices.extend(
            _tick_conditions_for_members(
                out.combatants, {m.id for m in leaving_slot.members}, "end"
            )
        )
        next_idx = cur_idx + 1
        if next_idx >= len(slots):
            next_idx = 0
            out.round += 1
        entering_slot = slots[next_idx]
        out.active_slot_id = entering_slot.slot_id
        notices.extend(
            _tick_conditions_for_members(
                out.combatants, {m.id for m in entering_slot.members}, "start"
            )
        )
        return out, notices

    # Stepping backward (delta < 0): no duration ticks, decrement round on wrap (floor 1).
    prev_idx = cur_idx - 1
    if prev_idx < 0:
        prev_idx = len(slots) - 1
        out.round = max(1, out.round - 1)
    out.active_slot_id = slots[prev_idx].slot_id
    return out, []


def apply_hp_delta(
    combatant: Combatant,
    amount: int,
    *,
    mode: DamageMode = "damage",
    modifier: DamageModifier = "normal",
    apply_dr: bool = False,
) -> tuple[Combatant, int | None]:
    """Apply damage, healing, or Temp HP to a 5e-family combatant.

    Returns `(updated_combatant, concentration_dc)` where `concentration_dc` is
    `max(10, effective_damage // 2)` if the combatant is concentrating and took
    net damage > 0, else `None`.
    """
    amt = max(0, int(amount))
    c = combatant.model_copy(deep=True)

    if mode == "temp":
        c.hp_temp = amt
        return c, None

    if mode == "heal":
        if c.hp_max > 0:
            c.hp_current = min(c.hp_max, c.hp_current + amt)
        else:
            c.hp_current = c.hp_current + amt
        return c, None

    # Damage mode: optional DR, then resistance/vulnerability modifier, then Temp HP -> HP.
    eff = amt
    if apply_dr and c.dr > 0:
        eff = max(0, eff - c.dr)
    if modifier == "half":
        eff = eff // 2
    elif modifier == "double":
        eff = eff * 2

    if eff <= 0:
        return c, None

    rem = eff
    if c.hp_temp > 0:
        absorbed = min(c.hp_temp, rem)
        c.hp_temp -= absorbed
        rem -= absorbed
    c.hp_current = max(0, c.hp_current - rem)

    conc_dc = max(10, eff // 2) if c.concentrating else None
    return c, conc_dc


def apply_sra2_damage(
    wounds: Sra2CombatWounds,
    dv: int,
    *,
    track: Literal["physical", "mental"] = "physical",
) -> tuple[Sra2CombatWounds, str]:
    """Apply incoming DV against Shadowrun: Anarchy 2.0 wound thresholds.

    Thresholds are `[light_thr, serious_thr, incap_thr]`:
    - `dv < light_thr`: No wound (absorbed by armor/soak).
    - `light_thr <= dv < serious_thr`: 1 Light wound (escalates to Serious -> Incap if full).
    - `serious_thr <= dv < incap_thr`: 1 Serious wound (escalates to Incap if full).
    - `dv >= incap_thr`: Incapacitated.
    """
    w = wounds.model_copy(deep=True)
    thresholds = w.phys_thresholds if track == "physical" else w.mental_thresholds
    light_thr, serious_thr, incap_thr = (
        thresholds[0] if len(thresholds) > 0 else 3,
        thresholds[1] if len(thresholds) > 1 else 6,
        thresholds[2] if len(thresholds) > 2 else 9,
    )
    amt = max(0, int(dv))
    if amt < light_thr:
        return w, "No wound (below Light threshold)"

    if amt >= incap_thr:
        w.incapacitated = True
        return w, "Incapacitated"

    if amt >= serious_thr:
        for i, filled in enumerate(w.serious):
            if not filled:
                w.serious[i] = True
                return w, "Serious wound"
        w.incapacitated = True
        return w, "Incapacitated (Serious track full)"

    # Light wound — escalate if all Light boxes are already marked.
    for i, filled in enumerate(w.light):
        if not filled:
            w.light[i] = True
            return w, "Light wound"
    for i, filled in enumerate(w.serious):
        if not filled:
            w.serious[i] = True
            return w, "Serious wound (Light track full)"
    w.incapacitated = True
    return w, "Incapacitated (all wound tracks full)"


def move_combatant_to_group(
    state: CombatEncounterState,
    combatant_id: str,
    target_group_id: str | None,
    new_target_order_ids: Sequence[str] | None = None,
) -> CombatEncounterState:
    """Assign `combatant_id` to `target_group_id` (or `None` for Individual) and apply ordering."""
    out = state.model_copy(deep=True)
    groups_by_id = {g.id: g for g in out.init_groups}
    valid_gid = target_group_id if (target_group_id and target_group_id in groups_by_id) else None

    target_c = next((c for c in out.combatants if c.id == combatant_id), None)
    if target_c is None:
        return out

    target_c.group_id = valid_gid
    if valid_gid is not None:
        grp = groups_by_id[valid_gid]
        # Seed group init_mod from its first member when the group has no init_mod yet.
        existing_members = [c for c in out.combatants if c.group_id == valid_gid and c.id != combatant_id]
        if not existing_members and grp.init_mod == 0 and target_c.init_mod != 0:
            grp.init_mod = target_c.init_mod
        if grp.initiative is not None:
            target_c.initiative = grp.initiative

    if new_target_order_ids:
        out.combatants = reorder_by_ordered_ids(
            out.combatants,
            list(new_target_order_ids),
            id_fn=lambda c: c.id,
        )
    return out


def clear_non_keeps(
    state: CombatEncounterState,
    *,
    reset_round: bool = True,
) -> CombatEncounterState:
    """Remove all combatants with `keep=False`, prune empty groups, and reset round/turn."""
    out = state.model_copy(deep=True)
    out.combatants = [c for c in out.combatants if c.keep]
    remaining_gids = {c.group_id for c in out.combatants if c.group_id}
    out.init_groups = [g for g in out.init_groups if g.id in remaining_gids]
    if reset_round:
        out.round = 1
        out.active_slot_id = None
    return out


def copy_keeps_state(source_state: CombatEncounterState) -> CombatEncounterState:
    """Create a fresh encounter state seeded ONLY with `keep=True` combatants (fresh UUIDs)."""
    kept_combatants: list[Combatant] = []
    old_to_new_gid: dict[str, str] = {}
    kept_groups: list[InitiativeGroup] = []
    groups_by_id = {g.id: g for g in source_state.init_groups}

    for c in source_state.combatants:
        if not c.keep:
            continue
        new_gid: str | None = None
        if c.group_id and c.group_id in groups_by_id:
            if c.group_id not in old_to_new_gid:
                src_g = groups_by_id[c.group_id]
                new_g = src_g.model_copy(
                    update={"id": str(uuid.uuid4()), "initiative": None}
                )
                old_to_new_gid[c.group_id] = new_g.id
                kept_groups.append(new_g)
            new_gid = old_to_new_gid[c.group_id]
        cloned = c.model_copy(
            deep=True,
            update={
                "id": str(uuid.uuid4()),
                "group_id": new_gid,
                "initiative": None,
                "visible": True,
            },
        )
        kept_combatants.append(cloned)

    return CombatEncounterState(
        mode="setup",
        round=1,
        active_slot_id=None,
        auto_expand_active=source_state.auto_expand_active,
        init_groups=kept_groups,
        combatants=kept_combatants,
        encounter_notes="",
        difficulty=source_state.difficulty.model_copy(deep=True),
    )


def import_keeps_into(
    source_state: CombatEncounterState,
    target_state: CombatEncounterState,
) -> tuple[CombatEncounterState, int]:
    """Copy `keep=True` combatants from `source_state` into `target_state` with fresh UUIDs.

    Skips combatants whose `(name.lower(), source_id)` already exists as a `keep=True`
    entry in `target_state` so repeating Import Keeps won't double up the party.
    Returns `(updated_target, added_count)`.
    """
    out = target_state.model_copy(deep=True)
    existing_keys = {
        (c.name.strip().lower(), c.source_id)
        for c in out.combatants
        if c.keep
    }
    added = 0
    for c in source_state.combatants:
        if not c.keep:
            continue
        key = (c.name.strip().lower(), c.source_id)
        if key in existing_keys:
            continue
        existing_keys.add(key)
        out.combatants.append(
            c.model_copy(
                deep=True,
                update={
                    "id": str(uuid.uuid4()),
                    "group_id": None,
                    "initiative": None,
                    "visible": True,
                },
            )
        )
        added += 1
    return out, added


# ---------------------------------------------------------------------------
# Draw Steel Alternating Side-Activation Engine, Malice & Minion Squads
# ---------------------------------------------------------------------------

DrawSteelStaminaStatus = Literal["healthy", "winded", "dying", "dead", "down"]


@dataclass(frozen=True)
class DrawSteelSlot:
    """One selectable turn unit on either the Heroes side or the Director side."""

    slot_id: str
    side: DrawSteelSide
    is_group: bool
    name: str
    members: tuple[Combatant, ...]
    turns_per_round: int
    turns_taken: int
    total_ev: int
    is_ready: bool
    is_active: bool
    all_defeated: bool
    has_captain: bool
    has_villain_actions: bool
    just_acted_last: bool


def minions_alive_count(combatant: Combatant) -> int:
    """Compute how many minions remain standing in a Minion Squad's shared Stamina pool."""
    if combatant.ds.organization != "minion":
        return 1 if combatant.hp_current > 0 else 0
    each = max(1, int(combatant.ds.minion_stamina_each or 1))
    pool = max(0, int(combatant.hp_current))
    if pool <= 0:
        return 0
    return min(int(combatant.ds.minion_count), math.ceil(pool / each))


def draw_steel_stamina_status(combatant: Combatant) -> DrawSteelStaminaStatus:
    """Return Draw Steel Stamina state (`healthy`, `winded`, `dying`, `dead`, `down`)."""
    org = combatant.ds.organization
    if org == "minion":
        return "down" if combatant.hp_current <= 0 else "healthy"
    winded = combatant.hp_max // 2
    if org == "hero":
        if combatant.hp_max > 0 and combatant.hp_current <= -winded:
            return "dead"
        if combatant.hp_current <= 0:
            return "dying"
        if combatant.hp_current <= winded:
            return "winded"
        return "healthy"
    if combatant.hp_max > 0 and combatant.hp_current <= 0:
        return "down"
    if combatant.hp_max > 0 and combatant.hp_current <= winded:
        return "winded"
    return "healthy"


def apply_draw_steel_stamina(
    combatant: Combatant,
    amount: int,
    *,
    mode: DamageMode = "damage",
    area_targets: int | None = None,
) -> tuple[Combatant, str]:
    """Apply Stamina damage, healing, or Temp Stamina under Draw Steel v1.01 rules.

    - Minion Squads cannot regain Stamina or gain Temp Stamina; damage reduces the
      shared pool (capped at `area_targets * minion_stamina_each` for Area effects)
      and reports how many minions dropped.
    - Heroes allow negative Stamina down to `-Winded` (Dying -> Dead).
    - Non-minion monsters clamp at 0 and report Winded / Defeated transitions.
    Returns `(updated_combatant, notice)`.
    """
    amt = max(0, int(amount))
    out = combatant.model_copy(deep=True)
    if amt == 0:
        return out, ""

    org = out.ds.organization
    if org == "minion":
        if mode != "damage":
            return out, "Minions cannot regain Stamina or gain Temporary Stamina."
        each = max(1, int(out.ds.minion_stamina_each or 1))
        prev_alive = minions_alive_count(out)
        eff_dmg = amt
        if area_targets is not None and area_targets > 0:
            eff_dmg = min(amt, int(area_targets) * each)
        out.hp_current = max(0, out.hp_current - eff_dmg)
        new_alive = minions_alive_count(out)
        dropped = max(0, prev_alive - new_alive)
        if new_alive == 0 and prev_alive > 0:
            return out, f"{out.name} wiped out! ({dropped} minion{'s' if dropped != 1 else ''} dropped)"
        if dropped > 0:
            return (
                out,
                f"{out.name}: {dropped} minion{'s' if dropped != 1 else ''} dropped! "
                f"({new_alive}/{out.ds.minion_count} alive)",
            )
        return out, f"{out.name}: took {eff_dmg} damage ({out.hp_current}/{out.hp_max} pool, {new_alive} alive)"

    prev_status = draw_steel_stamina_status(out)
    if mode == "temp":
        out.hp_temp = max(out.hp_temp, amt)
        return out, f"{out.name}: Temp Stamina set to {out.hp_temp}"
    if mode == "heal":
        out.hp_current = min(out.hp_max, out.hp_current + amt)
        return out, ""

    # Damage: absorb Temp Stamina first.
    absorbed = min(out.hp_temp, amt)
    out.hp_temp -= absorbed
    rem = amt - absorbed
    if org == "hero":
        dying_floor = -(out.hp_max // 2) if out.hp_max > 0 else 0
        out.hp_current = max(dying_floor, out.hp_current - rem)
    else:
        out.hp_current = max(0, out.hp_current - rem)

    new_status = draw_steel_stamina_status(out)
    if new_status != prev_status:
        if new_status == "dead":
            return out, f"{out.name} reached -{out.hp_max // 2} Stamina (Dead)!"
        if new_status == "dying":
            return out, f"{out.name} is Dying!"
        if new_status == "down":
            return out, f"{out.name} is defeated!"
        if new_status == "winded":
            return out, f"{out.name} is Winded!"
    return out, ""


def living_hero_count(state: CombatEncounterState) -> int:
    """Count living friendly heroes/retainers generating Director Malice."""
    count = 0
    for c in state.combatants:
        if not c.visible or c.disposition != "friendly":
            continue
        if c.ds.organization == "terrain":
            continue
        if draw_steel_stamina_status(c) not in {"dead", "down"}:
            count += 1
    return count


def compute_draw_steel_avg_victories(state: CombatEncounterState) -> int:
    """Return encounter avg_victories (or average across imported Draw Steel PCs when set)."""
    if state.draw_steel.avg_victories > 0:
        return int(state.draw_steel.avg_victories)
    pc_v = [
        int(c.ds.victories)
        for c in state.combatants
        if c.disposition == "friendly" and c.source_kind == "character"
    ]
    if not pc_v:
        return 0
    return sum(pc_v) // len(pc_v)


def _is_member_defeated(c: Combatant) -> bool:
    return draw_steel_stamina_status(c) in {"dead", "down"}


def build_draw_steel_side_slots(
    state: CombatEncounterState,
    *,
    include_hidden: bool = False,
) -> tuple[list[DrawSteelSlot], list[DrawSteelSlot], list[Combatant]]:
    """Build `(hero_slots, director_slots, terrain_objects)` for Draw Steel alternating play."""
    eligible = [c for c in state.combatants if include_hidden or c.visible]
    terrain = [c for c in eligible if c.ds.organization == "terrain"]
    creatures = [c for c in eligible if c.ds.organization != "terrain"]

    groups_by_id = {g.id: g for g in state.init_groups}
    grouped: dict[str, list[Combatant]] = {}
    hero_slots: list[DrawSteelSlot] = []
    director_slots: list[DrawSteelSlot] = []

    for c in creatures:
        if c.group_id and c.group_id in groups_by_id:
            grouped.setdefault(c.group_id, []).append(c)
            continue
        side: DrawSteelSide = "heroes" if c.disposition == "friendly" else "director"
        defeated = _is_member_defeated(c)
        tpr = max(1, int(c.ds.turns_per_round or (2 if c.ds.organization == "solo" else 1)))
        taken = int(c.ds.turns_taken_this_round or 0)
        slot = DrawSteelSlot(
            slot_id=c.id,
            side=side,
            is_group=False,
            name=c.name,
            members=(c,),
            turns_per_round=tpr,
            turns_taken=taken,
            total_ev=int(c.ds.ev or 0),
            is_ready=(not defeated) and (taken < tpr),
            is_active=(state.active_slot_id == c.id),
            all_defeated=defeated,
            has_captain=False,
            has_villain_actions=c.ds.organization in {"leader", "solo"},
            just_acted_last=(state.draw_steel.last_activated_slot_id == c.id),
        )
        (hero_slots if side == "heroes" else director_slots).append(slot)

    for g in state.init_groups:
        members = grouped.get(g.id)
        if not members:
            continue
        side = "heroes" if all(m.disposition == "friendly" for m in members) else "director"
        all_def = all(_is_member_defeated(m) for m in members)
        tpr = max(
            int(g.turns_per_round or 1),
            max((int(m.ds.turns_per_round or 1) for m in members), default=1),
        )
        taken = int(g.turns_taken_this_round or 0)
        has_minion = any(m.ds.organization == "minion" for m in members)
        has_non_minion_living = any(
            m.ds.organization not in {"minion", "terrain"} and not _is_member_defeated(m)
            for m in members
        )
        slot = DrawSteelSlot(
            slot_id=g.id,
            side=side,
            is_group=True,
            name=g.name,
            members=tuple(members),
            turns_per_round=tpr,
            turns_taken=taken,
            total_ev=sum(int(m.ds.ev or 0) for m in members),
            is_ready=(not all_def) and (taken < tpr),
            is_active=(state.active_slot_id == g.id),
            all_defeated=all_def,
            has_captain=has_minion and has_non_minion_living,
            has_villain_actions=any(m.ds.organization in {"leader", "solo"} for m in members),
            just_acted_last=(state.draw_steel.last_activated_slot_id == g.id),
        )
        (hero_slots if side == "heroes" else director_slots).append(slot)

    return hero_slots, director_slots, terrain


def roll_draw_steel_first_side(
    state: CombatEncounterState,
    *,
    rng: random.Random | None = None,
) -> tuple[CombatEncounterState, int, DrawSteelSide]:
    """Roll 1d10 to decide who goes first (6-10 Heroes, 1-5 Director)."""
    r = rng or random
    roll = r.randint(1, 10)
    first: DrawSteelSide = "heroes" if roll >= 6 else "director"
    out = state.model_copy(deep=True)
    out.draw_steel.first_side_roll = roll
    out.draw_steel.first_side = first
    if out.active_slot_id is None:
        out.draw_steel.current_side = first
    return out, roll, first


def start_draw_steel_combat_malice(
    state: CombatEncounterState,
) -> tuple[CombatEncounterState, int]:
    """Award Round 1 starting Malice: `avg_victories + living_heroes + 1`."""
    out = state.model_copy(deep=True)
    heroes = living_hero_count(out)
    avg_v = compute_draw_steel_avg_victories(out)
    gained = avg_v + heroes + 1
    out.draw_steel.malice = min(999, out.draw_steel.malice + gained)
    out.draw_steel.malice_combat_started = True
    return out, gained


def _tick_draw_steel_conditions(
    combatant: Combatant,
    timing: Literal["start", "end"],
) -> list[str]:
    """Tick Draw Steel EoT / timed conditions and emit Save Ends (6+ on 1d10) reminders."""
    notices: list[str] = []
    remaining: list[ActiveCondition] = []
    for cond in combatant.conditions:
        if timing == "end" and cond.rounds_remaining is None and "save" in (cond.note or "").lower():
            notices.append(f"{combatant.name}: roll Save Ends (6+ on 1d10) for {cond.name}")
            remaining.append(cond)
            continue
        if cond.rounds_remaining is not None and cond.tick_on == timing:
            new_rem = cond.rounds_remaining - 1
            if new_rem <= 0:
                notices.append(f"{cond.name} expired on {combatant.name}")
                continue
            remaining.append(cond.model_copy(update={"rounds_remaining": new_rem}))
        else:
            remaining.append(cond)
    combatant.conditions = remaining
    return notices


def activate_draw_steel_slot(
    state: CombatEncounterState,
    slot_id: str,
) -> tuple[CombatEncounterState, list[str]]:
    """Make `slot_id` the currently active Hero or Director Monster Group."""
    out = state.model_copy(deep=True)
    hero_slots, dir_slots, _ = build_draw_steel_side_slots(out, include_hidden=False)
    target = next((s for s in hero_slots + dir_slots if s.slot_id == slot_id), None)
    if target is None:
        return out, []

    out.active_slot_id = slot_id
    out.draw_steel.current_side = target.side
    member_ids = {m.id for m in target.members}
    notices: list[str] = []
    for c in out.combatants:
        if c.id in member_ids:
            notices.extend(_tick_draw_steel_conditions(c, "start"))
    return out, notices


def end_draw_steel_turn(
    state: CombatEncounterState,
) -> tuple[CombatEncounterState, list[str], bool]:
    """End the active Draw Steel turn, mark it acted, and flip to the opposing side if ready.

    Returns `(new_state, notices, round_complete)`.
    """
    out = state.model_copy(deep=True)
    if not out.active_slot_id:
        return out, [], False

    hero_slots, dir_slots, _ = build_draw_steel_side_slots(out, include_hidden=False)
    active = next((s for s in hero_slots + dir_slots if s.slot_id == out.active_slot_id), None)
    if active is None:
        out.active_slot_id = None
        return out, [], False

    notices: list[str] = []
    member_ids = {m.id for m in active.members}
    for c in out.combatants:
        if c.id in member_ids:
            notices.extend(_tick_draw_steel_conditions(c, "end"))

    if active.is_group:
        for g in out.init_groups:
            if g.id == active.slot_id:
                g.turns_taken_this_round = min(g.turns_per_round, g.turns_taken_this_round + 1)
    else:
        for c in out.combatants:
            if c.id == active.slot_id:
                tpr = max(1, int(c.ds.turns_per_round or 1))
                c.ds.turns_taken_this_round = min(tpr, c.ds.turns_taken_this_round + 1)

    finished_side = active.side
    out.draw_steel.last_activated_slot_id = active.slot_id
    out.active_slot_id = None

    # Determine next side from remaining Ready slots.
    h_after, d_after, _ = build_draw_steel_side_slots(out, include_hidden=False)
    heroes_ready = any(s.is_ready for s in h_after)
    director_ready = any(s.is_ready for s in d_after)

    if not heroes_ready and not director_ready:
        return out, notices, True

    other_side: DrawSteelSide = "director" if finished_side == "heroes" else "heroes"
    if other_side == "heroes" and heroes_ready:
        out.draw_steel.current_side = "heroes"
    elif other_side == "director" and director_ready:
        out.draw_steel.current_side = "director"
    else:
        out.draw_steel.current_side = finished_side

    return out, notices, False


def toggle_draw_steel_slot_acted(
    state: CombatEncounterState,
    slot_id: str,
) -> CombatEncounterState:
    """Manually toggle a slot between Ready (`0`) and Acted (`turns_per_round`) for undo/bonus turns."""
    out = state.model_copy(deep=True)
    for g in out.init_groups:
        if g.id == slot_id:
            if g.turns_taken_this_round > 0:
                g.turns_taken_this_round = max(0, g.turns_taken_this_round - 1)
            else:
                g.turns_taken_this_round = max(1, g.turns_per_round)
            if out.active_slot_id == slot_id:
                out.active_slot_id = None
            return out
    for c in out.combatants:
        if c.id == slot_id:
            tpr = max(1, int(c.ds.turns_per_round or 1))
            if c.ds.turns_taken_this_round > 0:
                c.ds.turns_taken_this_round = max(0, c.ds.turns_taken_this_round - 1)
            else:
                c.ds.turns_taken_this_round = tpr
            if out.active_slot_id == slot_id:
                out.active_slot_id = None
            return out
    return out


def toggle_draw_steel_villain_action(
    state: CombatEncounterState,
    combatant_id: str,
    va_index: int,
) -> tuple[CombatEncounterState, str]:
    """Toggle Villain Action pip 0/1/2 on a Leader or Solo monster."""
    if va_index not in (0, 1, 2):
        return state, ""
    out = state.model_copy(deep=True)
    for c in out.combatants:
        if c.id != combatant_id:
            continue
        cur = bool(c.ds.villain_actions_used[va_index])
        c.ds.villain_actions_used[va_index] = not cur
        if not cur:
            out.draw_steel.villain_action_used_this_round = True
            return out, f"{c.name} used Villain Action {va_index + 1}!"
        return out, f"Reset Villain Action {va_index + 1} on {c.name}"
    return out, ""


def start_draw_steel_next_round(
    state: CombatEncounterState,
    *,
    auto_add_malice: bool = True,
) -> tuple[CombatEncounterState, int]:
    """Advance to Round N+1, reset all Ready flags & Villain Action round lock, and gain Malice."""
    out = state.model_copy(deep=True)
    out.round += 1
    out.active_slot_id = None
    out.draw_steel.last_activated_slot_id = None
    out.draw_steel.villain_action_used_this_round = False
    out.draw_steel.current_side = out.draw_steel.first_side

    for g in out.init_groups:
        g.turns_taken_this_round = 0
    for c in out.combatants:
        c.ds.turns_taken_this_round = 0
        # Surprised expires at the end of Round 1.
        if out.round == 2:
            c.conditions = [cd for cd in c.conditions if cd.name.strip().lower() != "surprised"]

    gained = 0
    if auto_add_malice:
        gained = living_hero_count(out) + out.round
        out.draw_steel.malice = min(999, out.draw_steel.malice + gained)
        out.draw_steel.malice_combat_started = True
    return out, gained


def apply_last_stand_stamina(state: CombatEncounterState) -> tuple[CombatEncounterState, int]:
    """Optional Rule (Draw Steel: Monsters p.32): drop living enemies to 1 Stamina (or 1/minion)."""
    out = state.model_copy(deep=True)
    affected = 0
    for c in out.combatants:
        if not c.visible or c.disposition == "friendly" or c.ds.organization == "terrain":
            continue
        if c.ds.organization == "minion":
            alive = minions_alive_count(c)
            if alive > 0 and c.hp_current > alive:
                c.hp_current = alive
                c.ds.minion_stamina_each = 1
                affected += 1
        elif c.hp_current > 1:
            c.hp_current = 1
            c.hp_temp = 0
            affected += 1
    return out, affected
